"""Direct-sales pipeline on top of the shared customer and product records."""
import csv,io,re
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field, field_validator, model_validator

from auth import current_user
from core import db, Input, Result, document, now, fail, require, permissions, audit, customer_record, rate_limit
from pymongo.errors import DuplicateKeyError
from business_notification_events import emit_business_notice

router = APIRouter(prefix='/sales')
STAGES = ('new', 'contacted', 'qualified', 'requirements', 'quote_sent', 'negotiation', 'won', 'lost')
DEFAULT_STAGE_DEFINITIONS = [
    {'key': 'new', 'label_en': 'New', 'label_el': 'Νέο', 'outcome': 'open'},
    {'key': 'contacted', 'label_en': 'Contacted', 'label_el': 'Σε επικοινωνία', 'outcome': 'open'},
    {'key': 'qualified', 'label_en': 'Qualified', 'label_el': 'Κατάλληλος πελάτης', 'outcome': 'open'},
    {'key': 'requirements', 'label_en': 'Requirements', 'label_el': 'Απαιτήσεις', 'outcome': 'open'},
    {'key': 'quote_sent', 'label_en': 'Quote Sent', 'label_el': 'Η προσφορά στάλθηκε', 'outcome': 'open'},
    {'key': 'negotiation', 'label_en': 'Negotiation', 'label_el': 'Διαπραγμάτευση', 'outcome': 'open'},
    {'key': 'won', 'label_en': 'Won', 'label_el': 'Κερδισμένη', 'outcome': 'won'},
    {'key': 'lost', 'label_en': 'Lost', 'label_el': 'Χαμένη', 'outcome': 'lost'},
]
SALES_ROLES = {'super_admin', 'admin', 'sales_manager', 'sales_rep'}
SALES_SOURCES = {'website', 'social', 'email', 'phone', 'referral', 'event', 'campaign', 'partner', 'affiliate', 'manual'}


def opportunity_status(stage):
    return {'won': 'won', 'lost': 'lost'}.get(stage, 'open')


def validate_stage_transition(old_stage, next_stage, manager):
    closed = {'won', 'lost'}
    if old_stage in closed and next_stage in closed and next_stage != old_stage:
        fail(409, 'REOPEN_REQUIRED', 'Reopen the opportunity before changing its closed outcome.')
    if old_stage in closed and next_stage not in closed and not manager:
        fail(409, 'CLOSED_OPPORTUNITY', 'Ask a Sales Manager to reopen a closed opportunity.')


def is_manager(user):
    return 'sales.opportunities.assign' in permissions(user)


async def scoped_query(user):
    await require(user, 'sales.opportunities.view')
    if is_manager(user):
        return {}
    if 'sales_rep' in user.get('roles', []):
        return {'owner_user_id': user['id']}
    fail(403, 'SALES_SCOPE_REQUIRED', 'Sales records are limited to assigned opportunities.')


async def scoped_record(user, opportunity_id):
    scope = await scoped_query(user)
    row = await db.sales_opportunities.find_one({'$and': [scope, {'id': opportunity_id}]}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Opportunity not found.')
    return row


class OpportunityCreate(Input):
    title: str = Field(min_length=3, max_length=200)
    company_name: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(default='', max_length=160)
    contact_email: str = Field(default='', max_length=254)
    contact_phone: str = Field(default='', max_length=60)
    customer_id: str | None = None
    source: Literal['website', 'social', 'email', 'phone', 'referral', 'event', 'campaign', 'partner', 'affiliate', 'manual'] = 'manual'
    business_segment: str = Field(default='', max_length=120)
    product_ids: list[str] = Field(default_factory=list, max_length=50)
    estimated_value_minor: int = Field(default=0, ge=0, le=10000000000)
    currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    probability: int = Field(default=10, ge=0, le=100)
    expected_close_at: date | None = None
    next_action_at: date | None = None
    priority: Literal['low', 'normal', 'high'] = 'normal'
    next_action: str = Field(default='', max_length=1000)
    competitors: str = Field(default='', max_length=500)
    owner_user_id: str | None = None


class WebsiteLeadConversion(Input):
    title: str = Field(min_length=3,max_length=200)
    company_name: str = Field(min_length=1,max_length=200)
    owner_user_id: str | None = Field(default=None,max_length=100)
    priority: Literal['low','normal','high']='normal'
    next_action: str = Field(default='Reply to website enquiry',max_length=1000)

    @field_validator('title','company_name')
    @classmethod
    def strip_required_text(cls,value):
        value=value.strip()
        if not value:raise ValueError('This field is required.')
        return value

    @field_validator('next_action')
    @classmethod
    def strip_next_action(cls,value):
        return value.strip()


class OpportunityUpdate(Input):
    revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=3, max_length=200)
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, min_length=1, max_length=160)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=60)
    customer_id: str | None = None
    source: Literal['website', 'social', 'email', 'phone', 'referral', 'event', 'campaign', 'partner', 'manual'] | None = None
    business_segment: str | None = Field(default=None, max_length=120)
    product_ids: list[str] | None = Field(default=None, max_length=50)
    estimated_value_minor: int | None = Field(default=None, ge=0, le=10000000000)
    probability: int | None = Field(default=None, ge=0, le=100)
    expected_close_at: date | None = None
    next_action_at: date | None = None
    priority: Literal['low', 'normal', 'high'] | None = None
    next_action: str | None = Field(default=None, max_length=1000)
    competitors: str | None = Field(default=None, max_length=500)
    stage: str | None = Field(default=None, min_length=2, max_length=40, pattern=r'^[a-z][a-z0-9_]*$')
    lost_reason: str | None = Field(default=None, max_length=1000)
    owner_user_id: str | None = None

    @model_validator(mode='after')
    def non_nullable_fields(self):
        for key in ('title', 'company_name', 'contact_name', 'contact_email', 'contact_phone', 'source', 'business_segment',
                    'product_ids', 'estimated_value_minor', 'probability', 'priority', 'next_action', 'competitors',
                    'stage', 'lost_reason', 'owner_user_id'):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f'{key} cannot be null.')
        return self


class ActivityNote(Input):
    note: str = Field(min_length=1, max_length=5000)


class PipelineStage(Input):
    key: str = Field(min_length=2, max_length=40, pattern=r'^[a-z][a-z0-9_]*$')
    label_en: str = Field(min_length=1, max_length=60)
    label_el: str = Field(min_length=1, max_length=60)
    outcome: Literal['open', 'won', 'lost'] = 'open'


class PipelineStagesUpdate(Input):
    revision: int = Field(ge=1)
    stages: list[PipelineStage] = Field(min_length=3, max_length=20)


class SalesTargetUpdate(Input):
    target_minor: int = Field(ge=1, le=1000000000000)
    revision: int = Field(ge=0)
    owner_user_id: str | None = Field(default=None, max_length=100)


class SalesOrderAttributionUpdate(Input):
    opportunity_id: str | None = Field(default=None, max_length=100)
    revision: int = Field(ge=0)

    @model_validator(mode='after')
    def require_explicit_opportunity_choice(self):
        if 'opportunity_id' not in self.model_fields_set:
            raise ValueError('opportunity_id must be explicitly supplied; null removes the attribution.')
        return self


def sales_month_bounds(month):
    if not isinstance(month, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', month):
        fail(422, 'INVALID_TARGET_PERIOD', 'Select a month in YYYY-MM format.')
    try:
        start = datetime.strptime(month, '%Y-%m').replace(tzinfo=timezone.utc)
    except ValueError:
        fail(422, 'INVALID_TARGET_PERIOD', 'Select a month in YYYY-MM format.')
    if start.year == 9999 and start.month == 12:
        fail(422, 'INVALID_TARGET_PERIOD', 'Select a month before year 9999.')
    next_month = start.replace(year=start.year + (start.month == 12), month=1 if start.month == 12 else start.month + 1)
    return start.isoformat(), next_month.isoformat()


def normalized_timestamp(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def opportunity_closed_at(opportunity, activity_rows):
    """Resolve a current Won/Lost date from its stored field or stage history."""
    stage = opportunity.get('stage')
    if stage not in ('won', 'lost') or opportunity.get('status') != stage:
        return None
    current = normalized_timestamp(opportunity.get('closed_at'))
    if current:
        return current
    timestamps = []
    for activity in activity_rows:
        outcome = activity.get('stage_outcome')
        if outcome not in ('won', 'lost'):
            match = re.search(r' to (won|lost)\.$', activity.get('summary', ''))
            outcome = match.group(1) if match else None
        timestamp = normalized_timestamp(activity.get('created_at'))
        if outcome == stage and timestamp:
            timestamps.append(timestamp)
    return max(timestamps) if timestamps else None


def summarize_closed_outcomes(rows, month):
    """Summarize current terminal opportunity outcomes by closure month and currency."""
    start, end = sales_month_bounds(month)
    outcomes = {stage: {'count': 0, 'estimated_values_by_currency': {}} for stage in ('won', 'lost')}
    missing_close_date = 0
    for row in rows:
        stage = row.get('stage')
        if stage not in outcomes or row.get('status') != stage:
            continue
        closed_at = normalized_timestamp(row.get('closed_at'))
        if not closed_at:
            missing_close_date += 1
            continue
        if not start <= closed_at < end:
            continue
        currency = str(row.get('currency') or '').strip().upper()
        if not re.fullmatch(r'[A-Z]{3}', currency):
            continue
        try:
            amount = max(0, int(row.get('estimated_value_minor') or 0))
        except (TypeError, ValueError):
            amount = 0
        summary = outcomes[stage]
        summary['count'] += 1
        values = summary['estimated_values_by_currency']
        values[currency] = values.get(currency, 0) + amount
    won = outcomes['won']['count']
    closed = won + outcomes['lost']['count']
    rate = None if not closed else ((won * 1000 + closed // 2) // closed) / 10
    return {
        'period': month,
        'outcomes': outcomes,
        'won_opportunity_count': won,
        'lost_opportunity_count': outcomes['lost']['count'],
        'closed_opportunity_count': closed,
        'win_rate_percentage': rate,
        'missing_close_date_count': missing_close_date,
        'definitions': {
            'win_rate': 'Won opportunities divided by Won and Lost opportunities whose current terminal close date falls in the selected month.',
            'estimated_values': 'Pipeline estimates at report time, grouped by currency; these are not orders, collected cash or actual revenue.',
            'missing_close_date_count': 'Current Won/Lost opportunities without a reliable stored or activity-history close timestamp; excluded from the month report.',
        },
    }


def validate_pipeline_stages(stages):
    keys = [stage['key'] for stage in stages]
    if len(keys) != len(set(keys)):
        fail(422, 'DUPLICATE_STAGE', 'Each pipeline stage must have a unique key.')
    by_key = {stage['key']: stage for stage in stages}
    for key, outcome in (('won', 'won'), ('lost', 'lost')):
        if key not in by_key or by_key[key].get('outcome') != outcome:
            fail(422, 'REQUIRED_OUTCOME_STAGE', 'Keep exactly one required Won and Lost outcome stage.')
    if any(stage['outcome'] in ('won', 'lost') and stage['key'] not in ('won', 'lost') for stage in stages):
        fail(422, 'RESERVED_STAGE_OUTCOME', 'Only the reserved won and lost stages can close an opportunity.')
    if not any(stage['outcome'] == 'open' for stage in stages):
        fail(422, 'OPEN_STAGE_REQUIRED', 'Keep at least one open pipeline stage.')
    return stages


def validate_active_stage(stage_key, definitions):
    if stage_key not in {stage['key'] for stage in definitions}:
        fail(422, 'INVALID_STAGE', 'Select an active pipeline stage.')


def validate_stage_removal(removed_keys, in_use_keys):
    if set(removed_keys) & set(in_use_keys):
        fail(409, 'STAGE_IN_USE', 'Move opportunities out of a stage before removing it.')


def add_verified_shop_order(totals, row):
    if row.get('verified_source') != 'provider_api' or row.get('payment_status') not in ('paid', 'refunded', 'partially_refunded'):
        return
    currency = row.get('currency')
    if not isinstance(currency, str):
        return
    currency = currency.strip().upper()
    if not re.fullmatch(r'[A-Z]{3}', currency):
        return
    summary = totals.setdefault(currency, {
        'verified_order_count': 0,
        'gross_merchandise_minor': 0,
        'provider_refunded_minor': 0,
        'net_collected_minor': 0,
        'units_sold': 0,
        'average_gross_merchandise_minor': 0,
    })
    try:
        gross_merchandise = max(0, int(row.get('subtotal_minor') or 0))
    except (TypeError, ValueError):
        gross_merchandise = 0
    try:
        refunded = max(0, int(row.get('refunded_minor') or 0))
    except (TypeError, ValueError):
        refunded = 0
    amount_total = row.get('amount_total_minor')
    if amount_total is None:
        amount_total = row.get('total_minor', 0)
    try:
        amount_total = max(0, int(amount_total or 0))
    except (TypeError, ValueError):
        amount_total = 0
    summary['verified_order_count'] += 1
    summary['gross_merchandise_minor'] += gross_merchandise
    summary['provider_refunded_minor'] += refunded
    summary['net_collected_minor'] += max(0, amount_total - refunded)
    items = row.get('items')
    for item in items if isinstance(items, list) else []:
        try:
            quantity = int(item.get('quantity') or 0) if isinstance(item, dict) else 0
        except (TypeError, ValueError):
            quantity = 0
        summary['units_sold'] += max(0, quantity)
    summary['average_gross_merchandise_minor'] = (
        summary['gross_merchandise_minor'] + summary['verified_order_count'] // 2
    ) // summary['verified_order_count']


def summarize_verified_shop_orders(rows):
    """Report verified online-shop collections without mixing currencies or channels."""
    totals = {}
    for row in rows:
        add_verified_shop_order(totals, row)
    return totals


def summarize_salesperson_shop_orders(order_rows, attribution_rows, owner_user_id):
    """Count only one explicitly active, manager-attributed order per seller."""
    attributed_order_ids = {
        row.get('order_id') for row in attribution_rows
        if row.get('status') == 'active' and row.get('owner_user_id') == owner_user_id
    }
    return summarize_verified_shop_orders(row for row in order_rows if row.get('id') in attributed_order_ids)


def sales_customer_counts_pipeline(report_order_query, period_start):
    """Count scoped new/repeat buyers without returning customer identifiers."""
    return [
        {'$match': report_order_query},
        {'$match': {'customer_id': {'$type': 'string', '$ne': ''}}},
        {'$group': {'_id': '$customer_id'}},
        {'$lookup': {'from': 'checkout_orders', 'let': {'customer_id': '$_id'}, 'pipeline': [
            {'$match': {'$expr': {'$and': [
                {'$eq': ['$customer_id', '$$customer_id']},
                {'$lt': ['$verified_at', period_start]},
                {'$eq': ['$verified_source', 'provider_api']},
                {'$in': ['$payment_status', ['paid', 'refunded', 'partially_refunded']]},
            ]}}},
            {'$limit': 1},
        ], 'as': '_prior_verified_orders'}},
        {'$group': {'_id': None,
            'new_customer_count': {'$sum': {'$cond': [{'$eq': [{'$size': '$_prior_verified_orders'}, 0]}, 1, 0]}},
            'returning_customer_count': {'$sum': {'$cond': [{'$gt': [{'$size': '$_prior_verified_orders'}, 0]}, 1, 0]}},
        }},
        {'$project': {'_id': 0, 'new_customer_count': 1, 'returning_customer_count': 1}},
    ]


def sales_product_performance_pipeline(report_order_query, page=1, page_size=20):
    """Aggregate immutable product lines from provider-verified online Shop orders."""
    offset = (max(1, int(page)) - 1) * max(1, int(page_size))
    limit = max(1, int(page_size))
    return [
        {'$match': report_order_query},
        {'$unwind': '$items'},
        {'$match': {
            'items.product_id': {'$type': 'string', '$ne': ''},
            'items.quantity': {'$gt': 0},
            'items.price_minor': {'$gte': 0},
        }},
        {'$group': {
            '_id': {
                'order_id': '$id',
                'product_id': '$items.product_id',
                'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}},
            },
            'title': {'$first': {'$ifNull': ['$items.title', ''] }},
            'sku': {'$first': {'$ifNull': ['$items.sku', ''] }},
            'brand_id': {'$first': {'$ifNull': ['$items.brand_id', ''] }},
            'category_ids': {'$first': {'$ifNull': ['$items.category_ids', []] }},
            'units_sold': {'$sum': '$items.quantity'},
            'gross_merchandise_minor': {'$sum': {'$multiply': ['$items.price_minor', '$items.quantity']}},
        }},
        {'$group': {
            '_id': {'product_id': '$_id.product_id', 'currency': '$_id.currency'},
            'title': {'$first': '$title'},
            'sku': {'$first': '$sku'},
            'brand_id': {'$first': '$brand_id'},
            'category_ids': {'$first': '$category_ids'},
            'verified_order_count': {'$sum': 1},
            'units_sold': {'$sum': '$units_sold'},
            'gross_merchandise_minor': {'$sum': '$gross_merchandise_minor'},
        }},
        {'$facet': {
            'items': [
                {'$sort': {'_id.currency': 1, 'gross_merchandise_minor': -1, '_id.product_id': 1}},
                {'$skip': offset},
                {'$limit': limit},
                {'$project': {
                    '_id': 0, 'product_id': '$_id.product_id', 'currency': '$_id.currency',
                    'title': 1, 'sku': 1, 'brand_id': 1, 'category_ids': 1,
                    'verified_order_count': 1, 'units_sold': 1,
                    'gross_merchandise_minor': 1,
                }},
            ],
            'summary': [{'$count': 'total'}],
        }},
    ]


def sales_partner_performance_pipeline(report_order_query, page=1, page_size=20):
    """Aggregate verified online dealer orders without exposing buyers or order IDs."""
    offset = (max(1, int(page)) - 1) * max(1, int(page_size))
    limit = max(1, int(page_size))
    return [
        {'$match': {**report_order_query, 'dealer_org_id': {'$type': 'string', '$ne': ''}}},
        {'$project': {
            'dealer_org_id': 1, 'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}},
            'gross_merchandise_minor': {'$max': [0, {'$ifNull': ['$subtotal_minor', 0]}]},
            'provider_refunded_minor': {'$max': [0, {'$ifNull': ['$refunded_minor', 0]}]},
            'net_collected_minor': {'$max': [0, {'$subtract': [
                {'$ifNull': ['$amount_total_minor', {'$ifNull': ['$total_minor', 0]}]},
                {'$ifNull': ['$refunded_minor', 0]},
            ]}]},
            'units_sold': {'$reduce': {
                'input': {'$cond': [{'$isArray': '$items'}, '$items', []]},
                'initialValue': 0,
                'in': {'$add': ['$$value', {'$max': [0, {'$ifNull': ['$$this.quantity', 0]}]}]},
            }},
        }},
        {'$group': {
            '_id': {'dealer_org_id': '$dealer_org_id', 'currency': '$currency'},
            'verified_order_count': {'$sum': 1},
            'gross_merchandise_minor': {'$sum': '$gross_merchandise_minor'},
            'provider_refunded_minor': {'$sum': '$provider_refunded_minor'},
            'net_collected_minor': {'$sum': '$net_collected_minor'},
            'units_sold': {'$sum': '$units_sold'},
        }},
        {'$lookup': {
            'from': 'organizations', 'localField': '_id.dealer_org_id',
            'foreignField': 'id', 'pipeline': [{'$project': {'_id': 0, 'name': 1, 'type': 1}}],
            'as': 'organization',
        }},
        {'$set': {'organization': {'$arrayElemAt': ['$organization', 0]}}},
        {'$match': {'organization.type': {'$in': ['dealer', 'reseller']}}},
        {'$facet': {
            'items': [
                {'$sort': {'organization.name': 1, '_id.currency': 1, '_id.dealer_org_id': 1}},
                {'$skip': offset},
                {'$limit': limit},
                {'$project': {
                    '_id': 0, 'dealer_org_id': '$_id.dealer_org_id', 'currency': '$_id.currency',
                    'dealer_name': {'$ifNull': ['$organization.name', '$_id.dealer_org_id']},
                    'verified_order_count': 1, 'gross_merchandise_minor': 1,
                    'provider_refunded_minor': 1, 'net_collected_minor': 1, 'units_sold': 1,
                }},
            ],
            'summary': [{'$count': 'total'}],
        }},
    ]


def _sales_product_report_csv(month, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Period', 'Product ID', 'Product', 'SKU', 'Brand ID', 'Category IDs', 'Currency',
        'Verified order count', 'Units sold', 'Original gross merchandise amount'])
    for row in rows:
        writer.writerow([
            _sales_csv_cell(month), _sales_csv_cell(row.get('product_id')),
            _sales_csv_cell(row.get('title')), _sales_csv_cell(row.get('sku')),
            _sales_csv_cell(row.get('brand_id')),
            _sales_csv_cell(' | '.join(str(value) for value in (row.get('category_ids') or [])
                if isinstance(value, str) and value)),
            _sales_csv_cell(row.get('currency')), row.get('verified_order_count', 0),
            row.get('units_sold', 0), _sales_amount(row.get('gross_merchandise_minor', 0)),
        ])
    return '\ufeff' + output.getvalue()


def _sales_partner_report_csv(month, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Payment month (UTC)', 'Partner organization ID', 'Partner', 'Currency',
        'Verified order count', 'Gross merchandise amount', 'Provider-confirmed refunds',
        'Net collected including tax/shipping', 'Units sold'])
    for row in rows:
        writer.writerow([
            _sales_csv_cell(month), _sales_csv_cell(row.get('dealer_org_id')),
            _sales_csv_cell(row.get('dealer_name')), _sales_csv_cell(row.get('currency')),
            row.get('verified_order_count', 0), _sales_amount(row.get('gross_merchandise_minor', 0)),
            _sales_amount(row.get('provider_refunded_minor', 0)),
            _sales_amount(row.get('net_collected_minor', 0)), row.get('units_sold', 0),
        ])
    return '\ufeff' + output.getvalue()


def _sales_target_csv(data):
    output=io.StringIO();writer=csv.writer(output)
    writer.writerow(['Period','Scope','Owner user ID','Currency','Target amount','Verified order count','Gross merchandise amount','Provider-confirmed refunds','Paid orders net of refunds','Attainment percent','Units on verified orders','Average gross merchandise per verified order','New customers','Returning customers'])
    targets={row['currency']:row for row in data.get('targets',[])}
    actuals=data.get('actuals_by_currency',{})
    scope='salesperson' if data.get('owner_user_id') else 'team'
    for currency in sorted(set(targets)|set(actuals)):
        target=targets.get(currency,{})
        actual=actuals.get(currency,{})
        target_minor=target.get('target_minor')
        net_minor=actual.get('net_collected_minor',0)
        attainment=''
        if isinstance(target_minor,int) and target_minor>0:
            basis_points=(max(0,int(net_minor))*10000+target_minor//2)//target_minor
            attainment=f'{basis_points//100}.{basis_points%100:02d}'
        writer.writerow([_sales_csv_cell(data.get('period','')),scope,_sales_csv_cell(data.get('owner_user_id') or ''),
            _sales_csv_cell(currency),'' if target_minor is None else _sales_amount(target_minor),actual.get('verified_order_count',0),
            _sales_amount(actual.get('gross_merchandise_minor',0)),_sales_amount(actual.get('provider_refunded_minor',0)),
            _sales_amount(net_minor),attainment,actual.get('units_sold',0),
            _sales_amount(actual.get('average_gross_merchandise_minor',0)),'',''])
    customer_counts=data.get('customer_counts')
    if customer_counts is not None:
        writer.writerow([_sales_csv_cell(data.get('period','')),scope,_sales_csv_cell(data.get('owner_user_id') or ''),
            'Customers (all currencies)','','','','','','','','',customer_counts.get('new_customer_count',0),
            customer_counts.get('returning_customer_count',0)])
    return '\ufeff'+output.getvalue()


def _sales_amount(value):
    amount=int(value or 0)
    sign='-' if amount<0 else ''
    amount=abs(amount)
    return f'{sign}{amount//100}.{amount%100:02d}'


def _sales_csv_cell(value):
    text=str(value or '')
    return "'"+text if text.startswith(('=','+','-','@')) else text


def _sales_target_order_query(order_ids,start,end):
    return {
        'id':{'$in':order_ids},'verified_source':'provider_api',
        'verified_at':{'$gte':start,'$lt':end},
        'payment_status':{'$in':['paid','refunded','partially_refunded']},
    }


def validate_order_attribution(order, opportunity):
    if order.get('verified_source') != 'provider_api' or order.get('payment_status') not in {'paid', 'refunded', 'partially_refunded'}:
        fail(409, 'ORDER_NOT_PAID', 'Only provider-verified paid Shop orders can count toward Sales targets.')
    if not order.get('customer_id') or order.get('customer_id') != opportunity.get('customer_id'):
        fail(409, 'CUSTOMER_MISMATCH', 'The Shop order and opportunity must belong to the same customer.')
    if opportunity.get('stage') != 'won' or opportunity.get('status') != 'won':
        fail(409, 'OPPORTUNITY_NOT_WON', 'Attribute paid orders only to a Won opportunity.')
    owner_user_id = opportunity.get('owner_user_id')
    if not isinstance(owner_user_id, str) or not owner_user_id:
        fail(409, 'OPPORTUNITY_OWNER_REQUIRED', 'The Won opportunity must have a Sales owner.')
    verified_at = order.get('verified_at')
    if not isinstance(verified_at, str) or not re.match(r'^\d{4}-(0[1-9]|1[0-2])-\d{2}', verified_at):
        fail(409, 'ORDER_VERIFICATION_DATE_REQUIRED', 'The provider-verified payment date is unavailable.')
    return {'owner_user_id': owner_user_id, 'payment_month': verified_at[:7]}


async def current_pipeline_config():
    row = await db.sales_stage_settings.find_one({'id': 'sales_pipeline'}, {'_id': 0})
    return row or {'id': 'sales_pipeline', 'revision': 1, 'stages': DEFAULT_STAGE_DEFINITIONS}


class SalesTaskCreate(Input):
    opportunity_id: str | None = Field(default=None, max_length=100)
    owner_user_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default='', max_length=3000)
    due_at: date | None = None
    priority: Literal['low', 'normal', 'high'] = 'normal'

    @model_validator(mode='after')
    def owner_must_not_be_null(self):
        if 'owner_user_id' in self.model_fields_set and self.owner_user_id is None:
            raise ValueError('owner_user_id cannot be null.')
        return self


class SalesTaskUpdate(Input):
    revision: int = Field(ge=1)
    owner_user_id: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=3000)
    due_at: date | None = None
    priority: Literal['low', 'normal', 'high'] | None = None
    status: Literal['open', 'completed'] | None = None

    @model_validator(mode='after')
    def reject_null_updates(self):
        for key in ('owner_user_id', 'title', 'description', 'priority', 'status'):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f'{key} cannot be null.')
        return self


async def validate_products(ids):
    if not ids:
        return
    if len(set(ids)) != len(ids):
        fail(422, 'DUPLICATE_PRODUCT', 'Select each product once.')
    count = await db.products.count_documents({'id': {'$in': ids}, 'status': 'published'})
    if count != len(ids):
        fail(422, 'PRODUCT_UNAVAILABLE', 'One or more selected products are not published.')


async def validate_customer(user, customer_id):
    if not customer_id:
        return None
    return await customer_record(user, customer_id, 'customer.read')


async def validate_owner(owner_id):
    row = await db.users.find_one({'id': owner_id, 'status': 'active', 'roles': {'$in': list(SALES_ROLES)}}, {'_id': 0, 'id': 1, 'name': 1})
    if not row:
        fail(422, 'INVALID_OWNER', 'Choose an active sales user.')
    return row


def project(row):
    return {k: v for k, v in row.items() if k != '_id'}


def normalized_contact_email(value):
    value = (value or '').strip().lower()
    if value and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value):
        fail(422, 'INVALID_EMAIL', 'Enter a valid contact email address.')
    return value


def website_enquiry_opportunity_values(enquiry,body,owner,currency,initial_stage):
    return {'title':body.title.strip(),'company_name':body.company_name.strip(),
        'contact_name':enquiry.get('name','').strip(),'contact_email':normalized_contact_email(enquiry.get('email','')),
        'contact_phone':'','customer_id':None,'source':'website','source_enquiry_id':enquiry['id'],
        'business_segment':'','product_ids':[],'estimated_value_minor':0,'currency':currency,'probability':10,
        'expected_close_at':None,'next_action_at':None,'priority':body.priority,
        'next_action':body.next_action or 'Reply to website enquiry','competitors':'',
        'owner_user_id':owner['id'],'owner_name':owner.get('name',''),'stage':initial_stage['key'],
        'status':'open','lost_reason':'','closed_at':None,'revision':1}


def summarize_pipeline(rows, stage_definitions=None):
    """Summarize opportunity estimates without combining unlike currencies."""
    stage_definitions = stage_definitions or DEFAULT_STAGE_DEFINITIONS
    stages = {
        stage['key']: {'count': 0, 'estimated_values_by_currency': {}}
        for stage in stage_definitions
    }
    open_weighted_estimate_by_currency = {}
    open_opportunity_count = 0
    closed_outcomes = {
        stage: {'count': 0, 'estimated_values_by_currency': {}}
        for stage in ('won', 'lost')
    }

    for row in rows:
        stage = row.get('stage')
        if stage not in stages:
            continue
        currency = str(row.get('currency') or 'EUR').upper()
        if not re.fullmatch(r'[A-Z]{3}', currency):
            currency = 'EUR'
        try:
            amount = max(0, int(row.get('estimated_value_minor') or 0))
        except (TypeError, ValueError):
            amount = 0

        stage_summary = stages[stage]
        stage_summary['count'] += 1
        by_currency = stage_summary['estimated_values_by_currency']
        by_currency[currency] = by_currency.get(currency, 0) + amount

        if stage in closed_outcomes:
            outcome = closed_outcomes[stage]
            outcome['count'] += 1
            outcome_values = outcome['estimated_values_by_currency']
            outcome_values[currency] = outcome_values.get(currency, 0) + amount
            continue

        open_opportunity_count += 1
        try:
            probability = min(100, max(0, int(row.get('probability') or 0)))
        except (TypeError, ValueError):
            probability = 0
        weighted_amount = (amount * probability + 50) // 100
        open_weighted_estimate_by_currency[currency] = (
            open_weighted_estimate_by_currency.get(currency, 0) + weighted_amount
        )

    won_opportunity_count = closed_outcomes['won']['count']
    closed_opportunity_count = won_opportunity_count + closed_outcomes['lost']['count']
    win_rate_percentage = None
    if closed_opportunity_count:
        win_rate_tenths = (won_opportunity_count * 1000 + closed_opportunity_count // 2) // closed_opportunity_count
        win_rate_percentage = win_rate_tenths / 10

    return {
        'stages': stages,
        'stage_definitions': stage_definitions,
        'open_opportunity_count': open_opportunity_count,
        'open_weighted_estimate_by_currency': open_weighted_estimate_by_currency,
        'closed_outcomes': closed_outcomes,
        'won_opportunity_count': won_opportunity_count,
        'closed_opportunity_count': closed_opportunity_count,
        'win_rate_percentage': win_rate_percentage,
        'definitions': {
            'stage_estimates': 'Unweighted estimated opportunity value by stage and currency.',
            'open_weighted_estimate': 'Estimated value multiplied by probability for open opportunities only; excludes won and lost opportunities and is not actual revenue.',
            'closed_outcomes': 'Won and lost opportunity estimates are reported separately and are excluded from the open weighted estimate.',
            'win_rate': 'Won opportunity count divided by currently closed won and lost opportunities; all-time current status, not actual revenue or a period sales metric.',
        },
    }


def summarize_quote_outcomes(sent_count, accepted_count, declined_count):
    """Report all-time customer outcomes for individually emailed quote versions."""
    sent = max(0, int(sent_count or 0))
    accepted = min(sent, max(0, int(accepted_count or 0)))
    declined = min(sent - accepted, max(0, int(declined_count or 0)))
    decided = accepted + declined
    def percentage(count):
        return ((count * 1000 + sent // 2) // sent) / 10 if sent else None
    return {
        'sent_quote_count': sent,
        'accepted_quote_count': accepted,
        'declined_quote_count': declined,
        'pending_quote_response_count': sent - decided,
        'quote_conversion_rate_percentage': percentage(accepted),
        'quote_response_rate_percentage': percentage(decided),
    }


def summarize_pipeline_sources(rows, stage_definitions=None):
    """Break opportunity estimates down by lead source without reporting them as actuals."""
    stage_outcomes = {stage['key']: stage.get('outcome', 'open') for stage in (stage_definitions or DEFAULT_STAGE_DEFINITIONS)}
    sources = {}
    for row in rows:
        stage = row.get('stage')
        if stage not in stage_outcomes:
            continue
        source_value = row.get('source')
        source = source_value if isinstance(source_value, str) and source_value in SALES_SOURCES else 'other'
        report = sources.setdefault(source, {
            'opportunity_count': 0, 'open_count': 0, 'won_count': 0, 'lost_count': 0,
            'estimated_values_by_currency': {}, 'weighted_open_estimate_by_currency': {},
        })
        currency = str(row.get('currency') or 'EUR').upper()
        if not re.fullmatch(r'[A-Z]{3}', currency):
            currency = 'EUR'
        try:
            amount = max(0, int(row.get('estimated_value_minor') or 0))
        except (TypeError, ValueError):
            amount = 0
        report['opportunity_count'] += 1
        estimates = report['estimated_values_by_currency']
        estimates[currency] = estimates.get(currency, 0) + amount
        outcome = stage_outcomes[stage]
        if outcome == 'won':
            report['won_count'] += 1
        elif outcome == 'lost':
            report['lost_count'] += 1
        else:
            report['open_count'] += 1
            try:
                probability = min(100, max(0, int(row.get('probability') or 0)))
            except (TypeError, ValueError):
                probability = 0
            weighted = (amount * probability + 50) // 100
            forecasts = report['weighted_open_estimate_by_currency']
            forecasts[currency] = forecasts.get(currency, 0) + weighted
    return {source: sources[source] for source in sorted(sources)}


@router.get('/dashboard', response_model=Result)
async def dashboard(user=Depends(current_user)):
    await require(user, 'sales.view')
    if is_manager(user):
        scope = {}
    elif 'sales_rep' in user.get('roles', []):
        await require(user, 'sales.opportunities.view')
        scope = {'owner_user_id': user['id']}
    else:
        fail(403, 'SALES_SCOPE_REQUIRED', 'Sales pipeline totals are limited to Sales staff.')
    config = await current_pipeline_config()
    rows = await db.sales_opportunities.find(
        scope,
        {'_id': 0, 'stage': 1, 'estimated_value_minor': 1, 'currency': 1, 'probability': 1, 'source': 1},
    ).to_list(None)
    summary = summarize_pipeline(rows, config['stages'])
    summary['pipeline_by_source'] = summarize_pipeline_sources(rows, config['stages'])
    summary['definitions']['pipeline_by_source'] = (
        'Opportunity counts and estimated values grouped by source and currency. Weighted values include open opportunities only; all figures are estimates, not actual revenue.'
    )
    shop_config = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1})
    summary['currency'] = (shop_config or {}).get('currency', 'EUR')
    if 'sales.quotes.view' in permissions(user):
        quote_scope = {} if is_manager(user) else {'owner_user_id': user['id']}
        sent_quotes = {**quote_scope, 'delivery_status': 'sent'}
        sent_quote_count = await db.sales_quotes.count_documents(sent_quotes)
        accepted_quote_count = await db.sales_quotes.count_documents({
            **sent_quotes, 'customer_response_status': 'accepted',
        })
        declined_quote_count = await db.sales_quotes.count_documents({
            **sent_quotes, 'customer_response_status': 'declined',
        })
        summary['quote_outcomes'] = summarize_quote_outcomes(
            sent_quote_count, accepted_quote_count, declined_quote_count,
        )
        summary['definitions']['quote_outcomes'] = (
            'All-time rates use individually emailed quote versions marked sent. Acceptance rate is accepted versions divided by sent versions; response rate is accepted plus declined divided by sent. Pending versions remain in the denominator. This is quote conversion, not paid sales revenue.'
        )
    else:
        summary['quote_outcomes'] = {}
        summary['definitions']['quote_outcomes'] = 'Quote response metrics are hidden without sales.quotes.view permission.'
    if 'sales.reports.view' in permissions(user):
        order_cursor = db.checkout_orders.find(
            {'verified_source': 'provider_api', 'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']}},
            {'_id': 0, 'verified_source': 1, 'payment_status': 1, 'currency': 1, 'subtotal_minor': 1,
             'amount_total_minor': 1, 'total_minor': 1, 'refunded_minor': 1, 'items.quantity': 1},
        )
        collections = {}
        async for order in order_cursor:
            add_verified_shop_order(collections, order)
        summary['verified_online_shop_collections_by_currency'] = collections
    else:
        summary['verified_online_shop_collections_by_currency'] = {}
    summary['definitions']['verified_online_shop_collections'] = (
        'All-time verified paid, refunded and partially refunded online-shop orders. Net collected includes tax and shipping, less provider-confirmed refunds. Excludes POS and has no salesperson attribution.'
    )
    summary['definitions']['sales_actual_metrics'] = (
        'Units sum immutable line quantities on provider-verified online Shop orders and are not adjusted for product returns. Average gross merchandise is the provider-verified order subtotal divided by order count, before tax, shipping and refunds. Currencies are separate; POS and direct/partner sales are excluded.'
    )
    return summary


async def _sales_product_performance_data(month, page, page_size):
    start, end = sales_month_bounds(month)
    order_query = {
        'verified_source': 'provider_api',
        'verified_at': {'$gte': start, '$lt': end},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    result = await db.checkout_orders.aggregate(
        sales_product_performance_pipeline(order_query, page, page_size), allowDiskUse=True,
    ).to_list(1)
    bucket = result[0] if result else {}
    meta = bucket.get('summary') or []
    return {
        'period': month,
        'items': bucket.get('items') or [],
        'total': (meta[0].get('total') or 0) if meta else 0,
        'page': page,
        'page_size': page_size,
        'definitions': {
            'product_performance': 'Only provider-verified online Shop orders verified in the selected UTC month are included. Line amounts use the immutable pre-tax unit price multiplied by quantity and are shown as original gross merchandise before order-level refunds. Product-level refund allocation is unavailable; POS and direct/partner sales are excluded. Currencies are kept separate.',
        },
    }


@router.get('/reports/products', response_model=Result)
async def sales_product_performance(
    month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
):
    await require(user, 'sales.reports.view')
    return await _sales_product_performance_data(month, page, page_size)


@router.get('/reports/products.csv')
async def export_sales_product_performance(
    month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    user=Depends(current_user),
):
    await require(user, 'sales.reports.view')
    await rate_limit('sales-product-report-export:' + user['id'], 10, 60)
    data = await _sales_product_performance_data(month, 1, 10001)
    if data['total'] > 10000:
        fail(413, 'SALES_REPORT_TOO_LARGE', 'Narrow the reporting period to export no more than 10,000 products.')
    await audit(user, 'sales.product_performance_exported', 'sales_product_report', after={
        'period': month, 'product_count': data['total'],
    })
    return Response(_sales_product_report_csv(month, data['items']), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename=rteq-sales-products-{month}.csv',
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


async def _sales_partner_performance_data(month, page, page_size):
    start, end = sales_month_bounds(month)
    order_query = {
        'verified_source': 'provider_api',
        'verified_at': {'$gte': start, '$lt': end},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    result = await db.checkout_orders.aggregate(
        sales_partner_performance_pipeline(order_query, page, page_size), allowDiskUse=True,
    ).to_list(1)
    bucket = result[0] if result else {}
    meta = bucket.get('summary') or []
    return {
        'period': month,
        'items': bucket.get('items') or [],
        'total': (meta[0].get('total') or 0) if meta else 0,
        'page': page,
        'page_size': page_size,
        'definitions': {
            'partner_performance': 'Only provider-verified dealer/reseller online-Shop orders with a linked partner organization are included, grouped by UTC payment-verification month and currency. Net collected includes tax and shipping less provider-confirmed refunds. Gross merchandise is pre-tax. Units are not adjusted for product returns. This is not a commission, margin, or payout report; POS and direct Sales orders are excluded.',
        },
    }


@router.get('/reports/partners', response_model=Result)
async def sales_partner_performance(
    month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
):
    await require(user, 'sales.reports.view')
    return await _sales_partner_performance_data(month, page, page_size)


@router.get('/reports/partners.csv')
async def export_sales_partner_performance(
    month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    user=Depends(current_user),
):
    await require(user, 'sales.reports.view')
    await rate_limit('sales-partner-report-export:' + user['id'], 10, 60)
    data = await _sales_partner_performance_data(month, 1, 10001)
    if data['total'] > 10000:
        fail(413, 'SALES_REPORT_TOO_LARGE', 'Narrow the reporting period to export no more than 10,000 partner/currency rows.')
    await audit(user, 'sales.partner_performance_exported', 'sales_partner_report', after={
        'period': month, 'partner_currency_count': data['total'],
    })
    return Response(_sales_partner_report_csv(month, data['items']), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename=rteq-sales-partners-{month}.csv',
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@router.get('/reports/closed-outcomes', response_model=Result)
async def closed_outcomes_report(month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'), owner_user_id: str = Query('', max_length=100), user=Depends(current_user)):
    await require(user, 'sales.opportunities.view')
    scope = await scoped_query(user)
    if owner_user_id:
        if not is_manager(user) and owner_user_id != user['id']:
            fail(403, 'SALES_SCOPE_REQUIRED', 'Sales representatives can only view their own close history.')
        if is_manager(user):
            await validate_owner(owner_user_id)
        scope['owner_user_id'] = owner_user_id
    rows = await db.sales_opportunities.find(
        {**scope, 'stage': {'$in': ['won', 'lost']}, 'status': {'$in': ['won', 'lost']}},
        {'_id': 0, 'id': 1, 'stage': 1, 'status': 1, 'currency': 1, 'estimated_value_minor': 1, 'closed_at': 1},
    ).to_list(None)
    missing_ids = [row['id'] for row in rows if not normalized_timestamp(row.get('closed_at'))]
    activity_map = {}
    if missing_ids:
        activity_rows = await db.sales_activities.find(
            {'opportunity_id': {'$in': missing_ids}, 'kind': 'updated', '$or': [
                {'stage_outcome': {'$in': ['won', 'lost']}},
                {'summary': {'$regex': r'^Stage changed from .+ to (won|lost)\.$'}},
            ]},
            {'_id': 0, 'opportunity_id': 1, 'stage_outcome': 1, 'summary': 1, 'created_at': 1},
        ).sort('created_at', -1).to_list(None)
        for activity in activity_rows:
            activity_map.setdefault(activity['opportunity_id'], []).append(activity)
    for row in rows:
        row['closed_at'] = opportunity_closed_at(row, activity_map.get(row['id'], []))
    return summarize_closed_outcomes(rows, month)


@router.get('/opportunities/{opportunity_id}/orders', response_model=list[Result])
async def opportunity_orders(opportunity_id: str, user=Depends(current_user)):
    await require(user, 'sales.targets.manage')
    opportunity = await scoped_record(user, opportunity_id)
    if opportunity.get('stage') != 'won' or not opportunity.get('customer_id'):
        return []
    orders = await db.checkout_orders.find({
        'customer_id': opportunity['customer_id'], 'verified_source': 'provider_api',
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }, {'_id': 0, 'id': 1, 'order_no': 1, 'verified_at': 1, 'created_at': 1, 'payment_status': 1,
        'currency': 1, 'amount_total_minor': 1, 'total_minor': 1, 'refunded_minor': 1}).sort('verified_at', -1).limit(100).to_list(100)
    if not orders:
        return []
    attribution_rows = await db.sales_order_attributions.find(
        {'order_id': {'$in': [row['id'] for row in orders]}},
        {'_id': 0, 'order_id': 1, 'opportunity_id': 1, 'owner_user_id': 1, 'status': 1, 'revision': 1},
    ).to_list(len(orders))
    by_order = {row['order_id']: row for row in attribution_rows}
    result = []
    for order in orders:
        attribution = by_order.get(order['id'], {})
        amount_total = order.get('amount_total_minor', order.get('total_minor', 0)) or 0
        refunded = order.get('refunded_minor', 0) or 0
        active = attribution.get('status') == 'active'
        result.append({
            **order,
            'amount_total_minor': amount_total,
            'refunded_minor': refunded,
            'net_collected_minor': max(0, amount_total - refunded),
            'attribution_opportunity_id': attribution.get('opportunity_id') if active else None,
            'attribution_owner_user_id': attribution.get('owner_user_id') if active else None,
            'attribution_revision': attribution.get('revision', 0),
        })
    return result


@router.put('/orders/{order_id}/attribution', response_model=Result)
async def attribute_shop_order(order_id: str, body: SalesOrderAttributionUpdate, user=Depends(current_user)):
    await require(user, 'sales.targets.manage')
    order = await db.checkout_orders.find_one({
        'id': order_id, 'verified_source': 'provider_api',
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }, {'_id': 0, 'id': 1, 'customer_id': 1, 'verified_source': 1, 'verified_at': 1, 'payment_status': 1})
    if not order:
        fail(404, 'NOT_FOUND', 'Provider-verified paid Shop order not found.')
    old = await db.sales_order_attributions.find_one({'order_id': order_id}, {'_id': 0})
    current_revision = old.get('revision', 0) if old else 0
    if body.revision != current_revision:
        fail(409, 'VERSION_CONFLICT', 'Order attribution changed. Reload before saving.')
    opportunity = None
    attribution_fields = None
    if body.opportunity_id is not None:
        opportunity = await scoped_record(user, body.opportunity_id)
        attribution_fields = validate_order_attribution(order, opportunity)
        if old and old.get('status') == 'active' and old.get('opportunity_id') == opportunity['id'] and old.get('owner_user_id') == attribution_fields['owner_user_id']:
            return {key: old.get(key) for key in ('id', 'order_id', 'opportunity_id', 'owner_user_id', 'payment_month', 'status', 'revision', 'updated_at') if key in old}
    elif not old or old.get('status') != 'active':
        fail(409, 'ATTRIBUTION_NOT_ACTIVE', 'This order does not have an active Sales attribution to remove.')

    if not old:
        row = document(
            id=order_id, order_id=order_id, opportunity_id=opportunity['id'],
            owner_user_id=attribution_fields['owner_user_id'], payment_month=attribution_fields['payment_month'],
            status='active', revision=1, created_by=user['id'], updated_by=user['id'],
        )
        try:
            await db.sales_order_attributions.insert_one(row.copy())
        except DuplicateKeyError:
            fail(409, 'VERSION_CONFLICT', 'Order attribution changed. Reload before saving.')
        before = None
    elif opportunity is None:
        result = await db.sales_order_attributions.update_one(
            {'order_id': order_id, 'revision': body.revision, 'status': 'active'},
            {'$set': {'status': 'removed', 'updated_at': now(), 'updated_by': user['id'], 'removed_at': now(), 'removed_by': user['id']}, '$inc': {'revision': 1}},
        )
        if not result.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Order attribution changed. Reload before saving.')
        before = {'opportunity_id': old['opportunity_id'], 'owner_user_id': old['owner_user_id'], 'status': old['status']}
    else:
        result = await db.sales_order_attributions.update_one(
            {'order_id': order_id, 'revision': body.revision},
            {'$set': {
                'opportunity_id': opportunity['id'], 'owner_user_id': attribution_fields['owner_user_id'],
                'payment_month': attribution_fields['payment_month'], 'status': 'active',
                'updated_at': now(), 'updated_by': user['id'], 'removed_at': None, 'removed_by': None,
            }, '$inc': {'revision': 1}},
        )
        if not result.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Order attribution changed. Reload before saving.')
        before = {'opportunity_id': old.get('opportunity_id'), 'owner_user_id': old.get('owner_user_id'), 'status': old.get('status')}

    saved = await db.sales_order_attributions.find_one({'order_id': order_id}, {'_id': 0}) if old else row
    await audit(user, 'sales.order_attributed' if opportunity else 'sales.order_attribution_removed', 'checkout_order', order_id,
        before=before, after={'opportunity_id': saved.get('opportunity_id'), 'owner_user_id': saved.get('owner_user_id'), 'status': saved.get('status'), 'revision': saved.get('revision')})
    return {key: saved[key] for key in ('id', 'order_id', 'opportunity_id', 'owner_user_id', 'payment_month', 'status', 'revision', 'created_at', 'updated_at') if key in saved}


async def _sales_target_owner(owner_user_id,user):
    await require(user, 'sales.targets.view')
    if 'sales_rep' in user.get('roles', []) and not is_manager(user):
        if owner_user_id and owner_user_id != user['id']:
            fail(403, 'SALES_SCOPE_REQUIRED', 'Sales representatives can only view their own target progress.')
        target_owner_id = user['id']
    elif is_manager(user):
        target_owner_id = owner_user_id or None
        if target_owner_id:
            await validate_owner(target_owner_id)
    else:
        fail(403, 'SALES_SCOPE_REQUIRED', 'Sales target progress is limited to Sales staff.')
    return target_owner_id


@router.get('/targets', response_model=Result)
async def sales_targets(month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'), owner_user_id: str = Query('', max_length=100), user=Depends(current_user)):
    target_owner_id=await _sales_target_owner(owner_user_id,user)
    start, end = sales_month_bounds(month)
    target_query = {'period': month, 'owner_user_id': target_owner_id}
    target_rows = await db.sales_targets.find(
        target_query, {'_id': 0, 'id': 1, 'period': 1, 'currency': 1, 'target_minor': 1, 'revision': 1, 'owner_user_id': 1},
    ).sort('currency', 1).to_list(100)
    actuals = {}
    order_query = {
        'verified_source': 'provider_api', 'verified_at': {'$gte': start, '$lt': end},
        'payment_status': {'$in': ['paid', 'refunded', 'partially_refunded']},
    }
    report_order_query = order_query
    order_ids = []
    projection = {'_id': 0, 'id': 1, 'verified_source': 1, 'verified_at': 1, 'payment_status': 1, 'currency': 1,
        'subtotal_minor': 1, 'amount_total_minor': 1, 'total_minor': 1, 'refunded_minor': 1, 'items.quantity': 1}
    if target_owner_id:
        attribution_rows = await db.sales_order_attributions.find(
            {'owner_user_id': target_owner_id, 'payment_month': month, 'status': 'active'},
            {'_id': 0, 'order_id': 1, 'owner_user_id': 1, 'status': 1},
        ).to_list(None)
        order_ids = [row['order_id'] for row in attribution_rows]
        report_order_query = {**order_query, 'id': {'$in': order_ids}}
        report_orders = await db.checkout_orders.find(report_order_query, projection).to_list(None) if order_ids else []
        actuals = summarize_salesperson_shop_orders(report_orders, attribution_rows, target_owner_id)
    else:
        async for order in db.checkout_orders.find(order_query, projection):
            add_verified_shop_order(actuals, order)
    customer_count_rows = await db.checkout_orders.aggregate(
        sales_customer_counts_pipeline(report_order_query, start), allowDiskUse=True,
    ).to_list(1) if target_owner_id is None or order_ids else []
    customer_counts = customer_count_rows[0] if customer_count_rows else {
        'new_customer_count': 0, 'returning_customer_count': 0,
    }
    return {'period': month, 'targets': target_rows, 'actuals_by_currency': actuals,
        'owner_user_id': target_owner_id, 'customer_counts': customer_counts,
        'definitions': {'actual_collections': 'Paid orders net of current provider-confirmed refunds. Team progress includes all provider-verified online-shop orders. Salesperson progress includes only provider-verified online-shop orders explicitly attributed by a Sales Manager to a Won opportunity owned by that salesperson. Progress is grouped by payment verification month; current refunds reduce the original payment month. Amounts include tax and shipping. POS sales are not yet connected to this report.',
            'customer_counts': 'Unique customer IDs on the selected report scope are classified as new when no earlier provider-verified paid Shop order with a verified_at timestamp exists, and returning otherwise. Counts are aggregate, omit guest/unlinked orders, and are not split by currency.'}}


@router.get('/targets/orders', response_model=Result)
async def sales_target_orders(month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'), owner_user_id: str = Query('', max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), user=Depends(current_user)):
    target_owner_id=await _sales_target_owner(owner_user_id,user)
    start,end=sales_month_bounds(month)
    attribution_query={'payment_month':month,'status':'active'}
    if target_owner_id:attribution_query['owner_user_id']=target_owner_id
    attribution_rows=await db.sales_order_attributions.find(attribution_query,{'_id':0,'order_id':1,'owner_user_id':1}).to_list(None)
    order_ids=[row['order_id'] for row in attribution_rows]
    query=_sales_target_order_query(order_ids,start,end)
    total=await db.checkout_orders.count_documents(query) if order_ids else 0
    projection={'_id':0,'id':1,'order_no':1,'verified_at':1,'created_at':1,'payment_status':1,'currency':1,
        'subtotal_minor':1,'amount_total_minor':1,'total_minor':1,'refunded_minor':1,'items.quantity':1}
    rows=await db.checkout_orders.find(query,projection).sort([('verified_at',-1),('id',-1)]).skip((page-1)*page_size).limit(page_size).to_list(page_size) if order_ids else []
    owner_by_order={row['order_id']:row.get('owner_user_id') for row in attribution_rows}
    items=[]
    for row in rows:
        totals={};add_verified_shop_order(totals,row)
        currency=str(row.get('currency') or '').strip().upper()
        summary=totals.get(currency)
        if not summary:continue
        items.append({
            'id':row['id'],'order_no':row.get('order_no'),'verified_at':row.get('verified_at'),
            'created_at':row.get('created_at'),'payment_status':row.get('payment_status'),'currency':currency,
            'gross_merchandise_minor':summary['gross_merchandise_minor'],
            'provider_refunded_minor':summary['provider_refunded_minor'],
            'net_collected_minor':summary['net_collected_minor'],
            'units_sold':summary['units_sold'],
            'average_gross_merchandise_minor':summary['average_gross_merchandise_minor'],
            'owner_user_id':owner_by_order.get(row['id']),
        })
    return {'period':month,'owner_user_id':target_owner_id,'items':items,'total':total,'page':page,'page_size':page_size}


@router.get('/targets.csv')
async def export_sales_targets(month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'), owner_user_id: str = Query('', max_length=100), user=Depends(current_user)):
    await rate_limit('sales-target-export:'+user['id'],10,60)
    data=await sales_targets(month,owner_user_id,user)
    csv_content=_sales_target_csv(data)
    await audit(user,'sales.targets_exported','sales_targets',after={
        'period':month,'scope':'salesperson' if data['owner_user_id'] else 'team',
        'owner_user_id':data['owner_user_id'],'currency_count':len(data['actuals_by_currency']|{row['currency']:{} for row in data['targets']}),
    })
    scope='salesperson' if data['owner_user_id'] else 'team'
    return Response(csv_content,media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition':f'attachment; filename=rteq-sales-targets-{scope}-{month}.csv',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.put('/targets/{month}/{currency}', response_model=Result)
async def set_sales_target(month: str, currency: str, body: SalesTargetUpdate, user=Depends(current_user)):
    await require(user, 'sales.targets.manage')
    sales_month_bounds(month)
    currency = currency.upper()
    if not re.fullmatch(r'[A-Z]{3}', currency):
        fail(422, 'INVALID_CURRENCY', 'Select a three-letter currency code.')
    target_owner_id = body.owner_user_id
    if target_owner_id:
        await validate_owner(target_owner_id)
    target_id = f'{month}:{currency}:{target_owner_id}' if target_owner_id else f'{month}:{currency}'
    existing = await db.sales_targets.find_one({'id': target_id}, {'_id': 0})
    if not existing:
        if body.revision != 0:
            fail(409, 'VERSION_CONFLICT', 'This target changed. Reload before saving.')
        row = document(id=target_id, period=month, currency=currency, target_minor=body.target_minor,
            owner_user_id=target_owner_id, revision=1,
            scope='sales_rep_order_attribution' if target_owner_id else 'team_online_shop',
            created_by=user['id'], updated_by=user['id'])
        try:
            await db.sales_targets.insert_one(row)
        except DuplicateKeyError:
            fail(409, 'VERSION_CONFLICT', 'This target changed. Reload before saving.')
        before = None
        result = row
    else:
        if body.revision != existing.get('revision'):
            fail(409, 'VERSION_CONFLICT', 'This target changed. Reload before saving.')
        saved = await db.sales_targets.update_one(
            {'id': target_id, 'revision': body.revision},
            {'$set': {'target_minor': body.target_minor, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}},
        )
        if not saved.modified_count:
            fail(409, 'VERSION_CONFLICT', 'This target changed. Reload before saving.')
        before = {'target_minor': existing['target_minor'], 'revision': existing['revision']}
        result = await db.sales_targets.find_one({'id': target_id}, {'_id': 0})
    await audit(user, 'sales.target_saved', 'sales_target', target_id, before=before,
        after={'period': month, 'currency': currency, 'owner_user_id': target_owner_id, 'target_minor': body.target_minor, 'revision': result['revision']})
    return {key: result[key] for key in ('id', 'period', 'currency', 'owner_user_id', 'target_minor', 'revision', 'created_at', 'updated_at') if key in result}


@router.get('/stages', response_model=Result)
async def pipeline_stages(user=Depends(current_user)):
    await require(user, 'sales.opportunities.view')
    config = await current_pipeline_config()
    return {'stages': config['stages'], 'revision': config.get('revision', 1)}


@router.put('/stages', response_model=Result)
async def update_pipeline_stages(body: PipelineStagesUpdate, user=Depends(current_user)):
    await require(user, 'sales.pipeline.manage')
    stages = validate_pipeline_stages([stage.model_dump() for stage in body.stages])
    old = await current_pipeline_config()
    previous_keys = {stage['key'] for stage in old['stages']}
    next_keys = {stage['key'] for stage in stages}
    removed = previous_keys - next_keys
    in_use = await db.sales_opportunities.distinct('stage', {'stage': {'$in': sorted(removed)}}) if removed else []
    validate_stage_removal(removed, in_use)
    saved = await db.sales_stage_settings.update_one(
        {'id': 'sales_pipeline', 'revision': body.revision},
        {'$set': {'stages': stages, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}},
    )
    if not saved.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Pipeline settings changed. Reload before saving.')
    result = await current_pipeline_config()
    await audit(user, 'sales.pipeline_stages_updated', 'sales_pipeline', 'sales_pipeline',
        before={'stage_keys': sorted(previous_keys)}, after={'stage_keys': [stage['key'] for stage in stages]})
    return {'stages': result['stages'], 'revision': result['revision']}


async def finish_website_enquiry_conversion(user,enquiry,opportunity):
    activity=document(opportunity_id=opportunity['id'],kind='website_enquiry',actor_id=opportunity.get('created_by',user['id']),
        actor_name=opportunity.get('created_by_name') or user.get('name',''),summary=enquiry.get('message',''),
        source_enquiry_id=enquiry['id'])
    await db.sales_activities.update_one({'source_enquiry_id':enquiry['id']},{'$setOnInsert':activity},upsert=True)
    saved=await db.contact_enquiries.update_one({'id':enquiry['id'],'channel':'website'},
        {'$set':{'sales_opportunity_id':opportunity['id'],'sales_converted_at':opportunity.get('created_at',now()),
            'sales_converted_by':opportunity.get('created_by',user['id'])}})
    if not saved.matched_count:fail(409,'ENQUIRY_CHANGED','The website enquiry is no longer available for Sales conversion.')
    marked=await db.contact_enquiries.update_one({'id':enquiry['id'],'read_at':{'$exists':False}},
        {'$set':{'read_at':opportunity.get('created_at',now()),'read_by':opportunity.get('created_by',user['id'])}})
    if marked.modified_count:await audit(user,'message.website_enquiry_read','website_enquiry',enquiry['id'])


@router.get('/website-enquiries',response_model=list[Result])
async def website_enquiries(user=Depends(current_user)):
    await require(user,'sales.leads.convert')
    if not is_manager(user):fail(403,'SALES_MANAGER_REQUIRED','Only Sales Managers can review public website enquiries.')
    rows=await db.contact_enquiries.find({'channel':'website','sales_opportunity_id':{'$exists':False}},
        {'_id':0,'id':1,'name':1,'email':1,'subject':1,'message':1,'language':1,'created_at':1}).sort('created_at',-1).limit(200).to_list(200)
    linked=set(await db.sales_opportunities.distinct('source_enquiry_id',{'source_enquiry_id':{'$type':'string'}}))
    return [row for row in rows if row['id'] not in linked]


@router.post('/website-enquiries/{enquiry_id}/convert',response_model=Result)
async def convert_website_enquiry(enquiry_id:str,body:WebsiteLeadConversion,user=Depends(current_user)):
    await require(user,'sales.leads.convert')
    await require(user,'sales.opportunities.create')
    if not is_manager(user):fail(403,'SALES_MANAGER_REQUIRED','Only Sales Managers can convert public website enquiries.')
    enquiry=await db.contact_enquiries.find_one({'id':enquiry_id,'channel':'website'},
        {'_id':0,'id':1,'name':1,'email':1,'subject':1,'message':1,'language':1,'created_at':1,'sales_opportunity_id':1})
    if not enquiry:fail(404,'NOT_FOUND','Website enquiry not found.')
    if enquiry.get('sales_opportunity_id'):
        existing=await db.sales_opportunities.find_one({'id':enquiry['sales_opportunity_id']},{'_id':0})
        if existing:
            await finish_website_enquiry_conversion(user,enquiry,existing)
            return {**project(existing),'already_converted':True}
    existing=await db.sales_opportunities.find_one({'source_enquiry_id':enquiry_id},{'_id':0})
    if existing:
        await finish_website_enquiry_conversion(user,enquiry,existing)
        return {**project(existing),'already_converted':True}
    owner_id=body.owner_user_id or user['id']
    if owner_id!=user['id']:await require(user,'sales.opportunities.assign')
    owner=await validate_owner(owner_id)
    settings=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'currency':1})
    currency=(settings or {}).get('currency','EUR').upper()
    stage_config=await current_pipeline_config()
    initial_stage=next((item for item in stage_config['stages'] if item['key']=='new' and item['outcome']=='open'),None)
    if not initial_stage:initial_stage=next(item for item in stage_config['stages'] if item['outcome']=='open')
    values=website_enquiry_opportunity_values(enquiry,body,owner,currency,initial_stage)
    row=document(**values,created_by=user['id'],created_by_name=user.get('name',''),updated_by=user['id'])
    try:await db.sales_opportunities.insert_one(row.copy())
    except DuplicateKeyError:
        existing=await db.sales_opportunities.find_one({'source_enquiry_id':enquiry_id},{'_id':0})
        if not existing:raise
        await finish_website_enquiry_conversion(user,enquiry,existing)
        return {**project(existing),'already_converted':True}
    await finish_website_enquiry_conversion(user,enquiry,row)
    await audit(user,'sales.website_enquiry_converted','sales_opportunity',row['id'],
        after={'source_enquiry_id':enquiry_id,'owner_user_id':owner_id,'source':'website'})
    return {**project(row),'already_converted':False}


@router.get('/owners', response_model=list[Result])
async def owners(user=Depends(current_user)):
    await require(user, 'sales.opportunities.assign')
    rows = await db.users.find({'status': 'active', 'roles': {'$in': list(SALES_ROLES)}}, {'_id': 0, 'id': 1, 'name': 1, 'roles': 1}).sort('name', 1).limit(500).to_list(500)
    return rows


@router.get('/products', response_model=list[Result])
async def products(channel: Literal['', 'website', 'dealer', 'staff'] = '', user=Depends(current_user)):
    await require(user, 'sales.opportunities.view')
    query = {'status': 'published'}
    if channel:
        query = {'$and': [query, {'$or': [{'channels': channel}, {'channels': {'$exists': False}}]}]}
    rows = await db.products.find(query, {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'product_type': 1, 'variants': 1}).sort('title.en', 1).limit(1000).to_list(1000)
    for row in rows:
        row['variants'] = [{'id': variant.get('id'), 'sku': variant.get('sku', ''), 'title': variant.get('title', ''), 'status': variant.get('status', 'active')}
            for variant in row.get('variants', []) if variant.get('status', 'active') == 'active']
    return rows


@router.get('/opportunities', response_model=list[Result])
async def opportunities(q: str = Query('', max_length=100), stage: str = '', source: Literal['', 'website', 'social', 'email', 'phone', 'referral', 'event', 'campaign', 'partner', 'affiliate', 'manual', 'other'] = '', owner_user_id: str = '', user=Depends(current_user)):
    scope = await scoped_query(user)
    query = dict(scope)
    if stage:
        config = await current_pipeline_config()
        validate_active_stage(stage, config['stages'])
        query['stage'] = stage
    if source == 'other':
        query['source'] = {'$nin': list(SALES_SOURCES)}
    elif source:
        query['source'] = source
    if owner_user_id and is_manager(user):
        query['owner_user_id'] = owner_user_id
    if q.strip():
        pattern = re.escape(q.strip())
        query['$or'] = [{'title': {'$regex': pattern, '$options': 'i'}}, {'company_name': {'$regex': pattern, '$options': 'i'}}, {'contact_name': {'$regex': pattern, '$options': 'i'}}, {'contact_email': {'$regex': pattern, '$options': 'i'}}]
    rows = await db.sales_opportunities.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).limit(500).to_list(500)
    return rows


@router.get('/opportunities/{opportunity_id}', response_model=Result)
async def opportunity(opportunity_id: str, user=Depends(current_user)):
    return project(await scoped_record(user, opportunity_id))


@router.post('/opportunities', response_model=Result)
async def create_opportunity(body: OpportunityCreate, user=Depends(current_user)):
    await require(user, 'sales.opportunities.create')
    if not set(user.get('roles', [])) & SALES_ROLES:
        fail(403, 'STAFF_REQUIRED', 'Only authorized Sales staff can create opportunities.')
    currency = body.currency.upper()
    cfg = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1})
    if currency != (cfg or {}).get('currency', 'EUR'):
        fail(422, 'UNSUPPORTED_CURRENCY', 'Use the currently configured Sales currency.')
    await validate_products(body.product_ids)
    customer = await validate_customer(user, body.customer_id)
    stage_config = await current_pipeline_config()
    initial_stage = next((item for item in stage_config['stages'] if item['key'] == 'new' and item['outcome'] == 'open'), None)
    if not initial_stage:
        initial_stage = next(item for item in stage_config['stages'] if item['outcome'] == 'open')
    owner_id = body.owner_user_id or user['id']
    owner = {'id': user['id'], 'name': user.get('name', '')} if owner_id == user['id'] else None
    if owner_id != user['id']:
        await require(user, 'sales.opportunities.assign')
        owner = await validate_owner(owner_id)
    row = document(**body.model_dump(exclude={'expected_close_at', 'next_action_at', 'currency', 'company_name', 'contact_email', 'owner_user_id'}),
        company_name=customer['business_name'] if customer else body.company_name,
        contact_email=normalized_contact_email(body.contact_email),
        expected_close_at=body.expected_close_at.isoformat() if body.expected_close_at else None,
        next_action_at=body.next_action_at.isoformat() if body.next_action_at else None,
        currency=currency, owner_user_id=owner_id, owner_name=owner.get('name',''), stage=initial_stage['key'], status='open', lost_reason='', revision=1,
        created_by=user['id'], updated_by=user['id'], closed_at=None)
    await db.sales_opportunities.insert_one(row.copy())
    await db.sales_activities.insert_one(document(opportunity_id=row['id'],kind='created',actor_id=user['id'],summary='Opportunity created.'))
    await audit(user, 'sales.opportunity_created', 'sales_opportunity', row['id'], after={'stage': initial_stage['key'], 'owner_user_id': owner_id, 'source': body.source})
    await emit_business_notice('sales.opportunity.created',row.get('customer_id'),row['id'])
    return project(row)


@router.put('/opportunities/{opportunity_id}', response_model=Result)
async def update_opportunity(opportunity_id: str, body: OpportunityUpdate, user=Depends(current_user)):
    await require(user, 'sales.opportunities.edit')
    old = await scoped_record(user, opportunity_id)
    if old['owner_user_id'] != user['id'] and not is_manager(user):
        fail(403, 'SALES_SCOPE_REQUIRED', 'You can only edit your assigned opportunities.')
    data = body.model_dump(exclude={'revision'}, exclude_unset=True)
    if not data:
        return project(old)
    if 'contact_email' in data:
        data['contact_email'] = normalized_contact_email(data['contact_email'])
    if 'owner_user_id' in data and data['owner_user_id'] != old['owner_user_id']:
        await require(user, 'sales.opportunities.assign')
        owner = await validate_owner(data['owner_user_id'])
        data['owner_name'] = owner.get('name', '')
    if 'customer_id' in data and data['customer_id']:
        customer = await validate_customer(user, data['customer_id'])
        data['company_name'] = customer['business_name']
    elif old.get('customer_id') and not ('customer_id' in data and data['customer_id'] is None) and 'company_name' in data:
        if data['company_name'] != old['company_name']:
            fail(409, 'CUSTOMER_NAME_LINKED', 'Update the linked customer record to change its company name.')
        data.pop('company_name')
    if 'product_ids' in data and data['product_ids'] is not None:
        await validate_products(data['product_ids'])
    if 'estimated_value_minor' in data or 'probability' in data:
        await require(user, 'sales.opportunities.edit')
    next_stage = data.get('stage', old['stage'])
    config = await current_pipeline_config()
    validate_active_stage(next_stage, config['stages'])
    validate_stage_transition(old['stage'], next_stage, is_manager(user))
    if next_stage in ('won', 'lost'):
        await require(user, 'sales.opportunities.close')
        if next_stage == 'lost' and not (data.get('lost_reason') or old.get('lost_reason')):
            fail(422, 'LOST_REASON_REQUIRED', 'Add a reason before marking an opportunity lost.')
    elif old.get('lost_reason') and 'lost_reason' not in data:
        data['lost_reason'] = ''
    for key in ('expected_close_at', 'next_action_at'):
        if key in data:
            data[key] = data[key].isoformat() if data[key] else None
    stage_changed = next_stage != old['stage']
    if stage_changed:
        data['status'] = opportunity_status(next_stage)
    data['updated_at'] = now()
    data['updated_by'] = user['id']
    if stage_changed:
        data['closed_at'] = data['updated_at'] if next_stage in ('won', 'lost') else None
    result = await db.sales_opportunities.update_one({'id': opportunity_id, 'revision': body.revision, 'owner_user_id': old['owner_user_id']}, {'$set': data, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Opportunity changed. Reload before saving.')
    new = await db.sales_opportunities.find_one({'id': opportunity_id}, {'_id': 0})
    changed_fields = sorted(k for k in data if k not in ('updated_at', 'updated_by'))
    summary = 'Opportunity updated.'
    if next_stage != old['stage']:
        summary = f"Stage changed from {old['stage']} to {next_stage}."
    elif new['owner_user_id'] != old['owner_user_id']:
        summary = 'Opportunity owner changed.'
    await db.sales_activities.insert_one(document(opportunity_id=opportunity_id,kind='updated',actor_id=user['id'],actor_name=user.get('name',''),summary=summary,changed_fields=changed_fields,stage_outcome=next_stage if stage_changed and next_stage in ('won','lost') else None))
    await audit(user, 'sales.opportunity_updated', 'sales_opportunity', opportunity_id, before={'stage': old['stage'], 'owner_user_id': old['owner_user_id']}, after={'stage': new['stage'], 'owner_user_id': new['owner_user_id'], 'changed_fields': sorted(k for k in data if k not in ('updated_at', 'updated_by'))})
    if stage_changed or new['owner_user_id']!=old['owner_user_id']:
        await emit_business_notice('sales.opportunity.updated',new.get('customer_id'),opportunity_id)
    return project(new)


@router.get('/opportunities/{opportunity_id}/activities', response_model=list[Result])
async def activities(opportunity_id: str, user=Depends(current_user)):
    await require(user, 'sales.activities.view')
    await scoped_record(user, opportunity_id)
    return await db.sales_activities.find({'opportunity_id': opportunity_id}, {'_id': 0}).sort('created_at', -1).limit(100).to_list(100)


@router.post('/opportunities/{opportunity_id}/activities', response_model=Result)
async def add_activity(opportunity_id: str, body: ActivityNote, user=Depends(current_user)):
    await require(user, 'sales.activities.create')
    await scoped_record(user, opportunity_id)
    row = document(opportunity_id=opportunity_id,kind='note',actor_id=user['id'],actor_name=user.get('name',''),summary=body.note)
    await db.sales_activities.insert_one(row.copy())
    await audit(user, 'sales.opportunity_note_added', 'sales_opportunity', opportunity_id)
    return row


async def sales_task_scope(user):
    await require(user, 'sales.tasks.view')
    if is_manager(user):
        return {}
    if 'sales_rep' in user.get('roles', []):
        opportunity_ids = await db.sales_opportunities.distinct('id', {'owner_user_id': user['id']})
        return {'$and': [{'owner_user_id': user['id']}, {'$or': [
            {'opportunity_id': None}, {'opportunity_id': {'$in': opportunity_ids}},
        ]}]}
    fail(403, 'SALES_SCOPE_REQUIRED', 'Sales tasks are limited to assigned representatives.')


def sales_task_query(scope, status='open', owner_user_id='', opportunity_id='', due_from=None, due_to=None,
    overdue_only=False, q='', today=None):
    clauses = [scope]
    if status != 'all':
        clauses.append({'status': status})
    elif overdue_only:
        clauses.append({'status': 'open'})
    if owner_user_id:
        clauses.append({'owner_user_id': owner_user_id})
    if opportunity_id:
        clauses.append({'opportunity_id': opportunity_id})
    if due_from:
        clauses.append({'due_at': {'$gte': due_from.isoformat()}})
    if due_to:
        clauses.append({'due_at': {'$lte': due_to.isoformat()}})
    if overdue_only:
        clauses.append({'due_at': {'$lt': (today or date.today()).isoformat()}})
    if q.strip():
        pattern = re.escape(q.strip()[:100])
        clauses.append({'$or': [{'title': {'$regex': pattern, '$options': 'i'}},
                                {'description': {'$regex': pattern, '$options': 'i'}},
                                {'opportunity_title': {'$regex': pattern, '$options': 'i'}},
                                {'company_name': {'$regex': pattern, '$options': 'i'}}]})
    return {'$and': clauses}


def sales_task_report_pipeline(start, end, today, due_through):
    """Aggregate workload and activity without returning task descriptions or customer details."""
    return [{'$match': sales_task_report_match(start, end)}, {'$group': {
        '_id': {'$ifNull': ['$owner_user_id', '']},
        'owner_name': {'$first': {'$ifNull': ['$owner_name', '']}},
        'open_tasks': {'$sum': {'$cond': [{'$eq': ['$status', 'open']}, 1, 0]}},
        'overdue_open_tasks': {'$sum': {'$cond': [{'$and': [
            {'$eq': ['$status', 'open']}, {'$ne': ['$due_at', None]}, {'$lt': ['$due_at', today]},
        ]}, 1, 0]}},
        'due_in_next_7_days': {'$sum': {'$cond': [{'$and': [
            {'$eq': ['$status', 'open']}, {'$gte': ['$due_at', today]}, {'$lte': ['$due_at', due_through]},
        ]}, 1, 0]}},
        'created_in_month': {'$sum': {'$cond': [{'$and': [
            {'$gte': ['$created_at', start]}, {'$lt': ['$created_at', end]},
        ]}, 1, 0]}},
        'completed_in_month': {'$sum': {'$cond': [{'$and': [
            {'$eq': ['$status', 'completed']}, {'$gte': ['$completed_at', start]}, {'$lt': ['$completed_at', end]},
        ]}, 1, 0]}},
    }}, {'$sort': {'owner_name': 1, '_id': 1}}]


def sales_task_report_match(start, end, owner_user_id=''):
    relevant = {'$or': [
        {'status': 'open'},
        {'created_at': {'$gte': start, '$lt': end}},
        {'status': 'completed', 'completed_at': {'$gte': start, '$lt': end}},
    ]}
    clauses = [relevant]
    if owner_user_id:
        clauses.append({'owner_user_id': owner_user_id})
    return {'$and': clauses}


@router.get('/tasks', response_model=Result)
async def sales_tasks(q: str = Query('', max_length=100), status: Literal['open', 'completed', 'all'] = 'open',
    owner_user_id: str = Query('', max_length=100), opportunity_id: str = Query('', max_length=100),
    due_from: date | None = None, due_to: date | None = None, overdue_only: bool = False,
    page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    scope = await sales_task_scope(user)
    if due_from and due_to and due_from > due_to:
        fail(422, 'INVALID_PERIOD', 'Start date must not follow the end date.')
    if overdue_only and status == 'completed':
        fail(422, 'INVALID_TASK_FILTER', 'Completed tasks cannot be overdue.')
    if owner_user_id:
        if not is_manager(user) and owner_user_id != user['id']:
            fail(404, 'NOT_FOUND', 'Sales tasks not found.')
    if opportunity_id:
        await scoped_record(user, opportunity_id)
    query = sales_task_query(scope, status, owner_user_id, opportunity_id, due_from, due_to, overdue_only, q)
    total = await db.sales_tasks.count_documents(query)
    rows = await db.sales_tasks.find(query, {'_id': 0}).sort([('due_at_sort', 1), ('created_at', -1), ('id', 1)]).skip((page-1)*page_size).limit(page_size).to_list(page_size)
    return {'items': rows, 'total': total, 'page': page, 'page_size': page_size}


@router.get('/reports/follow-up', response_model=Result)
async def sales_follow_up_report(month: str = Query(pattern=r'^\d{4}-(0[1-9]|1[0-2])$'),
    owner_user_id: str = Query('', max_length=100), user=Depends(current_user)):
    await require(user, 'sales.reports.view')
    if owner_user_id:
        if not is_manager(user):
            fail(403, 'SALES_SCOPE_REQUIRED', 'Only Sales Managers can filter follow-up reports by owner.')
        await validate_owner(owner_user_id)
    start, end = sales_month_bounds(month)
    today = date.today()
    due_through = (today + timedelta(days=7)).isoformat()
    owners = await db.sales_tasks.aggregate([
        *sales_task_report_pipeline(start, end, today.isoformat(), due_through),
    ]).to_list(None)
    metrics = [{
        'owner_user_id': row['_id'], 'owner_name': row.get('owner_name', ''),
        'open_tasks': row.get('open_tasks', 0), 'overdue_open_tasks': row.get('overdue_open_tasks', 0),
        'due_in_next_7_days': row.get('due_in_next_7_days', 0),
        'created_in_month': row.get('created_in_month', 0), 'completed_in_month': row.get('completed_in_month', 0),
    } for row in owners]
    fields = ('open_tasks', 'overdue_open_tasks', 'due_in_next_7_days', 'created_in_month', 'completed_in_month')
    totals = {key: sum(row[key] for row in metrics) for key in fields}
    return {'period': month, 'as_of_date': today.isoformat(), 'owners': metrics, 'totals': totals,
        'definitions': {'open_tasks': 'Tasks currently open as of the report date.',
            'overdue_open_tasks': 'Currently open tasks with a due date before the report date.',
            'due_in_next_7_days': 'Currently open tasks due from the report date through seven days after it, inclusive.',
            'created_in_month': 'Tasks created during the selected UTC month, grouped by their current owner.',
            'completed_in_month': 'Tasks currently completed with a completion timestamp in the selected UTC month; reopened tasks are excluded.'}}


@router.post('/tasks', response_model=Result)
async def create_sales_task(body: SalesTaskCreate, user=Depends(current_user)):
    await require(user, 'sales.tasks.create')
    if not set(user.get('roles', [])) & SALES_ROLES:
        fail(403, 'STAFF_REQUIRED', 'Only authorized Sales staff can create tasks.')
    opportunity = await scoped_record(user, body.opportunity_id) if body.opportunity_id else None
    requested_owner = body.owner_user_id
    if requested_owner and requested_owner != user['id']:
        await require(user, 'sales.opportunities.assign')
        owner = await validate_owner(requested_owner)
    else:
        owner_id = requested_owner or (opportunity or {}).get('owner_user_id') or user['id']
        if owner_id != user['id']:
            await require(user, 'sales.opportunities.assign')
            owner = await validate_owner(owner_id)
        else:
            owner = {'id': user['id'], 'name': user.get('name', '')}
    if opportunity and owner['id'] != opportunity['owner_user_id']:
        fail(422, 'TASK_OWNER_MISMATCH', 'Assign the task to the owner of its linked opportunity.')
    due_at = body.due_at.isoformat() if body.due_at else None
    row = document(opportunity_id=body.opportunity_id, opportunity_title=(opportunity or {}).get('title', ''),
        company_name=(opportunity or {}).get('company_name', ''), owner_user_id=owner['id'], owner_name=owner.get('name', ''),
        title=body.title, description=body.description, due_at=due_at, due_at_sort=due_at or '9999-12-31',
        priority=body.priority, status='open', completed_at=None, completed_by=None, revision=1,
        created_by=user['id'], updated_by=user['id'])
    await db.sales_tasks.insert_one(row.copy())
    await audit(user, 'sales.task_created', 'sales_task', row['id'], after={'owner_user_id': row['owner_user_id'], 'opportunity_id': row['opportunity_id'], 'due_at': due_at})
    return row


@router.put('/tasks/{task_id}', response_model=Result)
async def update_sales_task(task_id: str, body: SalesTaskUpdate, user=Depends(current_user)):
    await require(user, 'sales.tasks.update')
    scope = await sales_task_scope(user)
    old = await db.sales_tasks.find_one({'$and': [scope, {'id': task_id}]}, {'_id': 0})
    if not old:
        fail(404, 'NOT_FOUND', 'Sales task not found.')
    data = body.model_dump(exclude={'revision'}, exclude_unset=True)
    if not data:
        return old
    if 'owner_user_id' in data and data['owner_user_id'] != old['owner_user_id']:
        await require(user, 'sales.opportunities.assign')
        owner = await validate_owner(data['owner_user_id'])
        if old.get('opportunity_id'):
            opportunity = await scoped_record(user, old['opportunity_id'])
            if owner['id'] != opportunity['owner_user_id']:
                fail(422, 'TASK_OWNER_MISMATCH', 'Assign the task to the owner of its linked opportunity.')
        data['owner_name'] = owner.get('name', '')
    if 'due_at' in data:
        data['due_at'] = data['due_at'].isoformat() if data['due_at'] else None
        data['due_at_sort'] = data['due_at'] or '9999-12-31'
    if 'status' in data and data['status'] != old['status']:
        if data['status'] == 'completed':
            data.update({'completed_at': now(), 'completed_by': user['id']})
        else:
            data.update({'completed_at': None, 'completed_by': None})
    data.update({'updated_at': now(), 'updated_by': user['id']})
    result = await db.sales_tasks.update_one({'$and': [scope, {'id': task_id, 'revision': body.revision}]}, {'$set': data, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sales task changed. Reload before updating it.')
    row = await db.sales_tasks.find_one({'id': task_id}, {'_id': 0})
    await audit(user, 'sales.task_updated', 'sales_task', task_id,
        before={'status': old['status'], 'owner_user_id': old['owner_user_id'], 'due_at': old.get('due_at')},
        after={'status': row['status'], 'owner_user_id': row['owner_user_id'], 'due_at': row.get('due_at')})
    return row
