"""Versioned internal sales quotes using the shared catalogue and price resolver."""
import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator

from auth import current_user
from core import db, Input, Result, document, now, fail, require, audit
from sales import is_manager, scoped_record, scoped_query, validate_customer, normalized_contact_email
from shop_pricing import resolve_price

router = APIRouter(prefix='/sales')


def quote_status(needs_approval, discount_minor=0):
    return 'pending_approval' if needs_approval or discount_minor > 0 else 'draft'


def decision_status(decision):
    return {'approve': 'approved', 'reject': 'rejected'}[decision]


def validate_decision(actor_id, creator_id):
    if actor_id == creator_id:
        fail(409, 'SELF_APPROVAL', 'A different authorized Sales Manager must decide this quote.')


def quote_net_subtotal(subtotal_minor, discount_minor):
    if discount_minor < 0 or discount_minor > subtotal_minor:
        fail(422, 'INVALID_QUOTE_DISCOUNT', 'The discount cannot exceed the quote subtotal.')
    return subtotal_minor - discount_minor


def validate_quote_product_channel(product):
    """Reject products explicitly excluded from internal Sales; allow legacy rows without channel metadata."""
    channels = product.get('channels')
    if channels is not None and (not isinstance(channels, list) or 'staff' not in channels):
        fail(422, 'PRODUCT_CHANNEL_UNAVAILABLE', 'This product is not enabled for internal Sales quotes.')


class QuoteLine(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1, le=10000)
    unit_price_minor: int | None = Field(default=None, ge=0, le=10000000000)


class QuoteAlternative(Input):
    title: str = Field(min_length=3, max_length=160)
    discount_minor: int = Field(default=0, ge=0, le=10000000000)
    lines: list[QuoteLine] = Field(min_length=1, max_length=10)


class QuoteInput(Input):
    opportunity_id: str | None = Field(default=None, max_length=100)
    customer_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    contact_name: str = Field(default='', max_length=160)
    contact_email: str = Field(default='', max_length=254)
    valid_until: date | None = None
    payment_terms: str = Field(default='', max_length=2000)
    delivery_terms: str = Field(default='', max_length=2000)
    warranty_terms: str = Field(default='', max_length=2000)
    license_terms: str = Field(default='', max_length=2000)
    internal_notes: str = Field(default='', max_length=5000)
    discount_minor: int = Field(default=0, ge=0, le=10000000000)
    lines: list[QuoteLine] = Field(min_length=1, max_length=50)
    alternatives: list[QuoteAlternative] = Field(default_factory=list, max_length=5)

    @model_validator(mode='after')
    def require_related_record(self):
        if not self.opportunity_id and not self.customer_id:
            raise ValueError('Link a quote to a customer or sales opportunity.')
        if self.valid_until and self.valid_until < date.today():
            raise ValueError('The quote validity date cannot be in the past.')
        return self


class QuoteUpdate(QuoteInput):
    revision: int = Field(ge=1)


class QuoteDecision(Input):
    decision: Literal['approve', 'reject']
    reason: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def rejection_requires_reason(self):
        if self.decision == 'reject' and len(self.reason.strip()) < 3:
            raise ValueError('Add a reason when rejecting a quote.')
        return self


async def prepare_quote_lines(requested_lines, customer_id, currency):
    lines = []
    needs_approval = False
    for line in requested_lines:
        product = await db.products.find_one({'id': line.product_id, 'status': 'published'}, {'_id': 0})
        if not product:
            fail(422, 'PRODUCT_UNAVAILABLE', 'One or more quoted products are not published.')
        validate_quote_product_channel(product)
        variant = None
        if line.variant_id:
            variant = next((row for row in product.get('variants', []) if row.get('id') == line.variant_id and row.get('status', 'active') == 'active'), None)
            if not variant:
                fail(422, 'VARIANT_UNAVAILABLE', 'Choose an active variant for each quoted product.')
        price = await resolve_price(product, variant, line.quantity, customer_id, None)
        if price['currency'].upper() != currency:
            fail(422, 'UNSUPPORTED_CURRENCY', 'The quote must use the configured Shop currency.')
        if line.unit_price_minor is None:
            unit_price_minor = price['unit_price_minor']
            if unit_price_minor <= 0:
                fail(422, 'QUOTE_PRICE_REQUIRED', 'Enter a proposed unit price for products without an approved price.')
            overridden = False
        else:
            unit_price_minor = line.unit_price_minor
            overridden = unit_price_minor != price['unit_price_minor']
        if unit_price_minor <= 0:
            fail(422, 'QUOTE_PRICE_REQUIRED', 'Quoted unit prices must be greater than zero.')
        needs_approval = needs_approval or overridden
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        if isinstance(title, dict):
            title = title.get('en') or title.get('el') or product.get('sku') or 'Product'
        lines.append({
            'product_id': product['id'], 'variant_id': (variant or {}).get('id'),
            'title': title, 'sku': (variant or product).get('sku', product.get('sku', '')),
            'quantity': line.quantity, 'unit_price_minor': unit_price_minor,
            'subtotal_minor': unit_price_minor * line.quantity,
            'price_source': 'negotiated' if overridden else price['price_source'],
            'price_rule_id': price.get('rule_id'), 'approval_required': overridden,
        })
    return lines, needs_approval


async def prepare_quote(user, body):
    opportunity = None
    if body.opportunity_id:
        opportunity = await scoped_record(user, body.opportunity_id)
        if body.customer_id and opportunity.get('customer_id') and body.customer_id != opportunity['customer_id']:
            fail(422, 'QUOTE_CUSTOMER_MISMATCH', 'The quote customer must match the linked opportunity.')

    customer_id = body.customer_id or (opportunity or {}).get('customer_id')
    customer = await validate_customer(user, customer_id) if customer_id else None
    if customer_id and not customer:
        fail(404, 'NOT_FOUND', 'Customer not found.')
    if not opportunity and not customer:
        fail(422, 'QUOTE_LINK_REQUIRED', 'Link a quote to a customer or sales opportunity.')

    config = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1})
    currency = (config or {}).get('currency', 'EUR').upper()
    if body.contact_email:
        contact_email = normalized_contact_email(body.contact_email)
    else:
        contact_email = (opportunity or {}).get('contact_email', '')
    contact_name = body.contact_name or (opportunity or {}).get('contact_name', '')
    company_name = (customer or {}).get('business_name') or (opportunity or {}).get('company_name', '')
    if not company_name:
        fail(422, 'QUOTE_COMPANY_REQUIRED', 'Add a company or customer before preparing a quote.')

    if opportunity:
        owner_user_id = opportunity['owner_user_id']
        owner_name = opportunity.get('owner_name', '')
    else:
        owner_user_id = user['id']
        owner_name = user.get('name', '')

    lines, needs_approval = await prepare_quote_lines(body.lines, customer_id, currency)
    subtotal_minor = sum(line['subtotal_minor'] for line in lines)
    if subtotal_minor <= 0:
        fail(422, 'QUOTE_TOTAL_REQUIRED', 'The quote subtotal must be greater than zero.')
    net_subtotal_minor = quote_net_subtotal(subtotal_minor, body.discount_minor)
    alternatives = []
    for option in body.alternatives:
        option_title = option.title.strip()
        if len(option_title) < 3:
            fail(422, 'QUOTE_ALTERNATIVE_TITLE_REQUIRED', 'Give each alternative option a descriptive title.')
        option_lines, option_requires_approval = await prepare_quote_lines(option.lines, customer_id, currency)
        option_subtotal = sum(line['subtotal_minor'] for line in option_lines)
        if option_subtotal <= 0:
            fail(422, 'QUOTE_TOTAL_REQUIRED', 'Each alternative option must have a positive subtotal.')
        option_net = quote_net_subtotal(option_subtotal, option.discount_minor)
        alternatives.append({
            'title': option_title, 'lines': option_lines, 'subtotal_minor': option_subtotal,
            'discount_minor': option.discount_minor, 'net_subtotal_minor': option_net,
            'tax_minor': None, 'amount_total_minor': None, 'tax_status': 'pending_review',
        })
        needs_approval = needs_approval or option_requires_approval or option.discount_minor > 0
    return {
        'opportunity_id': body.opportunity_id, 'customer_id': customer_id,
        'company_name': company_name, 'contact_name': contact_name,
        'contact_email': contact_email, 'owner_user_id': owner_user_id,
        'owner_name': owner_name, 'title': body.title,
        'valid_until': body.valid_until.isoformat() if body.valid_until else None,
        'payment_terms': body.payment_terms, 'delivery_terms': body.delivery_terms,
        'warranty_terms': body.warranty_terms, 'license_terms': body.license_terms,
        'internal_notes': body.internal_notes, 'lines': lines, 'alternatives': alternatives, 'currency': currency,
        'subtotal_minor': subtotal_minor, 'discount_minor': body.discount_minor,
        'net_subtotal_minor': net_subtotal_minor,
        'tax_minor': None, 'amount_total_minor': None,
        'tax_status': 'pending_review', 'status': quote_status(needs_approval, body.discount_minor),
    }


async def quote_scope(user):
    if is_manager(user):
        await require(user, 'sales.quotes.view')
        return {}
    await require(user, 'sales.quotes.view')
    if 'sales_rep' in user.get('roles', []):
        return {'owner_user_id': user['id']}
    fail(403, 'SALES_SCOPE_REQUIRED', 'Sales quote records are limited to assigned representatives.')


async def scoped_quote(user, quote_id):
    scope = await quote_scope(user)
    row = await db.sales_quotes.find_one({'$and': [scope, {'id': quote_id}]}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Quote not found.')
    return row


async def save_version(row, actor_id, event_type):
    snapshot = {k: v for k, v in row.items() if k != '_id'}
    await db.sales_quote_versions.insert_one(document(
        quote_id=row['id'], version=row['version'], revision=row['revision'],
        event_type=event_type, actor_id=actor_id, snapshot=snapshot,
    ))


@router.get('/quotes', response_model=Result)
async def quotes(q: str = Query('', max_length=100), status: str = '', page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    scope = await quote_scope(user)
    query = dict(scope)
    if status:
        if status not in {'draft', 'pending_approval', 'approved', 'rejected'}:
            fail(422, 'INVALID_QUOTE_STATUS', 'Select a valid quote status.')
        query['status'] = status
    if q.strip():
        pattern = re.escape(q.strip())
        query['$or'] = [{'title': {'$regex': pattern, '$options': 'i'}}, {'company_name': {'$regex': pattern, '$options': 'i'}}, {'contact_name': {'$regex': pattern, '$options': 'i'}}]
    total = await db.sales_quotes.count_documents(query)
    rows = await db.sales_quotes.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {'items': rows, 'total': total, 'page': page, 'page_size': page_size}


@router.get('/quotes/{quote_id}', response_model=Result)
async def quote(quote_id: str, user=Depends(current_user)):
    return await scoped_quote(user, quote_id)


@router.post('/quotes', response_model=Result)
async def create_quote(body: QuoteInput, user=Depends(current_user)):
    await require(user, 'sales.quotes.create')
    if not set(user.get('roles', [])) & {'super_admin', 'admin', 'sales_manager', 'sales_rep'}:
        fail(403, 'STAFF_REQUIRED', 'Only authorized Sales staff can create quotes.')
    data = await prepare_quote(user, body)
    row = document(**data, version=1, revision=1, created_by=user['id'], updated_by=user['id'], decided_by=None, decision_reason='')
    row['quote_family_id'] = row['id']
    row['supersedes_quote_id'] = None
    await db.sales_quotes.insert_one(row.copy())
    await save_version(row, user['id'], 'created')
    await audit(user, 'sales.quote_created', 'sales_quote', row['id'], after={'status': row['status'], 'subtotal_minor': row['subtotal_minor'], 'discount_minor': row['discount_minor'], 'net_subtotal_minor': row['net_subtotal_minor'], 'alternative_count': len(row['alternatives']), 'currency': row['currency'], 'version': 1})
    return row


@router.put('/quotes/{quote_id}', response_model=Result)
async def update_quote(quote_id: str, body: QuoteUpdate, user=Depends(current_user)):
    await require(user, 'sales.quotes.edit')
    old = await scoped_quote(user, quote_id)
    if old['status'] in {'approved', 'rejected'}:
        fail(409, 'QUOTE_VERSION_LOCKED', 'Create a new quote version after a decision; approved and rejected versions are immutable.')
    if old['created_by'] != user['id'] and not is_manager(user):
        fail(403, 'SALES_SCOPE_REQUIRED', 'You can only edit quotes you created.')
    data = await prepare_quote(user, body)
    row = {**old, **data, 'version': old['version'] + 1, 'revision': old['revision'] + 1, 'updated_at': now(), 'updated_by': user['id'], 'decided_by': None, 'decision_reason': ''}
    result = await db.sales_quotes.update_one({'id': quote_id, 'revision': body.revision, 'status': {'$in': ['draft', 'pending_approval']}}, {'$set': {k: v for k, v in row.items() if k not in {'id', 'created_at', 'created_by'}}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Quote changed or was decided. Reload before saving.')
    await save_version(row, user['id'], 'updated')
    await audit(user, 'sales.quote_updated', 'sales_quote', quote_id, before={'status': old['status'], 'discount_minor': old.get('discount_minor', 0), 'alternative_count': len(old.get('alternatives', [])), 'version': old['version']}, after={'status': row['status'], 'subtotal_minor': row['subtotal_minor'], 'discount_minor': row['discount_minor'], 'net_subtotal_minor': row['net_subtotal_minor'], 'alternative_count': len(row['alternatives']), 'currency': row['currency'], 'version': row['version']})
    return row


@router.post('/quotes/{quote_id}/decision', response_model=Result)
async def decide_quote(quote_id: str, body: QuoteDecision, user=Depends(current_user)):
    await require(user, 'sales.quotes.approve')
    if not is_manager(user):
        fail(403, 'SALES_MANAGER_REQUIRED', 'Only a Sales Manager can decide a quote.')
    old = await scoped_quote(user, quote_id)
    if old['status'] != 'pending_approval':
        fail(409, 'QUOTE_NOT_PENDING', 'Only quotes awaiting approval can be decided.')
    validate_decision(user['id'], old.get('updated_by', old['created_by']))
    status = decision_status(body.decision)
    result = await db.sales_quotes.update_one({'id': quote_id, 'revision': old['revision'], 'status': 'pending_approval'}, {'$set': {
        'status': status, 'decided_by': user['id'], 'decision_reason': body.reason.strip(),
        'updated_at': now(), 'updated_by': user['id'],
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Quote changed. Reload before deciding.')
    row = await db.sales_quotes.find_one({'id': quote_id}, {'_id': 0})
    await save_version(row, user['id'], body.decision)
    await audit(user, 'sales.quote_decided', 'sales_quote', quote_id, before={'status': old['status']}, after={'status': status, 'discount_minor': row.get('discount_minor', 0), 'net_subtotal_minor': row.get('net_subtotal_minor'), 'reason': body.reason.strip()})
    return row


@router.get('/quotes/{quote_id}/versions', response_model=list[Result])
async def quote_versions(quote_id: str, user=Depends(current_user)):
    row = await scoped_quote(user, quote_id)
    family_id = row.get('quote_family_id', row['id'])
    scope = await quote_scope(user)
    family = await db.sales_quotes.find({'$and': [scope, {'quote_family_id': family_id}]}, {'_id': 0, 'id': 1}).to_list(100)
    quote_ids = [version['id'] for version in family]
    history = await db.sales_quote_versions.find({'quote_id': {'$in': quote_ids}}, {'_id': 0, 'id': 1, 'quote_id': 1, 'version': 1, 'revision': 1, 'event_type': 1, 'actor_id': 1, 'created_at': 1, 'snapshot.status': 1, 'snapshot.title': 1}).sort([('created_at', 1), ('revision', 1)]).to_list(1000)
    return history


@router.post('/quotes/{quote_id}/new-version', response_model=Result)
async def create_quote_version(quote_id: str, user=Depends(current_user)):
    await require(user, 'sales.quotes.create')
    await require(user, 'sales.quotes.edit')
    old = await scoped_quote(user, quote_id)
    if old['status'] not in {'approved', 'rejected'}:
        fail(409, 'QUOTE_VERSION_NOT_FINAL', 'A new version can be created after a quote decision.')
    if old['created_by'] != user['id'] and not is_manager(user):
        fail(403, 'SALES_SCOPE_REQUIRED', 'You can only create a new version of a quote you created.')
    source = QuoteInput(
        opportunity_id=old.get('opportunity_id'), customer_id=old.get('customer_id'),
        title=old['title'], contact_name=old.get('contact_name', ''), contact_email=old.get('contact_email', ''),
        valid_until=old.get('valid_until') if not old.get('valid_until') or old['valid_until'] >= date.today().isoformat() else None, payment_terms=old.get('payment_terms', ''),
        delivery_terms=old.get('delivery_terms', ''), warranty_terms=old.get('warranty_terms', ''),
        license_terms=old.get('license_terms', ''), internal_notes=old.get('internal_notes', ''),
        discount_minor=old.get('discount_minor', 0),
        alternatives=[QuoteAlternative(
            title=option['title'], discount_minor=option.get('discount_minor', 0),
            lines=[QuoteLine(product_id=line['product_id'], variant_id=line.get('variant_id'),
                quantity=line['quantity'], unit_price_minor=line['unit_price_minor']) for line in option.get('lines', [])],
        ) for option in old.get('alternatives', [])],
        lines=[QuoteLine(product_id=line['product_id'], variant_id=line.get('variant_id'), quantity=line['quantity'], unit_price_minor=line['unit_price_minor']) for line in old['lines']],
    )
    data = await prepare_quote(user, source)
    family_id = old.get('quote_family_id', old['id'])
    latest = await db.sales_quotes.find_one({'quote_family_id': family_id}, {'_id': 0, 'version': 1}, sort=[('version', -1)])
    next_version = (latest or {}).get('version', old['version']) + 1
    row = document(**data, quote_family_id=family_id, supersedes_quote_id=old['id'], version=next_version,
        revision=1, created_by=user['id'], updated_by=user['id'], decided_by=None, decision_reason='')
    await db.sales_quotes.insert_one(row.copy())
    await save_version(row, user['id'], 'new_version')
    await audit(user, 'sales.quote_version_created', 'sales_quote', row['id'], before={'quote_id': old['id'], 'version': old['version']}, after={'quote_id': row['id'], 'version': next_version, 'status': row['status'], 'discount_minor': row['discount_minor'], 'net_subtotal_minor': row['net_subtotal_minor'], 'alternative_count': len(row['alternatives'])})
    return row
