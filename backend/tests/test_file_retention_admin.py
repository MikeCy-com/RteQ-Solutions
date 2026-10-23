"""Coverage for retention defaults and fail-closed review decisions."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_retention_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from finance_files import FILE_ASSET_CATEGORIES_BY_ROLE, retention_metadata_for_file_asset
from file_retention_admin import RetentionReview, retention_review_query, retention_review_row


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
