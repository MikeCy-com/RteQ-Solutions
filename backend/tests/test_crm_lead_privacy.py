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
