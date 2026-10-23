"""Pure scheduling checks for the durable AI outbox dispatcher."""
import os
from datetime import datetime, timezone

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_outbox_worker_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from outbox_worker import MAX_ATTEMPTS, _iso_after, ai_consumer_due_filter, retry_delay


def test_ai_event_queue_claims_unprocessed_due_and_expired_leases_only():
    query = ai_consumer_due_filter('2026-10-23T10:00:00+00:00')
    clauses = query['$and']
    status = next(item['$or'] for item in clauses if '$or' in item and any('consumers.ai.status' in branch for branch in item['$or']))
    assert {'consumers.ai': {'$exists': False}} in status
    assert {'consumers.ai.status': {'$in': ['pending', 'pending_retry']}} in status
    assert {'consumers.ai.status': 'processing', 'consumers.ai.lease_until': {'$lte': '2026-10-23T10:00:00+00:00'}} in status
    assert {'consumers.ai.status': 'processed'} not in status
    assert {'consumers.ai.status': 'failed'} not in status


def test_ai_event_retry_filter_caps_attempts_and_can_be_bound_to_one_event():
    query = ai_consumer_due_filter('2026-10-23T10:00:00+00:00', event_id='event-1')
    assert {'id': 'event-1'} in query['$and']
    assert {'$or': [{'consumers.ai.attempts': {'$exists': False}}, {'consumers.ai.attempts': {'$lt': MAX_ATTEMPTS}}]} in query['$and']
    due = next(item['$or'] for item in query['$and'] if any('consumers.ai.retry_at' in branch for branch in item.get('$or', [])))
    assert {'consumers.ai.retry_at': {'$lte': '2026-10-23T10:00:00+00:00'}} in due


def test_iso_after_uses_utc_and_preserves_the_supplied_base_time():
    base = datetime(2026, 10, 23, 10, 0, tzinfo=timezone.utc)
    assert _iso_after(5, base) == '2026-10-23T10:00:05+00:00'


def test_ai_event_retries_back_off_and_have_a_fixed_cap():
    assert [retry_delay(i) for i in (1, 2, 3, 8)] == [5, 10, 20, 640]
    assert retry_delay(20) == 3600

