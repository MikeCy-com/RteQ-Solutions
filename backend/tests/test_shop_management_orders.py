from datetime import date

import pytest
from pydantic import ValidationError

from shop_management import OrderInternalNote, _add_dealer_revenue, _net_collected_minor, _order_query, _report_window


def test_shop_order_filters_keep_the_server_scope_and_use_escaped_search():
    scope = {'dealer_org_id': 'dealer-1', 'buyer_customer_id': {'$in': ['customer-1']}}
    query = _order_query(scope, q='A+[B]', payment_status='paid', fulfilment_status='shipped',
                         product_id='product-1', assigned_user_id='staff-1')
    assert query['$and'][0] == scope
    assert query['$and'][1]['$or'][1]['order_no']['$regex'] == r'A\+\[B\]'
    assert {'payment_status': 'paid'} in query['$and']
    assert {'fulfilment_status': 'shipped'} in query['$and']
    assert {'items.product_id': 'product-1'} in query['$and']
    assert {'assigned_user_id': 'staff-1'} in query['$and']


def test_shop_order_date_filters_are_utc_and_end_date_is_inclusive():
    query = _order_query({}, start_date=date(2026, 1, 2), end_date=date(2026, 1, 3))
    assert query['$and'][1]['created_at']['$gte'] == '2026-01-02T00:00:00+00:00'
    assert query['$and'][2]['created_at']['$lt'] == '2026-01-04T00:00:00+00:00'


def test_internal_order_notes_require_revision_and_trim_whitespace():
    payload = OrderInternalNote(revision=0, note='  Return call requested  ')
    assert payload.note == 'Return call requested'
    with pytest.raises(ValidationError):
        OrderInternalNote(note='Missing revision')


def test_net_collected_uses_verified_total_less_provider_refunds():
    assert _net_collected_minor({'amount_total_minor': 1200, 'total_minor': 1000, 'refunded_minor': 200}) == 1000
    assert _net_collected_minor({'total_minor': 900}) == 900
    assert _net_collected_minor({}) == 0


def test_shop_dashboard_period_uses_the_users_local_calendar_days():
    assert _report_window(date(2026, 7, 1), date(2026, 7, 1), {'timezone': 'Europe/Nicosia'}) == (
        '2026-06-30T21:00:00+00:00', '2026-07-01T21:00:00+00:00')


def test_dealer_channel_sales_sum_only_each_dealers_currency_and_net_collections():
    totals = {}
    _add_dealer_revenue(totals, {'dealer_org_id': 'dealer-1', 'amount_total_minor': 1200, 'refunded_minor': 200}, 'EUR')
    _add_dealer_revenue(totals, {'dealer_org_id': 'dealer-1', 'amount_total_minor': 500}, 'EUR')
    _add_dealer_revenue(totals, {'dealer_org_id': 'dealer-2', 'amount_total_minor': 700}, 'USD')
    _add_dealer_revenue(totals, {'amount_total_minor': 900}, 'EUR')
    assert totals[('dealer-1', 'EUR')]['orders'] == 2
    assert totals[('dealer-1', 'EUR')]['net_collected_minor'] == 1500
    assert totals[('dealer-2', 'USD')]['net_collected_minor'] == 700
