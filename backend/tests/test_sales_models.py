"""Focused schema and lifecycle checks for the first Sales pipeline increment."""
import csv,io,os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from fastapi import HTTPException
from core import PERMISSIONS

from sales import OpportunityCreate, OpportunityUpdate, SalesOrderAttributionUpdate, SalesTargetUpdate, WebsiteLeadConversion, _sales_csv_cell, _sales_partner_report_csv, _sales_product_report_csv, _sales_target_csv, _sales_target_order_query, opportunity_closed_at, opportunity_status, project, sales_customer_counts_pipeline, sales_month_bounds, sales_partner_performance_pipeline, sales_product_performance_pipeline, summarize_closed_outcomes, summarize_pipeline, summarize_pipeline_sources, summarize_quote_outcomes, summarize_salesperson_shop_orders, summarize_verified_shop_orders, validate_active_stage, validate_order_attribution, validate_pipeline_stages, validate_stage_removal, validate_stage_transition, website_enquiry_opportunity_values


def test_opportunity_create_defaults_and_values():
    row = OpportunityCreate(title='Workshop scanner', company_name='Example Garage', estimated_value_minor=125000)
    assert row.source == 'manual'
    assert row.currency == 'EUR'
    assert row.contact_name == ''
    assert row.estimated_value_minor == 125000


def test_opportunity_create_accepts_affiliate_as_a_lead_source():
    row = OpportunityCreate(title='Workshop scanner', company_name='Example Garage', source='affiliate')
    assert row.source == 'affiliate'


@pytest.mark.parametrize('payload', [
    {'title': 'x', 'company_name': 'Example', 'contact_name': 'Alex'},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'estimated_value_minor': -1},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'probability': 101},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'source': 'unknown'},
])
def test_opportunity_create_rejects_invalid_data(payload):
    with pytest.raises(ValidationError):
        OpportunityCreate(**payload)


def test_website_lead_conversion_builds_a_zero_value_unlinked_website_opportunity():
    body = WebsiteLeadConversion(title=' Website: Dyno request ', company_name=' Example Garage ', owner_user_id='rep-1')
    row = website_enquiry_opportunity_values(
        {'id': 'enquiry-1', 'name': ' Alex Driver ', 'email': 'Alex@example.com', 'message': 'Need tuning support.'},
        body, {'id': 'rep-1', 'name': 'Sales Rep'}, 'EUR', {'key': 'new'},
    )

    assert row['title'] == 'Website: Dyno request'
    assert row['company_name'] == 'Example Garage'
    assert row['contact_name'] == 'Alex Driver'
    assert row['contact_email'] == 'alex@example.com'
    assert row['source'] == 'website'
    assert row['source_enquiry_id'] == 'enquiry-1'
    assert row['customer_id'] is None
    assert row['estimated_value_minor'] == 0
    assert row['currency'] == 'EUR'
    assert row['owner_user_id'] == 'rep-1'
    assert row['stage'] == 'new'
    assert row['status'] == 'open'


def test_website_lead_conversion_rejects_blank_fields_and_bad_source_email():
    with pytest.raises(ValidationError):
        WebsiteLeadConversion(title='   ', company_name='Garage')
    body = WebsiteLeadConversion(title='Website enquiry', company_name='Garage')
    with pytest.raises(HTTPException):
        website_enquiry_opportunity_values(
            {'id': 'enquiry-2', 'email': 'not-an-email'}, body,
            {'id': 'rep-1', 'name': 'Sales Rep'}, 'EUR', {'key': 'new'},
        )


def test_only_sales_managers_receive_website_lead_conversion_permission():
    assert 'sales.leads.convert' in PERMISSIONS['sales_manager']
    assert 'sales.leads.convert' not in PERMISSIONS['sales_rep']
    assert 'sales.leads.convert' in PERMISSIONS['admin']
    assert 'sales.leads.convert' in PERMISSIONS['super_admin']


def test_update_requires_optimistic_revision():
    with pytest.raises(ValidationError):
        OpportunityUpdate(stage='qualified')
    assert OpportunityUpdate(revision=2, stage='qualified').revision == 2


@pytest.mark.parametrize(('stage', 'status'), [('new', 'open'), ('negotiation', 'open'), ('won', 'won'), ('lost', 'lost')])
def test_stage_status_lifecycle(stage, status):
    assert opportunity_status(stage) == status


def test_closed_outcome_cannot_be_switched_without_reopening():
    with pytest.raises(HTTPException) as error:
        validate_stage_transition('lost', 'won', manager=True)
    assert error.value.status_code == 409


def test_only_manager_can_reopen_closed_opportunity():
    with pytest.raises(HTTPException) as error:
        validate_stage_transition('won', 'qualified', manager=False)
    assert error.value.status_code == 409
    validate_stage_transition('won', 'qualified', manager=True)


def test_projection_never_returns_mongo_internal_id():
    assert project({'id': 'opp-1', '_id': 'private', 'title': 'Opportunity'}) == {'id': 'opp-1', 'title': 'Opportunity'}


def test_pipeline_dashboard_keeps_currencies_separate_and_excludes_closed_outcomes_from_forecast():
    summary = summarize_pipeline([
        {'stage': 'qualified', 'estimated_value_minor': 10000, 'currency': 'EUR', 'probability': 50},
        {'stage': 'negotiation', 'estimated_value_minor': 10000, 'currency': 'USD', 'probability': 25},
        {'stage': 'won', 'estimated_value_minor': 70000, 'currency': 'EUR', 'probability': 100},
        {'stage': 'lost', 'estimated_value_minor': 30000, 'currency': 'GBP', 'probability': 100},
    ])

    assert summary['stages']['qualified']['estimated_values_by_currency'] == {'EUR': 10000}
    assert summary['stages']['won']['estimated_values_by_currency'] == {'EUR': 70000}
    assert summary['open_opportunity_count'] == 2
    assert summary['open_weighted_estimate_by_currency'] == {'EUR': 5000, 'USD': 2500}
    assert summary['closed_outcomes']['won']['count'] == 1
    assert summary['closed_outcomes']['lost']['estimated_values_by_currency'] == {'GBP': 30000}
    assert summary['won_opportunity_count'] == 1
    assert summary['closed_opportunity_count'] == 2
    assert summary['win_rate_percentage'] == 50.0


def test_pipeline_win_rate_is_none_until_an_opportunity_is_closed():
    assert summarize_pipeline([])['win_rate_percentage'] is None
    summary = summarize_pipeline([
        {'stage': 'won', 'estimated_value_minor': 100, 'currency': 'EUR', 'probability': 100},
        {'stage': 'lost', 'estimated_value_minor': 100, 'currency': 'EUR', 'probability': 100},
        {'stage': 'new', 'estimated_value_minor': 100, 'currency': 'EUR', 'probability': 0},
    ])
    assert summary['win_rate_percentage'] == 50.0
    assert summary['closed_opportunity_count'] == 2


def test_quote_conversion_and_response_rates_use_sent_quote_versions():
    summary = summarize_quote_outcomes(sent_count=16, accepted_count=1, declined_count=1)

    assert summary == {
        'sent_quote_count': 16,
        'accepted_quote_count': 1,
        'declined_quote_count': 1,
        'pending_quote_response_count': 14,
        'quote_conversion_rate_percentage': 6.3,
        'quote_response_rate_percentage': 12.5,
    }
    empty = summarize_quote_outcomes(0, 0, 0)
    assert empty['quote_conversion_rate_percentage'] is None
    assert empty['quote_response_rate_percentage'] is None


def test_quote_outcome_counts_are_clamped_to_sent_versions():
    summary = summarize_quote_outcomes(sent_count=2, accepted_count=4, declined_count=3)
    assert summary['accepted_quote_count'] == 2
    assert summary['declined_quote_count'] == 0
    assert summary['pending_quote_response_count'] == 0
    assert summary['quote_conversion_rate_percentage'] == 100.0


def test_pipeline_source_summary_separates_currency_and_closed_estimates_from_open_forecasts():
    summary = summarize_pipeline_sources([
        {'source': 'website', 'stage': 'qualified', 'estimated_value_minor': 12000, 'currency': 'EUR', 'probability': 50},
        {'source': 'website', 'stage': 'won', 'estimated_value_minor': 3000, 'currency': 'EUR', 'probability': 100},
        {'source': 'social', 'stage': 'lost', 'estimated_value_minor': 4000, 'currency': 'USD', 'probability': 100},
        {'source': 'partner', 'stage': 'new', 'estimated_value_minor': 900, 'currency': 'USD', 'probability': 25},
        {'source': 'legacy', 'stage': 'new', 'estimated_value_minor': 101, 'currency': 'invalid', 'probability': 100},
        {'source': {'legacy': True}, 'stage': 'new', 'estimated_value_minor': 99, 'currency': 'EUR', 'probability': 100},
    ])

    assert summary['website'] == {
        'opportunity_count': 2, 'open_count': 1, 'won_count': 1, 'lost_count': 0,
        'estimated_values_by_currency': {'EUR': 15000},
        'weighted_open_estimate_by_currency': {'EUR': 6000},
    }
    assert summary['social']['weighted_open_estimate_by_currency'] == {}
    assert summary['social']['lost_count'] == 1
    assert summary['partner']['weighted_open_estimate_by_currency'] == {'USD': 225}
    assert summary['other']['estimated_values_by_currency'] == {'EUR': 200}


def test_closed_outcome_report_filters_by_close_month_and_keeps_currencies_separate():
    report = summarize_closed_outcomes([
        {'id': 'won-1', 'stage': 'won', 'status': 'won', 'closed_at': '2026-10-05T12:00:00+00:00', 'currency': 'EUR', 'estimated_value_minor': 15000},
        {'id': 'lost-1', 'stage': 'lost', 'status': 'lost', 'closed_at': '2026-10-20T09:00:00+00:00', 'currency': 'USD', 'estimated_value_minor': 25000},
        {'id': 'won-2', 'stage': 'won', 'status': 'won', 'closed_at': '2026-11-01T00:00:00+00:00', 'currency': 'EUR', 'estimated_value_minor': 10000},
        {'id': 'undated', 'stage': 'lost', 'status': 'lost', 'currency': 'EUR', 'estimated_value_minor': 5000},
        {'id': 'open', 'stage': 'new', 'status': 'open', 'currency': 'EUR', 'estimated_value_minor': 5000},
    ], '2026-10')

    assert report['outcomes']['won'] == {'count': 1, 'estimated_values_by_currency': {'EUR': 15000}}
    assert report['outcomes']['lost'] == {'count': 1, 'estimated_values_by_currency': {'USD': 25000}}
    assert report['win_rate_percentage'] == 50.0
    assert report['missing_close_date_count'] == 1


def test_legacy_close_date_uses_latest_matching_terminal_stage_activity():
    row = {'stage': 'won', 'status': 'won'}
    events = [
        {'summary': 'Stage changed from negotiation to won.', 'created_at': '2025-12-01T10:00:00+00:00'},
        {'summary': 'Stage changed from won to qualified.', 'created_at': '2026-01-01T10:00:00+00:00'},
        {'stage_outcome': 'lost', 'created_at': '2026-02-01T10:00:00+00:00'},
        {'stage_outcome': 'won', 'created_at': '2026-03-01T10:00:00+00:00'},
    ]
    assert opportunity_closed_at(row, events) == '2026-03-01T10:00:00+00:00'


def test_actual_shop_collection_report_uses_only_verified_orders_and_keeps_currency_separate():
    totals = summarize_verified_shop_orders([
        {'verified_source': 'provider_api', 'payment_status': 'paid', 'currency': 'EUR', 'subtotal_minor': 1000, 'amount_total_minor': 1230, 'items': [{'quantity': 2}]},
        {'verified_source': 'provider_api', 'payment_status': 'partially_refunded', 'currency': 'EUR', 'subtotal_minor': 500, 'amount_total_minor': 615, 'refunded_minor': 200, 'items': [{'quantity': 3}]},
        {'verified_source': 'provider_api', 'payment_status': 'refunded', 'currency': 'USD', 'subtotal_minor': 800, 'amount_total_minor': 900, 'refunded_minor': 900, 'items': [{'quantity': 1}]},
        {'verified_source': 'provider_api', 'payment_status': 'pending', 'currency': 'EUR', 'subtotal_minor': 99999, 'amount_total_minor': 99999},
        {'payment_status': 'paid', 'currency': 'EUR', 'subtotal_minor': 99999, 'amount_total_minor': 99999},
    ])

    assert totals['EUR'] == {
        'verified_order_count': 2,
        'gross_merchandise_minor': 1500,
        'provider_refunded_minor': 200,
        'net_collected_minor': 1645,
        'units_sold': 5,
        'average_gross_merchandise_minor': 750,
    }
    assert totals['USD']['net_collected_minor'] == 0
    assert totals['USD']['verified_order_count'] == 1
    assert totals['USD']['units_sold'] == 1
    assert totals['USD']['average_gross_merchandise_minor'] == 800


def test_actual_shop_collection_report_does_not_treat_unknown_currency_as_eur():
    totals = summarize_verified_shop_orders([
        {'verified_source': 'provider_api', 'payment_status': 'paid', 'currency': '???', 'amount_total_minor': 5000},
        {'verified_source': 'provider_api', 'payment_status': 'paid', 'amount_total_minor': 5000},
        {'verified_source': 'provider_api', 'payment_status': 'paid', 'currency': ' eur ', 'amount_total_minor': 1200},
    ])

    assert totals == {
        'EUR': {
            'verified_order_count': 1,
            'gross_merchandise_minor': 0,
            'provider_refunded_minor': 0,
            'net_collected_minor': 1200,
            'units_sold': 0,
            'average_gross_merchandise_minor': 0,
        },
    }


def test_sales_customer_count_pipeline_uses_verified_history_and_returns_only_aggregates():
    report_query = {
        'verified_source': 'provider_api', 'verified_at': {'$gte': '2026-10-01', '$lt': '2026-11-01'},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    pipeline = sales_customer_counts_pipeline(report_query, '2026-10-01')

    assert pipeline[0] == {'$match': report_query}
    assert pipeline[1] == {'$match': {'customer_id': {'$type': 'string', '$ne': ''}}}
    assert pipeline[2] == {'$group': {'_id': '$customer_id'}}
    lookup = pipeline[3]['$lookup']
    assert lookup['from'] == 'checkout_orders'
    prior_match = lookup['pipeline'][0]['$match']['$expr']['$and']
    assert {'$eq': ['$customer_id', '$$customer_id']} in prior_match
    assert {'$lt': ['$verified_at', '2026-10-01']} in prior_match
    assert {'$eq': ['$verified_source', 'provider_api']} in prior_match
    assert {'$in': ['$payment_status', ['paid', 'refunded', 'partially_refunded']]} in prior_match
    assert pipeline[-1] == {'$project': {'_id': 0, 'new_customer_count': 1, 'returning_customer_count': 1}}


def test_product_performance_pipeline_uses_verified_shop_orders_and_aggregates_order_product_lines():
    query = {
        'verified_source': 'provider_api',
        'verified_at': {'$gte': '2026-10-01T00:00:00+00:00', '$lt': '2026-11-01T00:00:00+00:00'},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    pipeline = sales_product_performance_pipeline(query, page=2, page_size=25)

    assert pipeline[0] == {'$match': query}
    assert pipeline[1] == {'$unwind': '$items'}
    assert pipeline[2]['$match']['items.product_id'] == {'$type': 'string', '$ne': ''}
    assert pipeline[3]['$group']['_id'] == {
        'order_id': '$id', 'product_id': '$items.product_id',
        'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}},
    }
    assert pipeline[3]['$group']['gross_merchandise_minor'] == {
        '$sum': {'$multiply': ['$items.price_minor', '$items.quantity']},
    }
    assert pipeline[4]['$group']['verified_order_count'] == {'$sum': 1}
    assert pipeline[5]['$facet']['items'][1:3] == [{'$skip': 25}, {'$limit': 25}]
    assert 'customer_id' not in str(pipeline)
    assert pipeline[-1]['$facet']['summary'] == [{'$count': 'total'}]


def test_product_performance_csv_is_currency_separated_and_neutralizes_formulas():
    csv_text = _sales_product_report_csv('2026-10', [{
        'product_id': 'product-1', 'title': '=HYPERLINK("unsafe")', 'sku': 'TOOL-1',
        'brand_id': 'brand-1', 'category_ids': ['category-a'], 'currency': 'EUR',
        'verified_order_count': 2, 'units_sold': 3, 'gross_merchandise_minor': 12500,
    }])
    rows = list(csv.reader(io.StringIO(csv_text.lstrip('\ufeff'))))

    assert rows[0][-3:] == ['Verified order count', 'Units sold', 'Original gross merchandise amount']
    assert rows[1] == ['2026-10', 'product-1', "'=HYPERLINK(\"unsafe\")", 'TOOL-1', 'brand-1',
        'category-a', 'EUR', '2', '3', '125.00']


def test_partner_performance_pipeline_uses_verified_partner_orders_without_buyer_fields():
    query = {
        'verified_source': 'provider_api',
        'verified_at': {'$gte': '2026-10-01T00:00:00+00:00', '$lt': '2026-11-01T00:00:00+00:00'},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    pipeline = sales_partner_performance_pipeline(query, page=2, page_size=25)

    assert pipeline[0]['$match'] == {**query, 'dealer_org_id': {'$type': 'string', '$ne': ''}}
    projection = pipeline[1]['$project']
    assert projection['net_collected_minor']['$max'][1]['$subtract'][0] == {
        '$ifNull': ['$amount_total_minor', {'$ifNull': ['$total_minor', 0]}],
    }
    assert '$reduce' in str(projection['units_sold'])
    assert pipeline[2]['$group']['verified_order_count'] == {'$sum': 1}
    assert pipeline[3]['$lookup']['from'] == 'organizations'
    assert pipeline[3]['$lookup']['pipeline'] == [{'$project': {'_id': 0, 'name': 1, 'type': 1}}]
    assert pipeline[5]['$match'] == {'organization.type': {'$in': ['dealer', 'reseller']}}
    assert pipeline[6]['$facet']['items'][1:3] == [{'$skip': 25}, {'$limit': 25}]
    assert 'customer_id' not in str(pipeline)
    assert 'order_id' not in str(pipeline)


def test_partner_performance_csv_keeps_currency_and_net_collection_fields_separate():
    csv_text = _sales_partner_report_csv('2026-10', [{
        'dealer_org_id': 'partner-1', 'dealer_name': '=External Partner', 'currency': 'EUR',
        'verified_order_count': 2, 'gross_merchandise_minor': 12500,
        'provider_refunded_minor': 500, 'net_collected_minor': 14000, 'units_sold': 3,
    }])
    rows = list(csv.reader(io.StringIO(csv_text.lstrip('\ufeff'))))

    assert rows[0][0:4] == ['Payment month (UTC)', 'Partner organization ID', 'Partner', 'Currency']
    assert rows[1] == ['2026-10', 'partner-1', "'=External Partner", 'EUR', '2', '125.00',
        '5.00', '140.00', '3']


def test_actual_sales_report_permission_is_not_granted_to_sales_representatives():
    assert 'sales.reports.view' in PERMISSIONS['sales_manager']
    assert {'sales.view', 'sales.targets.view', 'sales.targets.manage', 'sales.opportunities.assign'} <= PERMISSIONS['super_admin']
    assert {'sales.view', 'sales.targets.view', 'sales.targets.manage'} <= PERMISSIONS['admin']
    assert 'sales.reports.view' not in PERMISSIONS['sales_rep']
    assert 'sales.targets.view' in PERMISSIONS['sales_manager']
    assert 'sales.targets.manage' in PERMISSIONS['sales_manager']
    assert 'sales.targets.view' in PERMISSIONS['sales_rep']
    assert 'sales.targets.manage' not in PERMISSIONS['sales_rep']


def test_sales_target_month_boundaries_and_positive_amount_validation():
    assert sales_month_bounds('2026-12') == ('2026-12-01T00:00:00+00:00', '2027-01-01T00:00:00+00:00')
    with pytest.raises(HTTPException):
        sales_month_bounds('2026-13')
    with pytest.raises(ValidationError):
        SalesTargetUpdate(target_minor=0, revision=0)
    assert SalesTargetUpdate(target_minor=10000, revision=0).target_minor == 10000


def test_sales_target_can_be_scoped_to_a_salesperson():
    target = SalesTargetUpdate(target_minor=10000, revision=2, owner_user_id='rep-1')
    assert target.owner_user_id == 'rep-1'


def test_sales_target_csv_preserves_currency_scope_and_net_refund_math():
    csv_text = _sales_target_csv({
        'period': '2026-10', 'owner_user_id': 'rep-1',
        'targets': [{'currency': 'EUR', 'target_minor': 50000}],
        'actuals_by_currency': {'EUR': {
            'verified_order_count': 2, 'gross_merchandise_minor': 42000,
            'provider_refunded_minor': 4500, 'net_collected_minor': 37500,
            'units_sold': 5, 'average_gross_merchandise_minor': 21000,
        }, 'USD': {'verified_order_count': 1, 'gross_merchandise_minor': 10000,
            'provider_refunded_minor': 0, 'net_collected_minor': 10000,
            'units_sold': 1, 'average_gross_merchandise_minor': 10000}},
        'customer_counts': {'new_customer_count': 1, 'returning_customer_count': 2},
    })
    rows = list(csv.reader(io.StringIO(csv_text.lstrip('\ufeff'))))
    assert rows[0][0:4] == ['Period', 'Scope', 'Owner user ID', 'Currency']
    assert rows[1] == ['2026-10', 'salesperson', 'rep-1', 'EUR', '500.00', '2', '420.00', '45.00', '375.00', '75.00', '5', '210.00', '', '']
    assert rows[2][0:4] == ['2026-10', 'salesperson', 'rep-1', 'USD']
    assert rows[2][4] == '' and rows[2][8] == '100.00' and rows[2][9] == ''
    assert rows[2][10:] == ['1', '100.00', '', '']
    assert rows[3] == ['2026-10', 'salesperson', 'rep-1', 'Customers (all currencies)', '', '', '', '', '', '', '', '', '1', '2']
    assert _sales_csv_cell('=HYPERLINK("unsafe")') == "'=HYPERLINK(\"unsafe\")"


def test_order_attribution_requires_an_explicit_opportunity_value():
    with pytest.raises(ValidationError):
        SalesOrderAttributionUpdate(revision=0)
    assert SalesOrderAttributionUpdate(revision=2, opportunity_id=None).opportunity_id is None


def test_salesperson_target_counts_only_explicit_active_attributions_and_net_refunds():
    orders = [
        {'id': 'order-1', 'verified_source': 'provider_api', 'payment_status': 'partially_refunded', 'currency': 'EUR', 'amount_total_minor': 1500, 'subtotal_minor': 1200, 'refunded_minor': 400},
        {'id': 'order-2', 'verified_source': 'provider_api', 'payment_status': 'paid', 'currency': 'EUR', 'amount_total_minor': 900, 'subtotal_minor': 800},
        {'id': 'order-3', 'verified_source': 'provider_api', 'payment_status': 'paid', 'currency': 'USD', 'amount_total_minor': 1000, 'subtotal_minor': 900},
        {'id': 'order-4', 'verified_source': 'provider_api', 'payment_status': 'pending', 'currency': 'EUR', 'amount_total_minor': 5000},
    ]
    attributions = [
        {'order_id': 'order-1', 'owner_user_id': 'rep-1', 'status': 'active'},
        {'order_id': 'order-2', 'owner_user_id': 'rep-2', 'status': 'active'},
        {'order_id': 'order-3', 'owner_user_id': 'rep-1', 'status': 'removed'},
        {'order_id': 'order-4', 'owner_user_id': 'rep-1', 'status': 'active'},
    ]
    result = summarize_salesperson_shop_orders(orders, attributions, 'rep-1')
    assert result['EUR']['net_collected_minor'] == 1100
    assert result['EUR']['provider_refunded_minor'] == 400
    assert result['EUR']['verified_order_count'] == 1
    assert 'USD' not in result


def test_sales_history_query_is_bound_to_attributed_verified_orders_and_payment_month():
    query = _sales_target_order_query(['order-1', 'order-2'], '2026-10-01T00:00:00+00:00', '2026-11-01T00:00:00+00:00')
    assert query['id'] == {'$in': ['order-1', 'order-2']}
    assert query['verified_source'] == 'provider_api'
    assert query['verified_at'] == {'$gte': '2026-10-01T00:00:00+00:00', '$lt': '2026-11-01T00:00:00+00:00'}
    assert query['payment_status'] == {'$in': ['paid', 'refunded', 'partially_refunded']}


def test_order_attribution_requires_provider_payment_same_customer_and_won_opportunity():
    order = {'verified_source': 'provider_api', 'payment_status': 'paid', 'customer_id': 'customer-1', 'verified_at': '2026-10-21T12:00:00+00:00'}
    opportunity = {'customer_id': 'customer-1', 'stage': 'won', 'status': 'won', 'owner_user_id': 'rep-1'}
    assert validate_order_attribution(order, opportunity) == {'owner_user_id': 'rep-1', 'payment_month': '2026-10'}
    for invalid_order, invalid_opportunity in [
        ({**order, 'verified_source': 'redirect'}, opportunity),
        ({**order, 'customer_id': 'customer-2'}, opportunity),
        (order, {**opportunity, 'stage': 'negotiation'}),
    ]:
        with pytest.raises(HTTPException):
            validate_order_attribution(invalid_order, invalid_opportunity)


def test_weighted_forecast_uses_half_up_minor_unit_rounding_and_zero_probability():
    summary = summarize_pipeline([
        {'stage': 'new', 'estimated_value_minor': 1, 'currency': 'eur', 'probability': 50},
        {'stage': 'contacted', 'estimated_value_minor': 1, 'currency': 'EUR', 'probability': 0},
    ])

    assert summary['open_weighted_estimate_by_currency'] == {'EUR': 1}


def test_pipeline_stage_configuration_keeps_required_outcomes_and_allows_custom_open_stages():
    configured = [
        {'key': 'new', 'label_en': 'New lead', 'label_el': 'Νέο ενδιαφέρον', 'outcome': 'open'},
        {'key': 'demo_booked', 'label_en': 'Demo booked', 'label_el': 'Προγραμματισμένη επίδειξη', 'outcome': 'open'},
        {'key': 'won', 'label_en': 'Won', 'label_el': 'Κερδισμένη', 'outcome': 'won'},
        {'key': 'lost', 'label_en': 'Lost', 'label_el': 'Χαμένη', 'outcome': 'lost'},
    ]
    assert validate_pipeline_stages(configured) == configured
    assert validate_active_stage('demo_booked', configured) is None
    summary = summarize_pipeline([{'stage': 'demo_booked', 'estimated_value_minor': 500, 'currency': 'EUR', 'probability': 40}], configured)
    assert summary['stages']['demo_booked']['count'] == 1


@pytest.mark.parametrize('stages', [
    [
        {'key': 'new', 'label_en': 'New', 'label_el': 'Νέο', 'outcome': 'open'},
        {'key': 'new', 'label_en': 'Repeat', 'label_el': 'Επαναλαμβανόμενο', 'outcome': 'open'},
        {'key': 'won', 'label_en': 'Won', 'label_el': 'Κερδισμένη', 'outcome': 'won'},
        {'key': 'lost', 'label_en': 'Lost', 'label_el': 'Χαμένη', 'outcome': 'lost'},
    ],
    [
        {'key': 'new', 'label_en': 'New', 'label_el': 'Νέο', 'outcome': 'open'},
        {'key': 'contacted', 'label_en': 'Contacted', 'label_el': 'Σε επικοινωνία', 'outcome': 'open'},
        {'key': 'won', 'label_en': 'Won', 'label_el': 'Κερδισμένη', 'outcome': 'won'},
    ],
])
def test_pipeline_stage_configuration_rejects_duplicate_or_missing_terminal_stages(stages):
    with pytest.raises(HTTPException):
        validate_pipeline_stages(stages)


def test_opportunities_cannot_be_moved_to_a_stage_that_is_no_longer_configured():
    with pytest.raises(HTTPException) as error:
        validate_active_stage('deleted_stage', [
            {'key': 'new'}, {'key': 'won'}, {'key': 'lost'},
        ])
    assert error.value.status_code == 422


def test_pipeline_stage_removal_is_rejected_while_opportunities_still_use_it():
    with pytest.raises(HTTPException) as error:
        validate_stage_removal({'qualified', 'requirements'}, ['requirements'])
    assert error.value.status_code == 409


def test_pipeline_stage_removal_allows_unused_stages():
    assert validate_stage_removal({'qualified'}, []) is None
