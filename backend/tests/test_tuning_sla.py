"""Tests for configured file-service target deadlines and queue summaries."""
import os
from datetime import datetime,timezone
import pytest
from pydantic import ValidationError

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_tuning_sla_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from finance_files import Service,service_deadline
from file_workflow import tuning_sla_summary


def test_service_turnaround_target_is_optional_and_bounded():
    base={'name':{'en':'Diagnostics','el':'Διαγνωστικά'},'description':{'en':'','el':''},'token_price':0,'category':'Diagnostics'}
    assert Service(**base).turnaround_target_hours is None
    assert Service(**base,turnaround_target_hours=72).turnaround_target_hours==72
    with pytest.raises(ValidationError):Service(**base,turnaround_target_hours=0)
    with pytest.raises(ValidationError):Service(**base,turnaround_target_hours=9000)


def test_service_deadline_uses_calendar_hours_and_preserves_timezone():
    assert service_deadline('2026-10-22T10:00:00+00:00', 24) == '2026-10-23T10:00:00+00:00'
    assert service_deadline('2026-10-22T10:00:00Z', None) is None


def test_queue_sla_marks_any_overdue_open_item_and_uses_earliest_deadline():
    row = {
        'status': 'working',
        'items': [
            {'state': 'working', 'sla_due_at': '2026-10-22T09:00:00+00:00'},
            {'state': 'quality_review', 'sla_due_at': '2026-10-22T12:00:00+00:00'},
            {'state': 'fulfilled', 'sla_due_at': '2026-10-20T12:00:00+00:00'},
        ],
    }
    now = datetime(2026, 10, 22, 10, 0, tzinfo=timezone.utc)

    assert tuning_sla_summary(row, now) == {
        'sla_due_at': '2026-10-22T09:00:00+00:00',
        'sla_overdue': True,
    }


def test_queue_sla_ignores_completed_orders_and_revisions_after_first_delivery():
    at = datetime(2026, 10, 22, 10, 0, tzinfo=timezone.utc)
    completed = {'status': 'fulfilled', 'items': [{'state': 'fulfilled', 'sla_due_at': '2026-10-20T10:00:00+00:00'}]}
    revision = {'status': 'revision_requested', 'items': [{'state': 'revision_requested', 'fulfilled_at': '2026-10-21T10:00:00+00:00', 'sla_due_at': '2026-10-20T10:00:00+00:00'}]}

    assert tuning_sla_summary(completed, at) == {'sla_due_at': None, 'sla_overdue': False}
    assert tuning_sla_summary(revision, at) == {'sla_due_at': None, 'sla_overdue': False}
