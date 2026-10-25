"""Timeline access and pagination against an isolated, disposable MongoDB instance.

Set RTEQ_TEST_MONGOD to a local mongod executable to run the database cases.
No application database or deployment credentials are used.
"""
import asyncio
import base64
import os
import socket
import subprocess
import time
from uuid import uuid4

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_communications_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient

import core
import customer360_communications as timeline
import customer360_policy as policy
import support

ADMIN = {'id': 'admin', 'name': 'Admin', 'roles': ['admin']}
TECHNICIAN = {'id': 'tech-1', 'name': 'Technician', 'roles': ['technician']}
CUSTOMER = {'id': 'portal-1', 'roles': ['customer'], 'customer_ids': ['c1']}
STAMP = '2026-10-25T10:00:00+00:00'


@pytest.fixture(scope='module')
def mongo_uri(tmp_path_factory):
    binary = os.environ.get('RTEQ_TEST_MONGOD')
    if not binary:
        pytest.skip('Set RTEQ_TEST_MONGOD to run isolated MongoDB timeline tests.')
    directory = tmp_path_factory.mktemp('communications-mongo')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([binary, '--bind_ip', '127.0.0.1', '--port', str(port),
        '--dbpath', str(directory), '--logpath', str(directory / 'mongo.log')],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    uri = f'mongodb://127.0.0.1:{port}'
    client = MongoClient(uri, serverSelectionTimeoutMS=500)
    try:
        for _ in range(40):
            try:
                client.admin.command('ping')
                break
            except Exception:
                if process.poll() is not None:
                    pytest.fail('Disposable MongoDB failed to start; inspect its test log.')
                time.sleep(.25)
        else:
            pytest.fail('Disposable MongoDB did not become ready.')
        yield uri
    finally:
        client.close()
        process.terminate()
        process.wait(timeout=15)


@pytest.fixture
def seeded(mongo_uri):
    client = MongoClient(mongo_uri)
    database = client['rteq_communications_tests_' + uuid4().hex]
    database.customers.insert_many([
        {'id': 'c1', 'business_name': 'First workshop', 'portal_enabled': True},
        {'id': 'c2', 'business_name': 'Second workshop', 'portal_enabled': True},
    ])
    database.conversations.insert_many([
        {'id': 'conv1', 'customer_id': 'c1', 'subject': 'Portal thread'},
        {'id': 'conv2', 'customer_id': 'c2', 'subject': 'Other customer'},
    ])
    database.communications.insert_many([
        {'id': 'p1', 'conversation_id': 'conv1', 'customer_id': 'c1', 'internal': False,
            'created_at': STAMP, 'body': '<script>alert(1)</script>', 'author_name': 'Customer', 'secret': 'omit'},
        {'id': 'internal', 'conversation_id': 'conv1', 'customer_id': 'c1', 'internal': True, 'created_at': STAMP},
        {'id': 'orphan', 'conversation_id': 'missing', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP},
        {'id': 'mismatched', 'conversation_id': 'conv2', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP},
        {'id': 'other', 'conversation_id': 'conv2', 'customer_id': 'c2', 'internal': False, 'created_at': STAMP},
    ])
    database.tickets.insert_many([
        {'id': 't1', 'customer_id': 'c1', 'subject': 'Assigned support', 'assigned_user_id': 'tech-1'},
        {'id': 't2', 'customer_id': 'c1', 'subject': 'Other technician', 'assigned_user_id': 'tech-2'},
        {'id': 't3', 'customer_id': 'c2', 'subject': 'Other customer', 'assigned_user_id': 'tech-1'},
    ])
    database.ticket_messages.insert_many([
        {'id': 's1', 'ticket_id': 't1', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP,
            'author_id': 'tech-1', 'author_name': 'Technician', 'body': 'Public reply', 'request_hash': 'omit'},
        {'id': 's2', 'ticket_id': 't2', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP, 'body': 'Unassigned'},
        {'id': 'private', 'ticket_id': 't1', 'customer_id': 'c1', 'internal': True, 'created_at': STAMP},
        {'id': 'imported', 'ticket_id': 't1', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP,
            'author_id': 'inbound-email:e1', 'body': 'Duplicate email'},
        {'id': 'wrong-parent', 'ticket_id': 't3', 'customer_id': 'c1', 'internal': False, 'created_at': STAMP},
    ])
    email = {'matched_customer_id': 'c1', 'ticket_id': 't1', 'status': 'linked', 'reviewed_at': STAMP,
        'created_at': '2026-10-25T12:00:00+00:00', 'received_at': '2026-10-25T09:00:00+00:00',
        'sender_name': '', 'sender_email': 'sender@example.test', 'subject': 'Reviewed email', 'text_body': 'Please help',
        'payload_hash': 'omit', 'provider_message_id': 'omit', 'processing_token': 'omit'}
    database.inbound_support_emails.insert_many([
        dict(email, id='e1'), dict(email, id='unassigned-email', ticket_id='t2'),
        dict(email, id='pending', status='pending_review'), dict(email, id='processing', status='processing'),
        dict(email, id='rejected', status='rejected'), dict(email, id='not-reviewed', reviewed_at=None),
        dict(email, id='wrong-parent', ticket_id='t3'),
    ])
    try:
        yield mongo_uri, database.name, database
    finally:
        client.drop_database(database.name)
        client.close()


def run_with_database(seeded, monkeypatch, action):
    uri, name, _ = seeded

    async def run():
        client = AsyncIOMotorClient(uri)
        try:
            for module in (core, policy, timeline, support):
                monkeypatch.setattr(module, 'db', client[name])
            return await action()
        finally:
            client.close()
    return asyncio.run(run())


def test_chronological_merge_projects_safe_fields_and_imported_email_once(seeded, monkeypatch):
    async def run():
        result = await timeline.communications('c1', None, 50, ADMIN)
        rows = result['items']
        assert [row['id'] for row in rows] == ['support:s2', 'support:s1', 'portal:p1', 'email:unassigned-email', 'email:e1']
        assert result['next_cursor'] is None
        assert len([row for row in rows if row['id'] == 'email:e1']) == 1
        assert rows[-1]['author_name'] == 'sender@example.test'
        assert rows[-1]['occurred_at'] == '2026-10-25T09:00:00+00:00'
        assert all(set(row) <= {'id', 'channel', 'thread_type', 'thread_id', 'subject', 'body', 'author_name', 'occurred_at'} for row in rows)
        assert rows[2]['body'] == '<script>alert(1)</script>'  # Plain text; rendered as text by React.
    run_with_database(seeded, monkeypatch, run)


def test_cursor_handles_equal_times_across_sources_and_new_arrivals(seeded, monkeypatch):
    async def run():
        first = await timeline.communications('c1', None, 2, ADMIN)
        seeded[2].communications.insert_one({'id': 'new', 'customer_id': 'c1', 'conversation_id': 'conv1',
            'internal': False, 'created_at': '2026-10-26T10:00:00+00:00'})
        rows = list(first['items'])
        cursor = first['next_cursor']
        while cursor:
            page = await timeline.communications('c1', cursor, 2, ADMIN)
            rows.extend(page['items'])
            cursor = page['next_cursor']
        assert [row['id'] for row in rows] == ['support:s2', 'support:s1', 'portal:p1', 'email:unassigned-email', 'email:e1']
        assert (await timeline.communications('c1', None, 2, ADMIN))['items'][0]['id'] == 'portal:new'
    run_with_database(seeded, monkeypatch, run)


@pytest.mark.parametrize('user', [TECHNICIAN, {'id': 'custom-tech', 'roles': ['custom'],
    '_role_scope_profiles': ['technician'], 'grants': ['message.read', 'support.read']}])
def test_technician_sees_only_assigned_ticket_messages_and_emails(seeded, monkeypatch, user):
    seeded[2].tickets.update_one({'id': 't1'}, {'$set': {'assigned_user_id': user['id']}})

    async def run():
        result = await timeline.communications('c1', None, 50, user)
        assert [row['id'] for row in result['items']] == ['support:s1', 'portal:p1', 'email:e1']
    run_with_database(seeded, monkeypatch, run)


def test_customer_visibility_and_contact_support_restriction(seeded, monkeypatch):
    async def run():
        assert len((await timeline.communications('c1', None, 50, CUSTOMER))['items']) == 5
        seeded[2].customer_contacts.insert_one({'customer_id': 'c1', 'portal_user_id': CUSTOMER['id'],
            'portal_enabled': True, 'portal_permissions': ['message.read']})
        assert [row['id'] for row in (await timeline.communications('c1', None, 50, CUSTOMER))['items']] == ['portal:p1']
        accounts = await support.conversation_accounts(CUSTOMER)
        assert accounts == [{'id': 'c1', 'business_name': 'First workshop'}]
        with pytest.raises(HTTPException) as denied:
            await timeline.communications('c2', None, 50, CUSTOMER)
        assert denied.value.status_code == 404
    run_with_database(seeded, monkeypatch, run)


def test_dealer_grants_do_not_cross_customer_or_permission_boundaries(seeded, monkeypatch):
    seeded[2].dealer_contracts.insert_one({'id': 'contract', 'dealer_org_id': 'dealer-1', 'status': 'active',
        'starts_at': '2020-01-01', 'ends_at': '2099-01-01'})
    seeded[2].dealer_grants.insert_one({'dealer_org_id': 'dealer-1', 'active': True, 'contract_id': 'contract',
        'customer_id': 'c1', 'permissions': ['message.read'], 'ends_at': '2099-01-01'})
    dealer = {'id': 'dealer-user', 'roles': ['dealer'], 'organization_id': 'dealer-1'}

    async def run():
        assert [row['id'] for row in (await timeline.communications('c1', None, 50, dealer))['items']] == ['portal:p1']
        for cid in ('c2', 'unknown'):
            with pytest.raises(HTTPException) as denied:
                await timeline.communications(cid, None, 50, dealer)
            assert denied.value.status_code == 404
        assert await support.conversation_accounts(dealer) == [{'id': 'c1', 'business_name': 'First workshop'}]
    run_with_database(seeded, monkeypatch, run)


def test_disabled_portal_and_explicit_denials_fail_closed(seeded, monkeypatch):
    async def run():
        for user in (dict(ADMIN, denials=['message.read']), dict(TECHNICIAN, denials=['message.read'])):
            with pytest.raises(HTTPException) as denied:
                await timeline.communications('c1', None, 50, user)
            assert denied.value.status_code == 403
        seeded[2].customers.update_one({'id': 'c1'}, {'$set': {'portal_enabled': False}})
        with pytest.raises(HTTPException) as denied:
            await timeline.communications('c1', None, 50, CUSTOMER)
        assert denied.value.status_code == 404
        assert await support.conversation_accounts(CUSTOMER) == []
    run_with_database(seeded, monkeypatch, run)


def test_http_query_validation(seeded, monkeypatch):
    async def run():
        app = FastAPI()
        app.include_router(timeline.router, prefix='/customers/{cid}/360')
        app.dependency_overrides[timeline.current_user] = lambda: ADMIN
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            for query in ('?limit=0', '?limit=101', '?cursor=invalid', '?cursor=' + 'x' * 2049):
                assert (await client.get('/customers/c1/360/communications' + query)).status_code == 422
            assert (await client.get('/customers/c1/360/communications')).status_code == 200
    run_with_database(seeded, monkeypatch, run)


@pytest.mark.parametrize('cursor', ['', 'garbage', base64.urlsafe_b64encode(b'{}').decode(),
    base64.urlsafe_b64encode(b'["2026-10-25", "portal:x"]').decode(),
    base64.urlsafe_b64encode(b'["2026-10-25T10:00:00+00:00", {"$gt":""}]').decode()])
def test_invalid_cursor_is_rejected(cursor):
    with pytest.raises(HTTPException) as rejected:
        timeline.decode_cursor(cursor)
    assert rejected.value.status_code == 422
