"""Supplier API, transaction and privacy checks on a disposable local replica set."""
import asyncio
import hashlib
import json
import os
import socket
import subprocess
import time
from types import SimpleNamespace
from uuid import uuid4
from urllib.parse import urlsplit

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_supplier_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import ValidationError
from pymongo import MongoClient
from pymongo.errors import WriteError

import core
import shop_policy
import shop_suppliers as suppliers
import shop_inventory as inventory
from collection_validation import ensure_collection_validators

MANAGER = {'id': 'manager', 'name': 'Manager', 'roles': ['warehouse'],
           'grants': ['shop.suppliers.view', 'shop.suppliers.manage']}
BUYER = {**MANAGER, 'id': 'buyer', 'grants': [*MANAGER['grants'], 'shop.cost.view', 'shop.inventory.view', 'shop.inventory.adjust']}
VIEWER = {'id': 'viewer', 'roles': ['warehouse'], 'grants': ['shop.suppliers.view']}
PROFILE = {'organization_id': 'org1', 'code': 'vendor-1', 'contact_email': 'procurement@example.com',
           'lead_time_days': 7, 'reason': 'Set up procurement profile'}
ITEM = {'product_id': 'p1', 'variant_id': 'v1', 'supplier_sku': 'SUP-123',
        'minimum_order_quantity': 2, 'reason': 'Supplier catalogue confirmed'}


def test_supplier_models_require_one_company_source_and_exact_cost_data():
    assert suppliers.SupplierCreate(**{**PROFILE, 'code': ' VENDOR-1 '}).code == 'vendor-1'
    with pytest.raises(ValidationError):
        suppliers.SupplierCreate(**PROFILE, company_name='Duplicate company')
    with pytest.raises(ValidationError):
        suppliers.SupplierCreate(code='vendor-1', reason='Test setup')
    for cost in (True, 1.5, -1):
        with pytest.raises(ValidationError):
            suppliers.SupplierProductCreate(**ITEM, quoted_cost_minor=cost, cost_currency='EUR')
    with pytest.raises(ValidationError):
        suppliers.SupplierProductCreate(**ITEM, quoted_cost_minor=12345)


def test_supplier_writes_refuse_standalone_database_before_mutation(monkeypatch):
    async def hello(_): return {'ok': 1}
    monkeypatch.setattr(suppliers, 'client', SimpleNamespace(admin=SimpleNamespace(command=hello)))
    async def callback(_): pytest.fail('A standalone database must not begin the write.')
    with pytest.raises(HTTPException) as error:
        asyncio.run(suppliers._write(callback))
    assert error.value.detail['code'] == 'TRANSACTIONS_REQUIRED'


@pytest.fixture(scope='module')
def mongo_uri(tmp_path_factory):
    configured = os.environ.get('RTEQ_TEST_MONGO_URI')
    if configured:
        parsed = urlsplit(configured)
        assert parsed.scheme == 'mongodb' and parsed.hostname in {'localhost', '127.0.0.1'}
        assert not parsed.username and not parsed.password and parsed.path in {'', '/'}
        probe = MongoClient(configured, serverSelectionTimeoutMS=3000)
        try:
            assert probe.admin.command('hello').get('isWritablePrimary')
            assert probe.admin.command('hello').get('setName')
        finally:
            probe.close()
        yield configured
        return
    binary = os.environ.get('RTEQ_TEST_MONGOD')
    if not binary:
        pytest.skip('Set RTEQ_TEST_MONGOD to run the disposable supplier replica-set tests.')
    directory = tmp_path_factory.mktemp('supplier-replica')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([binary, '--bind_ip', '127.0.0.1', '--port', str(port), '--replSet', 'supplier_tests',
        '--dbpath', str(directory), '--logpath', str(directory / 'mongo.log')],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    uri = f'mongodb://127.0.0.1:{port}/?directConnection=true'
    client = MongoClient(uri, serverSelectionTimeoutMS=500)
    try:
        for _ in range(80):
            try:
                client.admin.command('ping')
                break
            except Exception:
                if process.poll() is not None:
                    pytest.fail('Disposable MongoDB exited during startup.')
                time.sleep(.2)
        else:
            pytest.fail('Disposable MongoDB did not start.')
        client.admin.command('replSetInitiate', {'_id': 'supplier_tests', 'members': [{'_id': 0, 'host': f'127.0.0.1:{port}'}]})
        for _ in range(100):
            if client.admin.command('hello').get('isWritablePrimary'):
                break
            time.sleep(.2)
        else:
            pytest.fail('Disposable replica set did not elect its primary.')
        yield uri
    finally:
        client.close()
        process.terminate()
        process.wait(timeout=15)


@pytest.fixture
def run_api(mongo_uri, monkeypatch):
    name = 'rteq_supplier_tests_' + uuid4().hex

    def run(callback):
        async def invoke():
            client = AsyncIOMotorClient(mongo_uri)
            database = client[name]
            for module in (suppliers, core, shop_policy, inventory):
                monkeypatch.setattr(module, 'db', database)
            monkeypatch.setattr(suppliers, 'client', client)
            monkeypatch.setattr(inventory, 'client', client)
            try:
                await database.organizations.create_index('id', unique=True)
                await database.shop_supplier_products.create_index('id', unique=True)
                await suppliers.initialize_suppliers()
                for collection in ('inventory_accounts', 'inventory_receipts', 'inventory_movements'):
                    await database[collection].create_index('id', unique=True)
                await database.inventory_accounts.create_index([('stock_key', 1), ('location_id', 1)], unique=True)
                await database.inventory_receipts.create_index('request_key', unique=True)
                await database.inventory_movements.create_index('request_key', unique=True, sparse=True)
                await ensure_collection_validators(database, ['shop_supplier_products', 'inventory_accounts', 'inventory_receipts', 'inventory_movements'])
                await database.inventory_locations.insert_one({'id': 'main', 'name': 'Main shop', 'status': 'active', 'revision': 1})
                await database.organizations.insert_one({'id': 'org1', 'name': 'Canonical Partner Company',
                    'type': 'dealer', 'status': 'active', 'record_version': 4, 'private_company_data': 'never return'})
                await database.products.insert_many([
                    {'id': 'p1', 'sku': 'RTEQ-1', 'title': {'en': 'Diagnostic tool', 'el': 'Διαγνωστικό εργαλείο'},
                     'status': 'draft', 'price_minor': 50000, 'cost_price_minor': 12000, 'revision': 1,
                     'product_type': 'physical', 'stock_tracking': True,
                     'variants': [{'id': 'v1', 'sku': 'RTEQ-PRO', 'name': {'en': 'Pro'}, 'status': 'active', 'stock_tracking': True, 'cost_price_minor': 13000},
                                  {'id': 'v2', 'name': {'en': 'Old'}, 'status': 'archived'}]},
                    {'id': 'p2', 'sku': 'RTEQ-2', 'title': {'en': 'Retired tool'}, 'status': 'archived'},
                ])
                app = FastAPI()
                app.include_router(suppliers.router)
                app.include_router(inventory.router)
                principal = dict(BUYER)
                app.dependency_overrides[suppliers.current_user] = lambda: principal
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as http:
                    return await callback(http, database, principal)
            finally:
                await client.drop_database(name)
                client.close()
        return asyncio.run(invoke())
    return run


async def create(http, payload=None, key='supplier-create-001'):
    response = await http.post('/shop/management/suppliers', json=payload or PROFILE, headers={'Idempotency-Key': key})
    assert response.status_code == 200, response.text
    return response.json()


def test_link_existing_company_is_idempotent_and_preserves_canonical_identity(run_api):
    async def check(http, db, _):
        first = await create(http)
        assert first['id'] == 'org1' and first['company_name'] == 'Canonical Partner Company'
        assert await create(http) == first
        assert await db.organizations.count_documents({}) == 1
        company = await db.organizations.find_one({'id': 'org1'})
        assert company['type'] == 'dealer' and company['record_version'] == 5
        assert company['private_company_data'] == 'never return'
        assert 'request_hash' not in str(first) and 'private_company_data' not in str(first)
        assert await db.audit_events.count_documents({'action': 'shop.supplier.created'}) == 1
        conflict = await http.post('/shop/management/suppliers', json={**PROFILE, 'code': 'other'}, headers={'Idempotency-Key': 'supplier-create-001'})
        assert conflict.status_code == 409
    run_api(check)


def test_new_supplier_creates_one_shared_company_and_rejects_duplicate_identity(run_api):
    async def check(http, db, _):
        payload = {key: value for key, value in PROFILE.items() if key != 'organization_id'}
        created = await create(http, {**payload, 'company_name': 'New Supplier Ltd'})
        company = await db.organizations.find_one({'id': created['id']})
        assert company['name'] == 'New Supplier Ltd' and company['type'] == 'supplier'
        duplicate = await http.post('/shop/management/suppliers', json={**payload, 'code': 'second', 'company_name': 'NEW SUPPLIER LTD'}, headers={'Idempotency-Key': 'duplicate-company-002'})
        assert duplicate.status_code == 409
        assert await db.organizations.count_documents({}) == 2
    run_api(check)


def test_concurrent_create_retries_produce_one_profile_and_audit(run_api):
    async def check(http, db, _):
        rows = await asyncio.gather(create(http), create(http))
        assert rows[0]['id'] == rows[1]['id'] == 'org1'
        assert await db.audit_events.count_documents({'action': 'shop.supplier.created'}) == 1
    run_api(check)


def test_profile_stale_edit_fails_and_deactivation_preserves_company_and_links(run_api):
    async def check(http, db, _):
        await create(http)
        assert (await http.post('/shop/management/suppliers/org1/products', json=ITEM, headers={'Idempotency-Key': 'product-create-001'})).status_code == 200
        payload = {key: value for key, value in PROFILE.items() if key != 'organization_id'}
        response = await http.patch('/shop/management/suppliers/org1', json={**payload, 'status': 'inactive', 'revision': 1})
        assert response.status_code == 200 and response.json()['revision'] == 2
        assert (await db.organizations.find_one({'id': 'org1'}))['status'] == 'active'
        assert await db.shop_supplier_products.count_documents({'supplier_id': 'org1'}) == 1
        stale = await http.patch('/shop/management/suppliers/org1', json={**payload, 'status': 'active', 'revision': 1})
        assert stale.status_code == 409
        new_link = await http.post('/shop/management/suppliers/org1/products', json={**ITEM, 'variant_id': None}, headers={'Idempotency-Key': 'inactive-create-001'})
        assert new_link.status_code == 404
    run_api(check)


def test_costs_are_hidden_and_metadata_edit_preserves_them_without_cost_access(run_api):
    async def check(http, db, principal):
        await create(http)
        created = await http.post('/shop/management/suppliers/org1/products', json={**ITEM, 'quoted_cost_minor': 12345, 'cost_currency': 'EUR'}, headers={'Idempotency-Key': 'product-create-001'})
        row = created.json()
        assert created.status_code == 200 and row['quoted_cost_minor'] == 12345
        principal.update(MANAGER)
        listing = (await http.get('/shop/management/suppliers/org1/products')).json()
        public = listing['items'][0]
        assert public['can_view_cost'] is False
        assert not {'quoted_cost_minor', 'cost_currency', 'cost_updated_at', 'request_hash', 'supplier_sku_key'} & public.keys()
        update = {key: value for key, value in ITEM.items() if key not in ('product_id', 'variant_id')}
        edited = await http.patch(f"/shop/management/suppliers/org1/products/{row['id']}", json={**update, 'lead_time_days': 12, 'revision': 1})
        assert edited.status_code == 200 and 'quoted_cost_minor' not in edited.json()
        stored = await db.shop_supplier_products.find_one({'id': row['id']})
        assert stored['quoted_cost_minor'] == 12345 and stored['cost_currency'] == 'EUR'
        denied = await http.patch(f"/shop/management/suppliers/org1/products/{row['id']}", json={**update, 'revision': 2, 'quoted_cost_minor': None, 'cost_currency': None})
        assert denied.status_code == 403
        assert (await db.products.find_one({'id': 'p1'}))['price_minor'] == 50000
        assert await db.inventory_accounts.count_documents({}) == 0
        assert await db.payments.count_documents({}) == 0
        assert '12345' not in str(await db.audit_events.find({}).to_list(50))
    run_api(check)


def test_product_links_reject_mismatched_archived_and_duplicate_skus(run_api):
    async def check(http, db, _):
        await create(http)
        for item in ({**ITEM, 'variant_id': 'foreign'}, {**ITEM, 'variant_id': 'v2'}, {**ITEM, 'product_id': 'p2', 'variant_id': None}):
            response = await http.post('/shop/management/suppliers/org1/products', json=item, headers={'Idempotency-Key': uuid4().hex})
            assert response.status_code == 404
        one = await http.post('/shop/management/suppliers/org1/products', json=ITEM, headers={'Idempotency-Key': 'product-create-001'})
        replay = await http.post('/shop/management/suppliers/org1/products', json=ITEM, headers={'Idempotency-Key': 'product-create-001'})
        assert one.status_code == replay.status_code == 200
        assert one.json()['id'] == replay.json()['id']
        for item in ({**ITEM, 'variant_id': None}, {**ITEM, 'supplier_sku': 'DIFFERENT'}):
            duplicate = await http.post('/shop/management/suppliers/org1/products', json=item, headers={'Idempotency-Key': uuid4().hex})
            assert duplicate.status_code == 409
        assert await db.shop_supplier_products.count_documents({}) == 1
    run_api(check)


def test_permission_and_staff_gates_apply_to_every_route(run_api):
    async def check(http, db, principal):
        await create(http)
        principal.clear()
        principal.update({'id': 'portal', 'roles': ['customer'], 'grants': [*BUYER['grants']]})
        for path in ('', '/options/companies', '/options/products', '/org1/products'):
            assert (await http.get('/shop/management/suppliers' + path)).status_code == 403
        assert (await http.post('/shop/management/suppliers', json=PROFILE, headers={'Idempotency-Key': uuid4().hex})).status_code == 403
        principal.clear()
        principal.update(VIEWER)
        assert (await http.get('/shop/management/suppliers')).status_code == 200
        assert (await http.get('/shop/management/suppliers/options/products')).status_code == 403
        payload = {key: value for key, value in PROFILE.items() if key != 'organization_id'}
        assert (await http.patch('/shop/management/suppliers/org1', json={**payload, 'revision': 1, 'status': 'inactive'})).status_code == 403
    run_api(check)


def test_directory_pagination_search_and_option_projections(run_api):
    async def check(http, db, _):
        await create(http)
        payload = {key: value for key, value in PROFILE.items() if key != 'organization_id'}
        await create(http, {**payload, 'code': 'vendor-2', 'company_name': 'Bracket [ Supplier'}, key='supplier-create-002')
        pages = [(await http.get('/shop/management/suppliers', params={'page': page, 'page_size': 1})).json() for page in (1, 2)]
        assert pages[0]['total'] == pages[1]['total'] == 2
        assert pages[0]['items'][0]['id'] != pages[1]['items'][0]['id']
        search = (await http.get('/shop/management/suppliers', params={'q': '['})).json()
        assert search['total'] == 1 and search['items'][0]['code'] == 'vendor-2'
        products = (await http.get('/shop/management/suppliers/options/products')).json()
        assert len(products) == 1
        assert products[0]['variants'] == [{'id': 'v1', 'sku': 'RTEQ-PRO', 'name': {'en': 'Pro'}, 'status': 'active'}]
        assert not {'cost_price_minor', 'price_minor'} & products[0].keys()
    run_api(check)


def test_audit_failure_rolls_back_supplier_and_company_changes(run_api, monkeypatch):
    async def broken_audit(*_args, **_kwargs): raise RuntimeError('Audit unavailable')
    monkeypatch.setattr(suppliers, 'audit', broken_audit)
    async def check(http, db, _):
        with pytest.raises(RuntimeError, match='Audit unavailable'):
            await create(http)
        assert 'supplier_profile' not in await db.organizations.find_one({'id': 'org1'})
        payload = {key: value for key, value in PROFILE.items() if key != 'organization_id'}
        with pytest.raises(RuntimeError, match='Audit unavailable'):
            await create(http, {**payload, 'company_name': 'Rolled back supplier'})
        assert await db.organizations.count_documents({}) == 1
    run_api(check)


def test_database_validator_rejects_corrupt_cost_pairs_and_fractional_quantities(run_api):
    async def check(http, db, _):
        await create(http)
        response = await http.post('/shop/management/suppliers/org1/products', json=ITEM, headers={'Idempotency-Key': 'product-create-001'})
        assert response.status_code == 200
        identity = {'id': response.json()['id']}
        for invalid in ({'quoted_cost_minor': 500}, {'minimum_order_quantity': 1.5}, {'quoted_cost_minor': -1, 'cost_currency': 'EUR'}):
            with pytest.raises(WriteError):
                await db.shop_supplier_products.update_one(identity, {'$set': invalid})
        saved = await db.shop_supplier_products.find_one(identity)
        assert saved['quoted_cost_minor'] is None and saved['minimum_order_quantity'] == 2
    run_api(check)


def test_archived_company_blocks_new_links_and_preserves_existing_history(run_api):
    async def check(http, db, _):
        await create(http)
        await db.organizations.update_one({'id': 'org1'}, {'$set': {'status': 'archived'}})
        response = await http.post('/shop/management/suppliers/org1/products', json=ITEM, headers={'Idempotency-Key': 'product-create-001'})
        assert response.status_code == 404
        assert (await http.get('/shop/management/suppliers/org1/products')).status_code == 200
    run_api(check)


def test_metadata_edit_with_unchanged_cost_keeps_the_original_cost_timestamp(run_api):
    async def check(http, db, _):
        await create(http)
        cost = {'quoted_cost_minor': 12345, 'cost_currency': 'EUR'}
        response = await http.post('/shop/management/suppliers/org1/products', json={**ITEM, **cost}, headers={'Idempotency-Key': 'product-create-001'})
        original = response.json()
        body = {key: value for key, value in ITEM.items() if key not in ('product_id', 'variant_id')}
        edited = await http.patch(f"/shop/management/suppliers/org1/products/{original['id']}", json={**body, **cost, 'revision': 1, 'lead_time_days': 14})
        assert edited.status_code == 200
        assert edited.json()['cost_updated_at'] == original['cost_updated_at']
        audit = await db.audit_events.find_one({'action': 'shop.supplier_product.updated'})
        assert audit['after']['quoted_cost_changed'] is False
    run_api(check)


async def receipt_setup(http):
    await create(http)
    response = await http.post('/shop/management/suppliers/org1/products',
        json={**ITEM, 'quoted_cost_minor': 12345, 'cost_currency': 'EUR'}, headers={'Idempotency-Key': 'product-create-001'})
    assert response.status_code == 200, response.text
    return {'product_id': 'p1', 'variant_id': 'v1', 'location_id': 'main', 'quantity': 3, 'revision': 0,
        'reference': 'DEL-100', 'reason': 'Actual supplier delivery received', 'supplier_product_id': response.json()['id'],
        'supplier_product_revision': 1, 'supplier_revision': 1}


def test_supplier_receipt_records_stock_and_immutable_safe_references(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        response = await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})
        assert response.status_code == 200, response.text
        receipt = response.json()
        snapshot = receipt['supplier_snapshot']
        assert snapshot == {'organization_id': 'org1', 'company_name': 'Canonical Partner Company', 'supplier_code': 'vendor-1',
            'supplier_product_id': payload['supplier_product_id'], 'supplier_sku': 'SUP-123',
            'supplier_revision': 1, 'supplier_product_revision': 1}
        assert receipt['sku'] == 'RTEQ-PRO' and receipt['quantity_after'] == 3
        assert (await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'}))['on_hand'] == 3
        movement = await db.inventory_movements.find_one({'receipt_id': receipt['id']})
        assert movement['supplier_snapshot'] == snapshot
        await db.organizations.update_one({'id': 'org1'}, {'$set': {'name': 'Renamed Company'}})
        await db.shop_supplier_products.update_one({'id': payload['supplier_product_id']}, {'$set': {'supplier_sku': 'LATER-SKU'}})
        history = (await http.get('/shop/management/inventory/movements', params={'product_id': 'p1', 'variant_id': 'v1'})).json()
        assert history[0]['supplier_snapshot'] == snapshot
        assert '12345' not in json.dumps(history)
        assert 'request_hash' not in json.dumps(history)
        with pytest.raises(WriteError):
            await db.inventory_receipts.update_one({'id': receipt['id']}, {'$set': {'supplier_snapshot.quoted_cost_minor': 12345}})
        assert await db.payments.count_documents({}) == 0
        assert (await db.products.find_one({'id': 'p1'}))['price_minor'] == 50000
    run_api(check)


def test_concurrent_receipt_retries_add_stock_once(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        async def receive():
            return await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})
        first, second = await asyncio.gather(receive(), receive())
        assert first.status_code == second.status_code == 200
        assert first.json()['id'] == second.json()['id']
        assert await db.inventory_receipts.count_documents({}) == 1
        assert await db.inventory_movements.count_documents({}) == 1
        assert (await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'}))['on_hand'] == 3
        assert await db.audit_events.count_documents({'action': 'shop.inventory.received'}) == 1
        conflict = await http.post('/shop/management/inventory/receipts', json={**payload, 'quantity': 4}, headers={'Idempotency-Key': 'receipt-create-001'})
        assert conflict.status_code == 409
    run_api(check)


def test_distinct_concurrent_receipts_require_current_stock_revision(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        async def receive(key):
            return await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': key})
        responses = await asyncio.gather(receive('receipt-create-001'), receive('receipt-create-002'))
        assert sorted(row.status_code for row in responses) == [200, 409]
        assert (await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'}))['on_hand'] == 3
        assert await db.inventory_receipts.count_documents({}) == 1
    run_api(check)


def test_changed_supplier_sku_requires_reload_before_receiving(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        await db.shop_supplier_products.update_one({'id': payload['supplier_product_id']},
            {'$set': {'supplier_sku': 'UPDATED-SKU'}, '$inc': {'revision': 1}})
        failed = await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})
        assert failed.status_code == 409
        assert await db.inventory_accounts.count_documents({}) == 0
        options = (await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1', 'variant_id': 'v1'})).json()
        assert options['items'][0]['supplier_product_revision'] == 2
        received = await http.post('/shop/management/inventory/receipts', json={**payload, 'supplier_product_revision': 2}, headers={'Idempotency-Key': 'receipt-create-001'})
        assert received.status_code == 200
        assert received.json()['supplier_snapshot']['supplier_sku'] == 'UPDATED-SKU'
    run_api(check)


def test_supplier_reference_must_match_the_received_variant_and_current_profile(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        wrong_variant = await http.post('/shop/management/inventory/receipts', json={**payload, 'variant_id': None}, headers={'Idempotency-Key': 'receipt-create-001'})
        assert wrong_variant.status_code == 404
        await db.organizations.update_one({'id': 'org1'}, {'$inc': {'supplier_profile.revision': 1}})
        stale = await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})
        assert stale.status_code == 409
        await db.organizations.update_one({'id': 'org1'}, {'$set': {'supplier_profile.status': 'inactive'}})
        inactive = await http.post('/shop/management/inventory/receipts', json={**payload, 'supplier_revision': 2}, headers={'Idempotency-Key': 'receipt-create-001'})
        assert inactive.status_code == 404
        assert await db.inventory_receipts.count_documents({}) == 0
        assert await db.inventory_accounts.count_documents({}) == 0
    run_api(check)


def test_supplier_options_are_paginated_exact_match_and_cost_free(run_api):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        company = await create(http, {'company_name': 'Second Company', 'code': 'second', 'reason': 'Add second vendor'}, key='supplier-create-002')
        assert (await http.post(f"/shop/management/suppliers/{company['id']}/products", json={**ITEM, 'supplier_sku': 'SUP-[SECOND]'}, headers={'Idempotency-Key': 'product-create-002'})).status_code == 200
        pages = [(await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1', 'variant_id': 'v1', 'page_size': 1, 'page': page})).json() for page in (1, 2)]
        assert pages[0]['total'] == pages[1]['total'] == 2
        assert pages[0]['items'][0]['id'] != pages[1]['items'][0]['id']
        allowed = {'id', 'supplier_id', 'supplier_sku', 'supplier_product_revision', 'supplier_revision', 'company_name', 'supplier_code'}
        assert all(set(item) == allowed for page in pages for item in page['items'])
        searched = (await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1', 'variant_id': 'v1', 'q': '['})).json()
        assert searched['total'] == 1 and searched['items'][0]['supplier_sku'] == 'SUP-[SECOND]'
        base = (await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1'})).json()
        assert base['total'] == 0
        await db.organizations.update_one({'id': company['id']}, {'$set': {'status': 'inactive'}})
        active = (await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1', 'variant_id': 'v1'})).json()
        assert active['total'] == 1 and active['items'][0]['id'] == payload['supplier_product_id']
    run_api(check)


def test_inventory_permission_does_not_disclose_supplier_references(run_api):
    async def check(http, db, principal):
        payload = await receipt_setup(http)
        assert (await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})).status_code == 200
        principal.update({'grants': ['shop.inventory.view', 'shop.inventory.adjust']})
        assert (await http.get('/shop/management/inventory/supplier-options', params={'product_id': 'p1', 'variant_id': 'v1'})).status_code == 403
        assert (await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-002'})).status_code == 403
        history = (await http.get('/shop/management/inventory/movements', params={'product_id': 'p1', 'variant_id': 'v1'})).json()
        assert len(history) == 1 and 'supplier_snapshot' not in history[0]
        assert 'supplier_snapshot' in await db.inventory_movements.find_one({})
    run_api(check)


def test_receipt_audit_failure_rolls_back_stock_and_supplier_locks(run_api, monkeypatch):
    async def check(http, db, _):
        payload = await receipt_setup(http)
        async def broken_audit(*_args, **_kwargs): raise RuntimeError('Receipt audit unavailable')
        monkeypatch.setattr(inventory, 'audit', broken_audit)
        with pytest.raises(RuntimeError, match='Receipt audit unavailable'):
            await http.post('/shop/management/inventory/receipts', json=payload, headers={'Idempotency-Key': 'receipt-create-001'})
        assert await db.inventory_accounts.count_documents({}) == 0
        assert await db.inventory_movements.count_documents({}) == 0
        assert await db.inventory_receipts.count_documents({}) == 0
        assert 'receipt_revision' not in await db.shop_supplier_products.find_one({})
    run_api(check)


def test_legacy_manual_receipt_hash_and_replay_survive_catalogue_changes(run_api):
    async def check(http, db, _):
        legacy_payload = {'product_id': 'p1', 'variant_id': None, 'location_id': 'main', 'quantity': 3,
            'revision': 0, 'reference': None, 'reason': 'Legacy delivery received'}
        request_hash = hashlib.sha256(json.dumps(legacy_payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        row = core.document(stock_key='p1:base', product_id='p1', location_id='main', quantity=3,
            quantity_before=0, quantity_after=3, reason=legacy_payload['reason'], actor_user_id='buyer',
            request_key=core.digest('buyer:shop-inventory-receipt:legacy-receipt-001'), request_hash=request_hash, received_at=core.now())
        await db.inventory_receipts.insert_one(row.copy())
        await db.products.update_one({'id': 'p1'}, {'$set': {'stock_tracking': False}})
        await db.inventory_locations.update_one({'id': 'main'}, {'$set': {'status': 'inactive'}})
        response = await http.post('/shop/management/inventory/receipts', json=legacy_payload, headers={'Idempotency-Key': 'legacy-receipt-001'})
        assert response.status_code == 200 and response.json()['id'] == row['id']
        assert 'supplier_snapshot' not in response.json()
        assert await db.inventory_receipts.count_documents({}) == 1
        assert await db.inventory_accounts.count_documents({}) == 0
    run_api(check)


def test_manual_receipts_and_incomplete_supplier_references_are_independent(run_api):
    async def check(http, db, principal):
        principal.update({'grants': ['shop.inventory.adjust']})
        manual = {'product_id': 'p1', 'variant_id': None, 'quantity': 2, 'revision': 0, 'reason': 'Manual delivery received'}
        partial = await http.post('/shop/management/inventory/receipts', json={**manual, 'supplier_product_id': 'missing'}, headers={'Idempotency-Key': 'receipt-create-001'})
        assert partial.status_code == 422
        received = await http.post('/shop/management/inventory/receipts', json=manual, headers={'Idempotency-Key': 'receipt-create-001'})
        assert received.status_code == 200 and 'supplier_snapshot' not in received.json()
        assert (await db.inventory_accounts.find_one({'stock_key': 'p1:base'}))['on_hand'] == 2
    run_api(check)


def test_checkout_stock_reservation_is_atomic_and_idempotent(run_api, monkeypatch):
    import shop_stock_reservations as stock

    async def check(http, db, principal):
        monkeypatch.setattr(stock, 'db', db)
        product = await db.products.find_one({'id': 'p1'})
        publication = {'purchase_mode': 'purchase', 'stock_tracking': True,
                       'variants': product['variants']}
        await db.products.update_one({'id': 'p1'}, {'$set': {'publication': publication}})
        await db.inventory_accounts.insert_one(core.document(
            stock_key='p1:variant:v1', location_id='main', product_id='p1',
            variant_id='v1', on_hand=5, reserved=0, revision=1))
        line = {'product_id': 'p1', 'variant_id': 'v1', 'quantity': 4,
                'product_type': 'physical', 'title': 'Diagnostic tool', 'variant_sku': 'RTEQ-PRO'}
        await db.checkout_orders.insert_many([
            {'id': 'order-a', 'status': 'initiated', 'payment_status': 'pending', 'items': [line]},
            {'id': 'order-b', 'status': 'initiated', 'payment_status': 'pending', 'items': [line]},
        ])
        await db.checkout_orders.create_index('id', unique=True)

        async def tx(callback):
            async with await db.client.start_session() as session:
                return await session.with_transaction(callback)

        async def reserve(order_id):
            try:
                return await tx(lambda session: stock.reserve_checkout_stock(order_id, principal, session))
            except HTTPException as error:
                return error.detail['code']

        outcomes = await asyncio.gather(reserve('order-a'), reserve('order-b'))
        assert sorted(outcomes) == ['INSUFFICIENT_AVAILABLE_STOCK', 'reserved']
        winner = 'order-a' if outcomes[0] == 'reserved' else 'order-b'
        loser = 'order-b' if winner == 'order-a' else 'order-a'
        assert await reserve(winner) == 'reserved'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (5, 4, 2)
        assert not (await db.checkout_orders.find_one({'id': loser})).get('stock_reservation')
        assert await db.inventory_movements.count_documents({'order_id': winner}) == 1

        # No capture or release while payment is pending.
        for action in ('capture', 'release'):
            with pytest.raises(HTTPException):
                await tx(lambda session: stock.settle_checkout_stock(winner, principal, action, session))

        async def settle(session, order_id, payment_status, action):
            values = {'payment_status': payment_status}
            if payment_status == 'paid':
                values['verified_source'] = 'provider_api'
            await db.checkout_orders.update_one({'id': order_id}, {'$set': values}, session=session)
            return await stock.settle_checkout_stock(order_id, principal, action, session)

        assert await tx(lambda session: settle(session, winner, 'expired', 'release')) == 'released'
        assert await tx(lambda session: stock.settle_checkout_stock(winner, principal, 'release', session)) == 'released'
        assert await reserve(loser) == 'reserved'
        assert await tx(lambda session: settle(session, loser, 'paid', 'capture')) == 'captured'
        assert await tx(lambda session: stock.settle_checkout_stock(loser, principal, 'capture', session)) == 'captured'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (1, 0, 5)
        assert await db.inventory_movements.count_documents({'order_id': {'$in': [winner, loser]}}) == 4

    run_api(check)


def test_checkout_stock_rolls_back_all_lines_on_insufficient_stock(run_api, monkeypatch):
    import shop_stock_reservations as stock

    async def check(http, db, principal):
        monkeypatch.setattr(stock, 'db', db)
        product = await db.products.find_one({'id': 'p1'})
        await db.products.update_one({'id': 'p1'}, {'$set': {
            'publication': {'purchase_mode': 'purchase', 'stock_tracking': True, 'variants': product['variants']}}})
        await db.products.insert_one({'id': 'z2', 'revision': 1, 'product_type': 'physical',
            'stock_tracking': True, 'publication': {'purchase_mode': 'purchase', 'stock_tracking': True}})
        await db.inventory_accounts.insert_one(core.document(stock_key='p1:variant:v1',
            location_id='main', product_id='p1', variant_id='v1', on_hand=5, reserved=0, revision=1))
        await db.checkout_orders.insert_one({'id': 'multi', 'status': 'initiated', 'payment_status': 'pending', 'items': [
            {'product_id': 'p1', 'variant_id': 'v1', 'quantity': 1, 'product_type': 'physical'},
            {'product_id': 'z2', 'quantity': 1, 'product_type': 'physical'}]})
        async with await db.client.start_session() as session:
            with pytest.raises(HTTPException) as error:
                await session.with_transaction(lambda s: stock.reserve_checkout_stock('multi', principal, s))
        assert error.value.detail['code'] == 'INSUFFICIENT_AVAILABLE_STOCK'
        balance = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (balance['on_hand'], balance['reserved'], balance['revision']) == (5, 0, 1)
        assert await db.inventory_movements.count_documents({'order_id': 'multi'}) == 0
        assert 'stock_reservation' not in await db.checkout_orders.find_one({'id': 'multi'})

    run_api(check)


def test_checkout_integration_commits_order_stock_and_coupon_together(run_api, monkeypatch):
    import payments
    import shop_promotions
    import shop_stock_reservations as stock

    async def check(http, db, principal):
        for module in (payments, shop_promotions, stock):
            monkeypatch.setattr(module, 'db', db)
        monkeypatch.setattr(payments, 'client', db.client)
        product = await db.products.find_one({'id': 'p1'})
        await db.products.update_one({'id': 'p1'}, {'$set': {
            'publication': {'purchase_mode': 'purchase', 'stock_tracking': True, 'variants': product['variants']}}})
        await db.inventory_accounts.insert_one(core.document(
            stock_key='p1:variant:v1', location_id='main', product_id='p1',
            variant_id='v1', on_hand=3, reserved=0, revision=1))
        await db.checkout_orders.create_index('id', unique=True)
        await db.shop_promotion_claims.create_index('order_id', unique=True)
        await db.shop_promotions.insert_one({'id': 'coupon', 'status': 'active', 'usage_revision': 0,
            'total_usage_limit': 1})
        order = {'id': 'order-1', 'customer_id': 'customer-1', 'status': 'initiated',
                 'payment_status': 'pending', 'promotion_id': 'coupon',
                 'items': [{'product_id': 'p1', 'variant_id': 'v1', 'quantity': 1, 'product_type': 'physical'}]}
        await payments._create_checkout_order(order, principal)
        stored = await db.checkout_orders.find_one({'id': 'order-1'})
        assert stored['stock_reservation']['state'] == 'reserved'
        assert (await db.shop_promotion_claims.find_one({'order_id': 'order-1'}))['status'] == 'reserved'
        with pytest.raises(HTTPException) as error:
            await payments._create_checkout_order({**order, 'id': 'order-2'}, principal)
        assert error.value.detail['code'] == 'COUPON_USAGE_LIMIT'
        assert await db.checkout_orders.count_documents({'id': 'order-2'}) == 0
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (3, 1, 2)
        assert await db.inventory_movements.count_documents({'order_id': 'order-2'}) == 0

        verified = {'payment_status': 'paid', 'status': 'paid_awaiting_fulfilment',
                    'verified_source': 'provider_api'}
        assert await payments._verified_order_transition(stored, verified)
        assert not await payments._verified_order_transition(stored, verified)
        assert (await db.shop_promotion_claims.find_one({'order_id': 'order-1'}))['status'] == 'redeemed'
        assert (await db.checkout_orders.find_one({'id': 'order-1'}))['stock_reservation']['state'] == 'captured'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (2, 0, 3)

        unpaid = {**order, 'id': 'order-3', 'promotion_id': None}
        await payments._create_checkout_order(unpaid, principal)
        stored = await db.checkout_orders.find_one({'id': 'order-3'})
        expired = {'payment_status': 'expired', 'status': 'expired'}
        assert await payments._verified_order_transition(stored, expired)
        assert not await payments._verified_order_transition(stored, expired)
        assert (await db.checkout_orders.find_one({'id': 'order-3'}))['stock_reservation']['state'] == 'released'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (2, 0, 5)

    run_api(check)


def test_lost_provider_session_recovery_is_verified_and_idempotent(run_api, monkeypatch):
    import payments
    import shop_stock_reservations as stock

    async def check(http, db, principal):
        monkeypatch.setattr(payments, 'db', db)
        monkeypatch.setattr(payments, 'client', db.client)
        monkeypatch.setattr(stock, 'db', db)
        product = await db.products.find_one({'id': 'p1'})
        await db.products.update_one({'id': 'p1'}, {'$set': {
            'publication': {'purchase_mode': 'purchase', 'stock_tracking': True, 'variants': product['variants']}}})
        await db.inventory_accounts.insert_one(core.document(
            stock_key='p1:variant:v1', location_id='main', product_id='p1',
            variant_id='v1', on_hand=3, reserved=0, revision=1))
        order = {'id': 'order-recover', 'customer_id': 'customer-1',
                 'status': 'initiated', 'payment_status': 'pending',
                 'provider': 'stripe', 'livemode': False, 'currency': 'eur', 'subtotal_minor': 1000,
                 'items': [{'product_id': 'p1', 'variant_id': 'v1', 'quantity': 1, 'product_type': 'physical'}]}
        await payments._create_checkout_order(order, principal)
        await db.checkout_orders.update_one({'id': order['id']}, {'$set': {'status': 'review_required'}})
        verified = {'id': 'cs_test_recovery', 'mode': 'payment', 'status': 'complete',
                    'payment_status': 'paid', 'client_reference_id': order['id'],
                    'metadata': {'rteq_order_id': order['id'], 'customer_id': 'customer-1'},
                    'livemode': False, 'currency': 'eur', 'amount_subtotal': 1000,
                    'amount_total': 1190, 'total_details': {'amount_tax': 190},
                    'payment_intent': 'pi_test_recovery'}
        for change in (
            {'livemode': True}, {'currency': 'usd'}, {'amount_subtotal': 999},
            {'amount_total': 1189}, {'mode': 'subscription'},
            {'metadata': {'rteq_order_id': order['id'], 'customer_id': 'other'}},
        ):
            with pytest.raises(HTTPException) as error:
                await payments.record_verified_session('stripe', {**verified, **change})
            assert error.value.detail['code'] == 'PAYMENT_MISMATCH'
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert not stored.get('provider_session_id')
        assert stored['stock_reservation']['state'] == 'reserved'
        await payments.record_verified_session('stripe', verified)
        await payments.record_verified_session('stripe', verified)
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert stored['provider_session_id'] == verified['id']
        assert stored['payment_status'] == 'paid'
        assert stored['stock_reservation']['state'] == 'captured'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (2, 0, 3)
        with pytest.raises(HTTPException) as error:
            await payments.record_verified_session('stripe', {**verified, 'id': 'cs_test_duplicate'})
        assert error.value.detail['code'] == 'PAYMENT_MISMATCH'

    run_api(check)


def test_periodic_shop_reconciliation_expires_stock_once(run_api, monkeypatch):
    import payments
    import shop_stock_reservations as stock
    from datetime import datetime, timezone, timedelta

    async def check(http, db, principal):
        monkeypatch.setattr(payments, 'db', db)
        monkeypatch.setattr(payments, 'client', db.client)
        monkeypatch.setattr(stock, 'db', db)
        product = await db.products.find_one({'id': 'p1'})
        await db.products.update_one({'id': 'p1'}, {'$set': {
            'publication': {'purchase_mode': 'purchase', 'stock_tracking': True, 'variants': product['variants']}}})
        await db.inventory_accounts.insert_one(core.document(
            stock_key='p1:variant:v1', location_id='main', product_id='p1',
            variant_id='v1', on_hand=2, reserved=0, revision=1))
        old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        order = {'id': 'order-expiry', 'customer_id': 'customer-1',
                 'created_at': old, 'status': 'initiated', 'payment_status': 'pending',
                 'provider': 'stripe', 'livemode': False, 'currency': 'eur', 'subtotal_minor': 1000,
                 'provider_session_id': 'cs_test_expiry',
                 'items': [{'product_id': 'p1', 'variant_id': 'v1', 'quantity': 1, 'product_type': 'physical'}]}
        await payments._create_checkout_order(order, principal)
        retrieved = []
        class Provider:
            def is_live(self):
                return False
            async def retrieve(self, session_id):
                retrieved.append(session_id)
                return {'id': session_id, 'mode': 'payment', 'status': 'expired',
                        'payment_status': 'unpaid', 'client_reference_id': order['id'],
                        'metadata': {'rteq_order_id': order['id'], 'customer_id': 'customer-1'},
                        'livemode': False, 'currency': 'eur', 'amount_subtotal': 1000}
        monkeypatch.setattr(payments, 'gateway', lambda provider: Provider())
        await asyncio.gather(payments.reconcile_pending_shop_orders(), payments.reconcile_pending_shop_orders())
        await payments.reconcile_pending_shop_orders()
        assert retrieved == ['cs_test_expiry']
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert stored['payment_status'] == 'expired'
        assert stored['stock_reservation']['state'] == 'released'
        account = await db.inventory_accounts.find_one({'stock_key': 'p1:variant:v1'})
        assert (account['on_hand'], account['reserved'], account['revision']) == (2, 0, 3)

    run_api(check)


def test_shop_finance_handoff_is_gated_atomic_and_idempotent(run_api, monkeypatch):
    import core
    import shop_finance as finance

    async def check(http, db, principal):
        monkeypatch.setattr(core, 'db', db)
        monkeypatch.setattr(core, 'client', db.client)
        monkeypatch.setattr(finance, 'db', db)
        await db.customers.insert_one({'id': 'finance-customer', 'full_name': 'Shop customer'})
        await db.invoices.create_index('id', unique=True)
        await db.payments.create_index('id', unique=True)
        await db.checkout_orders.create_index('id', unique=True)
        order = {'id': 'finance-order', 'customer_id': 'finance-customer',
                 'payment_status': 'paid', 'verified_source': 'provider_api', 'livemode': True,
                 'provider': 'stripe', 'provider_session_id': 'cs_live_finance',
                 'payment_intent': 'pi_finance', 'currency': 'eur', 'tax_mode': 'calc_only',
                 'subtotal_minor': 2000, 'checkout_subtotal_minor': 1800,
                 'amount_total_minor': 2142, 'tax_minor': 342,
                 'items': [{'title': 'Diagnostic tool', 'quantity': 2, 'price_minor': 1000,
                            'discount_minor': 200, 'currency': 'eur'}]}
        session = {'id': 'cs_live_finance', 'payment_intent': 'pi_finance', 'amount_total': 2142,
                   'total_details': {'amount_tax': 342},
                   'automatic_tax': {'enabled': True, 'status': 'complete'}}
        order['payment_evidence'] = finance.provider_tax_evidence('stripe', session, order)
        assert order['payment_evidence']['tax_evidence_status'] == 'provider_calculated'
        await db.checkout_orders.insert_one(order.copy())
        with pytest.raises(HTTPException) as error:
            await finance.prepare_shop_finance(order['id'])
        assert error.value.detail['code'] == 'FINANCE_APPROVAL_REQUIRED'
        assert await db.invoices.count_documents({}) == 0
        assert await db.payments.count_documents({}) == 0
        await db.launch_approvals.insert_many([
            {'gate': gate, 'status': 'approved', 'evidence_reference': 'test-only'}
            for gate in ('wallet_policy', 'tax_policy', 'lawful_catalog')])
        sandbox = {**order, 'id': 'finance-test', 'livemode': False}
        await db.checkout_orders.insert_one(sandbox)
        with pytest.raises(HTTPException) as error:
            await finance.prepare_shop_finance(sandbox['id'])
        assert error.value.detail['code'] == 'TEST_PAYMENT'
        first, second = await asyncio.gather(finance.prepare_shop_finance(order['id']),
                                              finance.prepare_shop_finance(order['id']))
        assert first == second and first['state'] == 'prepared'
        assert await db.invoices.count_documents({}) == 1
        assert await db.payments.count_documents({}) == 1
        invoice = await db.invoices.find_one({'id': first['invoice_id']})
        payment = await db.payments.find_one({'id': first['payment_id']})
        assert invoice['status'] == 'draft' and invoice['invoice_no'] is None
        assert invoice['amount_total_minor'] is None and invoice['tax_status'] == 'pending_review'
        assert invoice['lines'][0]['subtotal_minor'] == 1800
        assert invoice['lines'][0]['tax_minor'] is None
        assert invoice['provider_tax_evidence']['provider_tax_minor'] == 342
        assert payment['amount_minor'] == 2142 and payment['allocated_minor'] == 0
        assert await db.payment_allocations.count_documents({}) == 0
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert stored['invoice_id'] == invoice['id'] and stored['payment_id'] == payment['id']

    run_api(check)


def test_shop_finance_does_not_infer_external_vat():
    import shop_finance as finance
    order = {'currency': 'eur', 'tax_mode': 'diy', 'subtotal_minor': 1000}
    session = {'id': 'revolut-ref', 'payment_intent': 'revolut-ref', 'amount_total': 1000,
               'total_details': {'amount_tax': 0}}
    result = finance.provider_tax_evidence('revolut', session, order)
    assert result['tax_evidence_status'] == 'external_tax_review_required'
    with pytest.raises(HTTPException) as error:
        finance.provider_tax_evidence('revolut', {**session, 'amount_total': 1001}, order)
    assert error.value.detail['code'] == 'TAX_EVIDENCE_INVALID'


def test_shop_invoice_review_and_issue_are_gated_and_transactional(run_api, monkeypatch):
    import core
    import shop_finance as finance
    import shop_invoice_issue as issuance
    import shop_invoice_email as delivery
    import auth
    from datetime import datetime
    from zoneinfo import ZoneInfo

    async def check(http, db, principal):
        monkeypatch.setattr(core, 'db', db)
        monkeypatch.setattr(core, 'client', db.client)
        monkeypatch.setattr(finance, 'db', db)
        monkeypatch.setattr(issuance, 'db', db)
        monkeypatch.setattr(delivery, 'db', db)
        monkeypatch.setattr(auth, 'db', db)
        await db.customers.insert_one({'id': 'buyer', 'status': 'active', 'legal_name': 'Buyer Ltd',
            'billing_address': '10 Test Street', 'city': 'Limassol', 'postal_code': '3000',
            'country_code': 'CY', 'vat_number': 'CYTEST'})
        await db.account_email_outbox.create_index('delivery_key', unique=True)
        await db.users.insert_one({'id': 'billing-user', 'status': 'active', 'roles': ['customer'],
            'email_verified': True, 'email': 'billing@example.test', 'customer_ids': ['buyer'],
            'notification_preferences': {'email': True}, 'language': 'el'})
        await db.customer_contacts.insert_one({'id': 'billing-contact', 'customer_id': 'buyer',
            'billing': True, 'portal_enabled': True, 'transactional_email': True,
            'portal_user_id': 'billing-user', 'portal_permissions': ['finance.read'], 'email': 'billing@example.test'})
        await db.invoices.create_index('id', unique=True)
        await db.payments.create_index('id', unique=True)
        await db.payment_allocations.create_index('request_key', unique=True)
        await db.checkout_orders.create_index('id', unique=True)
        await db.invoice_sequences.create_index('series_id', unique=True)
        await db.launch_approvals.insert_many([
            {'gate': gate, 'status': 'approved', 'evidence_reference': 'test-only'}
            for gate in ('wallet_policy', 'tax_policy', 'lawful_catalog')])
        order = {'id': 'invoice-order', 'customer_id': 'buyer', 'payment_status': 'paid',
                 'verified_source': 'provider_api', 'livemode': True, 'provider': 'stripe',
                 'provider_session_id': 'cs_live_invoice', 'payment_intent': 'pi_invoice',
                 'currency': 'eur', 'tax_mode': 'calc_only', 'subtotal_minor': 1000,
                 'amount_total_minor': 1190, 'tax_minor': 190,
                 'items': [{'title': 'Tool', 'quantity': 1, 'price_minor': 1000, 'currency': 'eur'}]}
        order['payment_evidence'] = finance.provider_tax_evidence('stripe', {
            'id': 'cs_live_invoice', 'payment_intent': 'pi_invoice', 'amount_total': 1190,
            'total_details': {'amount_tax': 190}, 'automatic_tax': {'enabled': True, 'status': 'complete'}}, order)
        await db.checkout_orders.insert_one(order.copy())
        prepared = await finance.prepare_shop_finance(order['id'])
        invoice_id = prepared['invoice_id']
        reviewer, issuer = {'id': 'finance-reviewer'}, {'id': 'finance-issuer'}
        scope = ['buyer']
        def review(tax):
            return issuance.ShopInvoiceTaxReview(revision=1, lines=[
                {'tax_minor': tax, 'tax_treatment': 'reviewed test treatment'}],
                evidence_reference='test evidence')
        with pytest.raises(HTTPException) as error:
            await issuance.review_shop_invoice(invoice_id, review(189), reviewer, scope)
        assert error.value.detail['code'] == 'TAX_TOTAL_MISMATCH'
        with pytest.raises(HTTPException) as error:
            await issuance.review_shop_invoice(invoice_id, review(190), reviewer, ['other'])
        assert error.value.status_code == 404
        result = await issuance.review_shop_invoice(invoice_id, review(190), reviewer, scope)
        assert result['revision'] == 2 and result['tax_status'] == 'approved'
        with pytest.raises(HTTPException) as error:
            await issuance.issue_shop_invoice(invoice_id, 2, reviewer, scope)
        assert error.value.detail['code'] == 'SELF_APPROVAL'
        with pytest.raises(HTTPException) as error:
            await issuance.issue_shop_invoice(invoice_id, 2, issuer, scope)
        assert error.value.detail['code'] == 'INVOICE_ISSUANCE_GATED'
        assert await db.payment_allocations.count_documents({}) == 0
        assert (await db.invoices.find_one({'id': invoice_id}))['invoice_no'] is None
        year = datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id': f'INV-{year}', 'year': year,
            'prefix': 'INV', 'number_width': 6, 'next_sequence': 1, 'status': 'active'})
        await db.launch_approvals.insert_one({'gate': 'shop_invoice_issuance', 'status': 'approved',
            'evidence_reference': 'test-only invoice policy', 'issuer_snapshot': {
                'legal_name': 'Test issuer', 'address': 'Test address', 'country_code': 'CY', 'vat_number': 'CYTEST2'}})
        first, second = await asyncio.gather(
            issuance.issue_shop_invoice(invoice_id, 2, issuer, scope),
            issuance.issue_shop_invoice(invoice_id, 2, issuer, scope))
        assert first == second and first['invoice_no'] == f'INV-{year}-000001'
        invoice = await db.invoices.find_one({'id': invoice_id})
        payment = await db.payments.find_one({'id': prepared['payment_id']})
        assert invoice['status'] == 'paid' and invoice['paid_minor'] == 1190
        assert invoice['billing_snapshot']['legal_name'] == 'Buyer Ltd'
        assert payment['invoice_id'] == invoice_id and payment['allocated_minor'] == 1190
        assert await db.payment_allocations.count_documents({'invoice_id': invoice_id}) == 1
        assert (await db.invoice_sequences.find_one({'series_id': f'INV-{year}'}))['next_sequence'] == 2
        assert await db.account_email_outbox.count_documents({'invoice_id': invoice_id}) == 1
        job = await db.account_email_outbox.find_one({'invoice_id': invoice_id}, {'_id': 0})
        assert job['state'] == 'pending' and job['user_id'] == 'billing-user'
        assert 'email' not in job and 'token_ciphertext' not in job
        sent = []
        async def send(recipient, subject, plain, html, pdf, filename):
            sent.append((recipient, filename, pdf[:5]))
        monkeypatch.setattr(delivery, 'send_invoice_email', send)
        assert await delivery.deliver_shop_invoice_email(job)
        assert sent == [('billing@example.test', first['invoice_no'] + '.pdf', b'%PDF-')]
        await db.customer_contacts.update_one({'id': 'billing-contact'}, {'$set': {'transactional_email': False}})
        assert not await delivery.deliver_shop_invoice_email(job)
        assert len(sent) == 1
        await db.account_email_outbox.update_one({'id': job['id']}, {'$set': {'state': 'sending', 'lease_token': 'test-lease'}})
        await auth._retry_account_email_job(job, 'EmailDeliveryError', 'test-lease')
        stored = await db.account_email_outbox.find_one({'id': job['id']})
        assert stored['state'] == 'dead' and stored['last_error'] == 'SMTP_ACCEPTANCE_UNCERTAIN'
        assert 'purge_at' not in stored

    run_api(check)


def test_issued_shop_invoice_pdf_uses_immutable_snapshot_and_rejects_drafts():
    from shop_invoice_pdf import render_shop_invoice, invoice_pdf_response
    invoice = {'status': 'paid', 'shop_order_id': 'order-1', 'tax_status': 'approved',
               'issued_at': '2026-12-05T10:00:00+00:00', 'invoice_no': 'INV-2026-000001',
               'currency': 'EUR', 'subtotal_minor': 1000, 'tax_minor': 190, 'amount_total_minor': 1190,
               'billing_snapshot': {'legal_name': 'Δοκιμή & <Customer>', 'address': 'Test address',
                                    'city': 'Λεμεσός', 'postal_code': '3000', 'country_code': 'CY'},
               'issuer_snapshot': {'legal_name': 'Test issuer', 'address': 'Test street',
                                    'country_code': 'CY', 'vat_number': 'CYTEST'},
               'lines': [{'description': 'Διαγνωστικό εργαλείο <b> &', 'quantity': 1,
                          'unit_price_minor': 1000, 'discount_minor': 0, 'subtotal_minor': 1000,
                          'tax_minor': 190, 'total_minor': 1190, 'tax_treatment': 'Reviewed treatment'}]}
    for language in ('en', 'el'):
        data = render_shop_invoice(invoice, language)
        assert data.startswith(b'%PDF-') and len(data) > 1000
    response = invoice_pdf_response(invoice)
    assert response.media_type == 'application/pdf'
    assert response.headers['cache-control'] == 'private, no-store'
    assert response.headers['content-disposition'] == 'attachment; filename="INV-2026-000001.pdf"'
    with pytest.raises(HTTPException) as error:
        render_shop_invoice({**invoice, 'status': 'draft'})
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        render_shop_invoice({**invoice, 'amount_total_minor': 1191})
    assert error.value.detail['code'] == 'INVOICE_DOCUMENT_INVALID'
    # Multi-page invoices must render without overflow or a missing repeated header.
    large = {**invoice, 'lines': invoice['lines'] * 80,
             'subtotal_minor': 80000, 'tax_minor': 15200, 'amount_total_minor': 95200}
    assert render_shop_invoice(large, 'el').startswith(b'%PDF-')


def test_paid_shop_license_grants_bind_tool_and_renew_once(run_api, monkeypatch):
    import core
    import shop_license_fulfilment as licences
    import shop_licenses as choices
    from shop_order_licences import activation_filter, order_progress
    from unittest.mock import AsyncMock
    from datetime import datetime, timedelta

    async def check(http, db, principal):
        monkeypatch.setattr(core, 'db', db)
        monkeypatch.setattr(core, 'client', db.client)
        monkeypatch.setattr(licences, 'db', db)
        monkeypatch.setattr(choices, 'db', db)
        monkeypatch.setattr(choices, 'order_scope', AsyncMock(return_value={'customer_id': 'buyer'}))
        monkeypatch.setattr(choices, 'authorize', AsyncMock())
        await db.launch_approvals.insert_many([
            {'gate': gate, 'status': 'approved', 'evidence_reference': 'test-only'}
            for gate in ('wallet_policy', 'tax_policy', 'lawful_catalog', 'shop_license_fulfilment')])
        await db.customers.insert_one({'id': 'buyer', 'status': 'active'})
        await db.customer_tools.insert_many([
            {'id': 'tool', 'customer_id': 'buyer', 'product_id': 'p1', 'status': 'active', 'record_version': 1},
            {'id': 'other-tool', 'customer_id': 'other', 'product_id': 'p1', 'status': 'active', 'record_version': 1},
            {'id': 'incompatible', 'customer_id': 'buyer', 'product_id': 'p2', 'status': 'active', 'record_version': 1}])
        await db.update_licenses.create_index('active_key', unique=True, sparse=True)
        await db.checkout_orders.create_index('id', unique=True)
        await db.products.insert_one({'id': 'update', 'publication': {'license_definition_ids': ['annual'],
            'eligible_tool_ids': ['p1']}})
        await db.license_definitions.insert_one({'id': 'annual', 'revision': 1, 'status': 'active',
            'title': {'en': 'Annual updates'}, 'entitlement_kind': 'updates', 'requires_tool': True,
            'duration_days': 365, 'eligible_product_ids': ['p1'], 'activation_workflow': 'manual',
            'renewal_behavior': 'extend'})
        lines = [{'product_id': 'update', 'product_type': 'update_license', 'quantity': 1}]
        grants = await licences.snapshot_license_grants(lines)
        assert len(grants) == 1 and grants[0]['requires_tool']
        await db.license_definitions.update_one({'id': 'annual'}, {'$set': {'duration_days': 7}})
        order = {'id': 'license-order', 'customer_id': 'buyer', 'items': lines, 'currency': 'eur',
            'payment_status': 'pending', 'livemode': True, 'verified_source': 'provider_api',
            'license_grants': grants, 'license_fulfilments': []}
        await db.checkout_orders.insert_one(order.copy())
        def body(tool, renew=None):
            return licences.LicenseFulfil(grant_key=grants[0]['key'], tool_id=tool, renew_license_id=renew,
                activation_reference='verified test activation', reason='Approved test purchase')
        actor = {'id': 'operator', 'name': 'Operator'}
        with pytest.raises(HTTPException) as error:
            await licences.fulfil_paid_license(order['id'], body('tool'), actor, {})
        assert error.value.detail['code'] == 'LICENSE_PAYMENT_REQUIRED'
        await db.checkout_orders.update_one({'id': order['id']}, {'$set': {'payment_status': 'paid'}})
        for tool in ('other-tool', 'incompatible'):
            with pytest.raises(HTTPException) as error:
                await licences.fulfil_paid_license(order['id'], body(tool), actor, {})
            assert error.value.detail['code'] == 'TOOL_NOT_ELIGIBLE'
        first, replay = await asyncio.gather(
            licences.fulfil_paid_license(order['id'], body('tool'), actor, {}),
            licences.fulfil_paid_license(order['id'], body('tool'), actor, {}))
        assert first == replay
        assert await db.update_licenses.count_documents({}) == 1
        row = await db.update_licenses.find_one({'id': first['license_id']})
        assert row['customer_id'] == 'buyer' and row['tool_id'] == 'tool'
        assert datetime.fromisoformat(row['ends_at']) - datetime.fromisoformat(row['starts_at']) == timedelta(days=365)
        issued = await db.checkout_orders.find_one({'id':order['id']})
        assert order_progress(issued)['entries'][0]['state'] == 'issued'
        next_order = {**order, 'id': 'renewal-order', 'payment_status': 'paid',
                      'license_fulfilment_status': 'awaiting_activation', 'license_auto_review_required': True}
        await db.checkout_orders.insert_one(next_order.copy())
        assert await db.checkout_orders.count_documents(activation_filter('review')) == 1
        async def lookup(tool):
            return await choices.grant_options(next_order['id'], grants[0]['key'], tool, '', actor)
        assert [item['id'] for item in (await lookup(None))['tools']] == ['tool']
        for target in ('other-tool','incompatible'):
            with pytest.raises(HTTPException) as unavailable:
                await lookup(target)
            assert unavailable.value.status_code == 404
        suggestions = await lookup('tool')
        assert suggestions['requires_renewal']
        assert suggestions['renewals'] == [{'id':row['id'], 'ends_at':row['ends_at']}]
        with pytest.raises(HTTPException) as error:
            await licences.fulfil_paid_license(next_order['id'], body('tool'), actor, {})
        assert error.value.detail['code'] == 'LICENSE_RENEWAL_REQUIRED'
        renewal = await licences.fulfil_paid_license(next_order['id'], body('tool', row['id']), actor, {})
        assert renewal['license_id'] == row['id']
        with pytest.raises(HTTPException) as closed:
            await lookup('tool')
        assert closed.value.status_code == 409
        assert await db.checkout_orders.count_documents(activation_filter('pending')) == 0
        assert await db.checkout_orders.count_documents(activation_filter('complete')) == 2
        renewed = await db.checkout_orders.find_one({'id':next_order['id']})
        assert order_progress(renewed)['entries'][0]['state'] == 'renewed'
        assert datetime.fromisoformat(renewal['ends_at']) - datetime.fromisoformat(row['ends_at']) == timedelta(days=365)
        assert await db.update_licenses.count_documents({}) == 1

    run_api(check)


def test_verified_refund_balance_cannot_be_allocated_twice(run_api, monkeypatch):
    import core
    import shop_refund_reconciliation as refunds

    async def check(http, db, principal):
        monkeypatch.setattr(core, 'db', db)
        monkeypatch.setattr(core, 'client', db.client)
        monkeypatch.setattr(refunds, 'db', db)
        await db.launch_approvals.insert_many([
            {'gate': gate, 'status': 'approved', 'evidence_reference': 'test-only'}
            for gate in ('wallet_policy', 'tax_policy', 'lawful_catalog')])
        order = {'id': 'refund-order', 'customer_id': 'buyer', 'provider': 'stripe',
                 'payment_intent': 'pi_test', 'currency': 'eur', 'livemode': True,
                 'amount_total_minor': 1000, 'payment_status': 'paid',
                 'verified_source': 'provider_api'}
        await db.checkout_orders.insert_one(order.copy())
        await refunds.record_shop_refund(order, 'stripe', 600, 'ch_test')
        await refunds.record_shop_refund(order, 'stripe', 200, 'ch_test')
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert stored['refunded_minor'] == 600
        assert stored['refund_review_status'] == 'review_required'
        for ref in ('return-a', 'return-b'):
            await db.shop_return_requests.insert_one({'id': ref, 'order_id': order['id'],
                'customer_id': 'buyer', 'status': 'inspected', 'revision': 1})
        body = refunds.ReturnRefundAllocation(revision=1, amount_minor=400, reason='Verified refund allocation')
        actor = {'id': 'operator', 'name': 'Finance'}
        results = await asyncio.gather(
            refunds.allocate_return_refund('return-a', body, actor, {}),
            refunds.allocate_return_refund('return-b', body, actor, {}),
            return_exceptions=True)
        assert sum(isinstance(x, dict) for x in results) == 1
        error = next(x for x in results if isinstance(x, HTTPException))
        assert error.detail['code'] == 'REFUND_ALLOCATION_EXCEEDS_BALANCE'
        winner = next(x for x in results if isinstance(x, dict))
        replay = await refunds.allocate_return_refund(winner['id'], body, actor, {})
        assert replay['refund_allocation'] == winner['refund_allocation']
        stored = await db.checkout_orders.find_one({'id': order['id']})
        assert stored['return_refund_allocated_minor'] == 400
        assert await db.credit_notes.count_documents({}) == 0
        assert await db.shop_return_requests.count_documents({'status': 'closed'}) == 1

    run_api(check)


def test_stripe_refund_requires_matching_original_charge_and_successful_amount():
    from shop_refund_reconciliation import verified_stripe_refund_amount
    order = {'payment_intent': 'pi_test', 'currency': 'eur', 'livemode': True,
             'amount_total_minor': 1000, 'payment_status': 'paid'}
    charge = {'id': 'ch_test', 'payment_intent': 'pi_test', 'currency': 'eur',
              'livemode': True, 'paid': True, 'status': 'succeeded',
              'amount': 1000, 'amount_refunded': 300}
    assert verified_stripe_refund_amount(charge, order, 'ch_test') == 300
    for changes in ({'currency': 'usd'}, {'livemode': False}, {'amount': 999},
                    {'payment_intent': 'pi_other'}, {'amount_refunded': 1001},
                    {'amount_refunded': True}, {'paid': False}):
        with pytest.raises(HTTPException):
            verified_stripe_refund_amount({**charge, **changes}, order, 'ch_test')


def test_shop_refund_execution_requires_dual_approval_and_exact_settlement(run_api, monkeypatch):
    import core
    import shop_refund_execution as refunds

    async def check(http, db, principal):
        monkeypatch.setattr(core, 'db', db)
        monkeypatch.setattr(core, 'client', db.client)
        monkeypatch.setattr(refunds, 'db', db)
        await db.launch_approvals.insert_many([
            {'gate': gate, 'status': 'approved', 'evidence_reference': 'test-only'}
            for gate in ('wallet_policy', 'tax_policy', 'lawful_catalog', 'shop_refund_execution')])
        await db.credit_notes.create_index('request_key', unique=True, sparse=True)
        session_id, provider_id, request_id = str(uuid4()), str(uuid4()), uuid4()
        order = {'id': 'refund-execution-order', 'customer_id': 'buyer', 'provider': 'revolut',
                 'provider_session_id': session_id, 'payment_intent': session_id, 'currency': 'eur',
                 'livemode': True, 'amount_total_minor': 1000, 'payment_status': 'paid',
                 'verified_source': 'provider_api', 'invoice_id': 'invoice-refund'}
        await db.checkout_orders.insert_one(order.copy())
        await db.invoices.insert_one({'id': 'invoice-refund', 'customer_id': 'buyer',
            'shop_order_id': order['id'], 'invoice_no': 'INV-TEST', 'status': 'paid',
            'tax_status': 'approved', 'amount_total_minor': 1000, 'currency': 'EUR'})
        creator={'id':'requester','name':'Requester'}
        approver={'id':'approver','name':'Approver'}
        body=refunds.RefundCreate(request_id=request_id,amount_minor=400,reason='Approved customer refund')
        op=await refunds.create_refund(order['id'],body,creator,{})
        assert await refunds.create_refund(order['id'],body,creator,{}) == op
        with pytest.raises(HTTPException) as error:
            await refunds.approve_refund(order['id'],refunds.RefundApproval(request_id=request_id,
                decision='approve',reason='Reviewed refund'),creator,{})
        assert error.value.detail['code']=='SELF_APPROVAL'
        await refunds.approve_refund(order['id'],refunds.RefundApproval(request_id=request_id,
            decision='approve',reason='Reviewed refund'),approver,{})
        provider_calls=[]
        state={'status':'processing','refunded':0}
        class Provider:
            def is_live(self):return True
            async def retrieve(self,ref):
                if ref==session_id:
                    return {'id':session_id,'client_reference_id':order['id'],'metadata':{'customer_id':'buyer'},
                        'payment_intent':session_id,'livemode':True,'payment_status':'paid','currency':'eur',
                        'amount_total':1000,'refunded_amount':state['refunded']}
                return {'id':provider_id,'metadata':{'rteq_refund_id':op['provider_request_id']},
                    'currency':'eur','provider_type':'refund','related_order_id':session_id,
                    'livemode':True,'amount_total':400,'provider_state':state['status']}
            async def refund_order(self,*args):
                provider_calls.append(args)
                return {'provider_refund_id':provider_id,'status':'processing'}
        monkeypatch.setattr(refunds,'gateway',lambda _:Provider())
        command=refunds.RefundExecute(request_id=request_id)
        with pytest.raises(HTTPException):
            await refunds.execute_refund(order['id'],command,creator,{})
        submitted=await refunds.execute_refund(order['id'],command,approver,{})
        assert submitted['state']=='processing'
        assert (await refunds.execute_refund(order['id'],command,approver,{}))['state']=='processing'
        assert len(provider_calls)==1 and provider_calls[0][3]==op['provider_request_id']
        verify=refunds.RefundVerify(request_id=request_id)
        assert (await refunds.verify_refund(order['id'],verify,approver,{}))['state']=='processing'
        assert (await db.checkout_orders.find_one({'id':order['id']}))['payment_status']=='paid'
        with pytest.raises(HTTPException):
            await refunds.prepare_refund_credit(order['id'],command,approver,{})
        state.update(status='completed',refunded=400)
        assert (await refunds.verify_refund(order['id'],verify,approver,{}))['state']=='settled'
        assert (await db.checkout_orders.find_one({'id':order['id']}))['refunded_minor']==400
        first=await refunds.prepare_refund_credit(order['id'],command,approver,{})
        assert await refunds.prepare_refund_credit(order['id'],command,approver,{})==first
        draft=await db.credit_notes.find_one({'id':first['id']})
        assert draft['status']=='draft' and draft['amount_minor']==400
        assert draft['tax_minor'] is None and draft['credit_note_no'] is None
        assert await db.credit_notes.count_documents({})==1

    run_api(check)


def test_refund_evidence_must_match_the_exact_approved_request():
    from shop_refund_execution import verified_refund_state
    order={'payment_intent':'pi_test','currency':'eur'}
    operation={'provider_request_id':'bound-request','amount_minor':300}
    evidence={'id':'re_test','metadata':{'rteq_refund_id':'bound-request'},'currency':'eur',
        'payment_intent':'pi_test','amount':300,'status':'succeeded'}
    assert verified_refund_state('stripe',order,operation,'re_test',evidence)=='settled'
    assert verified_refund_state('stripe',order,operation,'re_test',{**evidence,'status':'pending'})=='processing'
    for changes in ({'amount':301},{'payment_intent':'pi_other'},{'metadata':{'rteq_refund_id':'other'}}):
        with pytest.raises(HTTPException):
            verified_refund_state('stripe',order,operation,'re_test',{**evidence,**changes})


def test_shop_credit_issuance_preserves_invoice_and_refund_evidence(run_api, monkeypatch):
    import core
    import shop_credit_note_issue as credit
    import shop_invoice_email as delivery
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from shop_invoice_pdf import credit_note_pdf_response

    async def check(http, db, principal):
        monkeypatch.setattr(core,'db',db)
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(credit,'db',db)
        monkeypatch.setattr(delivery,'db',db)
        await db.account_email_outbox.create_index('delivery_key',unique=True)
        await db.customers.insert_one({'id':'buyer','status':'active'})
        await db.users.insert_one({'id':'billing-user','status':'active','roles':['customer'],
            'email_verified':True,'email':'billing@example.test','customer_ids':['buyer'],
            'notification_preferences':{'email':True},'language':'el'})
        await db.customer_contacts.insert_one({'id':'billing-contact','customer_id':'buyer','billing':True,
            'portal_enabled':True,'transactional_email':True,'portal_user_id':'billing-user',
            'portal_permissions':['finance.read'],'email':'billing@example.test'})
        await db.launch_approvals.insert_many([
            {'gate':gate,'status':'approved','evidence_reference':'test-only'}
            for gate in ('wallet_policy','tax_policy','lawful_catalog','shop_credit_note_issuance')])
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'CN-{year}','year':year,'status':'active',
            'prefix':'CN','number_width':6,'next_sequence':1})
        await db.credit_notes.create_index('credit_note_no',unique=True,partialFilterExpression={'credit_note_no':{'$type':'string'}})
        invoice={'id':'original','invoice_no':f'INV-{year}-000001','customer_id':'buyer','shop_order_id':'order',
            'currency':'EUR','status':'paid','tax_status':'approved','amount_total_minor':1190,
            'billing_snapshot':{'legal_name':'Buyer','address':'Address','country_code':'CY'},
            'issuer_snapshot':{'legal_name':'Issuer','address':'Address','country_code':'CY','vat_number':'TEST'},
            'lines':[{'description':'Tool','subtotal_minor':1000,'tax_minor':190,'tax_treatment':'reviewed'}]}
        await db.invoices.insert_one(invoice.copy())
        await db.checkout_orders.insert_one({'id':'order','invoice_id':'original','customer_id':'buyer',
            'livemode':True,'verified_source':'provider_api','payment_status':'partially_refunded','refunded_minor':595,
            'refund_operation':{'id':'refund','state':'settled','credit_note_id':'credit','amount_minor':595,
                'provider_refund_id':'ref'}})
        await db.credit_notes.insert_one({'id':'credit','invoice_id':'original','invoice_no':invoice['invoice_no'],
            'customer_id':'buyer','shop_order_id':'order','shop_refund_id':'refund','provider_refund_id':'ref',
            'currency':'EUR','amount_minor':595,'status':'draft','tax_status':'pending_review','revision':1})
        reviewer={'id':'reviewer','name':'Reviewer'}
        issuer={'id':'issuer','name':'Issuer'}
        def review(net,tax):
            return credit.CreditReview(revision=1,lines=[{'line_index':0,'net_minor':net,'tax_minor':tax}],
                evidence_reference='Test accountant evidence')
        with pytest.raises(HTTPException) as error:
            await credit.review_credit('credit',review(394,201),reviewer,['buyer'])
        assert error.value.detail['code']=='CREDIT_EXCEEDS_LINE'
        with pytest.raises(HTTPException):
            await credit.review_credit('credit',review(500,94),reviewer,['buyer'])
        with pytest.raises(HTTPException):
            await credit.review_credit('credit',review(500,95),reviewer,['other'])
        result=await credit.review_credit('credit',review(500,95),reviewer,['buyer'])
        assert result['revision']==2
        command=credit.CreditIssue(revision=2)
        with pytest.raises(HTTPException) as error:
            await credit.issue_credit('credit',command,reviewer,['buyer'])
        assert error.value.detail['code']=='SELF_APPROVAL'
        a,b=await asyncio.gather(credit.issue_credit('credit',command,issuer,['buyer']),
            credit.issue_credit('credit',command,issuer,['buyer']))
        assert a==b and a['credit_note_no']==f'CN-{year}-000001'
        row=await db.credit_notes.find_one({'id':'credit'})
        assert row['amount_total_minor']==595 and row['tax_minor']==95
        job=await db.account_email_outbox.find_one({'delivery_key':'shop-credit-note:credit'})
        assert job['kind']=='shop_credit_note' and job['credit_note_id']=='credit'
        assert job['state']=='pending'
        assert await db.account_email_outbox.count_documents({'credit_note_id':'credit'})==1
        sent=[]
        async def send(recipient,subject,plain,html,pdf,filename):
            sent.append((recipient,subject,filename,pdf[:5]))
        monkeypatch.setattr(delivery,'send_invoice_email',send)
        assert await delivery.deliver_shop_invoice_email(job)
        assert sent[0][0]=='billing@example.test' and 'πιστωτικό' in sent[0][1]
        assert sent[0][2]==a['credit_note_no']+'.pdf' and sent[0][3]==b'%PDF-'
        await db.customer_contacts.update_one({'id':'billing-contact'},{'$set':{'transactional_email':False}})
        assert not await delivery.deliver_shop_invoice_email(job)
        assert len(sent)==1

        assert credit_note_pdf_response(row,'el').body.startswith(b'%PDF')
        assert (await db.invoice_sequences.find_one({'series_id':f'CN-{year}'}))['next_sequence']==2
        original=await db.invoices.find_one({'id':'original'})
        assert original['amount_total_minor']==1190 and original['status']=='paid'
        assert (await db.checkout_orders.find_one({'id':'order'}))['refunded_minor']==595
        assert await db.payments.count_documents({})==0
        with pytest.raises(HTTPException):
            credit.credit_lines(invoice,[credit.CreditLine(line_index=0,net_minor=501,tax_minor=0)],[row],501)

    run_api(check)


def test_full_refund_corrects_only_exact_unchanged_licence(run_api,monkeypatch):
    import core
    import shop_license_refund as correction

    async def check(http,db,principal):
        monkeypatch.setattr(core,'db',db)
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(correction,'db',db)
        await db.launch_approvals.insert_many([
            {'gate':gate,'status':'approved','evidence_reference':'test-only'}
            for gate in ('wallet_policy','tax_policy','lawful_catalog','shop_license_refund_correction')])
        receipt={'grant_key':'g','kind':'updates','license_id':'lic','tool_id':'tool',
            'issued_record_version':1,'ends_at':'2030-01-01T00:00:00+00:00'}
        order={'id':'order-correction','customer_id':'buyer','livemode':True,'verified_source':'provider_api',
            'payment_status':'partially_refunded','refund_verified_source':'stripe_charge_api',
            'amount_total_minor':1000,'refunded_minor':500,'invoice_id':'original',
            'issued_credit_note_ids':['credit'],'license_fulfilments':[receipt],
            'license_grants':[{'key':'g','kind':'updates','definition_id':'def'}]}
        await db.checkout_orders.insert_one(order.copy())
        await db.credit_notes.insert_one({'id':'credit','shop_order_id':order['id'],'invoice_id':'original',
            'customer_id':'buyer','status':'issued','tax_status':'approved','amount_total_minor':1000})
        await db.update_licenses.insert_one({'id':'lic','customer_id':'buyer','license_definition_id':'def',
            'tool_id':'tool','record_version':1,'ends_at':receipt['ends_at'],'purchase_reference':order['id'],
            'shop_order_id':order['id'],'status':'active','active_key':'key'})
        body=correction.LicenceCorrection(grant_key='g',reason='Reviewed full refund',activation_reference='Confirmed vendor correction')
        actor={'id':'operator','name':'Operator'}
        with pytest.raises(HTTPException) as error:
            await correction.correct_refunded_licence(order['id'],body,actor,{})
        assert error.value.detail['code']=='FULL_REFUND_REQUIRED'
        await db.checkout_orders.update_one({'id':order['id']},{'$set':{'payment_status':'refunded','refunded_minor':1000}})
        await db.update_licenses.update_one({'id':'lic'},{'$set':{'record_version':2}})
        with pytest.raises(HTTPException) as error:
            await correction.correct_refunded_licence(order['id'],body,actor,{})
        assert error.value.detail['code']=='LICENSE_CHANGED'
        await db.update_licenses.update_one({'id':'lic'},{'$set':{'record_version':1}})
        a,b=await asyncio.gather(correction.correct_refunded_licence(order['id'],body,actor,{}),
            correction.correct_refunded_licence(order['id'],body,actor,{}))
        assert a==b and a['status']=='cancelled'
        row=await db.update_licenses.find_one({'id':'lic'})
        assert row['status']=='cancelled' and 'active_key' not in row and row['record_version']==2
    run_api(check)


def test_purchase_order_partial_receipt_and_stock_are_atomic(run_api,monkeypatch):
    import shop_purchase_orders as purchases

    async def check(http,db,principal):
        monkeypatch.setattr(purchases,'db',db)
        principal['roles']=['super_admin']
        principal['_session']={'mfa_verified':True}
        await db.organizations.update_one({'id':'org1'},{'$set':{'supplier_profile':{
            'code':'supplier','status':'active','revision':1}}})
        await db.shop_supplier_products.insert_one({'id':'link-po','supplier_id':'org1',
            'product_id':'p1','variant_id':'v1','variant_key':'v1','supplier_sku':'V1',
            'supplier_sku_key':'v1','status':'active','revision':1,'minimum_order_quantity':1,
            'quoted_cost_minor':500,'cost_currency':'EUR','request_key':'po-fixture','request_hash':'test-hash',
            'created_at':'2026-12-05T00:00:00+00:00','updated_at':'2026-12-05T00:00:00+00:00'})
        body={'request_id':str(uuid4()),'supplier_revision':1,'location_id':'main',
            'lines':[{'supplier_product_id':'link-po','supplier_product_revision':1,'quantity':5}],
            'reason':'Approved procurement request'}
        url='/shop/management/suppliers/org1/purchase-orders'
        response=await http.post(url,json=body)
        assert response.status_code==200,response.text
        po=response.json()
        assert po['subtotal_minor']==2500 and po['status']=='draft'
        replay=await http.post(url,json=body)
        assert replay.json()['id']==po['id']
        decision=url+'/'+po['id']+'/decision'
        submitted=await http.post(decision,json={'revision':1,'decision':'submit','reason':'Submit for review'})
        assert submitted.status_code==200,submitted.text
        denied=await http.post(decision,json={'revision':2,'decision':'approve','reason':'Independent review'})
        assert denied.status_code==403,denied.text
        principal['id']='other-approver'
        approved=await http.post(decision,json={'revision':2,'decision':'approve','reason':'Independent review'})
        assert approved.status_code==200,approved.text
        principal['id']='receiver'
        receipt={'product_id':'p1','variant_id':'v1','location_id':'main','quantity':3,'revision':0,
            'reason':'First delivery received','purchase_order_id':po['id'],'purchase_order_revision':3,
            'purchase_line_id':'link-po'}
        receive='/shop/management/inventory/receipts'
        headers={'Idempotency-Key':'receipt-po-first'}
        first=await http.post(receive,json=receipt,headers=headers)
        assert first.status_code==200,first.text
        duplicate=await http.post(receive,json=receipt,headers=headers)
        assert duplicate.json()['id']==first.json()['id']
        stored=await db.shop_purchase_orders.find_one({'id':po['id']})
        assert stored['status']=='partially_received' and stored['lines'][0]['received_quantity']==3
        bad=await http.post(receive,json={**receipt,'quantity':3,'revision':1,'purchase_order_revision':4},
            headers={'Idempotency-Key':'receipt-po-over'})
        assert bad.status_code==409,bad.text
        stock=await db.inventory_accounts.find_one({'stock_key':inventory.stock_key('p1','v1'),'location_id':'main'})
        assert stock['on_hand']==3
        stale=await http.post(receive,json={**receipt,'quantity':2,'revision':0,'purchase_order_revision':4},
            headers={'Idempotency-Key':'receipt-po-stale'})
        assert stale.status_code==409,stale.text
        assert (await db.shop_purchase_orders.find_one({'id':po['id']}))['lines'][0]['received_quantity']==3
        last=await http.post(receive,json={**receipt,'quantity':2,'revision':1,'purchase_order_revision':4},
            headers={'Idempotency-Key':'receipt-po-last'})
        assert last.status_code==200,last.text
        stored=await db.shop_purchase_orders.find_one({'id':po['id']})
        assert stored['status']=='received' and stored['lines'][0]['received_quantity']==5
        assert await db.inventory_receipts.count_documents({})==2
        assert await db.inventory_movements.count_documents({})==2
        principal['roles']=['warehouse']
        principal['grants']=['shop.suppliers.view']
        directory=await http.get(url)
        assert directory.status_code==200,directory.text
        public=directory.json()['items'][0]
        assert 'subtotal_minor' not in public and 'unit_cost_minor' not in public['lines'][0]

    run_api(check)


def test_supplier_invoice_matches_received_quantity_and_payment_evidence(run_api,monkeypatch):
    import shop_supplier_invoices as bills
    async def check(http,db,principal):
        monkeypatch.setattr(bills,'db',db)
        principal['roles']=['super_admin']
        principal['grants']=['shop.suppliers.view','shop.cost.view','finance.read','finance.write','finance.approve']
        principal['_session']={'mfa_verified':True}
        await db.organizations.update_one({'id':'org1'},{'$set':{'supplier_profile':{'code':'supplier','status':'active','revision':1}}})
        await db.shop_purchase_orders.insert_one({'id':'po-bill','supplier_id':'org1','supplier_name':'Supplier',
            'purchase_no':'PO-TEST','currency':'EUR','revision':1,'status':'partially_received',
            'lines':[{'id':'line','product_id':'p1','variant_id':'v1','product_name':'Tool','unit_cost_minor':1000,
                'currency':'EUR','ordered_quantity':5,'received_quantity':2}]})
        await db.launch_approvals.insert_many([
            {'gate':gate,'status':'approved','evidence_reference':'test-only'}
            for gate in ('shop_supplier_invoice_review','shop_supplier_payment_review')])
        url='/shop/management/suppliers/org1/invoices'
        body={'request_id':str(uuid4()),'purchase_order_id':'po-bill','purchase_revision':1,
            'supplier_invoice_no':'BILL-1','invoice_date':'2026-01-01','due_date':'2026-02-01',
            'lines':[{'purchase_line_id':'line','quantity':2,'tax_minor':380}],
            'freight_minor':100,'freight_tax_minor':19,'gross_minor':2499,'evidence_reference':'Test invoice evidence'}
        bad=await http.post(url,json={**body,'gross_minor':2500})
        assert bad.status_code==409,bad.text
        assert (await db.shop_purchase_orders.find_one({'id':'po-bill'}))['revision']==1
        response=await http.post(url,json=body)
        assert response.status_code==200,response.text
        bill=response.json()
        assert (await http.post(url,json=body)).json()['id']==bill['id']
        excess=await http.post(url,json={**body,'request_id':str(uuid4()),'supplier_invoice_no':'BILL-2','purchase_revision':2})
        assert excess.status_code==409,excess.text
        decision=url+'/'+bill['id']+'/decision'
        approve={'revision':1,'decision':'approve','reason':'Reviewed invoice evidence'}
        assert (await http.post(decision,json=approve)).status_code==403
        principal['id']='independent-approver'
        reviewed=await http.post(decision,json=approve)
        assert reviewed.status_code==200,reviewed.text
        expense=await db.expenses.find_one({'shop_supplier_invoice_id':bill['id']})
        assert expense['status']=='draft' and expense['amount_minor']==2499
        principal['id']='payment-recorder'
        path=url+'/'+bill['id']+'/payments'
        payment={'request_id':str(uuid4()),'revision':2,'amount_minor':1000,'payment_date':'2026-01-15',
            'payment_reference':'BANK-TEST-1','evidence_reference':'Bank statement evidence'}
        result=await http.post(path,json=payment)
        assert result.status_code==200,result.text
        evidence=result.json()
        assert (await http.post(path,json=payment)).json()['id']==evidence['id']
        assert (await db.shop_supplier_invoices.find_one({'id':bill['id']}))['paid_minor']==0
        confirm=path+'/'+evidence['id']+'/decision'
        command={'revision':1,'decision':'confirm','reason':'Verified bank evidence'}
        assert (await http.post(confirm,json=command)).status_code==403
        principal['id']='independent-approver'
        confirmed=await http.post(confirm,json=command)
        assert confirmed.status_code==200,confirmed.text
        listing=await http.get(url)
        assert listing.json()['balances'][0]['outstanding_minor']==1499
        assert await db.expenses.count_documents({'shop_supplier_invoice_id':bill['id']})==1
        assert await db.inventory_movements.count_documents({})==0
    run_api(check)


def test_pos_cash_sale_stock_receipt_and_shift_commit_together(run_api,monkeypatch):
    import pos_cash_sale as pos
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=1),principal)
        assert quote['amount_total_minor']==2380
        body=pos.CashFinalize(revision=1,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=2380,tendered_minor=3000)
        await db.inventory_accounts.update_one({'id':'stock'},{'$set':{'reserved':2}})
        with pytest.raises(HTTPException):
            await pos.finalize_cash('cart',body,principal)
        assert await db.pos_transactions.count_documents({})==0
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_sales_minor']==0
        await db.inventory_accounts.update_one({'id':'stock'},{'$set':{'reserved':1}})
        first,second=await asyncio.gather(pos.finalize_cash('cart',body,principal),pos.finalize_cash('cart',body,principal))
        assert first==second and first['change_minor']==620
        assert first['receipt_no']==f'POS-{year}-000001'
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==1 and stock['reserved']==1
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_sales_minor']==2380
        assert await db.pos_transactions.count_documents({})==1
        assert await db.pos_receipts.count_documents({})==1
        assert await db.inventory_movements.count_documents({})==1
        assert (await db.pos_carts.find_one({'id':'cart'}))['status']=='finalized'
    run_api(check)


def test_pos_cash_tax_uses_integer_line_rounding():
    from pos_cash_sale import line_tax
    assert line_tax(2,1000,1900,False)==(2000,380,2380)
    assert line_tax(1,1190,1900,True)==(1000,190,1190)
    assert line_tax(1,100,0,False)==(100,0,100)
    with pytest.raises(HTTPException):
        line_tax(1,100,True,False)


@pytest.mark.parametrize('with_coupon',[False,True])
def test_pos_card_reserves_then_settles_only_captured_payment(run_api,monkeypatch,with_coupon):
    import pos_cash_sale as pos
    import pos_card_sale as card
    import shop_promotions as promotions
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(card,'db',db)
        monkeypatch.setattr(promotions,'db',db)
        monkeypatch.setattr(promotions,'client',db.client)
        monkeypatch.setenv('REVOLUT_PARITY_LIVE_APPROVED','1')
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES|{'pos_revolut_checkout'}:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main','payment_provider':'revolut',
            'revolut_terminal_id':'device','revolut_location_id':'location'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        total=2142 if with_coupon else 2380
        if with_coupon:
            await db.launch_approvals.insert_one({'gate':'pos_coupon_checkout','status':'approved',
                'evidence_reference':'test-only','discount_tax_basis':'before_tax_calculation'})
            await db.shop_promotions.insert_one({'id':'promo','name':'Test discount','code':'TEST10','status':'active',
                'currency':'EUR','scope':'all','discount_type':'fixed','value':200,'minimum_order_minor':0,
                'starts_at':'2000-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00',
                'total_usage_limit':1,'usage_revision':0,'combinable':False})
            await db.pos_carts.update_one({'id':'cart'},{'$set':{'coupon_code':'TEST10'}})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=1),principal)
        assert quote['amount_total_minor']==total
        body=card.CardStart(revision=1,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=total)
        calls=[]
        state={'captured':False,'wrong_order':False}
        class Provider:
            def is_live(self):return True
            async def create_pos_merchant_order(self,sale,location):
                calls.append('order')
                assert sale['tax_status']=='approved' and location=='location'
                return {'order_id':'merchant','livemode':True}
            async def push_pos_payment(self,order,terminal,amount):
                calls.append('intent')
                return {'id':'intent','order_id':order,'terminal_id':terminal,'amount_minor':amount}
            async def pos_intent_status(self,ref):
                return {'id':ref,'state':'completed','order_id':'merchant','terminal_id':'device',
                    'amount_minor':total,'currency':'EUR','payment_id':'payment'}
            async def retrieve(self,ref):
                saved=await db.pos_transactions.find_one({'cart_id':'cart'})
                return {'id':ref,'livemode':True,'provider_type':'payment','currency':'eur','amount_total':total,
                    'metadata':{'rteq_pos_sale_id':saved['id']},'provider_state':'completed' if state['captured'] else 'authorised'}
            async def pos_payment_status(self,ref,amount,currency):
                return {'payment_id':ref,'verified':state['captured'],'order_id':'wrong' if state['wrong_order'] else 'merchant'}
        monkeypatch.setattr(card,'gateway',lambda _:Provider())
        started=await card.start_card('cart',body,principal)
        if with_coupon:
            claim=await db.shop_promotion_claims.find_one({'order_id':started['id']})
            assert claim['status']=='reserved' and claim['channel']=='pos' and 'expires_at' not in claim
            await db.shop_promotion_claims.update_one({'order_id':started['id']},{'$set':{'expires_at':'2000-01-01T00:00:00+00:00'}})
            await promotions.release_expired_claims()
            assert (await db.shop_promotion_claims.find_one({'order_id':started['id']}))['status']=='reserved'
        assert started['status']=='pending_provider_payment'
        assert (await card.start_card('cart',body,principal))['id']==started['id']
        assert calls==['order','intent']
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==3 and stock['reserved']==3
        assert (await card.check_card(started['id'],principal))['payment_status']=='pending'
        assert await db.pos_receipts.count_documents({})==0
        state.update(captured=True,wrong_order=True)
        assert (await card.check_card(started['id'],principal))['payment_status']=='pending'
        state['wrong_order']=False
        first,second=await asyncio.gather(card.check_card(started['id'],principal),card.check_card(started['id'],principal))
        assert first==second and first['payment_status']=='paid'
        assert (await db.pos_receipts.find_one({'id':first['receipt_id']}))['receipt_no']==f'POS-{year}-000001'
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==1 and stock['reserved']==1
        shift=await db.pos_shifts.find_one({'id':'shift'})
        assert shift['cash_sales_minor']==0 and shift['card_sales_minor']==total
        assert await db.pos_receipts.count_documents({})==1
        assert await db.inventory_movements.count_documents({})==1
        if with_coupon:
            assert (await db.shop_promotion_claims.find_one({'order_id':started['id']}))['status']=='redeemed'
            assert await db.shop_promotion_claims.count_documents({})==1
    run_api(check)


@pytest.mark.parametrize('with_coupon',[False,True])
def test_pos_card_cancellation_releases_only_confirmed_unpaid_stock(run_api,monkeypatch,with_coupon):
    import pos_cash_sale as pos
    import pos_card_sale as card
    import shop_promotions as promotions
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(card,'db',db)
        monkeypatch.setattr(promotions,'db',db)
        monkeypatch.setattr(promotions,'client',db.client)
        monkeypatch.setenv('REVOLUT_PARITY_LIVE_APPROVED','1')
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES|{'pos_revolut_checkout'}:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main','payment_provider':'revolut',
            'revolut_terminal_id':'device','revolut_location_id':'location'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        total=2142 if with_coupon else 2380
        if with_coupon:
            await db.launch_approvals.insert_one({'gate':'pos_coupon_checkout','status':'approved',
                'evidence_reference':'test-only','discount_tax_basis':'before_tax_calculation'})
            await db.shop_promotions.insert_one({'id':'promo','name':'Test discount','code':'TEST10','status':'active',
                'currency':'EUR','scope':'all','discount_type':'fixed','value':200,'minimum_order_minor':0,
                'starts_at':'2000-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00',
                'total_usage_limit':1,'usage_revision':0,'combinable':False})
            await db.pos_carts.update_one({'id':'cart'},{'$set':{'coupon_code':'TEST10'}})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=1),principal)
        assert quote['amount_total_minor']==total
        body=card.CardStart(revision=1,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=total)
        calls=[]
        state={'intent':'pending','order':'pending','uncertain':True}
        class Provider:
            def is_live(self):return True
            async def create_pos_merchant_order(self,sale,location):
                calls.append('order')
                return {'order_id':'merchant','livemode':True}
            async def push_pos_payment(self,order,terminal,amount):
                calls.append('intent')
                return {'id':'intent','order_id':order,'terminal_id':terminal,'amount_minor':amount}
            async def pos_intent_status(self,ref):
                return {'id':ref,'state':state['intent'],'order_id':'merchant','terminal_id':'device',
                    'amount_minor':total,'currency':'EUR','payment_id':'payment'}
            async def retrieve(self,ref):
                saved=await db.pos_transactions.find_one({'cart_id':'cart'})
                return {'id':ref,'livemode':True,'provider_type':'payment','currency':'eur','amount_total':total,
                    'metadata':{'rteq_pos_sale_id':saved['id']},'provider_state':state['order']}
            async def cancel_pos_intent(self,ref):
                calls.append('cancel-intent')
                state['intent']='cancelled'
                if state['uncertain']:raise RuntimeError('Lost cancellation response')
                return {'id':ref,'state':'cancelled'}
            async def expire(self,ref):
                calls.append('cancel-order')
                state['order']='cancelled'
                return await self.retrieve(ref)
        monkeypatch.setattr(card,'gateway',lambda _:Provider())
        started=await card.start_card('cart',body,principal)
        if with_coupon:
            claim=await db.shop_promotion_claims.find_one({'order_id':started['id']})
            assert claim['status']=='reserved' and claim['channel']=='pos' and 'expires_at' not in claim
            await db.shop_promotion_claims.update_one({'order_id':started['id']},{'$set':{'expires_at':'2000-01-01T00:00:00+00:00'}})
            await promotions.release_expired_claims()
            assert (await db.shop_promotion_claims.find_one({'order_id':started['id']}))['status']=='reserved'
        command=card.CardCancel(reason='Customer cancelled payment')
        state['order']='authorised'
        with pytest.raises(HTTPException):
            await card.cancel_card(started['id'],command,principal)
        assert calls==['order','intent']
        state['order']='pending'
        with pytest.raises(RuntimeError):
            await card.cancel_card(started['id'],command,principal)
        assert (await db.inventory_accounts.find_one({'id':'stock'}))['reserved']==3
        assert (await db.pos_transactions.find_one({'id':started['id']}))['provider_phase']=='cancelling'
        with pytest.raises(HTTPException):
            await card.cancel_card(started['id'],command,principal)
        assert calls==['order','intent','cancel-intent']
        state['order']='cancelled'
        a,b=await asyncio.gather(card.cancel_card(started['id'],command,principal),
            card.cancel_card(started['id'],command,principal))
        assert a==b and a['status']=='cancelled'
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==3 and stock['reserved']==1
        assert (await db.pos_carts.find_one({'id':'cart'}))['status']=='abandoned'
        assert await db.pos_receipts.count_documents({})==0
        assert await db.inventory_movements.count_documents({})==0
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_sales_minor']==0
        if with_coupon:
            assert (await db.shop_promotion_claims.find_one({'order_id':started['id']}))['status']=='released'
            assert await db.shop_promotion_claims.count_documents({})==1
    run_api(check)


def test_pos_customer_scope_and_approved_price_are_revalidated_at_settlement(run_api,monkeypatch):
    import pos_cash_sale as pos
    import pos_customer as customers
    import shop_pricing as pricing
    import pos as workspace
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(customers,'db',db)
        monkeypatch.setattr(pricing,'db',db)
        monkeypatch.setattr(workspace,'db',db)
        principal['roles']=['super_admin']
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        await db.customers.insert_many([
            {'id':'buyer','name':'Test Customer','customer_type':'individual','country_code':'CY','status':'active','private_notes':'private'},
            {'id':'other','name':'Test Other','customer_type':'individual','country_code':'CY','status':'active'},
            {'id':'pending','name':'Test Pending','status':'active','onboarding_state':'pending'}])
        await db.sales_opportunities.insert_one({'owner_user_id':'rep','customer_id':'buyer'})
        scoped={'id':'rep','roles':['sales_rep']}
        found=await customers.search_customers(scoped,'Test')
        assert [x['id'] for x in found]==['buyer'] and 'private_notes' not in found[0]
        with pytest.raises(HTTPException):
            await customers.customer_context(scoped,'other')
        await db.shop_settings.insert_one({'id':'shop','currency':'EUR','price_precedence':['customer','dealer','tier','quantity','promotion']})
        await db.price_rules.insert_one({'id':'buyer-price','scope':'customer','target_id':'buyer','product_id':'p1',
            'minimum_quantity':1,'currency':'EUR','unit_price_minor':800,'status':'active','approved_by':'manager',
            'starts_at':'2000-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00'})
        selected=await workspace.set_cart_customer('cart',workspace.CartCustomer(revision=1,customer_id='buyer'),principal)
        assert selected['lines'][0]['unit_price_minor']==800 and selected['lines'][0]['price_rule_id']=='buyer-price'
        with pytest.raises(HTTPException) as error:
            await pos.cash_quote('cart',pos.CashQuote(revision=2),principal)
        assert error.value.detail['code']=='POS_CUSTOMER_CHECKOUT_GATED'
        await db.launch_approvals.insert_one({'gate':'pos_customer_checkout','status':'approved',
            'evidence_reference':'test-only','receipt_allowed_customer_types':['individual']})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=2),principal)
        assert quote['amount_total_minor']==1904
        command=pos.CashFinalize(revision=2,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=1904,tendered_minor=2000)
        await db.price_rules.update_one({'id':'buyer-price'},{'$set':{'unit_price_minor':900}})
        with pytest.raises(HTTPException) as error:
            await pos.finalize_cash('cart',command,principal)
        assert error.value.detail['code']=='POS_PRICE_CHANGED'
        assert await db.pos_transactions.count_documents({})==0
        await db.price_rules.update_one({'id':'buyer-price'},{'$set':{'unit_price_minor':800}})
        receipt=await pos.finalize_cash('cart',command,principal)
        assert receipt['customer_id']=='buyer' and receipt['customer_snapshot']['name']=='Test Customer'
        assert receipt['amount_total_minor']==1904 and receipt['change_minor']==96
        sale=await db.pos_transactions.find_one({'cart_id':'cart'})
        assert sale['customer_id']=='buyer' and sale['lines'][0]['price_rule_id']=='buyer-price'
    run_api(check)


def test_pos_coupon_redemption_shares_online_limit_and_rolls_back_with_stock(run_api,monkeypatch):
    import pos_cash_sale as pos
    import shop_promotions as promotions
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(promotions,'db',db)
        monkeypatch.setattr(promotions,'client',db.client)
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        await db.launch_approvals.insert_one({'gate':'pos_coupon_checkout','status':'approved',
            'evidence_reference':'test-only','discount_tax_basis':'before_tax_calculation'})
        await db.shop_promotions.insert_one({'id':'promo','name':'Test discount','code':'TEST10','status':'active',
            'currency':'EUR','scope':'all','discount_type':'percentage','value':1000,'minimum_order_minor':0,
            'starts_at':'2000-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00',
            'total_usage_limit':1,'usage_revision':0,'combinable':False})
        await db.pos_carts.update_one({'id':'cart'},{'$set':{'coupon_code':'TEST10'}})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=1),principal)
        assert quote['amount_total_minor']==2142 and quote['discount_minor']==200 and quote['tax_minor']==342
        body=pos.CashFinalize(revision=1,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=2142,tendered_minor=3000)
        await db.inventory_accounts.update_one({'id':'stock'},{'$set':{'reserved':2}})
        with pytest.raises(HTTPException):
            await pos.finalize_cash('cart',body,principal)
        assert await db.pos_transactions.count_documents({})==0
        assert await db.shop_promotion_claims.count_documents({})==0
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_sales_minor']==0
        await db.inventory_accounts.update_one({'id':'stock'},{'$set':{'reserved':1}})
        first,second=await asyncio.gather(pos.finalize_cash('cart',body,principal),pos.finalize_cash('cart',body,principal))
        assert first==second and first['change_minor']==858
        assert first['receipt_no']==f'POS-{year}-000001'
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==1 and stock['reserved']==1
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_sales_minor']==2142
        assert await db.pos_transactions.count_documents({})==1
        assert await db.pos_receipts.count_documents({})==1
        assert await db.inventory_movements.count_documents({})==1
        assert (await db.pos_carts.find_one({'id':'cart'}))['status']=='finalized'
        claim=await db.shop_promotion_claims.find_one({'channel':'pos'})
        assert claim['status']=='redeemed' and 'expires_at' not in claim
        assert await db.shop_promotion_claims.count_documents({})==1
        with pytest.raises(HTTPException):
            await promotions.reserve_coupon('promo','another-customer','online-order')
    run_api(check)


def test_pos_manual_discount_requires_independent_approval_and_exact_revision(run_api,monkeypatch):
    import pos_cash_sale as pos
    import pos_manual_discount as discounts
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(discounts,'db',db)
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        await db.launch_approvals.insert_one({'gate':'pos_manual_discount','status':'approved',
            'evidence_reference':'test-only','discount_tax_basis':'before_tax_calculation',
            'maximum_discount_basis_points':2000})
        request=discounts.ManualRequest(revision=1,kind='unit_override',line_id='line',
            value=900,reason='Approved customer accommodation')
        row=await discounts.request_discount('cart',request,principal)
        assert row['manual_discount']['discount_minor']==200
        with pytest.raises(HTTPException):
            await pos.cash_quote('cart',pos.CashQuote(revision=2),principal)
        command=discounts.ManualReview(revision=2,decision='approve',reason='Reviewed price reduction')
        with pytest.raises(HTTPException) as error:
            await discounts.review_discount('cart',command,principal)
        assert error.value.detail['code']=='SELF_APPROVAL'
        manager={'id':'manager','name':'Manager'}
        approved=await discounts.review_discount('cart',command,manager)
        assert approved['revision']==3
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=3),principal)
        assert quote['amount_total_minor']==2142 and quote['discount_minor']==200 and quote['tax_minor']==342
        await db.pos_carts.update_one({'id':'cart'},{'$inc':{'revision':1}})
        with pytest.raises(HTTPException) as error:
            await pos.cash_quote('cart',pos.CashQuote(revision=4),principal)
        assert error.value.detail['code']=='POS_DISCOUNT_APPROVAL_REQUIRED'
        removed=await discounts.remove_discount('cart',discounts.ManualRemove(revision=4),principal)
        assert removed['revision']==5
        with pytest.raises(HTTPException):
            await discounts.request_discount('cart',discounts.ManualRequest(revision=5,kind='percentage',
                value=2500,reason='Exceeds policy maximum'),principal)
        await discounts.request_discount('cart',discounts.ManualRequest(revision=5,kind='fixed',
            value=200,reason='Reviewed fixed discount'),principal)
        await discounts.review_discount('cart',discounts.ManualReview(revision=6,decision='approve',
            reason='Independent approval'),manager)
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=7),principal)
        body=pos.CashFinalize(revision=7,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=2142,tendered_minor=3000)
        first,second=await asyncio.gather(pos.finalize_cash('cart',body,principal),pos.finalize_cash('cart',body,principal))
        assert first==second and first['discount_source']=='manual' and first['discount_minor']==200
        assert first['change_minor']==858
        sale=await db.pos_transactions.find_one({'cart_id':'cart'})
        assert sale['manual_discount']['reviewed_by']=='manager'
        assert await db.pos_receipts.count_documents({})==1
        assert await db.shop_promotion_claims.count_documents({})==0
    run_api(check)


def test_pos_cash_return_partial_allocation_and_exact_once_restock(run_api,monkeypatch):
    import pos_cash_returns as returns

    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(returns,'db',db)
        for gate in ('wallet_policy','tax_policy','lawful_catalog','pos_cash_returns'):
            await db.launch_approvals.insert_one({'gate':gate,'status':'approved','evidence_reference':'test-only'})
        await db.pos_returns.create_index('request_key',unique=True)
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'opening_float_minor':5000,'cash_sales_minor':0})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':1,'reserved':1,'revision':1})
        await db.pos_transactions.insert_one({'id':'original','receipt_id':'receipt','status':'completed',
            'payment_status':'paid','payment_method':'cash','amount_total_minor':1001,
            'inventory_location_id':'main','customer_id':'buyer'})
        receipt={'id':'receipt','receipt_no':'POS-TEST','transaction_id':'original','terminal_id':'terminal',
            'currency':'EUR','payment_method':'cash','amount_total_minor':1001,
            'lines':[{'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':3,
                'subtotal_minor':841,'tax_minor':160,'total_minor':1001}]}
        await db.pos_receipts.insert_one(receipt.copy())
        def request(quantity,disposition='restock'):
            return returns.CashReturnRequest(request_id=uuid4(),shift_id='shift',reason='Customer return',
                lines=[{'line_id':'line','quantity':quantity,'disposition':disposition,'condition_note':'Inspected condition'}])
        first=await returns.request_cash_return('receipt',request(1),principal)
        assert first['amount_total_minor']==333
        with pytest.raises(HTTPException):
            await returns.request_cash_return('receipt',request(1),principal)
        review=returns.CashReturnReview(revision=1,decision='approve',reason='Reviewed returned product')
        with pytest.raises(HTTPException):
            await returns.review_cash_return(first['id'],review,principal)
        manager={'id':'independent-manager','name':'Manager'}
        await returns.review_cash_return(first['id'],review,manager)
        with pytest.raises(HTTPException):
            await returns.confirm_cash_return(first['id'],returns.CashReturnConfirm(revision=2,confirmed_cash_minor=334),principal)
        body=returns.CashReturnConfirm(revision=2,confirmed_cash_minor=333)
        a,b=await asyncio.gather(returns.confirm_cash_return(first['id'],body,principal),
            returns.confirm_cash_return(first['id'],body,principal))
        assert a==b and a['status']=='completed'
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==2 and stock['reserved']==1
        with pytest.raises(HTTPException):
            await returns.request_cash_return('receipt',request(3),principal)
        last=await returns.request_cash_return('receipt',request(2,'do_not_restock'),principal)
        assert last['amount_total_minor']==668
        await returns.review_cash_return(last['id'],review,manager)
        await returns.confirm_cash_return(last['id'],returns.CashReturnConfirm(revision=2,confirmed_cash_minor=668),principal)
        assert (await db.pos_transactions.find_one({'id':'original'}))['refunded_minor']==1001
        assert (await db.pos_shifts.find_one({'id':'shift'}))['cash_refunds_minor']==1001
        assert (await db.inventory_accounts.find_one({'id':'stock'}))['on_hand']==2
        assert await db.inventory_movements.count_documents({})==1
        assert await db.pos_receipts.count_documents({})==1
        assert await db.credit_notes.count_documents({})==0
        with pytest.raises(HTTPException):
            await returns.request_cash_return('receipt',request(1),principal)
    run_api(check)


@pytest.mark.parametrize('provider_id',['stripe','revolut'])
def test_pos_card_refund_routes_to_original_provider_and_reconciles_closed_shift(run_api,monkeypatch,provider_id):
    import pos_cash_returns as returns
    import pos_card_returns as card
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(returns,'db',db)
        monkeypatch.setattr(card,'db',db)
        for gate in ('wallet_policy','tax_policy','lawful_catalog','pos_card_returns'):
            await db.launch_approvals.insert_one({'gate':gate,'status':'approved','evidence_reference':'test-only'})
        await db.pos_returns.create_index('request_key',unique=True)
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'opening_float_minor':5000,'cash_sales_minor':0,'card_sales_minor':1001})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':1,'reserved':1,'revision':1})
        await db.payment_settings.insert_one({'id':'gateways','active_provider':'revolut' if provider_id=='stripe' else 'stripe'})
        await db.pos_transactions.insert_one({'id':'original','receipt_id':'receipt','status':'completed',
            'payment_status':'paid','payment_method':'card','provider':provider_id,
            'provider_order_id':'order','provider_intent_id':'pi_original','provider_payment_id':'payment',
            'amount_total_minor':1001,'inventory_location_id':'main','customer_id':'buyer'})
        await db.pos_receipts.insert_one({'id':'receipt','receipt_no':'POS-TEST','transaction_id':'original',
            'terminal_id':'terminal','currency':'EUR','payment_method':'card','provider':provider_id,'amount_total_minor':1001,
            'lines':[{'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':3,
                'subtotal_minor':841,'tax_minor':160,'total_minor':1001}]})
        state={'amount':0,'request':None,'complete':False,'mismatch':False,'calls':0}
        class Provider:
            def is_live(self):return True
            async def retrieve(self,ref):
                if ref=='order':
                    return {'id':ref,'provider_type':'payment','currency':'eur','livemode':True,'amount_total':1001,
                        'metadata':{'rteq_pos_sale_id':'original'},'provider_state':'completed','refunded_amount':state['amount']}
                return {'id':ref,'provider_type':'refund','currency':'eur','livemode':True,'amount_total':333,
                    'related_order_id':'wrong' if state['mismatch'] else 'order',
                    'metadata':{'rteq_refund_id':state['request']},'provider_state':'completed' if state['complete'] else 'processing'}
            async def pos_payment_status(self,ref,amount,currency):
                return {'verified':True,'payment_id':ref,'order_id':'order'}
            async def retrieve_pos_payment_intent(self,ref):
                return {'id':ref,'status':'succeeded','livemode':True,'currency':'eur','amount_received':1001,
                    'latest_charge':'payment','metadata':{'rteq_pos_sale_id':'original'}}
            async def retrieve_payment_charge(self,ref):
                return {'id':'payment','payment_intent':ref,'livemode':True,'paid':True,'status':'succeeded',
                    'currency':'eur','amount':1001,'amount_refunded':state['amount'],'refunds_pending':False}
            async def refund_order(self,ref,amount,currency,request_id):
                assert provider_id=='revolut' and ref=='order' and amount==333
                state.update(request=request_id,calls=state['calls']+1)
                return {'provider_refund_id':'refund'}
            async def refund_pos_payment(self,ref,amount,currency,request_id):
                assert provider_id=='stripe' and ref=='pi_original' and amount==333
                state.update(request=request_id,calls=state['calls']+1)
                return {'provider_refund_id':'refund'}
            async def retrieve_refund(self,ref):
                return {'id':ref,'currency':'eur','amount':333,'charge':'payment',
                    'payment_intent':'wrong' if state['mismatch'] else 'pi_original',
                    'metadata':{'rteq_refund_id':state['request']},'status':'succeeded' if state['complete'] else 'pending'}
        def gateway_for(id):
            assert id==provider_id
            return Provider()
        monkeypatch.setattr(card,'gateway',gateway_for)
        request=returns.CashReturnRequest(request_id=uuid4(),shift_id='shift',reason='Customer card return',
            lines=[{'line_id':'line','quantity':1,'disposition':'restock','condition_note':'Inspected condition'}])
        row=await returns.request_cash_return('receipt',request,principal,method='card')
        assert row['provider']==provider_id and row['amount_total_minor']==333
        manager={'id':'independent-manager','name':'Manager'}
        approved=await returns.review_cash_return(row['id'],returns.CashReturnReview(revision=1,decision='approve',
            reason='Independent return approval'),manager)
        command=card.CardRefundCommand(revision=approved['revision'])
        submitted=await card.execute_card_refund(row['id'],command,manager)
        assert submitted['status']=='processing'
        assert (await card.execute_card_refund(row['id'],command,manager))['id']==row['id']
        assert state['calls']==1
        pending=await card.verify_card_refund(row['id'],card.CardRefundVerify(revision=submitted['revision']),manager)
        assert pending['status']=='processing'
        assert (await db.inventory_accounts.find_one({'id':'stock'}))['on_hand']==1
        await db.pos_shifts.update_one({'id':'shift'},{'$set':{'status':'closed'}})
        state.update(complete=True,amount=333,mismatch=True)
        command=card.CardRefundVerify(revision=pending['revision'])
        with pytest.raises(HTTPException):
            await card.verify_card_refund(row['id'],command,manager)
        state['mismatch']=False
        first,second=await asyncio.gather(card.verify_card_refund(row['id'],command,manager),
            card.verify_card_refund(row['id'],command,manager))
        assert first['status']==second['status']=='completed'
        assert (await db.pos_transactions.find_one({'id':'original'}))['refunded_minor']==333
        shift=await db.pos_shifts.find_one({'id':'shift'})
        assert shift['card_refunds_minor']==333 and shift.get('cash_refunds_minor',0)==0
        assert (await db.inventory_accounts.find_one({'id':'stock'}))['on_hand']==2
        assert await db.inventory_movements.count_documents({})==1
        assert await db.pos_receipts.count_documents({})==1
    run_api(check)


@pytest.mark.parametrize('cancel',[False,True])
def test_stripe_terminal_reservation_and_verified_settlement(run_api,monkeypatch,cancel):
    with_coupon=False
    import pos_cash_sale as pos
    import pos_card_sale as card
    import pos_stripe_terminal as terminal
    import shop_promotions as promotions
    from datetime import datetime
    from zoneinfo import ZoneInfo
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(pos,'db',db)
        monkeypatch.setattr(card,'db',db)
        monkeypatch.setattr(terminal,'db',db)
        monkeypatch.setattr(promotions,'db',db)
        monkeypatch.setattr(promotions,'client',db.client)
        monkeypatch.setenv('REVOLUT_PARITY_LIVE_APPROVED','1')
        await db.pos_transactions.create_index('cart_id',unique=True)
        await db.pos_receipts.create_index('transaction_id',unique=True)
        for gate in pos.CASH_GATES|{'pos_stripe_terminal_checkout','pos_stripe_native_acceptance'}:
            row={'gate':gate,'status':'approved','evidence_reference':'test-only'}
            if gate=='pos_cyprus_vat':
                row.update(pos_tax_rules={'standard':{'rate_basis_points':1900,
                    'price_includes_tax':False,'treatment':'Test VAT'}},
                    rounding='line_half_up',effective_from='2000-01-01',effective_until='2099-12-31')
            if gate=='pos_receipt_archive':
                row['issuer_snapshot']={'legal_name':'Test Issuer','address':'Test Address','vat_number':'TEST','country_code':'CY'}
            await db.launch_approvals.insert_one(row)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        await db.invoice_sequences.insert_one({'series_id':f'POS-{year}','year':year,'status':'active',
            'prefix':'POS','number_width':6,'next_sequence':1})
        await db.products.update_one({'id':'p1'},{'$set':{'status':'published','purchase_mode':'purchase',
            'price_minor':1000,'currency':'EUR','tax_category_id':'standard','price_includes_tax':False,
            'publication':{'purchase_mode':'purchase','stock_tracking':True,'price_minor':1000}}})
        await db.inventory_accounts.insert_one({'id':'stock','stock_key':'p1:base','location_id':'main',
            'product_id':'p1','variant_id':None,'on_hand':3,'reserved':1,'revision':1})
        await db.pos_terminals.insert_one({'id':'terminal','name':'Counter','status':'active','inventory_location_id':'main','payment_provider':'stripe','stripe_location_id':'tml_test'})
        await db.pos_shifts.insert_one({'id':'shift','terminal_id':'terminal','cashier_user_id':principal['id'],
            'status':'open','revision':1,'cash_sales_minor':0})
        line={'id':'line','product_id':'p1','variant_id':None,'name':'Tool','quantity':2,
            'unit_price_minor':1000,'price_source':'retail','price_rule_id':None,'discount_minor':0,
            'price_includes_tax':False,'tax_category_id':'standard'}
        await db.pos_carts.insert_one({'id':'cart','terminal_id':'terminal','shift_id':'shift',
            'cashier_user_id':principal['id'],'status':'draft','revision':1,'currency':'EUR','lines':[line]})
        total=2142 if with_coupon else 2380
        if with_coupon:
            await db.launch_approvals.insert_one({'gate':'pos_coupon_checkout','status':'approved',
                'evidence_reference':'test-only','discount_tax_basis':'before_tax_calculation'})
            await db.shop_promotions.insert_one({'id':'promo','name':'Test discount','code':'TEST10','status':'active',
                'currency':'EUR','scope':'all','discount_type':'fixed','value':200,'minimum_order_minor':0,
                'starts_at':'2000-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00',
                'total_usage_limit':1,'usage_revision':0,'combinable':False})
            await db.pos_carts.update_one({'id':'cart'},{'$set':{'coupon_code':'TEST10'}})
        quote=await pos.cash_quote('cart',pos.CashQuote(revision=1),principal)
        assert quote['amount_total_minor']==total
        body=card.CardStart(revision=1,request_id=uuid4(),quote_fingerprint=quote['quote_fingerprint'],
            expected_total_minor=total)
        state={'status':'requires_payment_method','charge_type':'card_present','calls':0}
        class Provider:
            def is_live(self):return True
            async def create_pos_payment_intent(self,sale):
                state['calls']+=1
                return await self.retrieve_pos_payment_intent('pi_test')
            async def retrieve_pos_payment_intent(self,ref):
                saved=await db.pos_transactions.find_one({'cart_id':'cart'})
                return {'id':ref,'livemode':True,'amount':total,'currency':'eur','status':state['status'],
                    'payment_method_types':['card_present'],'metadata':{'rteq_pos_sale_id':saved['id'],
                    'rteq_pos_location_id':'tml_test'},'amount_received':total if state['status']=='succeeded' else 0,
                    'latest_charge':'ch_test','client_secret':'test-secret'}
            async def pos_connection_token(self,location):
                assert location=='tml_test'
                return 'test-connection'
            async def retrieve_payment_charge(self,ref):
                return {'id':'ch_test','payment_intent':ref,'livemode':True,'currency':'eur','amount':total,
                    'paid':True,'captured':True,'status':'succeeded','amount_refunded':0,'refunds_pending':False,
                    'payment_method_details':{'type':state['charge_type']}}
            async def cancel_pos_payment_intent(self,ref,request_id):
                state['status']='canceled'
                return await self.retrieve_pos_payment_intent(ref)
        monkeypatch.setattr(terminal,'gateway',lambda _:Provider())
        started=await terminal.start_stripe_sale('cart',body,principal)
        assert started['provider']=='stripe' and started['provider_intent_id']=='pi_test'
        assert (await terminal.start_stripe_sale('cart',body,principal))['id']==started['id']
        assert state['calls']==1 and 'client_secret' not in started
        stock=await db.inventory_accounts.find_one({'id':'stock'})
        assert stock['on_hand']==3 and stock['reserved']==3
        credentials=await terminal.mobile_collection(started['id'],principal)
        assert credentials['payment_intent_client_secret']=='test-secret'
        with pytest.raises(HTTPException):
            await terminal.mobile_collection(started['id'],{'id':'other-cashier'})
        assert 'test-secret' not in str(await db.pos_transactions.find_one({'id':started['id']}))
        if cancel:
            result=await card.cancel_card(started['id'],card.CardCancel(reason='Customer cancelled payment'),principal)
            assert result['status']=='cancelled'
            assert (await db.inventory_accounts.find_one({'id':'stock'}))['reserved']==1
            assert await db.pos_receipts.count_documents({})==0
        else:
            assert (await card.check_card(started['id'],principal))['payment_status']=='pending'
            state.update(status='succeeded',charge_type='card')
            with pytest.raises(HTTPException):
                await card.check_card(started['id'],principal)
            state['charge_type']='card_present'
            first,second=await asyncio.gather(card.check_card(started['id'],principal),card.check_card(started['id'],principal))
            assert first==second and first['payment_status']=='paid'
            receipt=await db.pos_receipts.find_one({'id':first['receipt_id']})
            assert receipt['provider']=='stripe' and receipt['amount_total_minor']==total
            assert (await db.inventory_accounts.find_one({'id':'stock'}))['on_hand']==1
            assert (await db.pos_shifts.find_one({'id':'shift'}))['card_sales_minor']==total
            assert await db.inventory_movements.count_documents({})==1
    run_api(check)


def test_staff_pos_mobile_auth_isolated_mfa_and_own_sales(run_api,monkeypatch):
    import auth
    import pos_mobile_auth as mobile
    import pyotp
    from fastapi import Depends

    async def check(http,db,principal):
        monkeypatch.setattr(mobile,'db',db)
        monkeypatch.setattr(auth,'db',db)
        async def no_limit(*args,**kwargs):pass
        monkeypatch.setattr(mobile,'rate_limit',no_limit)
        monkeypatch.setattr(auth,'rate_limit',no_limit)
        await db.sessions.create_index('token_hash',unique=True)
        await db.auth_challenges.create_index('token_hash',unique=True)
        await db.mfa_replays.create_index('key',unique=True)
        secret=pyotp.random_base32()
        user={'id':'cashier','email':'cashier@example.com','name':'Cashier','roles':['super_admin'],
            'status':'active','mfa_enabled':True,'mfa_secret':auth.crypto.encrypt(secret.encode()).decode(),
            'password_hash':auth.hasher.hash('test-password-123'),'security_version':1,'customer_ids':[]}
        await db.users.insert_many([user,{**user,'id':'customer','email':'customer@example.com','roles':['customer']}])
        await db.pos_transactions.insert_many([
            {'id':'mine','cashier_user_id':'cashier','provider':'stripe','status':'pending_provider_payment','amount_total_minor':100},
            {'id':'other','cashier_user_id':'other','provider':'stripe','status':'pending_provider_payment','amount_total_minor':200},
            {'id':'revolut','cashier_user_id':'cashier','provider':'revolut','status':'pending_provider_payment','amount_total_minor':300}])
        app=FastAPI()
        app.include_router(mobile.router)
        @app.get('/general')
        async def general(user=Depends(auth.current_user)):
            return {'id':user['id']}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://test') as api:
            path='/pos/mobile'
            bad=await api.post(path+'/login',json={'email':'customer@example.com','password':'test-password-123'})
            assert bad.status_code==401,bad.text
            login=await api.post(path+'/login',json={'email':'cashier@example.com','password':'test-password-123'})
            assert login.status_code==200,login.text
            challenge=login.json()['challenge']
            assert 'access_token' not in login.json()
            assert login.headers['cache-control']=='no-store'
            code=pyotp.TOTP(secret).now()
            mfa=await api.post(path+'/mfa',json={'challenge':challenge,'code':code})
            assert mfa.status_code==200,mfa.text
            token=mfa.json()['access_token']
            assert mfa.json()['expires_in']==900
            headers={'Authorization':'Bearer '+token}
            assert (await api.post(path+'/mfa',json={'challenge':challenge,'code':code})).status_code==401
            assert (await api.get('/general',headers=headers)).status_code==401
            assert (await api.get('/general',headers={'Cookie':auth.COOKIE+'='+token})).status_code==401
            assert (await api.get(path+'/me',headers={'Cookie':auth.COOKIE+'='+token})).status_code==401
            rows=await api.get(path+'/sales',headers=headers)
            assert rows.status_code==200,rows.text
            assert [row['id'] for row in rows.json()]==['mine']
            assert rows.headers['cache-control']=='no-store'
            assert (await api.post(path+'/sales/other/verify',headers=headers)).status_code==404
            assert (await api.post(path+'/sales/revolut/verify',headers=headers)).status_code==404
            saved=await db.sessions.find_one({'user_id':'cashier'})
            assert saved['client_type']=='pos_mobile' and saved['token_hash']!=token
            await db.users.update_one({'id':'cashier'},{'$set':{'security_version':2}})
            assert (await api.get(path+'/me',headers=headers)).status_code==401
    run_api(check)


def test_stripe_mobile_collection_is_bound_to_one_staff_session(run_api,monkeypatch):
    import pos_mobile_auth as mobile
    import pos_stripe_terminal as terminal
    from fastapi import Response

    async def check(http,db,principal):
        monkeypatch.setattr(mobile,'db',db)
        async def no_limit(*args,**kwargs):pass
        monkeypatch.setattr(mobile,'rate_limit',no_limit)
        await db.pos_shifts.insert_one({'id':'shift','cashier_user_id':'cashier','status':'open'})
        await db.pos_transactions.insert_one({'id':'sale','cashier_user_id':'cashier','provider':'stripe',
            'status':'pending_provider_payment','provider_phase':'awaiting_capture','provider_intent_id':'pi_test',
            'provider_location_id':'tml_test','amount_total_minor':1234,'shift_id':'shift'})
        class Provider:
            async def retrieve_pos_payment_intent(self,ref):
                return {'id':ref,'livemode':True,'amount':1234,'currency':'eur','status':'requires_payment_method',
                    'payment_method_types':['card_present'],'metadata':{'rteq_pos_sale_id':'sale',
                        'rteq_pos_location_id':'tml_test'}}
            async def pos_connection_token(self,location):
                assert location=='tml_test'
                return 'fixture-connection-secret'
        async def ready():return Provider()
        async def credentials(sale_id,user):
            assert sale_id=='sale'
            return {'sale_id':sale_id,'payment_intent_client_secret':'fixture-client-secret'}
        monkeypatch.setattr(terminal,'stripe_ready',ready)
        monkeypatch.setattr(terminal,'mobile_collection',credentials)
        cashier={'id':'cashier','_session':{'id':'session-one'}}
        second={'id':'cashier','_session':{'id':'session-two'}}
        other={'id':'other','_session':{'id':'session-three'}}
        with pytest.raises(HTTPException):
            await mobile.collection('sale',Response(),other)
        response=Response()
        result=await mobile.collection('sale',response,cashier)
        assert result['payment_intent_client_secret']=='fixture-client-secret'
        assert response.headers['cache-control']=='no-store'
        with pytest.raises(HTTPException):
            await mobile.collection('sale',Response(),second)
        with pytest.raises(HTTPException):
            await mobile.connection_token('sale',Response(),second)
        assert (await mobile.connection_token('sale',Response(),cashier))['secret']=='fixture-connection-secret'
        saved=await db.pos_transactions.find_one({'id':'sale'})
        assert saved['collector_session_id']=='session-one' and 'fixture-client-secret' not in str(saved)
        await db.pos_transactions.update_one({'id':'sale'},{'$set':{'status':'completed'}})
        with pytest.raises(HTTPException):
            await mobile.connection_token('sale',Response(),cashier)
    run_api(check)


@pytest.mark.parametrize('provider_id',['stripe','revolut'])
def test_provider_settlement_evidence_preserves_original_provider_and_no_ledger_posting(run_api,monkeypatch,provider_id):
    import provider_settlements as settlement
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(settlement,'db',db)
        async def no_limit(*args,**kwargs):pass
        monkeypatch.setattr(settlement,'rate_limit',no_limit)
        principal['roles']=['super_admin']
        principal['_session']={'mfa_verified':True}
        for gate in ('wallet_policy','tax_policy','lawful_catalog'):
            await db.launch_approvals.insert_one({'gate':gate,'status':'approved','evidence_reference':'test-only'})
        original=str(uuid4())
        refund=str(uuid4())
        report=str(uuid4())
        await db.pos_transactions.insert_one({'id':'sale','provider':provider_id,'payment_method':'card',
            'status':'completed','payment_status':'paid','currency':'EUR','amount_total_minor':10000,
            'refunded_minor':2500,'provider_order_id':original,'provider_intent_id':'pi_original',
            'provider_payment_id':'ch_original','created_at':'2026-12-01T10:00:00+00:00'})
        state={'bad':False}
        class Provider:
            def is_live(self):return True
            async def retrieve(self,ref):
                return {'id':ref,'provider_type':'payment','currency':'eur','livemode':True,'amount_total':10000,
                    'metadata':{'rteq_pos_sale_id':'sale'},'provider_state':'completed','refunded_amount':2500}
            async def retrieve_pos_payment_intent(self,ref):
                return {'id':ref,'livemode':True,'status':'succeeded','currency':'eur','amount_received':10000,
                    'latest_charge':'ch_original','metadata':{'rteq_pos_sale_id':'sale'}}
            async def settlement_transactions(self,ref):
                assert ref=='pi_original'
                return {'id':'ch_original','payment_intent':ref,'livemode':True,'currency':'eur','paid':True,
                    'captured':True,'amount':10000,'amount_refunded':2500},[
                    {'id':'txn_a','source_id':'ch_original','kind':'payment','currency':'eur','gross_minor':10000,
                     'fee_minor':100,'net_minor':9900 if not state['bad'] else 9800,'expected_gross_minor':10000,'status':'available'},
                    {'id':'txn_b','source_id':'re_original','kind':'refund','currency':'eur','gross_minor':-2500,
                     'fee_minor':0,'net_minor':-2500,'expected_gross_minor':-2500,'status':'available'}]
            async def settlement_report(self,ref):
                assert ref==report
                header='transaction_id,order_id,original_order_id,type,state,amount,currency,settlement_amount,settlement_currency,fee_amount,fee_currency'
                a=','.join([str(uuid4()),original,original,'SETTLEMENT','COMPLETED','100.00','EUR',
                    '99.00' if not state['bad'] else '98.00','EUR','1.00','EUR'])
                b=','.join([str(uuid4()),refund,original,'REFUND','COMPLETED','25.00','EUR','-25.00','EUR','0.00','EUR'])
                return '\n'.join([header,a,b])
        def adapter(id):
            assert id==provider_id
            return Provider()
        monkeypatch.setattr(settlement,'gateway',adapter)
        body=settlement.Refresh(channel='pos',source_id='sale',report_id=report if provider_id=='revolut' else None)
        first=await settlement.refresh(body,principal)
        assert first['gross_minor']==10000 and first['refunded_minor']==2500
        assert first['fee_minor']==100 and first['provider_net_minor']==7400
        assert first['bank_payout_verified'] is False
        second=await settlement.refresh(body,principal)
        assert first['id']==second['id']
        assert await db.provider_settlement_evidence.count_documents({})==1
        assert await db.payments.count_documents({})==0
        assert await db.expenses.count_documents({})==0
        state['bad']=True
        with pytest.raises(HTTPException):
            await settlement.refresh(body,principal)
        saved=await db.provider_settlement_evidence.find_one({'id':first['id']})
        assert saved['provider_net_minor']==7400
        await db.pos_transactions.update_one({'id':'sale'},{'$set':{'refunded_minor':2600}})
        listing=await settlement.list_evidence('pos',1,principal)
        assert listing['items'][0]['evidence'] is None
        with pytest.raises(HTTPException):
            await settlement.refresh(body,{**principal,'_session':{'mfa_verified':False}})
    run_api(check)


def test_provider_settlement_rejects_mismatched_currencies_and_missing_refund():
    import provider_settlements as settlement
    row={'id':'txn_a','source_id':'ch_a','kind':'payment','currency':'eur','gross_minor':100,
        'fee_minor':1,'net_minor':99,'expected_gross_minor':100,'status':'available'}
    with pytest.raises(HTTPException):
        settlement.stripe_entries([row],100,10)
    with pytest.raises(HTTPException):
        settlement.stripe_entries([{**row,'currency':'usd'}],100,0)
    with pytest.raises(HTTPException):
        settlement.stripe_entries([row,row],200,0)
    assert settlement.euro_minor('12.34')==1234
    assert settlement.euro_minor('-12.3')==-1230
    with pytest.raises(HTTPException):
        settlement.euro_minor('0.001')


@pytest.mark.parametrize('provider_id',['stripe','revolut'])
def test_provider_payout_requires_independent_bank_statement_review(run_api,monkeypatch,provider_id):
    import provider_payouts as payouts
    from datetime import date
    async def check(http,db,principal):
        monkeypatch.setattr(core,'client',db.client)
        monkeypatch.setattr(payouts,'db',db)
        async def no_limit(*args,**kwargs):pass
        monkeypatch.setattr(payouts,'rate_limit',no_limit)
        principal['roles']=['super_admin']
        principal['_session']={'mfa_verified':True}
        for gate in ('wallet_policy','tax_policy','lawful_catalog'):
            await db.launch_approvals.insert_one({'gate':gate,'status':'approved','evidence_reference':'test-only'})
        await db.provider_payouts.create_index('id',unique=True)
        await db.provider_payouts.create_index('bank_transaction_key',unique=True,partialFilterExpression={'bank_transaction_key':{'$type':'string'}})
        ref='po_fixture' if provider_id=='stripe' else str(uuid4())
        ref2='po_second' if provider_id=='stripe' else str(uuid4())
        state={'status':'paid' if provider_id=='stripe' else 'completed'}
        class Provider:
            async def retrieve_payout(self,id):
                return {'id':id,'currency':'EUR','status':state['status'],'amount_minor':7400,
                    'created':'2020-01-01T10:00:00+00:00','automatic':True,'destination_id':'ba_fixture',
                    'destination_type':'current_pocket'}
            async def payout_balance_entries(self,id):
                return await self.retrieve_payout(id),[
                    {'id':'txn_a' if id==ref else 'txn_c','source':'ch_fixture','type':'charge','currency':'eur','amount':10000,'fee':100,'net':9900},
                    {'id':'txn_b' if id==ref else 'txn_d','source':'re_fixture','type':'refund','currency':'eur','amount':-2500,'fee':0,'net':-2500}]
        def gateway_for(id):
            assert id==provider_id
            return Provider()
        monkeypatch.setattr(payouts,'gateway',gateway_for)
        await db.provider_settlement_evidence.insert_one({'provider':'stripe','channel':'pos','source_id':'sale',
            'entries':[{'id':'txn_a','source_id':'ch_fixture','gross_minor':10000,'fee_minor':100,'net_minor':9900}]})
        body=payouts.PayoutLookup(provider=provider_id,payout_id=ref)
        row=await payouts.retrieve(body,principal)
        assert row['bank_status']=='unmatched' and row['amount_minor']==7400
        assert (await payouts.retrieve(body,principal))['id']==row['id']
        if provider_id=='stripe':
            assert row['component_status']=='verified' and row['unmatched_components']==1
            assert row['components'][0]['source_id_internal']=='sale'
        else:
            assert row['component_status']=='review_required'
        evidence=payouts.BankEvidence(revision=1,amount_minor=7400,statement_date=date.today(),
            account_reference='EUR operating',transaction_reference='BANK-CREDIT-001',
            evidence_reference='Statement page 1')
        with pytest.raises(HTTPException):
            await payouts.submit_bank(row['id'],evidence.model_copy(update={'amount_minor':7399}),principal)
        pending=await payouts.submit_bank(row['id'],evidence,principal)
        assert pending['bank_status']=='pending_review'
        other=await payouts.retrieve(payouts.PayoutLookup(provider=provider_id,payout_id=ref2),principal)
        with pytest.raises(HTTPException):
            await payouts.submit_bank(other['id'],evidence,principal)
        review=payouts.BankReview(revision=2,decision='approve',reason='Checked actual bank credit')
        with pytest.raises(HTTPException):
            await payouts.review_bank(row['id'],review,principal)
        manager={**principal,'id':'independent-manager'}
        state['status']='failed'
        with pytest.raises(HTTPException):
            await payouts.review_bank(row['id'],review,manager)
        state['status']='paid' if provider_id=='stripe' else 'completed'
        confirmed=await payouts.review_bank(row['id'],review,manager)
        assert confirmed['bank_status']=='statement_reviewed'
        assert await db.payments.count_documents({})==0
        assert await db.expenses.count_documents({})==0
    run_api(check)
