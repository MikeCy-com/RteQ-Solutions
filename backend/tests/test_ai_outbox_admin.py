"""Pure checks for the restricted AI dead-letter review surface."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_ai_outbox_admin_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from ai_outbox_admin import RetryAIEvent, dead_letter_query, dead_letter_summary


def test_dead_letter_filter_is_limited_to_failed_ai_consumer():
    assert dead_letter_query() == {'consumers.ai.status': 'failed'}


def test_dead_letter_summary_contains_only_bounded_operational_metadata():
    summary = dead_letter_summary({
        'id': 'event-1', 'kind': 'knowledge.updated', 'created_at': '2026-10-23T10:00:00+00:00',
        'customer_id': 'private-customer-id', 'payload': {'secret': 'private'},
        'consumers': {'ai': {'failed_at': '2026-10-23T10:05:00+00:00', 'attempts': 8,
                             'last_failure_code': 'MongoTimeout'}}
    })
    assert summary == {
        'id': 'event-1', 'kind': 'knowledge.updated', 'created_at': '2026-10-23T10:00:00+00:00',
        'failed_at': '2026-10-23T10:05:00+00:00', 'attempts': 8, 'last_failure_code': 'MongoTimeout'
    }
    assert 'customer_id' not in summary and 'payload' not in summary


def test_manual_retry_requires_a_bounded_nonblank_audit_reason():
    assert RetryAIEvent(reason='Reviewed after checking index').reason == 'Reviewed after checking index'
    with pytest.raises(ValidationError):
        RetryAIEvent(reason='short')
    with pytest.raises(ValidationError):
        RetryAIEvent(reason='x' * 501)
