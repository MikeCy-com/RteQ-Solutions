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
            assert database.workshop_jobs.index_information()['id_1']['unique'] is True
            assert database.editor_recovery.index_information()['editor_recovery_expiry']['expireAfterSeconds']==0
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
            import feature_storage
            monkeypatch.setattr(editor, 'restricted_database_mode', lambda:False)
            for unauthorized in (dict(owner, roles=['admin']),dict(owner, _session={})):
                with pytest.raises(HTTPException):
                    await editor.storage_readiness(res, unauthorized)
            before = await editor.storage_readiness(res, owner)
            assert before['checks']=={'workshop_jobs':'indexes','editor_recovery':'ready','shop_saved_carts':'indexes'}
            assert 'no-store' in res.headers['Cache-Control']
            await feature_storage.prepare_optional_storage(db, False)
            after = await editor.storage_readiness(res, owner)
            assert set(after['checks'].values())=={'ready'}
            assert await db.workshop_jobs.count_documents({})==0
            assert 'Private draft' not in str(after)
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
            await db.vehicle_makes.update_one({'id':make['id']},
                {'$set':{'slug':'staff-label','slug_key':'staff-label','record_version':2}})
            await catalog.init_catalog()
            assert await db.vehicle_makes.count_documents({})==96
            assert not await db.vehicle_makes.find_one({'slug':'mercedes-benz'})
            assert await db.vehicle_makes.find_one({'slug':'staff-label','status':'archived'})
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())

def test_resolution_requires_public_staff_reply_and_independent_review(monkeypatch):
    import asyncio
    from fastapi import HTTPException
    from motor.motor_asyncio import AsyncIOMotorClient
    from unittest.mock import AsyncMock
    import support, ai_knowledge
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client=AsyncIOMotorClient(uri)
        db=client['rteq_resolution_test_'+uuid4().hex]
        for module in (support,ai_knowledge):
            monkeypatch.setattr(module,'db',db)
            monkeypatch.setattr(module,'audit',AsyncMock())
        monkeypatch.setattr(ai_knowledge,'emit',AsyncMock())
        monkeypatch.setattr(support,'rate_limit',AsyncMock())
        monkeypatch.setattr(support,'customer_record',AsyncMock(return_value={'id':'c'}))
        monkeypatch.setattr(support,'get_ticket',AsyncMock(return_value={'customer_id':'c','status':'resolved'}))
        writer={'roles':['super_admin'],'id':'writer','_session':{'mfa_verified':True}}
        try:
            await db.ticket_messages.insert_one({'id':'reply','ticket_id':'t','customer_id':'c',
                'body':'Private conversation should remain here','internal':True,'staff_resolution_candidate':True})
            body=support.ResolutionDraft(message_id='reply',language='en',title='Renewal request',
                guidance='Open Tools and select Request renewal to ask for a new quote.',redacted=True)
            with pytest.raises(HTTPException):
                await support.resolution_draft('t',body,writer)
            await db.ticket_messages.update_one({}, {'$set':{'internal':False}})
            with pytest.raises(HTTPException):
                await support.resolution_draft('t',body.model_copy(update={'guidance':'Contact a private address at customer@example.test'}),writer)
            assert (await support.resolution_draft('t',body,writer))['status']=='draft'
            row=await db.knowledge_articles.find_one({})
            assert not row['website_visible'] and not row['ai_approval']
            assert 'Private conversation' not in str(row) and 'customer_id' in row and not row['customer_id']
            with pytest.raises(HTTPException):
                await support.resolution_draft('t',body,writer)
            review=ai_knowledge.Approval(revision=1,reason='Checked general guidance',reviewed_and_redacted=True)
            with pytest.raises(HTTPException) as same:
                await ai_knowledge.approve_article(row['id'],review,writer)
            assert same.value.status_code==403
            approved=await ai_knowledge.approve_article(row['id'],review,dict(writer,id='reviewer'))
            assert approved['ai_ready'] and not approved['website_visible']
            import ai_gateway
            monkeypatch.setattr(ai_gateway,'db',db)
            await ai_knowledge.index_article(await db.knowledge_articles.find_one({},{'_id':0}))
            async def citation():
                return await ai_gateway.connector_read('knowledge','read_citation',source_id='kb:'+row['id'],user=writer)
            with pytest.raises(HTTPException) as off:
                await citation()
            assert off.value.status_code==404
            assert not await ai_knowledge.retrieve(writer,'renewal')
            await db.ai_settings.insert_one({'id':'gateway','use_approved_resolutions':True})
            matches=await ai_knowledge.retrieve(writer,'renewal')
            assert len(matches)==1 and matches[0]['text']==body.guidance
            assert (await citation())['data'][0]['text']==body.guidance
            assert await ai_gateway.sources_current(writer,{},matches)
            assert not await ai_knowledge.retrieve_public('renewal')
            await db.ai_settings.update_one({}, {'$set':{'use_approved_resolutions':False}})
            assert not await ai_gateway.sources_current(writer,{},matches)
            await db.ai_settings.update_one({}, {'$set':{'use_approved_resolutions':True}})
            await ai_knowledge.approve_article(row['id'],review.model_copy(update={'action':'withdraw','revision':2}),dict(writer,id='reviewer'))
            assert not await ai_knowledge.retrieve(writer,'renewal')
            assert await db.knowledge_articles.count_documents({})==1
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())

def test_cart_recovery_recommendations_and_wholesale(monkeypatch):
    import asyncio
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException, Response
    from motor.motor_asyncio import AsyncIOMotorClient
    from unittest.mock import AsyncMock
    import shop_pricing, shop_assistance as shop, payments, core
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client=AsyncIOMotorClient(uri)
        db=client['rteq_shop_test_'+uuid4().hex]
        for module in (core,shop,shop_pricing,payments):
            monkeypatch.setattr(module,'db',db)
        monkeypatch.setattr(shop,'rate_limit',AsyncMock())
        owner={'roles':['customer'],'id':'me','customer_ids':['a']}
        res=Response()
        try:
            def published(id,kind='physical',**extras):
                return {'id':id,'publication':{'product_type':kind,'channels':['website'],'title':{'en':id},
                     'currency':'EUR','slug':id,'price_minor':1200,'purchase_mode':'purchase',**extras}}
            await db.products.insert_many([published('tool'),published('adapter','accessory',eligible_tool_ids=['tool']),
                published('kit','bundle',eligible_tool_ids=['tool'],purchase_mode='enquiry',bundle_components=[{'product_id':'adapter'}]),
                published('other','accessory',eligible_tool_ids=['x']),{'id':'draft','eligible_tool_ids':['tool']}])
            await db.customers.insert_one({'id':'a','status':'active'})
            await db.customer_tools.insert_one({'customer_id':'a','name':'Bench','status':'active','product_id':'tool','serial_number':'secret'})
            matches=await shop.device_matches('a',res,owner)
            assert [r['id'] for r in matches]==['adapter','kit'] and 'secret' not in str(matches)
            with pytest.raises(HTTPException):
                await shop.device_matches('other',res,owner)
            await db.ai_settings.insert_one({'id':'gateway','device_recommendations':False})
            assert not await shop.device_matches('a',res,owner)
            line={'product_id':'adapter','quantity':3}
            body=shop.CartEdit(owner='me',items=[line])
            from fastapi import FastAPI
            from httpx import ASGITransport, AsyncClient
            app=FastAPI()
            app.include_router(shop.router,prefix='/api/v1')
            app.dependency_overrides[shop.current_user]=lambda:owner
            async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as browser:
                url='/api/v1/shop/saved-cart'
                assert (await browser.put(url,json={'owner':'other','items':[line]})).status_code==409
                saved=await browser.put(url,json=body.model_dump(exclude_none=True))
                assert saved.status_code==200
                tag=saved.json()
                loaded=await browser.get(url)
                assert loaded.headers['cache-control']=='private, no-store'
                assert loaded.json()['tag']==tag['tag']
                assert loaded.json()['items'][0]['product_id']=='adapter'
                assert loaded.json()['items'][0]['quantity']==3
                assert loaded.json()['items'][0]['title']=={'en':'adapter'}
                assert 'price_minor' not in loaded.json()['items'][0]
                assert (await browser.put(url,json=body.model_dump())).status_code==409
            with pytest.raises(HTTPException):
                await shop.save_cart(body,owner)
            assert not (await shop.read_cart(res,dict(owner,id='other')))['items']
            await db.shop_saved_carts.update_one({}, {'$set':{'updated':(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()}})
            recovered=await shop.read_cart(res,owner)
            assert recovered['idle']
            assert recovered['items'][0]['product_id']=='adapter'
            assert recovered['items'][0]['quantity']==3
            assert recovered['items'][0]['title']=={'en':'adapter'}
            assert 'price_minor' not in recovered['items'][0]
            await db.shop_settings.insert_one({'id':'shop','currency':'EUR','price_precedence':['customer','dealer','tier','quantity','promotion']})
            await db.dealer_price_tiers.insert_one({'id':'trade','status':'active','member_org_ids':['dealer']})
            await db.price_rules.insert_one({'id':'tier-price','scope':'tier','status':'active','approved_by':'manager','currency':'EUR',
                'target_id':'trade','minimum_quantity':3,'unit_price_minor':850,'starts_at':'2020','ends_at':'2099','product_id':'adapter'})
            for quantity,dealer,price in ((2,'dealer',1200),(3,None,1200),(3,'dealer',850)):
                quote=await payments.quote_items([payments.CartItem(product_id='adapter',quantity=quantity)],'a',dealer)
                assert quote[0]['price_minor']==price
            await db.checkout_orders.insert_one({'created_by':'me','created_at':datetime.now(timezone.utc).isoformat(),
                'payment_status':'paid','items':[line]})
            await db.checkout_orders.insert_one({'created_by':'me','created_at':datetime.now(timezone.utc).isoformat(),
                'payment_status':'paid','items':[dict(line,quantity=1)]})
            paid=await shop.read_cart(res,owner)
            assert paid['checked_out'] and not paid['items']
            await db.products.update_one({'id':'adapter'},{'$unset':{'publication':''}})
            assert not await shop.compatible('tool')
            with pytest.raises(HTTPException):
                await shop.save_cart(body.model_copy(update=tag),owner)
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())

def test_inventory_restock_estimates_are_scoped_to_the_location(monkeypatch):
    import asyncio
    from motor.motor_asyncio import AsyncIOMotorClient
    import shop_inventory as inventory
    uri = os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client = AsyncIOMotorClient(uri)
        db = client['rteq_restock_test_' + uuid4().hex]
        monkeypatch.setattr(inventory, 'db', db)
        async def allow(user, permission):
            assert permission == 'shop.inventory.view'
        monkeypatch.setattr(inventory, 'action', allow)
        try:
            await db.inventory_locations.insert_one({'id':'main','name':'Shop','status':'active'})
            await db.products.insert_many([
                {'id':key,'product_type':'physical','stock_tracking':True,'low_stock_threshold':2}
                for key in ('low','good','empty')])
            await db.inventory_accounts.insert_many([
                {'stock_key':key+':base','location_id':'main','on_hand':qty,'reserved':1}
                for key, qty in (('low',3),('good',5))])
            movement={'stock_key':'low:base','quantity_delta':-15,'created_at':inventory.now(),
                      'movement_type':'pos_sale','location_id':'main'}
            await db.inventory_movements.insert_many([dict(movement),dict(movement,movement_type='checkout_capture'),
                dict(movement,location_id='other'),dict(movement,movement_type='transfer'),
                dict(movement,created_at='2020-01-01'),dict(movement,quantity_delta=1)])
            result=await inventory.inventory(status='restock', location_id='main',page=1,page_size=25,user={})
            assert result['total_items']==2
            assert [(r['product_id'],r['sold_30d'],r['restock_units']) for r in result['items']]==[
                ('empty',0,3),('low',30,12)]
            ordinary=await inventory.inventory(status='low_stock',location_id='main',page=1,page_size=25,user={})
            assert 'restock_units' not in ordinary['items'][0]
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())

def test_workshop_isolation_batched_tools_and_ai_totals(monkeypatch):
    import asyncio
    from datetime import datetime, timedelta, timezone
    from motor.motor_asyncio import AsyncIOMotorClient
    from fastapi import HTTPException, Response
    from unittest.mock import AsyncMock
    import core
    import workshop
    import ai_settings
    import customer360_records as records
    import customer360_policy
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client=AsyncIOMotorClient(uri)
        db=client['rteq_workshop_test_'+uuid4().hex]
        for module in (core,workshop,ai_settings,records,customer360_policy):
            monkeypatch.setattr(module,'db',db)
        monkeypatch.setattr(workshop,'audit',AsyncMock())
        monkeypatch.setattr(workshop,'rate_limit',AsyncMock())
        monkeypatch.setattr(core,'audit',AsyncMock())
        owner={'roles':['customer'],'id':'me','customer_ids':['a']}
        res=Response()
        try:
            await db.customers.insert_many([{'id':'a','status':'active'},{'id':'b','status':'active'}])
            await db.vehicles.insert_many([{'id':'v','customer_id':'a','make':'MAN','model':'TGX','vin':'never-return'},
                {'id':'other','customer_id':'b'}])
            for cid,vid in [('a','other'),('b','other')]:
                with pytest.raises(HTTPException):
                    await workshop.history(cid,vid,res,owner)
            job=workshop.Job(title='Workshop visit',branch='East',status='planned')
            created=await workshop.create_job('a','v',job,owner)
            await workshop.update_job('a','v',created['id'],job.model_copy(update={'status':'working'}),owner)
            with pytest.raises(HTTPException) as conflict:
                await workshop.update_job('a','v',created['id'],job,owner)
            assert conflict.value.status_code==409
            assert 'vin' not in await workshop.selection('a','v',owner)
            await db.tickets.insert_many([{'customer_id':'a','vehicle_id':'v','id':'ticket','tool_id':'t','private':'never-return'},
                {'customer_id':'b','vehicle_id':'v','id':'never-return'}])
            await db.customer_tools.insert_many([{'customer_id':'a','id':t,'name':t} for t in ('t','x')])
            expires=(datetime.now(timezone.utc)+timedelta(days=5)).isoformat()
            await db.entitlements.insert_one({'customer_id':'a','type':'support','status':'active','id':'licence',
                'tool_id':'t','starts_at':(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),
                'ends_at':expires,'name':'Support'})
            await db.entitlements.insert_one({'customer_id':'a','type':'support','status':'active','id':'undated',
                'tool_id':'x','ends_at':expires,'name':'Undated support'})
            await db.remote_authorizations.insert_one({'customer_id':'a','tool_id':'t','started_at':'2026-01-01'})
            tools={row['id']:row for row in await records.list_records('a','tools',0,200,owner)}
            assert tools['t']['support_license_status']=='active' and tools['x']['support_license_status']=='missing'
            assert tools['t']['support_until']==expires and 'support_until' not in tools['x']
            await db.entitlements.delete_one({'id':'undated'})
            assert tools['t']['last_remote_session']=='2026-01-01'
            result=await workshop.history('a','v',res,owner)
            assert 'never-return' not in str(result) and result['jobs'][0]['status']=='working'
            assert (await workshop.renewals('a',res,days=7,user=owner))['items'][0]['id']=='licence'
            await db.customer_contacts.insert_one({'customer_id':'a','portal_user_id':'me','portal_enabled':True,'portal_permissions':['tools.read']})
            assert not (await workshop.overview('a',res,owner))['can_write']
            await db.workshop_jobs.insert_many([
                {'id':str(i),'customer_id':'a','vehicle_id':'v','status':'planned','branch':'North'} for i in range(32)
            ] + [
                {'id':'urgent','customer_id':'a','vehicle_id':'v','status':'waiting','branch':'West','due':'2021-03-10'},
                {'id':'other','customer_id':'b','vehicle_id':'other','status':'planned','branch':'Private'},
                {'id':'done','customer_id':'a','vehicle_id':'v','status':'completed','branch':'Closed'},
            ])
            first=await workshop.overview('a',res,owner)
            second=await workshop.overview('a',res,owner,page=2)
            assert first['total']==34 and len(first['open_jobs'])==30 and len(second['open_jobs'])==4
            assert first['open_jobs'][0]['id']=='urgent'
            assert len({j['id'] for j in first['open_jobs']+second['open_jobs']})==34
            assert first['branches']==['East','North','West']
            assert (await workshop.overview('a',res,owner,branch='North',due='unscheduled'))['total']==32
            assert (await workshop.overview('a',res,owner,branch='West',state='waiting',due='overdue'))['total']==1
            assert (await workshop.overview('a',res,owner,branch='Private'))['total']==0
            assert (await workshop.overview('a',res,owner,due='today'))['total']==0
            assert 'tickets' not in await workshop.history('a','v',res,owner)
            with pytest.raises(HTTPException):
                await workshop.create_job('a','v',job,owner)
            with pytest.raises(HTTPException):
                await workshop.renewals('a',res,days=7,user=owner)
            admin={'id':'root','roles':['super_admin'],'_session':{'mfa_verified':True}}
            await db.website_chat_messages.insert_one({'created_at':core.now(),'role':'assistant','mode':'handoff',
                'topic':'product','escalation':'unanswered','body':'never-return'})
            await db.ai_runs.insert_one({'created_at':core.now(),'status':'complete','usage':{'total_tokens':50}})
            report=await ai_settings.insights(admin)
            assert report['topics']=={'product':1} and report['tokens']==50 and 'never-return' not in str(report)
            with pytest.raises(HTTPException):
                await ai_settings.insights(dict(admin,_session={}))
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())
