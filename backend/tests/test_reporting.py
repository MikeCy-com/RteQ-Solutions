from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

from admin import ReportExportRequest, _report_created_at_filter, _report_customer_query, _report_customer_record_query, _report_export_expiry, _report_export_scope_matches, _report_export_view, _render_customer_csv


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


def test_report_export_request_validates_dates_and_customer_id():
    request = ReportExportRequest(from_date=date(2026, 10, 1), to_date=date(2026, 10, 31), customer_id='customer-1')
    assert request.from_date == date(2026, 10, 1)
    assert request.customer_id == 'customer-1'


def test_report_export_views_never_expose_csv_payload_and_expiry_is_utc():
    payload = {'id': 'export-1', 'status': 'ready', 'csv_content': 'private customer data', 'row_count': 1,
        'customer_ids': ['private-customer-id'], 'filters': {'from': None, 'to': None, 'customer_id': 'private-customer-id'},
        'created_at': '2026-10-22T12:00:00+00:00', 'expires_at': datetime(2026, 10, 23, 12, tzinfo=timezone.utc)}
    view = _report_export_view(payload)
    assert 'csv_content' not in view and 'customer_ids' not in view
    assert 'customer_id' not in view['filters']
    assert _report_export_expiry(datetime(2026, 10, 23, 12)) == datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
    assert _report_export_expiry(payload['expires_at']) == payload['expires_at']
    assert _report_export_scope_matches(['c1', 'c2'], ['c1', 'c2', 'c3'])
    assert not _report_export_scope_matches(['c1', 'c2'], ['c1'])


def test_async_customer_csv_keeps_formula_injection_neutralization():
    csv_content = _render_customer_csv([{'business_name': '=Injected', 'email': '+formula@example.test', 'country_code': 'CY', 'status': 'active'}])
    assert csv_content.startswith('\ufeffBusiness,Email,Country,Status,Created at\r\n')
    assert "'=Injected,'+formula@example.test,CY,active," in csv_content
