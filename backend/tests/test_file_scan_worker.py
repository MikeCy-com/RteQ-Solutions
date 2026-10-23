"""Pure checks for durable file-scan queue policy."""
import os
from datetime import datetime

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_scan_worker_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from file_scan_worker import MAX_ATTEMPTS, _iso_after, retry_delay, scan_job_due_filter
from storage import scan_status_for_return_code


def test_file_scan_claim_filter_includes_pending_retries_and_expired_leases():
    query = scan_job_due_filter('2026-10-23T10:00:00+00:00')
    assert {'state': {'$in': ['pending', 'pending_retry']}} in query['$and'][0]['$or']
    assert {'state': 'processing', 'lease_until': {'$lte': '2026-10-23T10:00:00+00:00'}} in query['$and'][0]['$or']
    assert {'attempts': {'$lt': MAX_ATTEMPTS}} in query['$and']


def test_file_scan_claim_can_target_one_job():
    query = scan_job_due_filter('2026-10-23T10:00:00+00:00', 'scan-job-1')
    assert {'id': 'scan-job-1'} in query['$and']


def test_file_scan_retries_use_bounded_exponential_delay():
    assert retry_delay(1) == 30
    assert retry_delay(4) == 240
    assert retry_delay(MAX_ATTEMPTS) == 3600
    assert _iso_after(30, base=datetime.fromisoformat('2026-10-23T10:00:00+00:00')) == '2026-10-23T10:00:30+00:00'


def test_clamav_compatible_scanner_codes_fail_closed():
    assert scan_status_for_return_code(0) == 'clean'
    assert scan_status_for_return_code(1) == 'rejected'
    try:
        scan_status_for_return_code(2)
    except RuntimeError:
        pass
    else:
        raise AssertionError('Scanner infrastructure errors must remain quarantined.')

