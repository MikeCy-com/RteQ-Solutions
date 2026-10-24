"""Coverage for retention defaults and fail-closed review decisions."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_retention_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from finance_files import FILE_ASSET_CATEGORIES_BY_ROLE, retention_metadata_for_file_asset
from file_retention_admin import (
    RetentionReview, decode_retention_cursor, encode_retention_cursor, retention_after_query,
    retention_cursor_context, retention_review_query, retention_review_row,
)


def test_file_service_categories_default_to_manual_review_without_deletion():
    for role, categories in FILE_ASSET_CATEGORIES_BY_ROLE.items():
        for category in categories:
            assert retention_metadata_for_file_asset(role, category) == {
                'retention_policy': 'retain_until_manual_review',
                'retention_review_status': 'pending',
            }
    with pytest.raises(ValueError):
        retention_metadata_for_file_asset('input', 'return_file')


def test_manual_review_queue_selects_pending_and_legacy_unreviewed_files():
    query = retention_review_query()
    assert query['is_deleted'] == {'$ne': True}
    assert {'retention_review_status': 'pending'} in query['$or']
    assert {'retention_review_status': {'$exists': False}} in query['$or']


def test_retention_cursor_is_signed_bound_to_user_and_page_context():
    row = {'id': 'asset-2', 'asset_kind': 'file_asset', 'created_at': '2026-10-23T10:00:00+00:00'}
    context = retention_cursor_context(50, 'reviewer-1')
    token = encode_retention_cursor(row, context, 'reviewer-1')
    assert decode_retention_cursor(token, context, 'reviewer-1')['id'] == 'asset-2'
    with pytest.raises(HTTPException) as wrong_user:
        decode_retention_cursor(token, context, 'reviewer-2')
    assert wrong_user.value.status_code == 400
    with pytest.raises(HTTPException) as wrong_context:
        decode_retention_cursor(token, retention_cursor_context(100, 'reviewer-1'), 'reviewer-1')
    assert wrong_context.value.status_code == 400
    middle = len(token) // 2
    tampered = token[:middle] + ('A' if token[middle] != 'A' else 'B') + token[middle + 1:]
    with pytest.raises(HTTPException):
        decode_retention_cursor(tampered, context, 'reviewer-1')


def test_retention_keyset_query_orders_ties_across_asset_collections():
    after = {'created_at': '2026-10-23T10:00:00+00:00', 'asset_kind': 'file_asset', 'id': 'asset-2'}
    same_collection = retention_after_query(after, 'file_asset')
    assert {'created_at': after['created_at'], 'id': {'$gt': 'asset-2'}} in same_collection['$or']
    later_collection = retention_after_query(after, 'ticket_attachment')
    assert {'created_at': after['created_at']} in later_collection['$or']


def test_retention_review_rows_exclude_private_storage_and_customer_identifiers():
    row = retention_review_row({
        'id': 'asset-1', 'order_id': 'order-1', 'customer_id': 'customer-secret',
        'original_filename': 'working.bin', 'status': 'clean', 'size': 4096,
        'created_at': '2026-10-23T10:00:00+00:00', 'role': 'output',
        'category': 'working_version', 'storage_path': 'private/object', 'sha256': 'secret',
    }, 'file_asset')
    assert row['asset_kind'] == 'file_asset'
    assert row['order_id'] == 'order-1'
    assert row['category'] == 'working_version'
    assert not {'customer_id', 'storage_path', 'sha256'} & row.keys()


def test_review_requires_a_meaningful_reason():
    assert RetentionReview(reason='Customer confirmed retain').reason == 'Customer confirmed retain'
    with pytest.raises(ValidationError):
        RetentionReview(reason='keep')


@pytest.mark.parametrize(('asset_kind', 'collection_name'), [
    ('file_asset', 'file_assets'),
    ('ticket_attachment', 'ticket_attachments'),
])
def test_review_records_retain_decision_without_deleting_private_asset(monkeypatch, asset_kind, collection_name):
    import asyncio
    from types import SimpleNamespace
    import file_retention_admin

    class Collection:
        def __init__(self):self.update=None
        async def find_one(self, query, projection=None):
            assert query['$and'][0] == {'id': 'asset-1'}
            return {'id': 'asset-1', 'record_version': 1}
        async def update_one(self, query, update):
            self.query=query;self.update=update
            return SimpleNamespace(modified_count=1)

    collection=Collection();audits=[]
    class Database:
        def __getitem__(self, name):
            assert name == collection_name
            return collection
    async def no_op(*args, **kwargs):return None
    async def record_audit(*args, **kwargs):audits.append((args,kwargs))
    monkeypatch.setattr(file_retention_admin,'db',Database())
    monkeypatch.setattr(file_retention_admin,'require',no_op)
    monkeypatch.setattr(file_retention_admin,'audit',record_audit)
    monkeypatch.setattr(file_retention_admin,'now',lambda:'2026-10-24T10:00:00+00:00')
    result=asyncio.run(file_retention_admin.mark_file_retained_after_review(
        asset_kind,'asset-1',RetentionReview(reason='Review completed; retain pending legal check'),
        {'id':'admin-1'}))

    assert result['retention_review_status'] == 'reviewed_retained'
    assert result['retention_review_decision'] == 'retain'
    assert collection.update['$set']['retention_policy'] == 'retain_until_manual_review'
    assert collection.update['$set']['retention_reviewed_by'] == 'admin-1'
    assert collection.update['$inc'] == {'record_version': 1}
    assert '$unset' not in collection.update and '$pull' not in collection.update
    assert audits[0][0][1] == 'file.retention_reviewed'


def test_retention_review_pages_cover_both_collections_without_skipping_timestamp_ties(monkeypatch):
    import asyncio
    import file_retention_admin

    def matches(query, row):
        for key, expected in query.items():
            if key == '$and':
                if not all(matches(part, row) for part in expected):
                    return False
            elif key == '$or':
                if not any(matches(part, row) for part in expected):
                    return False
            elif isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == '$ne' and row.get(key) == value:
                        return False
                    if operator == '$exists' and ((key in row) != value):
                        return False
                    if operator == '$gt' and (row.get(key) is None or row[key] <= value):
                        return False
            elif row.get(key) != expected:
                return False
        return True

    class MemoryCursor:
        def __init__(self, rows):
            self.rows = rows
            self.max_rows = None
        def sort(self, fields):
            for field, direction in reversed(fields):
                self.rows.sort(key=lambda row: row.get(field, ''), reverse=direction < 0)
            return self
        def limit(self, count):
            self.max_rows = count
            return self
        async def to_list(self, count):
            return self.rows[:min(count, self.max_rows or count)]

    class MemoryCollection:
        def __init__(self, rows):
            self.rows = rows
        def find(self, query, projection=None):
            return MemoryCursor([row.copy() for row in self.rows if matches(query, row)])

    rows = {
        'file_assets': [
            {'id': 'asset-1', 'created_at': '2026-10-23T10:00:00+00:00', 'retention_review_status': 'pending',
             'original_filename': 'original.bin', 'status': 'clean', 'size': 100},
            {'id': 'asset-2', 'created_at': '2026-10-23T10:00:00+00:00', 'retention_review_status': 'pending',
             'original_filename': 'working.bin', 'status': 'clean', 'size': 200},
            {'id': 'asset-3', 'created_at': '2026-10-23T11:00:00+00:00', 'retention_review_status': 'pending',
             'original_filename': 'delivery.bin', 'status': 'clean', 'size': 300},
        ],
        'ticket_attachments': [
            {'id': 'ticket-1', 'created_at': '2026-10-23T10:00:00+00:00', 'retention_review_status': 'pending',
             'original_filename': 'diagnostic.pdf', 'status': 'quarantined', 'size': 400},
            {'id': 'ticket-2', 'created_at': '2026-10-23T12:00:00+00:00', 'retention_review_status': 'pending',
             'original_filename': 'scan.pdf', 'status': 'clean', 'size': 500},
            {'id': 'deleted', 'created_at': '2026-10-23T09:00:00+00:00', 'retention_review_status': 'pending',
             'is_deleted': True, 'original_filename': 'deleted.pdf', 'status': 'clean', 'size': 600},
        ],
    }

    class MemoryDatabase:
        def __getitem__(self, name):
            return MemoryCollection(rows[name])

    async def no_op(*args, **kwargs):
        return None

    monkeypatch.setattr(file_retention_admin, 'db', MemoryDatabase())
    monkeypatch.setattr(file_retention_admin, 'require', no_op)
    first = asyncio.run(file_retention_admin.pending_file_retention_review_page(2, None, {'id': 'reviewer-1'}))
    second = asyncio.run(file_retention_admin.pending_file_retention_review_page(2, first['next_cursor'], {'id': 'reviewer-1'}))
    third = asyncio.run(file_retention_admin.pending_file_retention_review_page(2, second['next_cursor'], {'id': 'reviewer-1'}))
    assert [row['id'] for row in first['items']] == ['asset-1', 'asset-2']
    assert [row['id'] for row in second['items']] == ['ticket-1', 'asset-3']
    assert [row['id'] for row in third['items']] == ['ticket-2']
    assert first['next_cursor'] and second['next_cursor'] and third['next_cursor'] is None
    assert not any(row['id'] == 'deleted' for row in first['items'] + second['items'] + third['items'])
