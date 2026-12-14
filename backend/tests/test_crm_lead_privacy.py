"""CRM staff API contract: never expose action tokens or encrypted secrets."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_crm_privacy_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import event_registration as crm


def contact():
    return {'id': 'lead', 'full_name': 'Example', 'email': 'example@example.test',
            'status': 'lead', 'marketing_consent': True,
            'marketing_optin': {'token_hash': 'private-confirmation-hash'},
            'marketing_unsubscribe_token_hash': 'private-unsubscribe-hash',
            'marketing_unsubscribe_ciphertext': 'private-encrypted-token',
            'marketing_opt_in_pending': False}


def registration():
    return {'id': 'booking', 'event_id': 'event', 'status': 'registered',
            'schedule_offer': {'token_hash': 'private-schedule-hash',
                               'approval_note': 'private staff note',
                               'approved_by': 'admin',
                               'delivery_status': 'needs_review',
                               'expires_at': '2026-11-24T12:00:00+00:00'}}


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *args):
        return self

    def limit(self, *args):
        return self

    async def to_list(self, *args):
        return self.rows


def test_staff_profile_and_booking_redactions_keep_useful_fields():
    sanitized = crm.crm_contact_response(contact())
    assert sanitized['email'] == 'example@example.test'
    assert sanitized['marketing_consent'] is True
    assert 'marketing_optin' not in sanitized
    assert all('private-' not in str(value) for value in sanitized.values())
    offer = crm.event_registration_response(registration())['schedule_offer']
    assert offer == {'delivery_status': 'needs_review',
                     'expires_at': '2026-11-24T12:00:00+00:00'}
    assert 'private-' not in str(offer)


def test_crm_list_and_detail_never_return_action_token_fields(monkeypatch):
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'scoped_contact', AsyncMock(return_value=contact()))
    monkeypatch.setattr(crm, 'db', SimpleNamespace(
        crm_contacts=SimpleNamespace(find=lambda *args, **kwargs: Cursor([contact()])),
        crm_activities=SimpleNamespace(find=lambda *args, **kwargs: Cursor([])),
        event_registrations=SimpleNamespace(find=lambda *args, **kwargs: Cursor([registration()])),
        crm_appointment_requests=SimpleNamespace(find=lambda *args, **kwargs: Cursor([]))))
    user = {'id': 'admin', 'roles': ['admin']}
    listing = asyncio.run(crm.list_leads(search='', limit=50, user=user))
    detail = asyncio.run(crm.lead_detail('lead', user=user))
    assert listing[0]['email'] == 'example@example.test'
    assert detail['registrations'][0]['schedule_offer']['delivery_status'] == 'needs_review'
    for payload in (listing, detail):
        serialized = str(payload)
        assert 'private-' not in serialized
        assert 'token_hash' not in serialized
        assert 'ciphertext' not in serialized

import pytest
from fastapi import HTTPException


def test_crm_event_and_source_filters_preserve_sales_rep_ownership(monkeypatch):
    captured = {}
    class Contacts:
        def find(self, query, projection):
            captured['query'] = query
            return Cursor([contact()])
    class Registrations:
        async def distinct(self, field, query):
            assert field == 'contact_id'
            assert query == {'event_id': 'event-1'}
            return ['lead']
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'db', SimpleNamespace(
        crm_contacts=Contacts(), event_registrations=Registrations()))
    user = {'id': 'rep-1', 'roles': ['sales_rep']}
    result = asyncio.run(crm.list_leads(
        search='example', source='event', event_id='event-1',
        status='lead', limit=25, user=user))
    assert result[0]['id'] == 'lead'
    clauses = captured['query']['$and']
    assert {'owner_user_id': 'rep-1'} in clauses
    assert {'first_source': 'event'} in clauses
    assert {'status': 'lead'} in clauses
    assert {'id': {'$in': ['lead']}} in clauses
    assert any('$or' in clause for clause in clauses)


def test_crm_event_filter_options_are_limited_to_contacts_in_user_scope(monkeypatch):
    class Contacts:
        async def distinct(self, field, query):
            assert field == 'id' and query == {'owner_user_id': 'rep-1'}
            return ['lead-1']
    class Registrations:
        async def distinct(self, field, query):
            assert field == 'event_id' and query == {'contact_id': {'$in': ['lead-1']}}
            return ['event-1']
        async def count_documents(self, query):
            assert query == {'event_id': 'event-1', 'contact_id': {'$in': ['lead-1']}}
            return 2
    class Events:
        def find(self, query, projection):
            assert query == {'id': {'$in': ['event-1']}}
            return Cursor([{'id': 'event-1', 'publication': {
                'slug': 'cyprus-workshop', 'title': {'en': 'Cyprus Workshop'}}}])
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'db', SimpleNamespace(
        crm_contacts=Contacts(), event_registrations=Registrations(), events=Events()))
    rows = asyncio.run(crm.list_crm_events(user={'id': 'rep-1', 'roles': ['sales_rep']}))
    assert rows == [{'id': 'event-1', 'slug': 'cyprus-workshop',
                     'title': {'en': 'Cyprus Workshop'}, 'status': 'unknown',
                     'registration_count': 2}]


def test_manual_lead_is_owned_by_sales_rep_and_never_grants_marketing_consent(monkeypatch):
    saved = {}
    activities = []
    class Contacts:
        async def find_one(self, query, projection):
            assert query == {'email_key': 'new@example.test'}
            return None
        async def insert_one(self, row):
            saved.update(row)
    class Activities:
        async def insert_one(self, row):
            activities.append(row)
    monkeypatch.setattr(crm, 'require', AsyncMock())
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'audit', AsyncMock())
    monkeypatch.setattr(crm, 'db', SimpleNamespace(
        crm_contacts=Contacts(), crm_activities=Activities()))
    user = {'id': 'rep-1', 'roles': ['sales_rep']}
    body = crm.LeadCreate(full_name='Manual workshop lead', email='new@example.test',
                          phone='+357 99 123456', business_name='Example Garage',
                          tags=['fleet'])
    result = asyncio.run(crm.create_manual_lead(body, user=user))
    assert result['id'] == saved['id']
    assert saved['first_source'] == 'manual'
    assert saved['creation_method'] == 'manual'
    assert saved['owner_user_id'] == 'rep-1'
    assert saved['email_key'] == 'new@example.test'
    assert saved['phone_key'] == '35799123456'
    assert saved['marketing_consent'] is False
    assert saved['marketing_consent_at'] is None
    assert saved['marketing_opt_in_pending'] is False
    assert activities[0]['kind'] == 'lead_created'


def test_manual_lead_rejects_duplicate_email(monkeypatch):
    class Contacts:
        async def find_one(self, query, projection):
            return {'id': 'existing-lead'}
    monkeypatch.setattr(crm, 'require', AsyncMock())
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'db', SimpleNamespace(crm_contacts=Contacts()))
    body = crm.LeadCreate(full_name='Duplicate lead', email='example@example.test')
    with pytest.raises(HTTPException) as error:
        asyncio.run(crm.create_manual_lead(body, user={'id': 'rep-1', 'roles': ['sales_rep']}))
    assert error.value.status_code == 409


def test_manual_lead_requires_a_real_contact_method(monkeypatch):
    monkeypatch.setattr(crm, 'require', AsyncMock())
    monkeypatch.setattr(crm, 'staff_crm_access', AsyncMock())
    monkeypatch.setattr(crm, 'db', SimpleNamespace(crm_contacts=SimpleNamespace(find_one=AsyncMock(return_value=None))))
    body = crm.LeadCreate(full_name='No contact method', phone='12')
    with pytest.raises(HTTPException) as error:
        asyncio.run(crm.create_manual_lead(body, user={'id': 'rep-1', 'roles': ['sales_rep']}))
    assert error.value.status_code == 422
