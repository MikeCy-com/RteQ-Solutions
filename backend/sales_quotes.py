"""Versioned sales quotes with controlled customer delivery and one-time responses."""
import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user, queue_sales_quote_email
from core import db, Input, Result, document, uid, now, fail, require, audit, rate_limit
from email_delivery import smtp_configured
from email_tokens import email_action_token_digest, new_email_action_token
from sales import is_manager, scoped_record, scoped_query, validate_customer, normalized_contact_email
from shop_pricing import partner_contract_is_current, resolve_price

router = APIRouter(prefix='/sales')
logger = logging.getLogger(__name__)


def quote_status(needs_approval, discount_minor=0):
    return 'pending_approval' if needs_approval or discount_minor > 0 else 'draft'


def decision_status(decision):
    return {'approve': 'approved', 'reject': 'rejected'}[decision]


def quote_response_filter(response_status):
    if not response_status:
        return {}
    if response_status not in {'pending', 'accepted', 'declined'}:
        fail(422, 'INVALID_QUOTE_RESPONSE_STATUS', 'Select a valid customer response status.')
    return {'customer_response_status': response_status}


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


def validate_partner_quote_product_channel(product, approved_product_ids):
    if product.get('id') not in (approved_product_ids or []):
        fail(422, 'PARTNER_PRODUCT_NOT_APPROVED', 'One or more products are not approved for this partner.')
    channels = product.get('channels')
    if channels is not None and (not isinstance(channels, list) or 'dealer' not in channels):
        fail(422, 'PRODUCT_CHANNEL_UNAVAILABLE', 'This product is not enabled for partner quotes.')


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
    partner_organization_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    contact_name: str = Field(default='', max_length=160)
    contact_email: str = Field(default='', max_length=254)
    contact_language: Literal['en', 'el'] = 'en'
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
        if self.partner_organization_id and (self.opportunity_id or self.customer_id):
            raise ValueError('A partner quote must link only to its partner organization.')
        if not self.opportunity_id and not self.customer_id and not self.partner_organization_id:
            raise ValueError('Link a quote to a customer, partner organization or sales opportunity.')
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


class QuotePublicToken(Input):
    token: str = Field(min_length=40, max_length=100)


class QuotePublicDecision(QuotePublicToken):
    decision: Literal['accept', 'decline']
    selected_option_id: str | None = Field(default=None, min_length=1, max_length=100)
    acknowledges_tax_pending: bool = False
    message: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def accept_acknowledges_tax_review(self):
        if self.decision == 'accept' and not self.acknowledges_tax_pending:
            raise ValueError('Confirm that tax is still under review before accepting this proposal.')
        return self


def quote_token_expiry(valid_until):
    """Expire response tokens at the end of the quote's stated validity date (UTC)."""
    day = date.fromisoformat(valid_until)
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=timezone.utc).isoformat()


def quote_needs_approval(quote):
    if quote.get('discount_minor', 0) > 0:
        return True
    for group in [quote.get('lines', []), *(item.get('lines', []) for item in quote.get('alternatives', []))]:
        if any(line.get('approval_required') or line.get('price_source') == 'negotiated' for line in group):
            return True
    return any(option.get('discount_minor', 0) > 0 for option in quote.get('alternatives', []))


def public_quote_view(quote):
    """Return only customer-facing quote fields; never expose internal notes or record IDs."""
    def public_line(line):
        return {
            'title': line.get('title', ''),
            'quantity': line.get('quantity', 0),
            'unit_price_minor': line.get('unit_price_minor', 0),
            'subtotal_minor': line.get('subtotal_minor', 0),
        }
    return {
        'title': quote.get('title', ''),
        'company_name': quote.get('company_name', ''),
        'version': quote.get('version', 1),
        'valid_until': quote.get('valid_until'),
        'currency': quote.get('currency', 'EUR'),
        'lines': [public_line(line) for line in quote.get('lines', [])],
        'subtotal_minor': quote.get('subtotal_minor', 0),
        'discount_minor': quote.get('discount_minor', 0),
        'net_subtotal_minor': quote.get('net_subtotal_minor', 0),
        'tax_status': 'pending_review',
        'payment_terms': quote.get('payment_terms', ''),
        'delivery_terms': quote.get('delivery_terms', ''),
        'warranty_terms': quote.get('warranty_terms', ''),
        'license_terms': quote.get('license_terms', ''),
        'alternatives': [{
            'id': option.get('id') or f'alternative-{index + 1}',
            'title': option.get('title', ''),
            'lines': [public_line(line) for line in option.get('lines', [])],
            'subtotal_minor': option.get('subtotal_minor', 0),
            'discount_minor': option.get('discount_minor', 0),
            'net_subtotal_minor': option.get('net_subtotal_minor', 0),
            'tax_status': 'pending_review',
        } for index, option in enumerate(quote.get('alternatives', []))],
    }


def quote_package(quote, option_id):
    """Resolve a customer-selected package from the immutable quote snapshot."""
    if option_id == 'main':
        return {
            'id': 'main', 'title': quote.get('title', ''),
            'lines': quote.get('lines', []),
            'subtotal_minor': quote.get('subtotal_minor', 0),
            'discount_minor': quote.get('discount_minor', 0),
            'net_subtotal_minor': quote.get('net_subtotal_minor', 0),
        }
    for index, option in enumerate(quote.get('alternatives', [])):
        stable_id = option.get('id') or f'alternative-{index + 1}'
        if stable_id == option_id:
            return {**option, 'id': stable_id}
    fail(422, 'QUOTE_OPTION_INVALID', 'Select a package offered in this quote.')


def customer_quote_package(quote, option_id):
    if not option_id:
        if quote.get('alternatives'):
            fail(422, 'QUOTE_OPTION_REQUIRED', 'Choose one of the packages offered in this quote.')
        option_id = 'main'
    return quote_package(quote, option_id)


def build_sales_order_document(quote):
    """Build a non-financial order snapshot for an accepted quote.

    Tax is unresolved, so this record cannot request payment, issue an invoice,
    post Finance entries, reserve inventory, or start fulfillment.
    """
    if quote.get('customer_response_status') != 'accepted' or not quote.get('customer_acknowledged_tax_pending'):
        fail(409, 'QUOTE_ACCEPTANCE_REQUIRED', 'An accepted quote with tax-review acknowledgement is required.')
    package = customer_quote_package(quote, quote.get('customer_selected_option_id', 'main'))
    return document(
        source_type='sales_quote', source_quote_id=quote['id'],
        order_no=f"SO-{quote['id'][:8].upper()}",
        source_quote_version=quote.get('version', 1),
        source_quote_option_id=package['id'], source_quote_option_title=package.get('title', ''),
        customer_id=quote.get('customer_id'), opportunity_id=quote.get('opportunity_id'),
        partner_organization_id=quote.get('partner_organization_id'),
        owner_user_id=quote.get('owner_user_id'), created_by=quote.get('created_by'),
        contact_name=quote.get('contact_name', ''), contact_email=quote.get('contact_email', ''),
        company_name=quote.get('company_name', ''), title=quote.get('title', ''),
        status='pending_tax_review', tax_status='pending_review',
        payment_status='not_requested', fulfillment_status='blocked_pending_tax_review',
        financial_posting_status='not_posted', currency=quote.get('currency', 'EUR'),
        lines=[{key: line.get(key) for key in (
            'product_id', 'variant_id', 'title', 'sku', 'quantity', 'unit_price_minor',
            'subtotal_minor', 'price_source', 'price_rule_id',
        ) if key in line} for line in package.get('lines', [])],
        subtotal_minor=package.get('subtotal_minor', 0),
        discount_minor=package.get('discount_minor', 0),
        net_subtotal_minor=package.get('net_subtotal_minor', 0),
        tax_minor=None, amount_total_minor=None,
        commercial_terms={key: quote.get(key, '') for key in (
            'payment_terms', 'delivery_terms', 'warranty_terms', 'license_terms',
        )},
        accepted_at=quote.get('customer_responded_at'),
    )


async def ensure_sales_order_for_accepted_quote(quote):
    """Create or recover the one order shell belonging to an accepted quote."""
    candidate = build_sales_order_document(quote)
    inserted = False
    try:
        result = await db.sales_orders.update_one(
            {'source_quote_id': quote['id']}, {'$setOnInsert': candidate}, upsert=True,
        )
        inserted = bool(result.upserted_id)
    except DuplicateKeyError:
        # Concurrent acceptance/retry: the unique source-quote index picked a winner.
        pass
    order = await db.sales_orders.find_one({'source_quote_id': quote['id']}, {'_id': 0})
    if not order:
        raise RuntimeError('Accepted quote order could not be recovered')
    quote_link = await db.sales_quotes.find_one(
        {'id': quote['id'], 'customer_response_status': 'accepted'},
        {'_id': 0, 'sales_order_id': 1, 'order_conversion_status': 1,
         'sales_order_status': 1, 'sales_order_tax_status': 1, 'order_converted_at': 1},
    )
    link_values = {
        'sales_order_id': order['id'], 'order_conversion_status': 'created',
        'sales_order_status': order['status'], 'sales_order_tax_status': order['tax_status'],
        'order_converted_at': order['created_at'],
    }
    link_needs_repair = quote_link and any(quote_link.get(key) != value for key, value in link_values.items())
    update = None
    if link_needs_repair:
        update = await db.sales_quotes.update_one(
            {'id': quote['id'], 'customer_response_status': 'accepted'},
            {'$set': {**link_values, 'updated_at': now()}},
        )
    if inserted:
        await audit(None, 'sales.quote_order_created', 'sales_order', order['id'],
            after={'source_quote_id': quote['id'], 'status': order['status'],
                   'tax_status': order['tax_status'], 'payment_status': order['payment_status']})
    elif update and update.modified_count:
        await audit(None, 'sales.quote_order_conversion_recovered', 'sales_quote', quote['id'],
            after={'order_conversion_status': 'created', 'sales_order_id': order['id']})
    return order


async def public_order_conversion_result(quote):
    """Try conversion without losing the customer's already-recorded response."""
    try:
        order = await ensure_sales_order_for_accepted_quote(quote)
        return {'order_created': True, 'order_conversion_status': 'created',
                'order_status': order['status']}
    except Exception as error:
        logger.warning('Sales quote order conversion remains pending (%s)', type(error).__name__)
        await db.sales_quotes.update_one(
            {'id': quote['id'], 'customer_response_status': 'accepted',
             'order_conversion_status': {'$ne': 'created'}},
            {'$set': {'order_conversion_status': 'pending', 'updated_at': now()}},
        )
        return {'order_created': False, 'order_conversion_status': 'pending',
                'order_status': None}


async def sales_quote_email_context(job, token):
    quote = await db.sales_quotes.find_one({
        'id': job.get('quote_id'),
        'customer_response_token_hash': job.get('token_hash'),
        'delivery_status': {'$in': ['queued', 'retry']},
        'customer_response_status': 'pending',
        'customer_response_token_expires_at': {'$gt': now()},
        'status': 'approved',
    }, {'_id': 0, 'id': 1, 'contact_email': 1, 'contact_name': 1, 'contact_language': 1,
        'customer_response_token_hash': 1, 'valid_until': 1})
    if not quote or quote['customer_response_token_hash'] != email_action_token_digest(token):
        return None
    return {'id': quote['id'], 'name': quote.get('contact_name', ''),
            'email': quote['contact_email'], 'language': quote.get('contact_language', 'en')}


async def set_quote_delivery_status(job, state, **fields):
    if not job or not job.get('quote_id') or not job.get('token_hash'):
        return
    status = {'sent': 'sent', 'expired': 'expired', 'cancelled': 'failed',
              'retry': 'retry', 'dead': 'failed'}.get(state)
    if not status:
        return
    changes = {'delivery_status': status, 'updated_at': now()}
    if state == 'sent':
        changes['delivered_at'] = fields.get('sent_at', now())
    updated = await db.sales_quotes.update_one({
        'id': job['quote_id'], 'customer_response_token_hash': job['token_hash'],
        'customer_response_status': 'pending',
    }, {'$set': changes})
    if updated.modified_count and state == 'sent':
        await audit(None, 'sales.quote_email_sent', 'sales_quote', job['quote_id'],
            after={'delivery_status': 'sent'})


async def prepare_quote_lines(requested_lines, customer_id, currency, partner_organization_id=None, approved_product_ids=None):
    lines = []
    needs_approval = False
    for line in requested_lines:
        product = await db.products.find_one({'id': line.product_id, 'status': 'published'}, {'_id': 0})
        if not product:
            fail(422, 'PRODUCT_UNAVAILABLE', 'One or more quoted products are not published.')
        if partner_organization_id:
            validate_partner_quote_product_channel(product, approved_product_ids)
        else:
            validate_quote_product_channel(product)
        variant = None
        if line.variant_id:
            variant = next((row for row in product.get('variants', []) if row.get('id') == line.variant_id and row.get('status', 'active') == 'active'), None)
            if not variant:
                fail(422, 'VARIANT_UNAVAILABLE', 'Choose an active variant for each quoted product.')
        price = await resolve_price(product, variant, line.quantity, customer_id, partner_organization_id)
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
    partner_profile = None
    partner_organization = None
    if body.partner_organization_id:
        if body.opportunity_id or body.customer_id:
            fail(422, 'QUOTE_PARTNER_LINK_CONFLICT', 'A partner quote cannot also link to a customer or opportunity.')
        partner_profile = await db.partner_profiles.find_one(
            {'organization_id': body.partner_organization_id}, {'_id': 0},
        )
        if not partner_contract_is_current(partner_profile):
            fail(422, 'PARTNER_ACCESS_INACTIVE', 'Partner quotes require an active, in-term partner profile.')
        if partner_profile.get('partner_type') == 'affiliate':
            fail(422, 'PARTNER_QUOTING_UNAVAILABLE', 'Affiliate profiles cannot request product quotes.')
        partner_organization = await db.organizations.find_one(
            {'id': body.partner_organization_id}, {'_id': 0, 'id': 1, 'name': 1},
        )
        if not partner_organization:
            fail(404, 'PARTNER_ORGANIZATION_NOT_FOUND', 'Partner organization not found.')
    if body.opportunity_id:
        opportunity = await scoped_record(user, body.opportunity_id)
        if body.customer_id and opportunity.get('customer_id') and body.customer_id != opportunity['customer_id']:
            fail(422, 'QUOTE_CUSTOMER_MISMATCH', 'The quote customer must match the linked opportunity.')

    customer_id = body.customer_id or (opportunity or {}).get('customer_id')
    customer = await validate_customer(user, customer_id) if customer_id else None
    if customer_id and not customer:
        fail(404, 'NOT_FOUND', 'Customer not found.')
    if not opportunity and not customer and not partner_organization:
        fail(422, 'QUOTE_LINK_REQUIRED', 'Link a quote to a customer, partner organization or sales opportunity.')

    config = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1})
    currency = (config or {}).get('currency', 'EUR').upper()
    if body.contact_email:
        contact_email = normalized_contact_email(body.contact_email)
    else:
        contact_email = (opportunity or {}).get('contact_email', '')
    contact_name = body.contact_name or (opportunity or {}).get('contact_name', '')
    company_name = (customer or {}).get('business_name') or (opportunity or {}).get('company_name', '') or (partner_organization or {}).get('name', '')
    if not company_name:
        fail(422, 'QUOTE_COMPANY_REQUIRED', 'Add a company or customer before preparing a quote.')

    if opportunity:
        owner_user_id = opportunity['owner_user_id']
        owner_name = opportunity.get('owner_name', '')
    else:
        owner_user_id = user['id']
        owner_name = user.get('name', '')

    partner_organization_id = body.partner_organization_id
    approved_product_ids = (partner_profile or {}).get('approved_product_ids', [])
    lines, needs_approval = await prepare_quote_lines(
        body.lines, customer_id, currency, partner_organization_id, approved_product_ids,
    )
    subtotal_minor = sum(line['subtotal_minor'] for line in lines)
    if subtotal_minor <= 0:
        fail(422, 'QUOTE_TOTAL_REQUIRED', 'The quote subtotal must be greater than zero.')
    net_subtotal_minor = quote_net_subtotal(subtotal_minor, body.discount_minor)
    alternatives = []
    for option in body.alternatives:
        option_title = option.title.strip()
        if len(option_title) < 3:
            fail(422, 'QUOTE_ALTERNATIVE_TITLE_REQUIRED', 'Give each alternative option a descriptive title.')
        option_lines, option_requires_approval = await prepare_quote_lines(
            option.lines, customer_id, currency, partner_organization_id, approved_product_ids,
        )
        option_subtotal = sum(line['subtotal_minor'] for line in option_lines)
        if option_subtotal <= 0:
            fail(422, 'QUOTE_TOTAL_REQUIRED', 'Each alternative option must have a positive subtotal.')
        option_net = quote_net_subtotal(option_subtotal, option.discount_minor)
        alternatives.append({
            'id': uid(),
            'title': option_title, 'lines': option_lines, 'subtotal_minor': option_subtotal,
            'discount_minor': option.discount_minor, 'net_subtotal_minor': option_net,
            'tax_minor': None, 'amount_total_minor': None, 'tax_status': 'pending_review',
        })
        needs_approval = needs_approval or option_requires_approval or option.discount_minor > 0
    return {
        'opportunity_id': body.opportunity_id, 'customer_id': customer_id,
        'partner_organization_id': partner_organization_id,
        'company_name': company_name, 'contact_name': contact_name,
        'contact_email': contact_email, 'contact_language': body.contact_language,
        'owner_user_id': owner_user_id,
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


async def sales_order_scope(user):
    await require(user, 'sales.quotes.view')
    if is_manager(user):
        return {}
    if 'sales_rep' in user.get('roles', []):
        return {'owner_user_id': user['id']}
    fail(403, 'SALES_SCOPE_REQUIRED', 'Sales orders are limited to assigned representatives.')


async def save_version(row, actor_id, event_type):
    snapshot = {k: v for k, v in row.items() if k != '_id'}
    await db.sales_quote_versions.insert_one(document(
        quote_id=row['id'], version=row['version'], revision=row['revision'],
        event_type=event_type, actor_id=actor_id, snapshot=snapshot,
    ))


@router.get('/quotes', response_model=Result)
async def quotes(q: str = Query('', max_length=100), status: str = '', response_status: str = '', page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    scope = await quote_scope(user)
    query = dict(scope)
    if status:
        if status not in {'draft', 'pending_approval', 'approved', 'rejected'}:
            fail(422, 'INVALID_QUOTE_STATUS', 'Select a valid quote status.')
        query['status'] = status
    query.update(quote_response_filter(response_status))
    if q.strip():
        pattern = re.escape(q.strip())
        query['$or'] = [{'title': {'$regex': pattern, '$options': 'i'}}, {'company_name': {'$regex': pattern, '$options': 'i'}}, {'contact_name': {'$regex': pattern, '$options': 'i'}}]
    total = await db.sales_quotes.count_documents(query)
    rows = await db.sales_quotes.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {'items': rows, 'total': total, 'page': page, 'page_size': page_size}


@router.get('/quotes/{quote_id}', response_model=Result)
async def quote(quote_id: str, user=Depends(current_user)):
    return await scoped_quote(user, quote_id)


@router.get('/orders', response_model=Result)
async def sales_orders(q: str = Query('', max_length=100), status: str = '',
        page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
        user=Depends(current_user)):
    scope = await sales_order_scope(user)
    query = dict(scope)
    if status:
        if status not in {'pending_tax_review'}:
            fail(422, 'INVALID_SALES_ORDER_STATUS', 'Select a valid Sales order status.')
        query['status'] = status
    if q.strip():
        pattern = re.escape(q.strip())
        query['$or'] = [
            {'title': {'$regex': pattern, '$options': 'i'}},
            {'company_name': {'$regex': pattern, '$options': 'i'}},
            {'source_quote_id': {'$regex': pattern, '$options': 'i'}},
            {'id': {'$regex': pattern, '$options': 'i'}},
        ]
    projection = {'_id': 0, 'id': 1, 'source_quote_id': 1, 'source_quote_version': 1,
        'customer_id': 1, 'opportunity_id': 1, 'owner_user_id': 1, 'title': 1,
        'company_name': 1, 'status': 1, 'tax_status': 1, 'payment_status': 1,
        'fulfillment_status': 1, 'currency': 1, 'net_subtotal_minor': 1,
        'created_at': 1, 'accepted_at': 1}
    total = await db.sales_orders.count_documents(query)
    rows = await db.sales_orders.find(query, projection).sort(
        [('created_at', -1), ('id', -1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {'items': rows, 'total': total, 'page': page, 'page_size': page_size}


@router.get('/orders/{order_id}', response_model=Result)
async def sales_order(order_id: str, user=Depends(current_user)):
    scope = await sales_order_scope(user)
    row = await db.sales_orders.find_one({'$and': [scope, {'id': order_id}]}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Sales order not found.')
    return row


@router.post('/quotes/{quote_id}/convert-order', response_model=Result)
async def convert_accepted_quote_order(quote_id: str, user=Depends(current_user)):
    await require(user, 'sales.quotes.approve')
    if not is_manager(user):
        fail(403, 'SALES_MANAGER_REQUIRED', 'Only a Sales Manager can retry accepted quote conversion.')
    old = await scoped_quote(user, quote_id)
    if old.get('customer_response_status') != 'accepted':
        fail(409, 'QUOTE_NOT_ACCEPTED', 'Only a customer-accepted quote can be converted to an order.')
    try:
        order = await ensure_sales_order_for_accepted_quote(old)
    except Exception as error:
        logger.warning('Sales manager order conversion retry failed (%s)', type(error).__name__)
        await db.sales_quotes.update_one(
            {'id': quote_id, 'customer_response_status': 'accepted',
             'order_conversion_status': {'$ne': 'created'}},
            {'$set': {'order_conversion_status': 'pending', 'updated_at': now()}},
        )
        fail(503, 'QUOTE_ORDER_CONVERSION_PENDING', 'The accepted quote is saved. Order conversion can be retried.')
    return {'order_conversion_status': 'created', 'sales_order': {
        'id': order['id'], 'status': order['status'], 'tax_status': order['tax_status'],
        'payment_status': order['payment_status'],
        'fulfillment_status': order['fulfillment_status'],
    }}


@router.post('/quotes/{quote_id}/send', response_model=Result)
async def send_quote(quote_id: str, user=Depends(current_user)):
    await require(user, 'sales.quotes.approve')
    if not is_manager(user):
        fail(403, 'SALES_MANAGER_REQUIRED', 'Only a Sales Manager can approve and send a customer quote.')
    await rate_limit('sales-quote-send:' + user['id'], 6, 3600)
    from delivery_settings import smtp_delivery_ready
    if not await smtp_delivery_ready():
        fail(409, 'EMAIL_NOT_CONFIGURED', 'Configure the SMTP relay and public application URL before sending customer quotes.')
    old = await scoped_quote(user, quote_id)
    if old.get('status') not in {'draft', 'approved'}:
        fail(409, 'QUOTE_NOT_READY_TO_SEND', 'Resolve internal price approval before sending this quote.')
    if old.get('status') == 'draft' and quote_needs_approval(old):
        fail(409, 'QUOTE_APPROVAL_REQUIRED', 'A different Sales Manager must approve discounts or negotiated prices before delivery.')
    if not old.get('contact_email'):
        fail(422, 'QUOTE_CONTACT_EMAIL_REQUIRED', 'Add a customer contact email before sending the quote.')
    if not old.get('valid_until'):
        fail(422, 'QUOTE_VALIDITY_REQUIRED', 'Set a quote validity date before sending it.')
    today = datetime.now(timezone.utc).date().isoformat()
    if old['valid_until'] < today:
        fail(409, 'QUOTE_EXPIRED', 'Set a future quote validity date before sending it.')
    if old.get('customer_response_status') in {'accepted', 'declined'}:
        fail(409, 'QUOTE_ALREADY_ANSWERED', 'Create a new quote version after a customer response.')
    if old.get('delivery_status') in {'queued', 'retry'}:
        fail(409, 'QUOTE_ALREADY_SENT', 'This quote already has an active delivery.')

    token = new_email_action_token()
    token_hash = email_action_token_digest(token)
    expires = quote_token_expiry(old['valid_until'])
    job = await queue_sales_quote_email(quote_id, token, token_hash, expires)
    update = {'delivery_status': 'queued', 'customer_response_status': 'pending',
        'customer_response_token_hash': token_hash, 'customer_response_token_expires_at': expires,
        'email_outbox_id': job['id'], 'updated_at': now(), 'updated_by': user['id']}
    if old.get('status') == 'draft':
        update.update({'status': 'approved', 'decided_by': user['id'],
                       'decision_reason': 'Approved by Sales Manager for customer delivery'})
    changed = await db.sales_quotes.update_one({
        'id': quote_id, 'revision': old['revision'], 'status': old['status'],
        '$or': [{'delivery_status': {'$exists': False}},
               {'delivery_status': {'$in': ['failed', 'expired', 'sent']}}],
        'customer_response_status': {'$in': [None, 'pending']},
    }, {'$set': update})
    if not changed.modified_count:
        await db.account_email_outbox.update_one({'id': job['id'], 'state': 'waiting'},
            {'$set': {'state': 'cancelled', 'updated_at': now(),
                      'purge_at': datetime.now(timezone.utc) + timedelta(days=30)},
             '$unset': {'token_ciphertext': ''}})
        fail(409, 'VERSION_CONFLICT', 'Quote changed or was sent. Reload before trying again.')
    activated = await db.account_email_outbox.update_one({'id': job['id'], 'state': 'waiting'},
        {'$set': {'state': 'pending', 'next_attempt_at': now(), 'updated_at': now()}})
    if not activated.modified_count:
        await db.account_email_outbox.update_one({'id': job['id'], 'state': 'waiting'},
            {'$set': {'state': 'cancelled', 'updated_at': now(),
                      'purge_at': datetime.now(timezone.utc) + timedelta(days=30)},
             '$unset': {'token_ciphertext': ''}})
        await db.sales_quotes.update_one({'id': quote_id, 'customer_response_token_hash': token_hash},
            {'$set': {'delivery_status': 'failed', 'updated_at': now()},
             '$unset': {'customer_response_token_hash': '', 'customer_response_token_expires_at': ''}})
        fail(503, 'QUOTE_EMAIL_QUEUE_FAILED', 'The quote email could not be queued. Try again.')
    row = await db.sales_quotes.find_one({'id': quote_id}, {'_id': 0})
    await save_version(row, user['id'], 'delivery_queued')
    await audit(user, 'sales.quote_delivery_queued', 'sales_quote', quote_id,
        before={'status': old['status'], 'delivery_status': old.get('delivery_status')},
        after={'status': row['status'], 'delivery_status': 'queued', 'version': row['version']})
    return row


@router.post('/quotes/public/view', response_model=Result)
async def public_quote(token: QuotePublicToken, request: Request):
    ip = request.client.host if request.client else 'unknown'
    await rate_limit('sales-quote-view:' + ip, 30, 60)
    token_hash = email_action_token_digest(token.token)
    row = await db.sales_quotes.find_one({
        'customer_response_token_hash': token_hash, 'customer_response_status': 'pending',
        'customer_response_token_expires_at': {'$gt': now()},
        'delivery_status': {'$in': ['queued', 'retry', 'sent']},
        'status': 'approved',
    }, {'_id': 0})
    if not row:
        fail(400, 'QUOTE_LINK_INVALID', 'This quote link is invalid or expired. Contact RTEQ for an updated quote.')
    return public_quote_view(row)


@router.post('/quotes/public/respond', response_model=Result)
async def public_quote_respond(body: QuotePublicDecision, request: Request):
    ip = request.client.host if request.client else 'unknown'
    await rate_limit('sales-quote-response:' + ip, 10, 300)
    token_hash = email_action_token_digest(body.token)
    status = 'accepted' if body.decision == 'accept' else 'declined'
    current = await db.sales_quotes.find_one({
        'customer_response_token_hash': token_hash, 'customer_response_status': 'pending',
        'customer_response_token_expires_at': {'$gt': now()},
        'delivery_status': {'$in': ['queued', 'retry', 'sent']},
        'status': 'approved',
    }, {'_id': 0})
    if not current:
        # A consumed link may safely repeat the same answer to recover a lost
        # response or finish an interrupted order conversion, but cannot change it.
        current = await db.sales_quotes.find_one({
            'customer_response_token_used_hash': token_hash,
            'customer_response_status': {'$in': ['accepted', 'declined']},
        }, {'_id': 0})
        if not current:
            fail(400, 'QUOTE_LINK_INVALID', 'This quote link is invalid or expired. Contact RTEQ for an updated quote.')
        if current.get('customer_response_status') != status:
            fail(409, 'QUOTE_ALREADY_ANSWERED', 'This quote link has already recorded a different response.')
        if status == 'accepted':
            selected_package = customer_quote_package(current, body.selected_option_id)
            if current.get('customer_selected_option_id', 'main') != selected_package['id']:
                fail(409, 'QUOTE_ALREADY_ANSWERED', 'This quote link has already accepted a different package.')
        conversion = await public_order_conversion_result(current) if status == 'accepted' else {
            'order_created': False, 'order_conversion_status': 'not_applicable', 'order_status': None,
        }
        return {'recorded': True, 'response': status, **conversion,
            'payment_requested': False, 'invoice_issued': False,
            'tax_status': 'pending_review', 'fulfillment_started': False}
    package = customer_quote_package(current, body.selected_option_id) if status == 'accepted' else None
    responded_at = now()
    update_values = {'customer_response_status': status, 'customer_responded_at': responded_at,
        'customer_response_message': body.message.strip(),
        'customer_acknowledged_tax_pending': body.acknowledges_tax_pending,
        'customer_response_token_used_hash': token_hash,
        'order_conversion_status': 'pending' if status == 'accepted' else 'not_applicable',
        'updated_at': responded_at}
    if package:
        update_values.update({'customer_selected_option_id': package['id'],
                              'customer_selected_option_title': package.get('title', '')})
    result = await db.sales_quotes.update_one({
        'id': current['id'], 'customer_response_token_hash': token_hash,
        'customer_response_status': 'pending', 'customer_response_token_expires_at': {'$gt': now()},
        'delivery_status': {'$in': ['queued', 'retry', 'sent']}, 'status': 'approved',
    }, {'$set': update_values, '$unset': {'customer_response_token_hash': '',
            'customer_response_token_expires_at': ''}})
    if not result.modified_count:
        current = await db.sales_quotes.find_one({
            'customer_response_token_used_hash': token_hash,
            'customer_response_status': {'$in': ['accepted', 'declined']},
        }, {'_id': 0})
        if not current:
            fail(400, 'QUOTE_LINK_INVALID', 'This quote link is invalid or expired. Contact RTEQ for an updated quote.')
        if current.get('customer_response_status') != status:
            fail(409, 'QUOTE_ALREADY_ANSWERED', 'This quote link has already recorded a different response.')
        if status == 'accepted':
            selected_package = customer_quote_package(current, body.selected_option_id)
            if current.get('customer_selected_option_id', 'main') != selected_package['id']:
                fail(409, 'QUOTE_ALREADY_ANSWERED', 'This quote link has already accepted a different package.')
    await audit(None, 'sales.quote_customer_response', 'sales_quote', current['id'],
        before={'customer_response_status': 'pending'},
        after={'customer_response_status': status, 'version': current['version'],
            **({'selected_option_id': package['id'], 'selected_option_title': package.get('title', '')}
                if package else {})})
    if status == 'accepted':
        current.update({'customer_response_status': status,
            'customer_acknowledged_tax_pending': body.acknowledges_tax_pending,
            'customer_selected_option_id': package['id'],
            'customer_selected_option_title': package.get('title', ''),
            'customer_responded_at': responded_at})
        conversion = await public_order_conversion_result(current)
    else:
        conversion = {'order_created': False, 'order_conversion_status': 'not_applicable',
                      'order_status': None}
    return {'recorded': True, 'response': status, **conversion,
        'payment_requested': False, 'invoice_issued': False,
        'tax_status': 'pending_review', 'fulfillment_started': False}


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
        partner_organization_id=old.get('partner_organization_id'),
        title=old['title'], contact_name=old.get('contact_name', ''), contact_email=old.get('contact_email', ''),
        contact_language=old.get('contact_language', 'en'),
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
