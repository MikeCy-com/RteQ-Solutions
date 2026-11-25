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


def test_scan_audit_is_insert_only_and_identical_retries_are_safe(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from pymongo.errors import DuplicateKeyError
    import file_scan_worker as worker
    job={'id':'job-1','asset_kind':'file_asset'}
    asset={'id':'asset-1','size':100}
    existing={'action':'file.scan_result_detected','entity_type':'file_asset','entity_id':'asset-1',
              'after':{'scan_status':'clean','size':100}}
    collection=SimpleNamespace(insert_one=AsyncMock(),find_one=AsyncMock(return_value=existing))
    monkeypatch.setattr(worker,'db',SimpleNamespace(audit_events=collection))
    asyncio.run(worker._record_scan_result(job,asset,'clean'))
    row=collection.insert_one.call_args.args[0]
    assert row['id']=='file-scan:job-1'
    assert row['after']==existing['after']
    collection.insert_one.side_effect=DuplicateKeyError('duplicate')
    asyncio.run(worker._record_scan_result(job,asset,'clean'))
    try:
        asyncio.run(worker._record_scan_result(job,asset,'rejected'))
    except RuntimeError as exc:
        assert 'Conflicting immutable scan audit result' in str(exc)
    else:
        raise AssertionError('Conflicting audit result must fail closed.')
