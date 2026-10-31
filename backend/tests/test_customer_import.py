"""Synthetic source data only; real writes use an isolated disposable replica set."""
import asyncio
import os
from uuid import uuid4

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_customer_import_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import ValidationError
from pymongo.errors import WriteError

from collection_validation import ensure_collection_validators
from crm import Customer, _customer_search_conditions
from customer_import import CustomerImportFile, prepare_rows, build_plan, summary, load_plan, commit_import
from test_shop_suppliers import mongo_uri

OWNER = {'id': 'owner', 'name': 'Import owner', 'roles': ['super_admin'], 'status': 'active'}


def source(*rows):
    return CustomerImportFile(source_sha256='a' * 64, filename='clients.xlsx', sheet='Customers',
        rows=[{'row': i + 2, 'name': 'Example', 'surname': f'Customer {i}', 'primary_phone': '55500000' + str(i), **row}
            for i, row in enumerate(rows)])


def test_optional_email_unknown_country_and_classification_are_real_crm_values():
    row = Customer(business_name='Offline customer', name='Offline customer', country_code='', customer_type='unclassified')
    assert row.email == ''
    assert Customer(business_name='Offline customer', name='Offline customer', email='   ').email == ''
    with pytest.raises(ValidationError):
        Customer(business_name='Example', name='Example', email='invalid')
    with pytest.raises(ValidationError):
        Customer(business_name='Example', name='Example', country_code='', vat_number='12345678A')
    assert any('secondary_phone_normalized' in clause for clause in _customer_search_conditions('55500000'))


def test_source_tax_id_is_separated_and_original_cells_are_preserved():
    prepared = prepare_rows(source({'surname': 'Α.Φ.Μ 123456789', 'secondary_phone': '+12 555 0100'}))
    data = prepared[0]['data']
    assert data['business_name'] == 'Example'
    assert data['tax_identification'] == '123456789'
    assert data['vat_number'] == '' and data['country_code'] == ''
    assert data['customer_type'] == 'unclassified'
    assert data['secondary_phone'] == '+12 555 0100'
    assert data['secondary_phone_normalized'] == '125550100'
    assert data['import_provenance']['original_cells']['surname'] == 'Α.Φ.Μ 123456789'


def test_invalid_email_and_zero_phone_do_not_create_fabricated_contact_details():
    item = prepare_rows(source({'email': 'bad address', 'primary_phone': '0'}))[0]
    assert item['data']['email'] == item['data']['phone'] == ''
    assert item['data']['import_provenance']['original_cells']['email'] == 'bad address'
    assert 'Original email entry for review: bad address' in item['data']['internal_description']
    assert set(item['warnings']) == {'invalid_email_preserved_in_source', 'missing_phone'}


def test_shared_addresses_and_numbers_do_not_merge_differently_named_customers():
    prepared = prepare_rows(source({'email': 'shared@example.com'},
        {'name': 'Another', 'email': 'shared@example.com', 'primary_phone': '555000000'}))
    assert len({item['data']['id'] for item in prepared}) == 2
    assert all(item['action'] == 'create' for item in build_plan(prepared, []))
    assert all('shared_source_email' in item['warnings'] and 'shared_source_phone' in item['warnings'] for item in prepared)


def test_matching_requires_name_and_contact_identity_and_conflicting_tax_stops_import():
    prepared = prepare_rows(source({'surname': 'Person ΑΦΜ 123456789', 'email': 'a@example.com'}))
    old = {'id': 'existing', 'name': 'Example Person', 'business_name': 'Example Person', 'email': 'a@example.com', 'tax_identification': '987654321'}
    assert build_plan(prepared, [old])[0]['action'] == 'review_required'
    assert build_plan(prepared, [{**old, 'tax_identification': '123456789'}])[0]['action'] == 'matched_existing'
    assert build_plan(prepared, [{**old, 'name': 'Other person', 'business_name': 'Other company'}])[0]['action'] == 'create'


def test_duplicate_source_rows_and_provenance_collisions_are_rejected():
    data = source({}, {}).model_dump();data['rows'][1]['row'] = 2
    with pytest.raises(ValueError):
        prepare_rows(CustomerImportFile(**data))
    prepared = prepare_rows(source({}))
    with pytest.raises(ValueError):
        build_plan(prepared, [{'id': prepared[0]['data']['id']}])


@pytest.mark.parametrize('actor', [None, {**OWNER, 'status': 'suspended'},
    {**OWNER, 'roles': ['customer'], 'grants': ['customer.write']}, {**OWNER, 'denials': ['customer.write']}])
def test_import_refuses_unapproved_principals_before_touching_the_database(actor):
    with pytest.raises(HTTPException) as error:
        asyncio.run(commit_import(None, None, [], actor, 'unused'))
    assert error.value.status_code == 403


@pytest.fixture
def isolated_import(mongo_uri):
    name = 'rteq_customer_import_tests_' + uuid4().hex
    def invoke(callback):
        async def run():
            client = AsyncIOMotorClient(mongo_uri)
            database = client[name]
            try:
                for collection in ('customers', 'wallets', 'audit_events'):
                    await database[collection].create_index('id', unique=True)
                await database.wallets.create_index('customer_id', unique=True)
                await ensure_collection_validators(database, ['customers', 'wallets'])
                return await callback(database, client)
            finally:
                await client.drop_database(name)
                client.close()
        return asyncio.run(run())
    return invoke


def test_real_import_is_atomic_repeat_safe_and_creates_no_accounts_messages_or_money(isolated_import):
    async def check(db, client):
        prepared = prepare_rows(source({}, {'secondary_phone': '+12 555 0101'}))
        preview = summary(await load_plan(db, prepared))
        result = await commit_import(db, client, prepared, OWNER, preview['plan_sha256'])
        assert result['actions'] == {'create': 2}
        assert await db.customers.count_documents({}) == await db.wallets.count_documents({}) == await db.audit_events.count_documents({}) == 2
        customer = await db.customers.find_one({})
        assert not customer['marketing_consent'] and not customer['portal_enabled'] and not customer['mobile_enabled']
        assert customer['vat_validation']['state'] == 'unverified'
        assert await db.wallets.count_documents({'available': 0, 'reserved': 0}) == 2
        for collection in ('users', 'sessions', 'customer_contacts', 'customer_consents', 'wallet_entries', 'outbox_events', 'account_email_outbox', 'notifications', 'vehicles'):
            assert await db[collection].count_documents({}) == 0
        preview = summary(await load_plan(db, prepared))
        assert preview['actions'] == {'already_imported': 2}
        await commit_import(db, client, prepared, OWNER, preview['plan_sha256'])
        assert await db.customers.count_documents({}) == await db.audit_events.count_documents({}) == 2
    isolated_import(check)


def test_changed_preview_does_not_overwrite_existing_customers(isolated_import):
    async def check(db, client):
        prepared = prepare_rows(source({'email': 'example@example.com'}))
        preview = summary(await load_plan(db, prepared))
        existing = {'id': 'old', 'business_name': 'Example Customer 0', 'name': 'Example Customer 0',
            'email': 'example@example.com', 'owner_org_id': 'dealer1', 'status': 'suspended', 'private_notes': 'preserve'}
        await db.customers.insert_one(existing.copy())
        with pytest.raises(HTTPException) as error:
            await commit_import(db, client, prepared, OWNER, preview['plan_sha256'])
        assert error.value.detail['code'] == 'IMPORT_PLAN_CHANGED'
        fresh = summary(await load_plan(db, prepared))
        assert fresh['actions'] == {'matched_existing': 1}
        await commit_import(db, client, prepared, OWNER, fresh['plan_sha256'])
        assert await db.customers.find_one({'id': 'old'}, {'_id': 0}) == existing
        assert await db.wallets.count_documents({}) == await db.audit_events.count_documents({}) == 0
    isolated_import(check)


def test_audit_failure_rolls_back_every_customer_and_zero_balance_wallet(isolated_import):
    async def check(db, client):
        await db.command({'collMod': 'audit_events', 'validator': {'action': {'$ne': 'customer.imported'}}})
        prepared = prepare_rows(source({}, {}))
        preview = summary(await load_plan(db, prepared))
        with pytest.raises(WriteError):
            await commit_import(db, client, prepared, OWNER, preview['plan_sha256'])
        assert await db.customers.count_documents({}) == await db.wallets.count_documents({}) == await db.audit_events.count_documents({}) == 0
    isolated_import(check)
