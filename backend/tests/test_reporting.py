from datetime import date

import pytest
from fastapi import HTTPException

from admin import _report_created_at_filter, _report_customer_query, _report_customer_record_query


def test_report_date_range_is_inclusive_by_utc_calendar_day():
    assert _report_created_at_filter(date(2026, 10, 1), date(2026, 10, 31)) == {
        'created_at': {
            '$gte': '2026-10-01T00:00:00+00:00',
            '$lt': '2026-11-01T00:00:00+00:00',
        }
    }
    assert _report_created_at_filter() == {}


def test_report_date_range_rejects_reversed_and_overflowing_dates():
    with pytest.raises(HTTPException) as reversed_range:
        _report_created_at_filter(date(2026, 11, 1), date(2026, 10, 31))
    assert reversed_range.value.status_code == 422
    with pytest.raises(HTTPException) as overflow:
        _report_created_at_filter(None, date.max)
    assert overflow.value.status_code == 422


def test_report_customer_queries_keep_the_authorized_scope_and_date_filter():
    scope = {'organization_id': 'org-1'}
    created = {'created_at': {'$gte': '2026-10-01T00:00:00+00:00'}}
    assert _report_customer_query(['c1', 'c2'], created) == {
        'customer_id': {'$in': ['c1', 'c2']}, **created
    }
    assert _report_customer_query(['c1'], created, 'c1') == {
        'customer_id': 'c1', **created
    }
    assert _report_customer_record_query(scope, created, 'c1') == {
        '$and': [scope, created, {'id': 'c1'}]
    }
    with pytest.raises(HTTPException) as out_of_scope:
        _report_customer_query(['c1'], created, 'other')
    assert out_of_scope.value.status_code == 404
