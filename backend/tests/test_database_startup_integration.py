"""Exercise the API's real database initializer with the CI replica set."""
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from pymongo import MongoClient


STRICT_ID_COLLECTIONS = (
    "provider_payouts", "provider_settlement_evidence", "pos_returns",
    "shop_supplier_invoices", "shop_purchase_orders", "delivery_provider_settings",
)


@pytest.mark.parametrize("previous_indexes", [False, True], ids=["empty", "existing"])
def test_database_startup_preserves_id_constraints(previous_indexes):
    uri = os.environ.get("RTEQ_TEST_MONGO_URI")
    if not uri:
        pytest.skip("Provide the disposable CI replica set with RTEQ_TEST_MONGO_URI.")
    assert uri.startswith(("mongodb://127.0.0.1:", "mongodb://localhost:")) and "@" not in uri
    with MongoClient(uri) as client:
        database = client["rteq_startup_test_" + uuid4().hex]
        env = {
            **os.environ,
            "MONGO_URL": uri, "DB_NAME": database.name,
            "APP_ORIGIN": "https://example.test",
            "ENCRYPTION_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
            "RTEQ_RESTRICTED_DB_ROLE": "0",
            "RTEQ_AI_DAILY_REQUESTS": "100", "RTEQ_AI_MAX_OUTPUT_TOKENS": "2000",
            "RTEQ_AI_TIMEOUT_SECONDS": "30",
            "AI_OPENAI_BASE_URL": "https://openai.example.test",
            "AI_ANTHROPIC_BASE_URL": "https://anthropic.example.test",
            "AI_GEMINI_BASE_URL": "https://gemini.example.test",
        }
        try:
            if previous_indexes:
                # Reuse an existing strict index regardless of its name. Retain any
                # older sparse index while building a stronger index alongside it.
                for name in STRICT_ID_COLLECTIONS:
                    if name == "provider_settlement_evidence":
                        database[name].create_index("id", unique=True)
                    else:
                        database[name].create_index("id", unique=True, sparse=True)
                database.delivery_provider_settings.create_index(
                    "id", unique=True, name="delivery_provider_id_unique"
                )
                database.shop_purchase_orders.create_index("id", unique=True, name="custom_unique")
                database.pos_returns.insert_one({"id": "existing-return"})
            database.products.insert_many([
                {'id':'blank-a','sku':'blank-a','slug':'blank-a','barcode_keys':[]},
                {'id':'blank-b','sku':'blank-b','slug':'blank-b','barcode_keys':[]},
                {'id':'coded','sku':'coded','slug':'coded','barcode':'XYZ-1'},
            ])
            for _ in range(2):
                subprocess.run(
                    [sys.executable, "-c",
                     "import asyncio; from initialize import initialize; asyncio.run(initialize())"],
                    cwd=Path(__file__).resolve().parents[1], env=env, check=True, timeout=120,
                )
            assert database.vehicle_makes.count_documents({'source':'RTEQ starter directory'}) == 96
            assert database.vehicle_models.count_documents({'catalogue_only':True}) == 520
            assert database.vehicle_models.count_documents({'vehicle_types':'truck'}) == 95
            assert database.vehicle_variants.count_documents({}) == 0
            assert database.file_service_compatibility.count_documents({}) == 0
            assert database.products.count_documents({'id':{'$in':['blank-a','blank-b']},
                                                       'barcode_keys':{'$exists':False}})==2
            assert database.products.find_one({'id':'coded'})['barcode_keys']==['xyz-1']
            for name in STRICT_ID_COLLECTIONS:
                indexes = database[name].index_information()
                strict = [idx for idx in indexes.values() if idx["key"] == [("id", 1)]
                          and idx.get("unique") and not idx.get("sparse")
                          and "partialFilterExpression" not in idx]
                assert len(strict) == 1, (name, indexes)
                if previous_indexes and name != "provider_settlement_evidence":
                    assert indexes["id_1"]["sparse"]
            if previous_indexes:
                assert "custom_unique" in database.shop_purchase_orders.index_information()
                assert database.pos_returns.count_documents({"id": "existing-return"}) == 1
        finally:
            client.drop_database(database.name)

def test_editor_recovery_and_admin_queues(monkeypatch):
    """Use only the disposable integration replica set, never the application DB."""
    import asyncio
    from datetime import datetime, timezone, timedelta
    from fastapi import HTTPException, Response
    from motor.motor_asyncio import AsyncIOMotorClient
    from unittest.mock import AsyncMock

    uri = os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri
    import editor_workspace as editor

    async def verify():
        client = AsyncIOMotorClient(uri)
        db = client['rteq_recovery_test_' + uuid4().hex]
        monkeypatch.setattr(editor, 'db', db)
        monkeypatch.setattr(editor, '_index_ready', False)
        monkeypatch.setattr(editor, 'rate_limit', AsyncMock())
        owner = {'id': 'writer', 'roles': ['super_admin'], 'grants': ['shop.products.view', 'shop.products.publish'], '_session': {'mfa_verified': True}}
        try:
            draft = editor.Recovery(base=4, data={'title': 'Private draft', 'unicode': 'Δοκιμή'})
            first = await editor.write_copy('site', 'site', draft, owner)
            res = Response()
            saved = await editor.read_copy('site', 'site', res, owner)
            assert saved['data'] == draft.data and saved['base'] == 4
            assert 'no-store' in res.headers['Cache-Control']
            assert await editor.read_copy('site', 'site', res, dict(owner, id='other')) == {}
            assert await editor.read_copy('site', 'site', res, dict(owner, denials=['cms.publish'])) == {}
            assert await db.site_drafts.count_documents({}) == 0
            assert (await db.editor_recovery.index_information())['editor_recovery_expiry']['expireAfterSeconds'] == 0
            with pytest.raises(HTTPException) as stale:
                await editor.write_copy('site', 'site', draft, owner)
            assert stale.value.status_code == 409
            update = draft.model_copy(update={'previous': first['tag']})
            second = await editor.write_copy('site', 'site', update, owner)
            assert second['tag'] != first['tag']
            with pytest.raises(HTTPException):
                await editor.discard_copy('site', 'site', first['tag'], owner)
            assert await editor.discard_copy('site', 'site', second['tag'], owner) == {'ok': True}
            with pytest.raises(HTTPException) as denied:
                await editor.write_copy('site', 'site', draft, {'roles': ['customer'], 'id': 'buyer'})
            assert denied.value.status_code == 403
            await editor.write_copy('site', 'site', draft, owner)
            past = datetime.now(timezone.utc) - timedelta(hours=1)
            await db.editor_recovery.update_many({}, {'$set': {'expires_at': past}})
            assert await editor.read_copy('site', 'site', res, owner) == {}
            await editor.write_copy('site', 'site', draft, owner)
            with pytest.raises(HTTPException):
                editor.encode_copy({'body': 'x' * 800000})
            with pytest.raises(HTTPException):
                await editor.overview(res, dict(owner, roles=['admin']))
            with pytest.raises(HTTPException):
                await editor.overview(res, dict(owner, _session={}))
            await db.cms_pages.insert_many([{'workflow': 'in_review'}, {'workflow': 'draft'}])
            await db.site_drafts.insert_one({'id': 'site', 'workflow': 'in_review'})
            await db.products.insert_many([{'status': 'draft'}, {'status': 'published'}])
            await db.customer_registration_requests.insert_one({'status': 'pending', 'purge_at': past})
            counts = (await editor.overview(res, owner))['counts']
            assert counts == {'site': 1, 'entries': 1, 'products': 1, 'registrations': 0}
        finally:
            await client.drop_database(db.name)
            client.close()

    asyncio.run(verify())

def test_large_catalogue_and_compatibility_matrix(monkeypatch):
    import asyncio
    from motor.motor_asyncio import AsyncIOMotorClient
    import tuning_catalog as catalog
    uri = os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client = AsyncIOMotorClient(uri)
        db = client['rteq_vehicle_test_' + uuid4().hex]
        monkeypatch.setattr(catalog, 'db', db)
        try:
            await catalog.init_catalog()
            owner={'id':'cataloguer','roles':['super_admin']}
            page=await catalog.browse('models',page=11,user=owner)
            assert page['total']==520 and len(page['items'])==20
            make=await db.vehicle_makes.find_one({'slug':'mercedes-benz'})
            truck_models=await catalog.public_vehicle_models(make_id=make['id'],vehicle_type='truck')
            assert 'Actros' in {x['name'] for x in truck_models}
            assert 'A-Class' not in {x['name'] for x in truck_models}
            model=truck_models[0]
            await db.vehicle_models.update_one({'id':model['id']},{'$set':{'status':'archived','name':'Archived'}})
            await catalog.init_catalog()
            assert await db.vehicle_models.count_documents({})==520
            assert await db.vehicle_models.find_one({'id':model['id'],'status':'archived','name':'Archived'})
            verified={'status':'active','verification_state':'confirmed','source_reference':'test','verified_on':'2026-01-01','confidence':90}
            await db.vehicle_variants.insert_one(dict(verified,id='v',model_id=truck_models[1]['id']))
            await db.vehicle_control_units.insert_many([dict(verified,id=i,variant_id='v') for i in ('a','b')])
            await db.file_services.insert_many([{'id':i,'status':'active'} for i in ('one','two')])
            await db.launch_approvals.insert_one({'gate':'lawful_catalog','status':'approved','evidence_reference':'test'})
            await db.file_service_compatibility.insert_many([
                dict(verified,service_id='one',variant_id='v',state='confirmed'),
                dict(verified,service_id='one',variant_id='v',control_unit_id='b',state='restricted')])
            request=catalog.FitmentBatch(variant_id='v',service_ids=['one','two'],control_unit_ids=['a','b'])
            rows=await catalog.public_compatibility_batch(request)
            assert rows[0]['one']['state']=='confirmed' and rows[1]['one']['state']=='restricted'
            assert rows[1]['two']['state']=='needs_review'
            await db.vehicle_variants.update_one({'id':'v'},{'$set':{'verification_state':'needs_review'}})
            assert (await catalog.public_compatibility_batch(request))[0]['one']['state']=='needs_review'
            await db.vehicle_makes.update_one({'id':make['id']},{'$set':{'status':'archived'}})
            assert await catalog.public_vehicle_variants(model_id=truck_models[1]['id'])==[]
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())
