"""Validation and scope-query tests for Sales follow-up tasks."""
import os
from datetime import date

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from sales import SalesTaskCreate, SalesTaskUpdate, sales_task_query


def test_task_creation_defaults_to_openable_task_with_normal_priority():
    task = SalesTaskCreate(title='Call the workshop')
    assert task.priority == 'normal'
    assert task.opportunity_id is None
    assert task.due_at is None


@pytest.mark.parametrize('payload', [
    {'title': 'x'},
    {'title': 'A' * 201},
    {'title': 'Call the workshop', 'owner_user_id': None},
    {'title': 'Call the workshop', 'priority': 'urgent'},
])
def test_task_creation_rejects_invalid_fields(payload):
    with pytest.raises(ValidationError):
        SalesTaskCreate(**payload)


def test_task_updates_require_a_revision_and_reject_null_status():
    with pytest.raises(ValidationError):
        SalesTaskUpdate(status='completed')
    with pytest.raises(ValidationError):
        SalesTaskUpdate(revision=1, status=None)
    assert SalesTaskUpdate(revision=3, due_at=None).revision == 3


def test_task_query_keeps_owner_scope_and_escapes_search_terms():
    scope = {'owner_user_id': 'rep-1'}
    query = sales_task_query(scope, status='open', overdue_only=True, q='A+[B]', today=date(2026, 1, 5))
    assert query['$and'][0] == scope
    assert {'status': 'open'} in query['$and']
    assert {'due_at': {'$lt': '2026-01-05'}} in query['$and']
    assert query['$and'][-1]['$or'][0]['title']['$regex'] == r'A\+\[B\]'


def test_task_query_date_window_is_inclusive_and_completed_filter_is_explicit():
    query = sales_task_query({}, status='completed', due_from=date(2026, 1, 1), due_to=date(2026, 1, 31))
    assert {'status': 'completed'} in query['$and']
    assert {'due_at': {'$gte': '2026-01-01'}} in query['$and']
    assert {'due_at': {'$lte': '2026-01-31'}} in query['$and']


def test_overdue_filter_excludes_completed_tasks_even_when_all_statuses_requested():
    query = sales_task_query({}, status='all', overdue_only=True, today=date(2026, 1, 5))
    assert {'status': 'open'} in query['$and']
