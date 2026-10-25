"""Signed customer-originated email intake and reviewed conversion to support."""
import asyncio
import hashlib
import hmac
import json
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_inbound_support_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

import inbound_support
import support
from core import document


class FakeRequest:
    def __init__(self, body, headers=None):
        self.raw = body
        self.headers = headers or {'content-length': str(len(body)), 'content-type': 'application/json'}

    async def stream(self):
        yield self.raw


class MemoryInboundEmails:
    def __init__(self, rows=()):
        self.rows = [dict(row) for row in rows]

    async def find_one(self, query, projection=None):
        for row in self.rows:
            if all(row.get(key) == value for key, value in query.items() if not key.startswith('$')):
                return dict(row)
        return None

    async def insert_one(self, row):
        if any(saved['provider_message_id'] == row['provider_message_id'] for saved in self.rows):
            raise DuplicateKeyError('provider message already received')
        self.rows.append(dict(row))

    async def find_one_and_update(self, query, update, **_kwargs):
        for row in self.rows:
            if row.get('id') != query.get('id'):
                continue
            if any(row.get(key) != value for key, value in query.items() if key not in {'id', '$or'}):
                continue
            if '$or' in query and not any(all(row.get(key) == value for key, value in option.items()) for option in query['$or']):
                continue
            row.update(update.get('$set', {}))
            for key in update.get('$unset', {}):
                row.pop(key, None)
            return dict(row)
        return None

    async def update_one(self, query, update):
        row = await self.find_one(query)
        if row:
            stored = next(item for item in self.rows if item['id'] == row['id'])
            stored.update(update.get('$set', {}))
            for key in update.get('$unset', {}):
                stored.pop(key, None)
            return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


def _signed(body, secret):
    return 'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_signed_inbound_webhook_is_idempotent_and_rejects_changed_replays(monkeypatch):
    secret = 'S' * 48
    rows = MemoryInboundEmails()
    monkeypatch.setenv('INBOUND_SUPPORT_WEBHOOK_SECRET', secret)
    monkeypatch.setattr(inbound_support, 'db', SimpleNamespace(inbound_support_emails=rows))
    body = {'provider_message_id': '<mail-1@example.test>', 'sender_email': 'Workshop@Example.test',
        'sender_name': ' Workshop ', 'subject': 'Help with diagnostics', 'text_body': 'Please advise.\nThanks.'}
    first_body = json.dumps(body, separators=(',', ':')).encode()
    reordered_body = json.dumps(dict(reversed(list(body.items()))), indent=1).encode()

    async def run():
        first = await inbound_support.receive_inbound_email(FakeRequest(first_body), _signed(first_body, secret))
        replay = await inbound_support.receive_inbound_email(FakeRequest(reordered_body), _signed(reordered_body, secret))
        assert first['accepted'] is True and first['duplicate'] is False
        assert replay == {'accepted': True, 'duplicate': True, 'id': first['id']}
        assert rows.rows[0]['sender_email'] == 'workshop@example.test'
        assert rows.rows[0]['status'] == 'pending_review'
        changed = dict(body, text_body='Different content.')
        changed_body = json.dumps(changed).encode()
        with pytest.raises(HTTPException) as conflict:
            await inbound_support.receive_inbound_email(FakeRequest(changed_body), _signed(changed_body, secret))
        assert conflict.value.status_code == 409
        assert len(rows.rows) == 1

    asyncio.run(run())


def test_inbound_webhook_fails_closed_for_missing_secret_bad_signature_size_and_attachments(monkeypatch):
    rows = MemoryInboundEmails()
    monkeypatch.setattr(inbound_support, 'db', SimpleNamespace(inbound_support_emails=rows))
    body = json.dumps({'provider_message_id': 'm1', 'sender_email': 'x@example.test', 'subject': 'Help',
        'text_body': 'Please help.'}).encode()

    async def run():
        monkeypatch.delenv('INBOUND_SUPPORT_WEBHOOK_SECRET', raising=False)
        with pytest.raises(HTTPException) as unconfigured:
            await inbound_support.receive_inbound_email(FakeRequest(body))
        assert unconfigured.value.status_code == 503

        secret = 'T' * 48
        monkeypatch.setenv('INBOUND_SUPPORT_WEBHOOK_SECRET', secret)
        with pytest.raises(HTTPException) as bad_signature:
            await inbound_support.receive_inbound_email(FakeRequest(body), '0' * 64)
        assert bad_signature.value.status_code == 401

        oversized = FakeRequest(body, {'content-length': str(inbound_support.MAX_WEBHOOK_BYTES + 1), 'content-type': 'application/json'})
        with pytest.raises(HTTPException) as too_large:
            await inbound_support.receive_inbound_email(oversized, _signed(body, secret))
        assert too_large.value.status_code == 413

        with_attachment = json.dumps({'provider_message_id': 'm2', 'sender_email': 'x@example.test',
            'subject': 'Help', 'text_body': 'Please help.', 'attachments': ['unsafe.bin']}).encode()
        with pytest.raises(HTTPException) as invalid:
            await inbound_support.receive_inbound_email(FakeRequest(with_attachment), _signed(with_attachment, secret))
        assert invalid.value.status_code == 422
        assert rows.rows == []

    asyncio.run(run())


def test_customer_email_review_creates_one_customer_originated_ticket(monkeypatch):
    inbound = document(provider_message_id='mail-2', sender_email='workshop@example.test', sender_name='Workshop',
        subject='Diagnostic help', text_body='The scanner returns code P0300.', payload_hash='hash', status='pending_review',
        matched_customer_id=None, ticket_id=None)
    rows = MemoryInboundEmails([inbound])
    tickets = {}
    opened = []
    audits = []

    class Tickets:
        async def find_one(self, query, _projection=None):
            return dict(tickets[query['id']]) if query.get('id') in tickets else None

    async def allow(*_args, **_kwargs):
        return None

    async def customer(*_args, **_kwargs):
        return {'id': 'customer-1', 'business_name': 'Workshop Ltd', 'status': 'active'}

    async def open_ticket(body, user, **kwargs):
        opened.append((body, user, kwargs))
        ticket = {'id': 'ticket-1', 'customer_id': body.customer_id, 'subject': body.subject, 'status': 'open'}
        tickets[ticket['id']] = ticket
        return ticket

    async def audit(*args, **kwargs):
        audits.append((args, kwargs))

    monkeypatch.setattr(inbound_support, 'db', SimpleNamespace(inbound_support_emails=rows, tickets=Tickets()))
    monkeypatch.setattr(inbound_support, 'require', allow)
    monkeypatch.setattr(inbound_support, 'customer_record', customer)
    monkeypatch.setattr(inbound_support, 'audit', audit)
    monkeypatch.setattr(support, 'open_ticket', open_ticket)
    monkeypatch.setattr(support, 'ticket_view', lambda ticket, user: dict(ticket))
    user = {'id': 'staff-1', 'name': 'Support Agent', 'roles': ['customer_support']}
    body = inbound_support.CreateTicketFromEmail(customer_id='customer-1', subject='Diagnostic help', category='sales')

    async def run():
        first = await inbound_support.create_ticket_from_email(inbound['id'], body, user)
        replay = await inbound_support.create_ticket_from_email(inbound['id'], body, user)
        assert first['ticket']['id'] == replay['ticket']['id'] == 'ticket-1'
        assert rows.rows[0]['status'] == 'ticket_created'
        assert rows.rows[0]['matched_customer_id'] == 'customer-1'
        assert opened[0][0].description.endswith('The scanner returns code P0300.')
        assert opened[0][2]['source'] == 'inbound_email'
        assert opened[0][2]['staff_origin'] is True
        assert opened[0][2]['idempotency_scope'] == 'inbound-support'
        assert len(opened) == 1
        assert len(audits) == 1

    asyncio.run(run())


def test_staff_can_reject_unlinked_inbound_mail_with_audited_reason(monkeypatch):
    email = document(provider_message_id='mail-spam', sender_email='spam@example.test', sender_name='',
        subject='Unsolicited offer', text_body='Please buy these unrelated items.', payload_hash='hash',
        status='pending_review', matched_customer_id=None, ticket_id=None)
    rows = MemoryInboundEmails([email])
    audit_rows = []

    async def allow(*_args, **_kwargs):
        return None

    async def audit(*args, **kwargs):
        audit_rows.append((args, kwargs))

    monkeypatch.setattr(inbound_support, 'db', SimpleNamespace(inbound_support_emails=rows))
    monkeypatch.setattr(inbound_support, 'require', allow)
    monkeypatch.setattr(inbound_support, 'audit', audit)
    user = {'id': 'support-1', 'roles': ['customer_support']}
    body = inbound_support.RejectInboundEmail(reason='Unsolicited message, not a support request.')

    async def run():
        result = await inbound_support.reject_inbound_email(email['id'], body, user)
        assert result['status'] == 'rejected'
        assert rows.rows[0]['review_reason'] == body.reason
        assert audit_rows[0][0][1] == 'support.inbound_email_rejected'
        with pytest.raises(HTTPException) as conflict:
            await inbound_support.reject_inbound_email(email['id'], body, user)
        assert conflict.value.status_code == 409

    asyncio.run(run())
