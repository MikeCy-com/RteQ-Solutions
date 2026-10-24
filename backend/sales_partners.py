"""Partner lifecycle profiles linked to the existing organization records."""
import asyncio
import io
import json
import zipfile
from datetime import date, datetime, timedelta, timezone
from typing import Literal
import re
from uuid import NAMESPACE_URL, uuid4, uuid5
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import ORIGIN, db, Input, Result, document, now, fail, require, audit
from email_delivery import public_app_url
from shop_policy import product_projection
from shop_pricing import partner_contract_is_current, resolve_price
from campaign_tracking import RETENTION_DAYS, campaign_order_attribution_stages


router = APIRouter(prefix='/sales/partners')
PARTNER_TYPES = {'distributor', 'reseller', 'workshop', 'affiliate', 'regional_agent', 'enterprise_fleet'}
PARTNER_STATUSES = {'application', 'pending_approval', 'active', 'suspended', 'rejected', 'terminated'}


class PartnerProfileInput(Input):
    partner_type: Literal['distributor', 'reseller', 'workshop', 'affiliate', 'regional_agent', 'enterprise_fleet']
    account_manager_user_id: str | None = None
    territory: list[str] = Field(default_factory=list, max_length=50)
    approved_product_ids: list[str] = Field(default_factory=list, max_length=200)
    tier: str = Field(default='', max_length=80)
    price_list_id: str | None = Field(default=None, max_length=100)
    target_minor: int = Field(default=0, ge=0, le=10_000_000_000)
    target_currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    payment_terms: str = Field(default='', max_length=500)
    contract_starts_at: str | None = None
    contract_ends_at: str | None = None

    @field_validator('territory')
    @classmethod
    def clean_territory(cls, values):
        cleaned = [value.strip() for value in values if value and value.strip()]
        if any(len(value) > 100 for value in cleaned):
            raise ValueError('Territory labels must be at most 100 characters.')
        return list(dict.fromkeys(cleaned))

    @field_validator('approved_product_ids')
    @classmethod
    def clean_products(cls, values):
        cleaned = [value.strip() for value in values if value and value.strip()]
        if len(cleaned) != len(set(cleaned)):
            raise ValueError('Approved products must be unique.')
        return cleaned

    @field_validator('contract_starts_at', 'contract_ends_at')
    @classmethod
    def timezone_required(cls, value):
        if value is None or value == '':
            return None
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError as exc:
            raise ValueError('Use an ISO-8601 timestamp.') from exc
        if parsed.tzinfo is None:
            raise ValueError('Contract timestamps must include a timezone.')
        return parsed.isoformat()


class PartnerCreate(PartnerProfileInput):
    organization_id: str = Field(min_length=1, max_length=100)


class PartnerProfileEdit(PartnerProfileInput):
    revision: int = Field(ge=1)


class PartnerDecision(Input):
    revision: int = Field(ge=1)
    action: Literal['submit', 'approve', 'reject', 'suspend', 'reinstate', 'terminate']
    reason: str = Field(min_length=5, max_length=500)


class PartnerQuoteRequestLine(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1, le=10000)


class PartnerQuoteRequestCreate(Input):
    items: list[PartnerQuoteRequestLine] = Field(min_length=1, max_length=100)
    note: str = Field(default='', max_length=2000)

    @field_validator('items')
    @classmethod
    def unique_requested_items(cls, values):
        keys = [(item.product_id, item.variant_id) for item in values]
        if len(keys) != len(set(keys)):
            raise ValueError('Each product and variant can appear only once in a quote request.')
        return values


class PartnerQuoteRequestDecision(Input):
    revision: int = Field(ge=1)
    status: Literal['reviewing', 'responded', 'declined', 'closed']
    response_note: str = Field(default='', max_length=2000)


class PartnerQuoteCreate(Input):
    revision: int = Field(ge=1)


def partner_transition(current, action):
    transitions = {
        ('application', 'submit'): 'pending_approval',
        ('pending_approval', 'approve'): 'active',
        ('pending_approval', 'reject'): 'rejected',
        ('active', 'suspend'): 'suspended',
        ('suspended', 'reinstate'): 'pending_approval',
    }
    if action == 'terminate' and current in {'application', 'pending_approval', 'active', 'suspended'}:
        return 'terminated'
    result = transitions.get((current, action))
    if not result:
        raise ValueError('This partner status transition is not allowed.')
    return result


def partner_view(row, organization_name=''):
    return {
        'id': row['id'], 'organization_id': row['organization_id'], 'organization_name': organization_name,
        'partner_type': row['partner_type'], 'status': row['status'], 'account_manager_user_id': row.get('account_manager_user_id'),
        'territory': row.get('territory', []), 'approved_product_ids': row.get('approved_product_ids', []),
        'tier': row.get('tier', ''), 'price_list_id': row.get('price_list_id'),
        'target_minor': row.get('target_minor', 0), 'target_currency': row.get('target_currency', 'EUR'),
        'payment_terms': row.get('payment_terms', ''), 'contract_starts_at': row.get('contract_starts_at'),
        'contract_ends_at': row.get('contract_ends_at'), 'revision': row.get('revision', 1),
        'created_at': row.get('created_at'), 'updated_at': row.get('updated_at'),
    }


def partner_catalog_price_view(price):
    return {
        'unit_price_minor': price['unit_price_minor'],
        'currency': price['currency'],
        'tax_status': 'not_calculated',
        'checkout_enabled': False,
    }


def partner_catalog_product_view(row, base_price):
    public = product_projection(row, public=True)
    if not public:
        return None
    result = {key: public.get(key) for key in (
        'id', 'title', 'slug', 'description', 'image', 'gallery', 'brand', 'category',
        'product_type', 'sku', 'path',
    )}
    result['variants'] = [{key: variant.get(key) for key in ('id', 'sku', 'name', 'attributes')}
        for variant in public.get('variants', [])]
    result['pricing'] = partner_catalog_price_view(base_price)
    return result


def partner_campaign_links(product, referral_code=None, origin=None):
    slug = product.get('slug') or ''
    content = re.sub(r'[^A-Za-z0-9-]', '-', slug)[:100] or 'product'
    links = {}
    for language in ('en', 'el'):
        prefix = '/el' if language == 'el' else ''
        path = f"{prefix}/products/{quote(slug, safe='')}"
        query = {
            'utm_source': 'partner', 'utm_medium': 'referral',
            'utm_campaign': 'product_share', 'utm_content': content,
        }
        if referral_code:
            query['rteq_ref'] = referral_code
        links[language] = f"{(origin or '').rstrip('/')}{path}?{urlencode(query)}"
    return links


def build_partner_asset_pack(product, links, image_data=None, image_reference=''):
    """Build a partner kit from published catalog copy; never resolve external URLs."""
    title = product.get('title') if isinstance(product.get('title'), dict) else {'en': str(product.get('title') or '')}
    descriptions = product.get('description') if isinstance(product.get('description'), dict) else {'en': str(product.get('description') or '')}
    brand = product.get('brand') or ''
    sku = product.get('sku') or ''
    hashtags = ['#RTEQSolutions']
    for value in (brand, product.get('category')):
        if isinstance(value, dict):
            value = value.get('en') or value.get('el') or ''
        if value:
            tag = re.sub(r'[^A-Za-z0-9]', '', str(value))
            if tag and f'#{tag}' not in hashtags:
                hashtags.append(f'#{tag}')
    selected_image = 'assets/product-image.webp' if image_data else None
    manifest = {
        'format': 'rteq-partner-campaign-pack-v1', 'product_sku': sku,
        'title': title, 'description': descriptions, 'brand': brand,
        'category': product.get('category'), 'product_urls': links,
        'selected_image_reference': image_reference,
        'embedded_image': selected_image,
        'measurement': 'Partner UTM attribution; affiliate referral code included only for approved affiliates. Session measurement requires visitor opt-in.',
        'commerce': 'This pack does not create an order, price quote, or commission.',
    }
    files = {
        'README.txt': '\n'.join([
            'RTEQ PARTNER CAMPAIGN PACK', '', f'Product: {title.get("en") or title.get("el") or sku} ({sku})',
            '', 'Use the localized caption and matching product link for your audience.',
            'The product link uses partner campaign tags. Affiliate referral codes appear only for approved affiliate partners.',
            'Session attribution is recorded only after a visitor opts in. This kit does not place orders or calculate commissions.',
            *(('', 'Image reference (not embedded):', image_reference) if image_reference and not image_data else ()),
        ]) + '\n',
        'copy/en/caption.txt': f"{title.get('en') or title.get('el') or sku}\n\n{descriptions.get('en') or descriptions.get('el') or ''}\n\nDiscover more: {links['en']}\n",
        'copy/el/caption.txt': f"{title.get('el') or title.get('en') or sku}\n\n{descriptions.get('el') or descriptions.get('en') or ''}\n\nΜάθετε περισσότερα: {links['el']}\n",
        'copy/hashtags.txt': ' '.join(hashtags) + '\n',
        'copy/product-links.txt': f"English: {links['en']}\nΕλληνικά: {links['el']}\n",
        'product.json': json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
    }
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        for path, content in files.items():
            bundle.writestr(path, content.encode('utf-8'))
        if image_data:
            if len(image_data) > 10 * 1024 * 1024:
                raise ValueError('Campaign image exceeds the asset-pack limit.')
            bundle.writestr('assets/product-image.webp', image_data)
    return archive.getvalue()


def partner_order_view(row):
    return {
        key: row[key] for key in (
            'id', 'order_no', 'created_at', 'updated_at', 'status', 'payment_status',
            'fulfilment_status', 'currency', 'subtotal_minor', 'discount_minor', 'tax_minor',
            'shipping_minor', 'total_minor', 'amount_total_minor', 'refunded_minor',
        ) if key in row
    } | {
        'fulfilment_status': row.get('fulfilment_status', 'not_started'),
        'items': [{key: item.get(key) for key in (
            'title', 'title_localized', 'sku', 'variant_sku', 'variant_name', 'quantity',
            'price_minor', 'unit_price_minor', 'line_total_minor',
        ) if key in item} for item in row.get('items', [])],
    }


def partner_sales_order_view(row):
    return {
        'id': row.get('id'),
        'order_no': row.get('order_no') or f"SO-{str(row.get('id', ''))[:8].upper()}",
        'source': 'sales_quote',
        'created_at': row.get('created_at'),
        'status': row.get('status', 'pending_tax_review'),
        'payment_status': row.get('payment_status', 'not_requested'),
        'fulfilment_status': row.get('fulfillment_status', 'blocked_pending_tax_review'),
        'tax_status': row.get('tax_status', 'pending_review'),
        'currency': row.get('currency', 'EUR'),
        'subtotal_minor': row.get('net_subtotal_minor', 0),
        'items': [{key: item.get(key) for key in (
            'title', 'sku', 'quantity', 'unit_price_minor', 'subtotal_minor',
        ) if key in item} for item in row.get('lines', [])],
    }

def partner_quote_request_transition(current, next_status):
    transitions = {
        ('submitted', 'reviewing'), ('submitted', 'declined'),
        ('reviewing', 'responded'), ('reviewing', 'declined'), ('reviewing', 'closed'),
        ('responded', 'closed'), ('declined', 'closed'),
    }
    if (current, next_status) not in transitions:
        raise ValueError('This partner quote-request transition is not allowed.')
    return next_status


def partner_quote_summary(quote):
    if not quote:
        return None
    return {
        'reference': quote.get('quote_no') or quote.get('id'),
        'title': quote.get('title', ''),
        'status': quote.get('status', 'draft'),
        'response_status': quote.get('customer_response_status'),
        'valid_until': quote.get('valid_until'),
        'currency': quote.get('currency', 'EUR'),
        'net_subtotal_minor': quote.get('net_subtotal_minor', 0),
        'order_status': quote.get('sales_order_status'),
        'tax_status': quote.get('sales_order_tax_status', quote.get('tax_status', 'pending_review')),
    }


def partner_quote_request_view(row, organization_name=None, formal_quote=None):
    result = {
        key: row[key] for key in (
            'id', 'request_no', 'status', 'created_at', 'updated_at', 'currency',
            'subtotal_estimate_minor', 'note', 'response_note', 'revision',
        ) if key in row
    }
    result['estimate_status'] = 'indicative_pre_tax_not_a_quote'
    result['items'] = [{key: item.get(key) for key in (
        'title', 'sku', 'variant_name', 'quantity', 'unit_price_minor', 'line_total_minor', 'currency',
    ) if key in item} for item in row.get('items', [])]
    if organization_name is not None:
        result['organization_name'] = organization_name
        result['organization_id'] = row.get('organization_id')
    if formal_quote:
        result['formal_quote'] = partner_quote_summary(formal_quote)
    elif row.get('formal_quote_id'):
        result['formal_quote_pending'] = True
    return result


async def formal_quotes_by_request(requests, organization_id=None):
    request_ids = [row.get('formal_quote_id') for row in requests if row.get('formal_quote_id')]
    if not request_ids:
        return {}
    root_query = {'id': {'$in': request_ids}}
    if organization_id:
        root_query['partner_organization_id'] = organization_id
    roots = await db.sales_quotes.find(root_query, {
        '_id': 0, 'id': 1, 'quote_family_id': 1, 'source_partner_request_id': 1,
    }).to_list(len(request_ids))
    family_to_request = {quote.get('quote_family_id', quote['id']): quote.get('source_partner_request_id') for quote in roots}
    family_to_request = {family: request_id for family, request_id in family_to_request.items() if request_id}
    if not family_to_request:
        return {}
    latest_query = {'quote_family_id': {'$in': list(family_to_request)}}
    if organization_id:
        latest_query['partner_organization_id'] = organization_id
    projection = {'_id': 0, 'id': 1, 'quote_no': 1, 'quote_family_id': 1, 'title': 1,
        'status': 1, 'customer_response_status': 1, 'valid_until': 1, 'currency': 1,
        'net_subtotal_minor': 1, 'sales_order_status': 1, 'sales_order_tax_status': 1,
        'tax_status': 1, 'version': 1}
    quotes = await db.sales_quotes.find(latest_query, projection).sort(
        [('version', -1), ('updated_at', -1)]).to_list(1000)
    result = {}
    for quote in quotes:
        request_id = family_to_request.get(quote.get('quote_family_id'))
        if request_id and request_id not in result:
            result[request_id] = quote
    return result

async def active_partner_for_portal(user):
    await require(user, 'partner.portal')
    if 'dealer' not in user.get('roles', []) or not user.get('organization_id'):
        fail(403, 'PARTNER_ORGANIZATION_REQUIRED', 'This account is not linked to a partner organization.')
    row = await db.partner_profiles.find_one({'organization_id': user['organization_id']}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_PROFILE_NOT_FOUND', 'A partner profile has not been set up for this organization.')
    if not partner_contract_is_current(row):
        fail(403, 'PARTNER_ACCESS_INACTIVE', 'Partner catalog access requires an active, in-term partner profile.')
    return row


async def partner_quote_request_items(body, profile, user):
    items = []
    currencies = set()
    for requested in body.items:
        if requested.product_id not in profile.get('approved_product_ids', []):
            fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'A requested product is not approved for your organization.')
        row = await db.products.find_one({
            'id': requested.product_id, 'status': 'published', 'publication': {'$type': 'object'},
            '$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}],
        }, {'_id': 0})
        public = product_projection(row, public=True) if row else None
        if not public:
            fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'A requested product is not available in your approved catalog.')
        variant = None
        if requested.variant_id:
            variant = next((value for value in public.get('variants', []) if value.get('id') == requested.variant_id), None)
            if not variant:
                fail(404, 'PARTNER_VARIANT_NOT_FOUND', 'A requested product variant is not available.')
        price = await resolve_price(public, variant, requested.quantity, None, user['organization_id'])
        currency = price['currency']
        currencies.add(currency)
        title = public.get('title') or {}
        if not isinstance(title, dict):
            title = {'en': str(title)}
        items.append({
            'product_id': public['id'], 'variant_id': requested.variant_id,
            'title': title.get('en') or title.get('el') or public.get('sku') or public['id'],
            'sku': (variant or {}).get('sku') or public.get('sku') or '',
            'variant_name': (variant or {}).get('name') or '',
            'quantity': requested.quantity, 'unit_price_minor': price['unit_price_minor'],
            'line_total_minor': price['subtotal_minor'], 'currency': currency,
        })
    if len(currencies) != 1:
        fail(422, 'PARTNER_REQUEST_CURRENCY_MISMATCH', 'All products in one quote request must use the same currency.')
    return items, next(iter(currencies)), sum(item['line_total_minor'] for item in items)


async def validate_profile_links(body, organization_id):
    organization = await db.organizations.find_one({'id': organization_id}, {'_id': 0, 'id': 1, 'name': 1, 'type': 1})
    if not organization or organization.get('type') == 'rteq':
        fail(404, 'ORGANIZATION_NOT_FOUND', 'Choose an existing partner organization.')
    if body.account_manager_user_id:
        manager = await db.users.find_one({'id': body.account_manager_user_id, 'status': 'active'}, {'_id': 0, 'id': 1})
        if not manager:
            fail(422, 'ACCOUNT_MANAGER_NOT_FOUND', 'Choose an active account manager.')
    if body.approved_product_ids:
        products = await db.products.find({
            'id': {'$in': body.approved_product_ids}, 'status': 'published',
            '$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}],
        }, {'_id': 0, 'id': 1}).to_list(len(body.approved_product_ids))
        if {product['id'] for product in products} != set(body.approved_product_ids):
            fail(422, 'PARTNER_PRODUCT_NOT_ELIGIBLE', 'Only published products eligible for the dealer channel can be approved.')
    if body.price_list_id and not await db.dealer_price_tiers.find_one({'id': body.price_list_id, 'status': 'active'}, {'_id': 0, 'id': 1}):
        fail(422, 'PARTNER_PRICE_LIST_NOT_FOUND', 'Choose an active dealer price list.')
    if body.contract_starts_at and body.contract_ends_at:
        if datetime.fromisoformat(body.contract_ends_at) <= datetime.fromisoformat(body.contract_starts_at):
            fail(422, 'INVALID_CONTRACT_DATES', 'The contract end must be after the start.')
    return organization


@router.get('', response_model=list[Result])
async def list_partners(status: str = '', partner_type: str = '', q: str = Query('', max_length=100), user=Depends(current_user)):
    await require(user, 'sales.partners.view')
    query = {}
    if status:
        if status not in PARTNER_STATUSES:
            fail(422, 'INVALID_PARTNER_STATUS', 'Choose a valid partner status.')
        query['status'] = status
    if partner_type:
        if partner_type not in PARTNER_TYPES:
            fail(422, 'INVALID_PARTNER_TYPE', 'Choose a valid partner type.')
        query['partner_type'] = partner_type
    rows = await db.partner_profiles.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).limit(500).to_list(500)
    if not rows:
        return []
    organizations = await db.organizations.find({'id': {'$in': [row['organization_id'] for row in rows]}},
        {'_id': 0, 'id': 1, 'name': 1}).to_list(500)
    names = {organization['id']: organization.get('name', '') for organization in organizations}
    results = [partner_view(row, names.get(row['organization_id'], '')) for row in rows]
    term = q.strip().casefold()
    return [row for row in results if term in (row['organization_name'] + ' ' + row['organization_id'] + ' ' + row['tier']).casefold()] if term else results


@router.post('', response_model=Result)
async def create_partner(body: PartnerCreate, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    organization = await validate_profile_links(body, body.organization_id)
    if await db.partner_profiles.find_one({'organization_id': organization['id']}, {'_id': 0, 'id': 1}):
        fail(409, 'PARTNER_PROFILE_EXISTS', 'This organization already has a partner profile.')
    row = document(**body.model_dump(exclude={'organization_id'}), organization_id=organization['id'], status='application', revision=1,
        referral_code=uuid4().hex,
        created_by=user['id'], submitted_by=None, decision_history=[])
    await db.partner_profiles.insert_one(row.copy())
    await audit(user, 'sales.partner_application_created', 'partner_profile', row['id'], after={'organization_id': organization['id'], 'partner_type': body.partner_type})
    return partner_view(row, organization.get('name', ''))


@router.put('/{partner_id}', response_model=Result)
async def edit_partner(partner_id: str, body: PartnerProfileEdit, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    old = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    if not old:
        fail(404, 'PARTNER_NOT_FOUND', 'Partner profile not found.')
    if old['status'] in {'rejected', 'terminated'}:
        fail(409, 'PARTNER_PROFILE_CLOSED', 'A rejected or terminated partner profile is read-only.')
    if old['status'] == 'active':
        fail(409, 'SUSPEND_BEFORE_PARTNER_EDIT', 'Suspend the active partner before changing its commercial profile, then submit it for independent reactivation review.')
    await validate_profile_links(body, old['organization_id'])
    values = body.model_dump(exclude={'revision'})
    if old['status'] == 'pending_approval':
        values['submitted_by'] = user['id']
    result = await db.partner_profiles.update_one({'id': partner_id, 'revision': body.revision},
        {'$set': {**values, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Partner profile changed. Reload the current version.')
    await audit(user, 'sales.partner_profile_updated', 'partner_profile', partner_id,
        before={'partner_type': old['partner_type'], 'tier': old.get('tier', ''), 'territory': old.get('territory', [])},
        after={'partner_type': body.partner_type, 'tier': body.tier, 'territory': body.territory})
    updated = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    org = await db.organizations.find_one({'id': updated['organization_id']}, {'_id': 0, 'name': 1})
    return partner_view(updated, org.get('name', '') if org else '')


@router.post('/{partner_id}/decision', response_model=Result)
async def decide_partner(partner_id: str, body: PartnerDecision, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    row = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_NOT_FOUND', 'Partner profile not found.')
    try:
        next_status = partner_transition(row['status'], body.action)
    except ValueError as exc:
        fail(409, 'PARTNER_TRANSITION_NOT_ALLOWED', str(exc))
    if body.action in {'approve', 'reject', 'reinstate'} and row.get('submitted_by') == user['id']:
        fail(409, 'INDEPENDENT_REVIEW_REQUIRED', 'A different manager must review this partner application.')
    history = {'action': body.action, 'from_status': row['status'], 'to_status': next_status,
        'reason': body.reason.strip(), 'actor_id': user['id'], 'at': now()}
    update = {'status': next_status, 'updated_at': now(), 'updated_by': user['id']}
    if body.action in {'submit', 'reinstate'}:
        update['submitted_by'] = user['id']
    result = await db.partner_profiles.update_one({'id': partner_id, 'revision': body.revision},
        {'$set': update, '$push': {'decision_history': history}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Partner profile changed. Reload the current version.')
    await audit(user, 'sales.partner_status_changed', 'partner_profile', partner_id,
        before={'status': row['status']}, after={'status': next_status, 'action': body.action, 'reason': body.reason.strip()})
    refreshed = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    organization = await db.organizations.find_one({'id': row['organization_id']}, {'_id': 0, 'name': 1})
    return {**partner_view(refreshed, organization.get('name', '') if organization else ''), 'decision_history': refreshed.get('decision_history', [])}


@router.get('/portal', response_model=Result)
async def partner_portal(user=Depends(current_user)):
    await require(user, 'partner.portal')
    if 'dealer' not in user.get('roles', []) or not user.get('organization_id'):
        fail(403, 'PARTNER_ORGANIZATION_REQUIRED', 'This account is not linked to a partner organization.')
    row = await db.partner_profiles.find_one({'organization_id': user['organization_id']}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_PROFILE_NOT_FOUND', 'A partner profile has not been set up for this organization.')
    organization = await db.organizations.find_one({'id': row['organization_id']}, {'_id': 0, 'name': 1})
    return partner_view(row, organization.get('name', '') if organization else '')


@router.get('/portal/catalog', response_model=list[Result])
async def partner_portal_catalog(q: str = Query('', max_length=100), user=Depends(current_user)):
    profile = await active_partner_for_portal(user)
    approved_ids = profile.get('approved_product_ids', [])
    if not approved_ids:
        return []
    clauses = [
        {'id': {'$in': approved_ids}},
        {'status': 'published'},
        {'publication': {'$type': 'object'}},
        {'$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}]},
    ]
    term = q.strip()
    if term:
        expression = re.escape(term)
        clauses.append({'$or': [
            {'publication.title.en': {'$regex': expression, '$options': 'i'}},
            {'publication.title.el': {'$regex': expression, '$options': 'i'}},
            {'publication.sku': {'$regex': expression, '$options': 'i'}},
            {'publication.brand': {'$regex': expression, '$options': 'i'}},
        ]})
    rows = await db.products.find({'$and': clauses}, {'_id': 0}).sort([('publication.title.en', 1), ('id', 1)]).limit(200).to_list(200)
    catalog = []
    for row in rows:
        public = product_projection(row, public=True)
        if not public:
            continue
        price = await resolve_price(public, None, 1, None, user['organization_id'])
        catalog.append(partner_catalog_product_view(row, price))
    return catalog


@router.get('/portal/catalog/{product_id}/asset-pack')
async def partner_portal_product_asset_pack(product_id: str, user=Depends(current_user)):
    profile = await active_partner_for_portal(user)
    if product_id not in profile.get('approved_product_ids', []):
        fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'This product is not approved for your organization.')
    row = await db.products.find_one({
        'id': product_id, 'status': 'published', 'publication': {'$type': 'object'},
        '$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}],
    }, {'_id': 0})
    product = product_projection(row, public=True) if row else None
    if not product:
        fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'This product is not available in your approved catalog.')

    referral_code = None
    if profile.get('partner_type') == 'affiliate':
        referral_code = profile.get('referral_code')
        if not isinstance(referral_code, str) or not re.fullmatch(r'[0-9a-f]{32}', referral_code):
            fail(503, 'REFERRAL_LINK_UNAVAILABLE', 'The affiliate referral link has not been configured.')
    links = partner_campaign_links(product, referral_code, public_app_url() or ORIGIN)

    gallery = product.get('gallery') if isinstance(product.get('gallery'), list) else []
    images = list(dict.fromkeys(
        value for value in [product.get('image'), *gallery]
        if isinstance(value, str) and value
    ))
    image_reference = images[0] if images else ''
    image_data = None
    match = re.fullmatch(r'/api/v1/media/([0-9a-fA-F-]{36})', image_reference)
    if match:
        media = await db.media_assets.find_one(
            {'id': match.group(1), 'archived': False},
            {'_id': 0, 'storage_path': 1, 'size': 1},
        )
        if not media or not isinstance(media.get('size'), int) or not 0 < media['size'] <= 10 * 1024 * 1024:
            fail(409, 'PARTNER_ASSET_UNAVAILABLE', 'The published product image is unavailable or exceeds the campaign-pack limit.')
        try:
            from storage import get_object
            image_data = await asyncio.to_thread(get_object, media['storage_path'])
        except Exception:
            fail(503, 'PARTNER_ASSET_STORAGE_UNAVAILABLE', 'The approved product image could not be retrieved from RTEQ media storage.')
        if len(image_data) != media['size'] or len(image_data) < 12 or image_data[:4] != b'RIFF' or image_data[8:12] != b'WEBP':
            fail(503, 'PARTNER_ASSET_INTEGRITY_FAILED', 'The approved product image failed its stored-media validation.')

    pack = build_partner_asset_pack(product, links, image_data, image_reference)
    await audit(user, 'sales.partner_asset_pack_downloaded', 'product', product_id,
        after={'partner_profile_id': profile['id'], 'embedded_image': bool(image_data)})
    filename_slug = re.sub(r'[^a-z0-9-]', '-', str(product.get('slug') or 'product').lower()).strip('-')[:60] or 'product'
    return Response(pack, media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="rteq-partner-{filename_slug}.zip"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    })


@router.get('/portal/orders', response_model=list[Result])
async def partner_portal_orders(user=Depends(current_user)):
    await require(user, 'partner.portal')
    if 'dealer' not in user.get('roles', []) or not user.get('organization_id'):
        fail(403, 'PARTNER_ORGANIZATION_REQUIRED', 'This account is not linked to a partner organization.')
    profile = await db.partner_profiles.find_one({'organization_id': user['organization_id']}, {'_id': 0, 'id': 1})
    if not profile:
        fail(404, 'PARTNER_PROFILE_NOT_FOUND', 'A partner profile has not been set up for this organization.')
    rows = await db.checkout_orders.find({'dealer_org_id': user['organization_id']}, {'_id': 0}) \
        .sort([('created_at', -1), ('id', -1)]).limit(200).to_list(200)
    sales_rows = await db.sales_orders.find(
        {'partner_organization_id': user['organization_id']}, {'_id': 0},
    ).sort([('created_at', -1), ('id', -1)]).limit(200).to_list(200)
    combined = [partner_order_view(row) for row in rows]
    combined.extend(partner_sales_order_view(row) for row in sales_rows)
    combined.sort(key=lambda row: (row.get('created_at') or '', row.get('id') or ''), reverse=True)
    return combined[:200]

@router.get('/portal/catalog/{product_id}/price', response_model=Result)
async def partner_portal_product_price(product_id: str, variant_id: str | None = Query(None, max_length=100), user=Depends(current_user)):
    profile = await active_partner_for_portal(user)
    if product_id not in profile.get('approved_product_ids', []):
        fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'This product is not approved for your organization.')
    row = await db.products.find_one({
        'id': product_id, 'status': 'published', 'publication': {'$type': 'object'},
        '$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}],
    }, {'_id': 0})
    public = product_projection(row, public=True) if row else None
    if not public:
        fail(404, 'PARTNER_PRODUCT_NOT_FOUND', 'This product is not available in your approved catalog.')
    variant = None
    if variant_id:
        variant = next((item for item in public.get('variants', []) if item.get('id') == variant_id and item.get('status', 'active') == 'active'), None)
        if not variant:
            fail(404, 'PARTNER_VARIANT_NOT_FOUND', 'This product variant is not available.')
    price = await resolve_price(public, variant, 1, None, user['organization_id'])
    return partner_catalog_price_view(price)


@router.post('/portal/quote-requests', response_model=Result)
async def create_partner_quote_request(body: PartnerQuoteRequestCreate, user=Depends(current_user)):
    profile = await active_partner_for_portal(user)
    items, currency, subtotal = await partner_quote_request_items(body, profile, user)
    timestamp = now()
    request_id = str(uuid4())
    row = document(
        id=request_id, request_no=f'PQR-{datetime.now(timezone.utc).year}-{request_id[:8].upper()}',
        partner_profile_id=profile['id'], organization_id=user['organization_id'],
        requested_by_user_id=user['id'], status='submitted', items=items, currency=currency,
        subtotal_estimate_minor=subtotal, note=body.note.strip(), response_note='', revision=1,
        created_at=timestamp, updated_at=timestamp,
    )
    await db.sales_partner_quote_requests.insert_one(row.copy())
    await audit(user, 'sales.partner_quote_request_submitted', 'partner_quote_request', row['id'],
        after={'status': row['status'], 'item_count': len(items), 'currency': currency})
    return partner_quote_request_view(row)


@router.get('/portal/quote-requests', response_model=list[Result])
async def partner_portal_quote_requests(user=Depends(current_user)):
    await require(user, 'partner.portal')
    if 'dealer' not in user.get('roles', []) or not user.get('organization_id'):
        fail(403, 'PARTNER_ORGANIZATION_REQUIRED', 'This account is not linked to a partner organization.')
    profile = await db.partner_profiles.find_one({'organization_id': user['organization_id']}, {'_id': 0, 'id': 1})
    if not profile:
        fail(404, 'PARTNER_PROFILE_NOT_FOUND', 'A partner profile has not been set up for this organization.')
    rows = await db.sales_partner_quote_requests.find(
        {'organization_id': user['organization_id']}, {'_id': 0},
    ).sort([('created_at', -1), ('id', -1)]).limit(200).to_list(200)
    formal_quotes = await formal_quotes_by_request(rows, user['organization_id'])
    return [partner_quote_request_view(row, formal_quote=formal_quotes.get(row['id'])) for row in rows]

@router.get('/requests', response_model=list[Result])
async def list_partner_quote_requests(status: str = '', user=Depends(current_user)):
    await require(user, 'sales.partners.view')
    statuses = {'submitted', 'reviewing', 'responded', 'declined', 'closed'}
    if status and status not in statuses:
        fail(422, 'INVALID_PARTNER_REQUEST_STATUS', 'Choose a valid quote-request status.')
    query = {'status': status} if status else {}
    rows = await db.sales_partner_quote_requests.find(query, {'_id': 0}) \
        .sort([('created_at', -1), ('id', -1)]).limit(500).to_list(500)
    organizations = await db.organizations.find(
        {'id': {'$in': list({row['organization_id'] for row in rows})}}, {'_id': 0, 'id': 1, 'name': 1},
    ).to_list(500) if rows else []
    names = {organization['id']: organization.get('name', '') for organization in organizations}
    formal_quotes = await formal_quotes_by_request(rows)
    return [partner_quote_request_view(row, names.get(row['organization_id'], ''), formal_quotes.get(row['id'])) for row in rows]

@router.post('/requests/{request_id}/create-quote', response_model=Result)
async def create_partner_quote(request_id: str, body: PartnerQuoteCreate, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    request_row = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})
    if not request_row:
        fail(404, 'PARTNER_QUOTE_REQUEST_NOT_FOUND', 'Partner quote request not found.')

    quote_id = request_row.get('formal_quote_id') or uuid5(
        NAMESPACE_URL, f'rteq:partner-quote:{request_id}',
    ).hex
    existing = await db.sales_quotes.find_one({'id': quote_id}, {'_id': 0})
    if existing:
        organization = await db.organizations.find_one(
            {'id': request_row['organization_id']}, {'_id': 0, 'name': 1},
        )
        return {'quote': existing, 'request': partner_quote_request_view(
            request_row, organization.get('name', '') if organization else '', existing,
        )}
    if request_row.get('formal_quote_id') and request_row['formal_quote_id'] != quote_id:
        fail(409, 'PARTNER_QUOTE_LINK_CONFLICT', 'This request is already linked to another quote.')
    reserved = request_row.get('formal_quote_id') == quote_id
    if not reserved and request_row['status'] != 'reviewing':
        fail(409, 'PARTNER_REQUEST_NOT_REVIEWING', 'Mark the request as reviewing before preparing a formal quote.')
    if not reserved and request_row.get('revision') != body.revision:
        fail(409, 'VERSION_CONFLICT', 'Partner quote request changed. Reload before creating the quote.')

    from sales_quotes import QuoteInput, QuoteLine, prepare_quote, save_version

    items = request_row.get('items', [])
    contact = await db.users.find_one({
        'id': request_row.get('requested_by_user_id'), 'organization_id': request_row['organization_id'],
        'status': 'active', 'roles': 'dealer',
    }, {'_id': 0, 'name': 1, 'email': 1, 'language': 1})
    lines = [QuoteLine(
        product_id=item['product_id'], variant_id=item.get('variant_id'),
        quantity=item['quantity'],
        unit_price_minor=item.get('unit_price_minor') if item.get('unit_price_minor', 0) > 0 else None,
    ) for item in items]
    quote_body = QuoteInput(
        partner_organization_id=request_row['organization_id'],
        title=f"Partner quote {request_row['request_no']}",
        contact_name=(contact or {}).get('name', ''), contact_email=(contact or {}).get('email', ''),
        contact_language=(contact or {}).get('language') if (contact or {}).get('language') in {'en', 'el'} else 'en',
        valid_until=datetime.now(timezone.utc).date() + timedelta(days=30),
        internal_notes=f"Created from partner quote request {request_row['request_no']}.",
        lines=lines,
    )
    data = await prepare_quote(user, quote_body)
    quote_no = f"PQ-{datetime.now(timezone.utc).year}-{quote_id[:8].upper()}"

    if not request_row.get('formal_quote_id'):
        linked = await db.sales_partner_quote_requests.update_one({
            'id': request_id, 'revision': body.revision, 'status': 'reviewing',
            'formal_quote_id': {'$exists': False},
        }, {'$set': {
            'formal_quote_id': quote_id, 'status': 'responded',
            'response_note': f"Formal quote {quote_no} has been prepared for review and will be sent separately.",
            'updated_at': now(), 'updated_by': user['id'],
        }, '$inc': {'revision': 1}})
        if not linked.modified_count:
            current = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})
            if current.get('formal_quote_id') != quote_id:
                fail(409, 'VERSION_CONFLICT', 'Partner quote request changed. Reload before creating the quote.')
            request_row = current
    else:
        request_row = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})

    quote_row = document(**data, id=quote_id, quote_no=quote_no,
        source_partner_request_id=request_id, quote_family_id=quote_id,
        supersedes_quote_id=None, version=1, revision=1,
        created_by=user['id'], updated_by=user['id'], decided_by=None, decision_reason='')
    try:
        inserted = await db.sales_quotes.update_one(
            {'id': quote_id}, {'$setOnInsert': quote_row}, upsert=True,
        )
    except DuplicateKeyError:
        inserted = None
    quote = await db.sales_quotes.find_one({'id': quote_id}, {'_id': 0})
    if not quote:
        quote = await db.sales_quotes.find_one({'source_partner_request_id': request_id}, {'_id': 0})
    if not quote:
        fail(503, 'PARTNER_QUOTE_CREATE_FAILED', 'The formal quote could not be recovered. Retry from this request.')
    if inserted and inserted.upserted_id:
        await save_version(quote, user['id'], 'created_from_partner_request')
        await audit(user, 'sales.partner_quote_created', 'sales_quote', quote['id'],
            after={'request_id': request_id, 'partner_organization_id': quote['partner_organization_id'],
                   'status': quote['status'], 'currency': quote['currency']})
    await audit(user, 'sales.partner_quote_request_converted', 'partner_quote_request', request_id,
        after={'quote_id': quote['id'], 'quote_no': quote.get('quote_no'), 'status': 'responded'})
    request_row = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})
    organization = await db.organizations.find_one(
        {'id': request_row['organization_id']}, {'_id': 0, 'name': 1},
    )
    return {'quote': quote, 'request': partner_quote_request_view(
        request_row, organization.get('name', '') if organization else '', quote,
    )}

@router.post('/requests/{request_id}/decision', response_model=Result)
async def decide_partner_quote_request(request_id: str, body: PartnerQuoteRequestDecision, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    row = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_QUOTE_REQUEST_NOT_FOUND', 'Partner quote request not found.')
    try:
        partner_quote_request_transition(row['status'], body.status)
    except ValueError as exc:
        fail(409, 'PARTNER_QUOTE_REQUEST_TRANSITION_NOT_ALLOWED', str(exc))
    response_note = body.response_note.strip()
    if body.status in {'responded', 'declined'} and len(response_note) < 5:
        fail(422, 'PARTNER_RESPONSE_REQUIRED', 'Add a response of at least five characters before responding or declining.')
    update = {'status': body.status, 'updated_at': now(), 'updated_by': user['id']}
    if body.status in {'responded', 'declined'}:
        update['response_note'] = response_note
    result = await db.sales_partner_quote_requests.update_one(
        {'id': request_id, 'revision': body.revision}, {'$set': update, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Partner quote request changed. Reload before saving.')
    await audit(user, 'sales.partner_quote_request_updated', 'partner_quote_request', request_id,
        before={'status': row['status']}, after={'status': body.status, 'response_recorded': body.status in {'responded', 'declined'}})
    refreshed = await db.sales_partner_quote_requests.find_one({'id': request_id}, {'_id': 0})
    organization = await db.organizations.find_one({'id': row['organization_id']}, {'_id': 0, 'name': 1})
    return partner_quote_request_view(refreshed, organization.get('name', '') if organization else '')


@router.get('/portal/referrals', response_model=Result)
async def partner_portal_referrals(user=Depends(current_user)):
    profile = await active_partner_for_portal(user)
    if profile.get('partner_type') != 'affiliate':
        fail(403, 'AFFILIATE_REFERRALS_NOT_AVAILABLE', 'Referral links are available to approved affiliate partners.')
    current = datetime.now(timezone.utc)
    cutoff = (current - timedelta(days=RETENTION_DAYS)).isoformat()
    session_match = {
        'partner_id': profile['id'], 'consent_version': 'v2',
        'created_at': {'$gte': cutoff}, 'expires_at': {'$gt': current},
    }
    session_totals = await db.campaign_sessions.aggregate([
        {'$match': session_match},
        {'$group': {'_id': None, 'sessions': {'$sum': 1}, 'page_views': {'$sum': '$page_view_count'}}},
    ]).to_list(1)
    paid_orders = await db.campaign_sessions.aggregate([
        {'$match': session_match}, *campaign_order_attribution_stages(current),
        {'$unwind': '$attributed_orders'},
        {'$group': {
            '_id': '$attributed_orders.currency',
            'eligible_orders': {'$sum': {'$cond': [
                {'$in': ['$attributed_orders.payment_status', ['paid', 'partially_refunded']]}, 1, 0,
            ]}},
            'collected_minor': {'$sum': '$attributed_orders.amount_total_minor'},
            'refunded_minor': {'$sum': '$attributed_orders.refunded_minor'},
        }},
        {'$sort': {'_id': 1}},
        {'$project': {
            '_id': 0, 'currency': '$_id', 'eligible_orders': 1,
            'collected_minor': 1, 'refunded_minor': 1,
            'net_collected_minor': {'$max': [0, {'$subtract': ['$collected_minor', '$refunded_minor']}]},
        }},
    ]).to_list(50)
    code = profile.get('referral_code')
    if not isinstance(code, str) or not re.fullmatch(r'[0-9a-f]{32}', code):
        fail(503, 'REFERRAL_LINK_UNAVAILABLE', 'The affiliate referral link has not been configured.')
    return {
        'referral_code': code, 'referral_url': f'{(public_app_url() or ORIGIN)}/?rteq_ref={code}',
        'window_days': RETENTION_DAYS,
        'sessions': session_totals[0]['sessions'] if session_totals else 0,
        'page_views': session_totals[0]['page_views'] if session_totals else 0,
        'currencies': paid_orders,
        'definitions': 'Counts only public-site sessions started after explicit v2 measurement opt-in. Paid-order totals include provider-verified Shop payments less provider-confirmed refunds, grouped by currency. Sessions and order links expire after 30 days; withdrawing consent deletes the session and removes its order links. Tracking does not calculate or promise commissions or payouts.',
    }
