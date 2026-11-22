"""Disposable MongoDB integration regression for public event registrations and CRM."""
import asyncio
import os
from uuid import uuid4
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_event_test')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
import event_registration as er


@pytest.fixture
def run_event_case(monkeypatch):
    uri = os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Provide a disposable MongoDB replica set using RTEQ_TEST_MONGO_URI.')
    assert uri.startswith('mongodb://127.0.0.1:') or uri.startswith('mongodb://localhost:')
    assert '@' not in uri
    def run(callback):
        async def exercise():
            client = AsyncIOMotorClient(uri)
            db = client['rteq_event_integration_' + uuid4().hex]
            monkeypatch.setattr(er, 'db', db)
            async def no_rate_limit(*args, **kwargs):
                return None
            monkeypatch.setattr(er, 'rate_limit', no_rate_limit)
            try:
                await db.crm_contacts.create_index('email_key', unique=True)
                await db.event_registrations.create_index([('event_id', 1), ('email_key', 1)], unique=True)
                await db.event_seats.create_index('id', unique=True)
                await db.crm_activities.create_index([('source', 1), ('source_id', 1)], unique=True,
                    partialFilterExpression={'source_id': {'$type': 'string'}})
                result = await callback(db)
                return result
            finally:
                await client.drop_database(db.name)
                client.close()
        return asyncio.run(exercise())
    return run


def test_one_remaining_seat_is_never_double_allocated(run_event_case):
    async def scenario(db):
        future = (datetime.now(timezone.utc) + timedelta(days=4)).isoformat()
        publication = {'slug': 'limited-workshop', 'title': {'en': 'Workshop'},
            'event_status': 'scheduled',
            'event_sessions': [{'id': 'room-a', 'starts_at': future,
                'location': {'en':'Limassol','el':'Λεμεσός'}, 'capacity': 1}]}
        await db.events.insert_one({'id': 'event-one', 'publication': publication})
        request = Request({'type': 'http', 'client': ('127.0.0.1', 12345), 'headers': []})
        first = er.EventSignup(full_name='Alex Visitor', email='alex@example.com',
            phone='+357 99123456', session_id='room-a', privacy_accepted=True)
        second = er.EventSignup(full_name='John Visitor', email='john@example.com',
            phone='+357 99123457', session_id='room-a', privacy_accepted=True)
        outcomes = await asyncio.gather(
            er.register_event('limited-workshop', first, request),
            er.register_event('limited-workshop', second, request),
            return_exceptions=True)
        assert sum(isinstance(r, dict) and r['status'] == 'registered' for r in outcomes) == 1
        assert sum(isinstance(r, HTTPException) and r.status_code == 409 for r in outcomes) == 1
        assert await db.event_registrations.count_documents({'event_id': 'event-one'}) == 1
        counter = await db.event_seats.find_one({'id':'event-one:room-a'})
        assert counter['reserved'] == 1
    run_event_case(scenario)


def test_duplicate_registration_retains_single_contact_and_activity(run_event_case):
    async def scenario(db):
        future = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        await db.events.insert_one({'id': 'event-two', 'publication': {'slug': 'seminar',
            'event_status': 'scheduled', 'event_starts_at': future,
            'venue': {'en':'Paphos','el':'Πάφος'}}})
        request = Request({'type':'http', 'client':('127.0.0.1',12345), 'headers':[]})
        signup = er.EventSignup(full_name='Alex Visitor', email='Alex@example.com',
            phone='+357 99123456', session_id='default', privacy_accepted=True)
        first = await er.register_event('seminar', signup, request)
        second = await er.register_event('seminar', signup, request)
        assert first['id'] == second['id']
        assert second['already_registered'] is True
        assert await db.crm_contacts.count_documents({}) == 1
        assert await db.crm_activities.count_documents({'kind':'event_registration'}) == 1
        cid = (await db.crm_contacts.find_one({'email_key':'alex@example.com'}))['id']
        await er.ingest_external_contact(source='website_chat',source_id='chat-1',
            name='Alex Visitor',email='alex@example.com',summary='Website chat started')
        await er.ingest_external_contact(source='website_chat',source_id='chat-1',
            name='Alex Visitor',email='alex@example.com',summary='Website chat started')
        assert await db.crm_activities.count_documents({'contact_id':cid}) == 2
    run_event_case(scenario)


def test_event_cancellation_frees_reserved_seat(run_event_case, monkeypatch):
    async def scenario(db):
        future = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
        await db.events.insert_one({'id':'event-three','publication':{'slug':'workshop',
            'event_status':'scheduled','event_sessions':[{'id':'a','starts_at':future,
                'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':1}]}})
        req = Request({'type':'http','client':('127.0.0.1',12345),'headers':[]})
        signup = lambda email: er.EventSignup(full_name='Test Visitor',email=email,
            phone='+357 99123456',session_id='a',privacy_accepted=True)
        accepted = await er.register_event('workshop',signup('first@example.com'),req)
        async def fake_require(user,permission):
            return True
        async def fake_audit(*args,**kwargs):
            return None
        monkeypatch.setattr(er,'require',fake_require)
        monkeypatch.setattr(er,'audit',fake_audit)
        result = await er.update_event_registration(accepted['id'],
            er.RegistrationDecision(status='cancelled'),
            user={'id':'admin','roles':['admin']})
        assert result['status'] == 'cancelled'
        accepted_next = await er.register_event('workshop',signup('second@example.com'),req)
        assert accepted_next['status'] == 'registered'
        assert (await db.event_seats.find_one({'id':'event-three:a'}))['reserved'] == 1
    run_event_case(scenario)
