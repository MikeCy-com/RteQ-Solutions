from datetime import date
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from shop_management import OrderInternalNote, _add_dealer_revenue, _best_sellers_pipeline, _net_collected_minor, _order_query, _report_window, _taxonomy_sales_pipeline
from shop_policy import order_projection


def test_verified_checkout_shipping_address_is_visible_to_scoped_customer_and_staff_only():
    row={
        'id':'order-1','shipping_address':{'name':'Customer Name','line1':'1 Main Street','country_code':'CY'},
        'shipping_address_verified':True,'shipping_address_issue':None,
        'shipping_address_source':'stripe_checkout','shipping_address_countries':['CY'],
        'internal_note':'staff-only',
    }

    customer=order_projection(row,{'roles':['customer'],'permissions':['shop.orders.view']})
    staff=order_projection(row,{'roles':['admin'],'permissions':['shop.orders.view']})

    assert customer['shipping_address']==row['shipping_address']
    assert 'shipping_address_verified' not in customer
    assert 'shipping_address_issue' not in customer
    assert 'shipping_address_source' not in customer
    assert 'shipping_address_countries' not in customer
    assert 'internal_note' not in customer
    assert staff['shipping_address_verified'] is True
    assert staff['shipping_address_issue'] is None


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


def test_shop_orders_can_filter_to_provider_verified_records_for_report_drilldown():
    query = _order_query({}, payment_status='paid', product_id='product-1', provider_verified=True)
    assert {'payment_status': 'paid'} in query['$and']
    assert {'items.product_id': 'product-1'} in query['$and']
    assert {'verified_source': 'provider_api'} in query['$and']


def test_shop_orders_can_filter_by_immutable_report_taxonomy_ids():
    query = _order_query({}, brand_id='brand-1', category_id='category-1')
    assert {'items.brand_id': 'brand-1'} in query['$and']
    assert {'items.category_ids': 'category-1'} in query['$and']
    unassigned = _order_query({}, brand_unassigned=True, category_unassigned=True)
    assert {'$or': [{'items.brand_id': None}, {'items.brand_id': {'$exists': False}}]} in unassigned['$and']
    assert {'$or': [{'items.category_ids': None}, {'items.category_ids': {'$exists': False}}, {'items.category_ids': []}]} in unassigned['$and']


def test_shop_order_date_filters_are_utc_and_end_date_is_inclusive():
    query = _order_query({}, start_date=date(2026, 1, 2), end_date=date(2026, 1, 3))
    assert query['$and'][1]['created_at']['$gte'] == '2026-01-02T00:00:00+00:00'
    assert query['$and'][2]['created_at']['$lt'] == '2026-01-04T00:00:00+00:00'


def test_shop_order_date_filters_can_match_dashboard_local_calendar_window():
    query = _order_query({}, start_date=date(2026, 7, 1), end_date=date(2026, 7, 1), zone=ZoneInfo('Europe/Nicosia'))
    assert query['$and'][1]['created_at']['$gte'] == '2026-06-30T21:00:00+00:00'
    assert query['$and'][2]['created_at']['$lt'] == '2026-07-01T21:00:00+00:00'


def test_best_sellers_use_verified_paid_order_line_snapshots_and_separate_currencies():
    pipeline = _best_sellers_pipeline({'dealer_org_id': 'dealer-1'}, '2026-07-01T00:00:00+00:00', '2026-08-01T00:00:00+00:00')
    query = pipeline[0]['$match']['$and']
    assert query[0] == {'dealer_org_id': 'dealer-1'}
    assert {'verified_source': 'provider_api'} in query
    assert {'payment_status': 'paid'} in query
    group = pipeline[3]['$group']
    assert group['_id']['product_id'] == '$items.product_id'
    assert group['_id']['currency'] == {'$toUpper': {'$ifNull': ['$currency', 'EUR']}}
    assert group['units_sold']['$sum'] == {'$ifNull': ['$items.quantity', 0]}
    assert pipeline[4]['$sort']['units_sold'] == -1
    assert pipeline[5]['$limit'] == 10
    without_prices = _best_sellers_pipeline({}, 'start', 'end', include_amounts=False)
    assert 'gross_merchandise_minor' not in without_prices[3]['$group']


def test_category_sales_deduplicate_category_ids_and_preserve_unassigned_lines():
    pipeline = _taxonomy_sales_pipeline({}, 'start', 'end', 'category')
    assert {'verified_source': 'provider_api'} in pipeline[0]['$match']['$and']
    assert {'payment_status': 'paid'} in pipeline[0]['$match']['$and']
    assert pipeline[3]['$set']['items.category_ids'] == {'$setUnion': [{'$ifNull': ['$items.category_ids', []]}, []]}
    assert pipeline[4]['$unwind'] == {'path': '$items.category_ids', 'preserveNullAndEmptyArrays': True}
    assert pipeline[5]['$group']['_id']['currency'] == {'$toUpper': {'$ifNull': ['$currency', 'EUR']}}
    assert pipeline[7]['$lookup']['from'] == 'product_categories'
    assert pipeline[-1]['$project']['title']['$ifNull'][1]['en'] == 'Unassigned category'


def test_brand_sales_keep_unassigned_lines_and_omit_amounts_without_pricing_permission():
    pipeline = _taxonomy_sales_pipeline({}, 'start', 'end', 'brand', include_amounts=False)
    assert pipeline[3]['$group']['_id']['taxonomy_id'] == '$items.brand_id'
    assert 'gross_merchandise_minor' not in pipeline[3]['$group']
    assert pipeline[5]['$lookup']['from'] == 'brands'
    assert pipeline[-1]['$project']['title']['$ifNull'][1]['en'] == 'Unassigned brand'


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
