"""File-order messages replay customer retries without exposing private keys."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_order_message_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

import file_workflow
from file_workflow import FileOrderMessage


class MessageCursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *_args):
        return self

    def limit(self, _limit):
        return self

    async def to_list(self, _length):
        return [dict(row) for row in self.rows]


class MessageCollection:
    def __init__(self):
        self.rows = []
        self.insert_count = 0

    async def find_one(self, query, projection):
        for row in self.rows:
            if all(row.get(key) == value for key, value in query.items()):
                return project(row, projection)
        return None

    def find(self, _query, projection):
        return MessageCursor([project(row, projection) for row in self.rows])

    async def insert_one(self, row):
        self.insert_count += 1
        if row.get('request_key') and any(existing.get('request_key') == row['request_key'] for existing in self.rows):
            raise DuplicateKeyError('duplicate file-order message request key')
        self.rows.append(dict(row))


def project(row, projection):
    if not projection:
        return dict(row)
    if any(value for key, value in projection.items() if key != '_id'):
        return {key: value for key, value in row.items() if projection.get(key)}
    return {key: value for key, value in row.items() if not projection.get(key)}


class OrderCollection:
    def __init__(self):
        self.update_count = 0

    async def update_one(self, *_args, **_kwargs):
        self.update_count += 1


def test_file_order_message_retries_replay_once_and_private_request_data_is_not_returned(monkeypatch):
    messages = MessageCollection()
    orders = OrderCollection()
    database = SimpleNamespace(file_order_messages=messages, file_orders=orders)
    audited = []
    order = {'id': 'order-1', 'customer_id': 'customer-1', 'order_no': 'FS-ORDER1'}
    user = {'id': 'customer-user-1', 'name': 'Customer', 'roles': ['customer']}

    async def order_detail(_order_id, _user):
        return dict(order)

    async def customer_record(_user, _customer_id, _permission):
        return {'id': 'customer-1'}

    async def audit(*args, **_kwargs):
        audited.append(args)

    monkeypatch.setattr(file_workflow, 'db', database)
    monkeypatch.setattr(file_workflow, 'order_detail', order_detail)
    monkeypatch.setattr(file_workflow, 'customer_record', customer_record)
    monkeypatch.setattr(file_workflow, 'audit', audit)

    async def run():
        first = await file_workflow.create_file_order_message(
            'order-1', FileOrderMessage(body='Please update me.'), user,
            idempotency_key='mobile-file-message-001',
        )
        replay = await file_workflow.create_file_order_message(
            'order-1', FileOrderMessage(body='Please update me.'), user,
            idempotency_key='mobile-file-message-001',
        )
        assert first['id'] == replay['id']
        assert 'request_key' not in first and 'request_hash' not in first

        with pytest.raises(HTTPException) as conflict:
            await file_workflow.create_file_order_message(
                'order-1', FileOrderMessage(body='A different message.'), user,
                idempotency_key='mobile-file-message-001',
            )
        assert conflict.value.status_code == 409

        response = await file_workflow.file_order_messages('order-1', user)
        assert len(response['messages']) == 1
        assert 'request_key' not in response['messages'][0]
        assert 'request_hash' not in response['messages'][0]

    asyncio.run(run())

    assert messages.insert_count == 1
    assert orders.update_count == 1
    assert len(audited) == 1
