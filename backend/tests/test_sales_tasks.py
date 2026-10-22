"""Validation and scope-query tests for Sales follow-up tasks."""
import os
from datetime import date

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from sales import SalesTaskCreate, SalesTaskUpdate, sales_task_query, sales_task_report_match, sales_task_report_pipeline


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


def test_follow_up_report_groups_by_owner_and_uses_explicit_date_windows():
    pipeline = sales_task_report_pipeline(
        '2026-01-01T00:00:00+00:00', '2026-02-01T00:00:00+00:00', '2026-01-15', '2026-01-22',
    )
    assert pipeline[0]['$match'] == sales_task_report_match(
        '2026-01-01T00:00:00+00:00', '2026-02-01T00:00:00+00:00',
    )
    group = pipeline[1]['$group']
    assert group['_id'] == {'$ifNull': ['$owner_user_id', '']}
    assert group['open_tasks']['$sum']['$cond'][0] == {'$eq': ['$status', 'open']}
    assert {'$lt': ['$due_at', '2026-01-15']} in group['overdue_open_tasks']['$sum']['$cond'][0]['$and']
    assert {'$gte': ['$due_at', '2026-01-15']} in group['due_in_next_7_days']['$sum']['$cond'][0]['$and']
    assert {'$lte': ['$due_at', '2026-01-22']} in group['due_in_next_7_days']['$sum']['$cond'][0]['$and']
    assert {'$lt': ['$created_at', '2026-02-01T00:00:00+00:00']} in group['created_in_month']['$sum']['$cond'][0]['$and']
    completion_filter = group['completed_in_month']['$sum']['$cond'][0]['$and']
    assert {'$eq': ['$status', 'completed']} in completion_filter
    assert {'$gte': ['$completed_at', '2026-01-01T00:00:00+00:00']} in completion_filter


def test_follow_up_report_match_scopes_owner_and_keeps_open_workload():
    query = sales_task_report_match(
        '2026-01-01T00:00:00+00:00', '2026-02-01T00:00:00+00:00', 'rep-1',
    )
    assert {'owner_user_id': 'rep-1'} in query['$and']
    assert {'status': 'open'} in query['$and'][0]['$or']
    assert {'created_at': {'$gte': '2026-01-01T00:00:00+00:00', '$lt': '2026-02-01T00:00:00+00:00'}} in query['$and'][0]['$or']
