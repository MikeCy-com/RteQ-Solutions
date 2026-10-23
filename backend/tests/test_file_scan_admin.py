"""Pure checks for safe failed-file-scan review and bounded manual retries."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_scan_admin_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from file_scan_admin import MAX_MANUAL_RETRIES, RetryFileScan, failed_scan_query, failed_scan_summary, manual_retry_query


def test_failed_scan_review_only_selects_failed_jobs_and_caps_retries():
    assert failed_scan_query() == {'state': 'failed'}
    query = manual_retry_query('job-1')
    assert {'id': 'job-1'} in query['$and']
    assert {'manual_retry_count': {'$lt': MAX_MANUAL_RETRIES}} in query['$and'][2]['$or']


def test_failed_scan_summary_omits_customer_and_file_content():
    summary = failed_scan_summary({
        'id': 'job-1', 'asset_id': 'asset-1', 'customer_id': 'customer-secret',
        'original_filename': 'private.bin', 'storage_path': 'private/object', 'data': b'private',
        'failed_at': '2026-10-23T10:00:00+00:00', 'attempts': 8,
        'last_error_code': 'ScannerTimeout',
    })
    assert summary == {
        'id': 'job-1', 'asset_id': 'asset-1', 'failed_at': '2026-10-23T10:00:00+00:00',
        'attempts': 8, 'last_error_code': 'ScannerTimeout', 'manual_retry_count': 0,
        'manual_retry_limit': 3, 'retryable': True,
    }
    assert not {'customer_id', 'original_filename', 'storage_path', 'data'} & summary.keys()


def test_failed_scan_summary_disables_retry_after_limit():
    summary = failed_scan_summary({'id': 'job-2', 'manual_retry_count': 3})
    assert summary['manual_retry_count'] == MAX_MANUAL_RETRIES
    assert summary['retryable'] is False


def test_file_scan_retry_requires_a_bounded_reason():
    assert RetryFileScan(reason='Scanner database repaired').reason == 'Scanner database repaired'
    with pytest.raises(ValidationError):
        RetryFileScan(reason='short')
    with pytest.raises(ValidationError):
        RetryFileScan(reason='x' * 501)

