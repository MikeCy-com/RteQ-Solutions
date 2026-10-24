"""Idempotency and private-field checks for customer support replies."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_support_message_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import support
from support import Message


class MessageCollection:
    def __init__(self):
        self.rows = {}
        self.insert_count = 0

    async def find_one(self, query, projection):
        row = self.rows.get(query['request_key'])
        if not row:
            return None
        return {key: value for key, value in row.items() if projection.get(key)}

    async def insert_one(self, row):
        self.insert_count += 1
        self.rows[row['request_key']] = row


def test_support_reply_idempotency_replays_same_message_and_rejects_changed_body(monkeypatch):
    messages = MessageCollection()
    database = SimpleNamespace(ticket_messages=messages)
    notices = []
    audit_rows = []
    ticket = {'id': 'ticket-1', 'customer_id': 'customer-1', 'category': 'sales', 'status': 'open'}
    user = {'id': 'customer-user-1', 'name': 'Customer', 'roles': ['customer']}

    async def get_ticket(_user, _ticket_id):
        return dict(ticket)

    async def customer_record(_user, _customer_id, _permission):
        return {'id': 'customer-1'}

    async def allow(*_args, **_kwargs):
        return None

    async def audit(*args, **_kwargs):
        audit_rows.append(args)

    async def notify(*_args, **_kwargs):
        notices.append(True)

    monkeypatch.setattr(support, 'db', database)
    monkeypatch.setattr(support, 'get_ticket', get_ticket)
    monkeypatch.setattr(support, 'customer_record', customer_record)
    monkeypatch.setattr(support, 'rate_limit', allow)
    monkeypatch.setattr(support, 'audit', audit)
    monkeypatch.setattr(support, 'create_staff_support_reply_notice', notify)

    async def run():
        first = await support.ticket_message('ticket-1', Message(body='Please check this issue.'), user,
                                             idempotency_key='mobile-message-001')
        replay = await support.ticket_message('ticket-1', Message(body='Please check this issue.'), user,
                                              idempotency_key='mobile-message-001')
        assert first['id'] == replay['id']
        assert 'request_key' not in first and 'request_hash' not in first
        with pytest.raises(HTTPException) as conflict:
            await support.ticket_message('ticket-1', Message(body='Different message.'), user,
                                         idempotency_key='mobile-message-001')
        assert conflict.value.status_code == 409

    asyncio.run(run())

    assert messages.insert_count == 1
    assert len(notices) == 1
    assert len(audit_rows) == 1
