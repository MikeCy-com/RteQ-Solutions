"""Controlled, server-calculated Shop coupon promotions."""
import re
import logging
from datetime import date, datetime, time, timezone, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, client, db, document, fail, now
from shop_policy import action

router = APIRouter(prefix='/shop')


def _instant(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def promotion_performance_window(start, end, user):
    try:
        zone = ZoneInfo(user.get('timezone') or 'Europe/Nicosia')
    except (ZoneInfoNotFoundError, TypeError):
        zone = ZoneInfo('Europe/Nicosia')
    end_day = end or datetime.now(zone).date()
    start_day = start or end_day - timedelta(days=29)
    if start_day > end_day:
        fail(422, 'INVALID_PERIOD', 'Start date must not follow the end date.')
    first = datetime.combine(start_day, time.min, tzinfo=zone).astimezone(timezone.utc).isoformat()
    after = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc).isoformat()
    return start_day, end_day, first, after


def promotion_performance_pipeline(start_at, end_at):
    return [
        {'$match': {'verified_source': 'provider_api', 'payment_status': {'$in': ['paid', 'partially_refunded', 'refunded']},
                    'promotion_id': {'$type': 'string'}, 'created_at': {'$gte': start_at, '$lt': end_at}}},
        {'$group': {'_id': {'promotion_id': '$promotion_id', 'code': {'$ifNull': ['$promotion_code', '']},
                            'name': {'$ifNull': ['$promotion_name', '']},
                            'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}}},
                    'verified_order_count': {'$sum': 1},
                    'discount_minor': {'$sum': {'$ifNull': ['$discount_minor', 0]}}}},
        {'$sort': {'discount_minor': -1, '_id.promotion_id': 1, '_id.currency': 1}},
        {'$limit': 1000},
        {'$project': {'_id': 0, 'promotion_id': '$_id.promotion_id', 'code': '$_id.code', 'name': '$_id.name',
                      'currency': '$_id.currency', 'verified_order_count': 1, 'discount_minor': 1}},
    ]


class Promotion(Input):
    name: str = Field(min_length=3, max_length=160)
    code: str = Field(min_length=3, max_length=40)
    discount_type: Literal['percentage', 'fixed']
    value: int = Field(ge=1, le=100000000)
    currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    scope: Literal['all', 'product', 'category', 'collection', 'dealer'] = 'all'
    target_id: str | None = Field(default=None, max_length=100)
    excluded_product_ids: list[str] = Field(default_factory=list, max_length=200)
    minimum_order_minor: int = Field(default=0, ge=0, le=10000000000)
    starts_at: str
    ends_at: str
    total_usage_limit: int | None = Field(default=None, ge=1, le=10000000)
    per_customer_usage_limit: int | None = Field(default=None, ge=1, le=1000000)
    customer_types: list[Literal['individual', 'business', 'dealer']] = Field(default_factory=list, max_length=3)
    combinable: bool = False
    status: Literal['draft', 'active', 'archived'] = 'draft'
    revision: int = Field(default=1, ge=1)

    @field_validator('code')
    @classmethod
    def normalize_code(cls, value):
        value = value.strip().upper()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{2,39}', value):
            raise ValueError('Use 3–40 letters, numbers, hyphens, or underscores for the coupon code.')
        return value

    @field_validator('name')
    @classmethod
    def normalize_name(cls, value):
        value = value.strip()
        if len(value) < 3:
            raise ValueError('Enter a promotion name with at least three characters.')
        return value

    @field_validator('starts_at', 'ends_at')
    @classmethod
    def normalize_dates(cls, value):
        return _instant(value)

    @field_validator('excluded_product_ids')
    @classmethod
    def unique_exclusions(cls, values):
        if len(values) != len(set(values)):
            raise ValueError('Excluded products must be unique.')
        return values

    @field_validator('customer_types')
    @classmethod
    def unique_customer_types(cls, values):
        if len(values) != len(set(values)):
            raise ValueError('Customer types must be unique.')
        return values

    @model_validator(mode='after')
    def validate_promotion(self):
        if self.ends_at <= self.starts_at:
            raise ValueError('End must follow start.')
        if self.discount_type == 'percentage' and self.value > 9500:
            raise ValueError('Percentage discounts must be 95% or less.')
        if self.scope == 'all' and self.target_id:
            raise ValueError('A general promotion cannot have a target.')
        if self.scope != 'all' and not self.target_id:
            raise ValueError('Choose a target for this promotion.')
        return self


def calculate_discount(lines, promotion):
    """Apply one promotion to marked eligible lines with stable minor-unit allocation."""
    eligible = [i for i, line in enumerate(lines) if line.get('promotion_eligible')]
    eligible_total = sum(lines[i]['price_minor'] * lines[i]['quantity'] for i in eligible)
    subtotal = sum(line['price_minor'] * line['quantity'] for line in lines)
    if eligible_total <= 0 or subtotal < promotion['minimum_order_minor']:
        fail(422, 'PROMOTION_NOT_APPLICABLE', 'This coupon does not apply to the current cart.')
    if not promotion.get('combinable') and any(line.get('price_source') == 'promotion' for line in lines):
        fail(422, 'PROMOTION_NOT_COMBINABLE', 'This coupon cannot be combined with the current promotional price.')
    if promotion['discount_type'] == 'percentage':
        discount = eligible_total * promotion['value'] // 10000
    else:
        discount = min(promotion['value'], eligible_total)
    max_discount = sum(max(0, lines[i]['price_minor'] * lines[i]['quantity'] - 1) for i in eligible)
    discount = min(discount, max_discount)
    if discount <= 0:
        fail(422, 'PROMOTION_NO_DISCOUNT', 'This coupon does not reduce the current cart total.')
    allocated = 0
    result = []
    eligible_left = len(eligible)
    for line in lines:
        row = {**line, 'discount_minor': 0, '_promotion_eligible': bool(line.get('promotion_eligible'))}
        if line.get('promotion_eligible'):
            line_total = line['price_minor'] * line['quantity']
            if promotion['discount_type'] == 'percentage':
                amount = line_total * promotion['value'] // 10000
            else:
                amount = (discount - allocated) if eligible_left == 1 else discount * line_total // eligible_total
            amount = min(amount, line_total)
            allocated += amount
            eligible_left -= 1
            row['discount_minor'] = amount
        row.pop('promotion_eligible', None)
        result.append(row)
    # Spread any minor-unit remainder over eligible lines without exceeding their value.
    remainder = discount - allocated
    if remainder:
        for row in result:
            if row['_promotion_eligible'] and remainder:
                capacity = row['price_minor'] * row['quantity'] - row['discount_minor']
                delta = min(capacity, remainder)
                row['discount_minor'] += delta
                remainder -= delta
    for row in result:
        row.pop('_promotion_eligible', None)
    return result, discount


async def _scope_match(promotion, line, dealer_org_id, *, session=None):
    kw={'session':session} if session is not None else {}
    if line['product_id'] in promotion.get('excluded_product_ids', []):
        return False
    scope, target = promotion['scope'], promotion.get('target_id')
    if scope == 'all':
        return True
    if scope == 'product':
        return line['product_id'] == target
    if scope == 'category':
        category = await db.product_categories.find_one({'id': target, 'status': 'active'}, {'_id': 0, 'id': 1}, **kw)
        return bool(category and target in line.get('category_ids', []))
    if scope == 'dealer':
        return dealer_org_id == target
    if scope == 'collection':
        collection = await db.product_collections.find_one({'id': target, 'status': 'active'}, {'_id': 0}, **kw)
        if not collection:
            return False
        if collection.get('mode') == 'manual':
            return line['product_id'] in collection.get('product_ids', [])
        rules = collection.get('rules', {})
        return all((
            (key == 'brand_id' and line.get('brand_id') == value)
            or (key == 'category_id' and value in line.get('category_ids', []))
            or (key == 'product_type' and line.get('product_type') == value)
            or (key == 'featured' and bool(line.get('featured')) == value)
        ) for key, value in rules.items()) and bool(rules)
    return False


async def apply_coupon(lines, code, customer_id=None, customer_type=None, dealer_org_id=None, *, session=None):
    kw={'session':session} if session is not None else {}
    if not code:
        return lines, {'discount_minor': 0, 'promotion': None}
    normalized = code.strip().upper()
    promotion = await db.shop_promotions.find_one({'code': normalized, 'status': 'active'}, {'_id': 0}, **kw)
    if not promotion:
        fail(422, 'COUPON_UNAVAILABLE', 'This coupon is invalid or is not currently available.')
    instant = datetime.now(timezone.utc).isoformat()
    if not promotion['starts_at'] <= instant < promotion['ends_at']:
        fail(422, 'COUPON_UNAVAILABLE', 'This coupon is invalid or is not currently available.')
    if promotion['currency'] != (lines[0].get('currency') if lines else None):
        fail(422, 'COUPON_CURRENCY_MISMATCH', 'This coupon is not available for the cart currency.')
    if promotion.get('customer_types') and customer_type not in promotion['customer_types']:
        fail(422, 'PROMOTION_CUSTOMER_INELIGIBLE', 'This coupon is not available for this customer account.')
    eligible_lines = []
    for line in lines:
        eligible_lines.append({**line, 'promotion_eligible': await _scope_match(promotion, line, dealer_org_id, **kw)})
    checked, discount = calculate_discount(eligible_lines, promotion)
    claims = {'promotion_id': promotion['id'], 'status': {'$in': ['reserved', 'redeemed']}}
    if promotion.get('total_usage_limit') is not None:
        if await db.shop_promotion_claims.count_documents(claims, **kw) >= promotion['total_usage_limit']:
            fail(422, 'COUPON_USAGE_LIMIT', 'This coupon has reached its usage limit.')
    if promotion.get('per_customer_usage_limit') is not None:
        if not customer_id:
            fail(401, 'CUSTOMER_ACCOUNT_REQUIRED', 'Sign in before using this coupon.')
        if await db.shop_promotion_claims.count_documents({**claims, 'customer_id': customer_id}, **kw) >= promotion['per_customer_usage_limit']:
            fail(422, 'COUPON_CUSTOMER_LIMIT', 'This coupon has reached its use limit for this account.')
    snapshot = {key: promotion.get(key) for key in (
        'id', 'name', 'code', 'discount_type', 'value', 'currency', 'scope', 'target_id',
        'excluded_product_ids', 'minimum_order_minor', 'starts_at', 'ends_at',
        'total_usage_limit', 'per_customer_usage_limit', 'customer_types', 'combinable',
    )}
    return checked, {'discount_minor': discount,
        'promotion': {key: snapshot[key] for key in ('id', 'name', 'code', 'discount_type', 'value', 'currency', 'combinable')},
        'promotion_snapshot': snapshot}


async def reserve_coupon(promotion_id, customer_id, order_id, session=None, *, channel='online'):
    """Reserve a coupon in the caller's order transaction, or a standalone transaction."""
    async def commit(session):
        existing = await db.shop_promotion_claims.find_one({'order_id': order_id}, {'_id': 0}, session=session)
        if existing:
            if existing['promotion_id'] != promotion_id or existing['customer_id'] != customer_id or existing.get('channel','online') != channel:
                fail(409, 'PROMOTION_CLAIM_CONFLICT', 'The coupon claim does not match this order.')
            return existing
        promo = await db.shop_promotions.find_one({'id': promotion_id, 'status': 'active'}, {'_id': 0}, session=session)
        if not promo:
            fail(409, 'COUPON_UNAVAILABLE', 'This coupon is no longer available.')
        if channel=='pos' and (not promo['starts_at'] <= now() < promo['ends_at'] or (promo.get('per_customer_usage_limit') is not None and not customer_id)):
            fail(409,'COUPON_UNAVAILABLE','Coupon eligibility changed.')
        counts = {'promotion_id': promotion_id, 'status': {'$in': ['reserved', 'redeemed']}}
        total = await db.shop_promotion_claims.count_documents(counts, session=session)
        if promo.get('total_usage_limit') is not None and total >= promo['total_usage_limit']:
            fail(409, 'COUPON_USAGE_LIMIT', 'This coupon has reached its usage limit.')
        customer_total = await db.shop_promotion_claims.count_documents({**counts, 'customer_id': customer_id}, session=session)
        if promo.get('per_customer_usage_limit') is not None and customer_total >= promo['per_customer_usage_limit']:
            fail(409, 'COUPON_CUSTOMER_LIMIT', 'This coupon has reached its use limit for this account.')
        # Updating one shared document serializes claims for this promotion under Mongo transactions.
        locked = await db.shop_promotions.update_one(
            {'id': promotion_id, 'status': 'active', 'usage_revision': promo.get('usage_revision', 0)},
            {'$inc': {'usage_revision': 1}}, session=session)
        if not locked.modified_count:
            fail(409, 'COUPON_CHANGED', 'This coupon changed. Refresh your cart and try again.')
        claim = document(promotion_id=promotion_id, customer_id=customer_id, order_id=order_id,
            status='reserved', created_at=now(), expires_at=(datetime.now(timezone.utc) + timedelta(hours=26)).isoformat())
        if channel=='pos':
            claim['channel']='pos'
            claim.pop('expires_at',None)  # Only verified POS settlement/cancellation may release this claim.
        await db.shop_promotion_claims.insert_one(claim, session=session)
        return claim
    if session is not None:
        if not session.in_transaction:
            raise ValueError('Coupon reservation requires an active transaction.')
        return await commit(session)
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Coupon checkout requires a transaction-capable database.')
    async with await client.start_session() as tx:
        return await tx.with_transaction(commit)


async def set_claim_status(order_id, status, session=None):
    if status not in ('redeemed', 'released'):
        return
    async def commit(tx):
        claim = await db.shop_promotion_claims.find_one({'order_id': order_id}, {'_id': 0}, session=tx)
        if not claim or claim['status'] == status:
            return
        if claim['status'] != 'reserved':
            if claim['status'] == 'released' and status == 'redeemed':
                fail(409, 'COUPON_CLAIM_RELEASED', 'The reserved coupon use has expired.')
            return
        await db.shop_promotion_claims.update_one({'id': claim['id'], 'status': 'reserved'},
            {'$set': {'status': status, 'updated_at': now()}}, session=tx)
        await db.shop_promotions.update_one({'id': claim['promotion_id']}, {'$inc': {'usage_revision': 1}}, session=tx)
    if session is not None:
        if not session.in_transaction:
            raise ValueError('Coupon settlement requires an active transaction.')
        return await commit(session)
    if not await db.shop_promotion_claims.find_one({'order_id': order_id}, {'_id': 0, 'id': 1}):
        return
    async with await client.start_session() as tx:
        await tx.with_transaction(commit)


async def release_expired_claims(limit=50):
    stamp = datetime.now(timezone.utc).isoformat()
    claims = await db.shop_promotion_claims.find({'status': 'reserved', 'channel': {'$ne':'pos'}, 'expires_at': {'$lte': stamp}},
        {'_id': 0, 'order_id': 1}).sort('expires_at', 1).limit(limit).to_list(limit)
    for claim in claims:
        order = await db.checkout_orders.find_one({'id': claim['order_id']},
            {'_id': 0, 'provider': 1, 'provider_session_id': 1, 'status': 1, 'created_at': 1})
        if order and order.get('provider_session_id'):
            try:
                # Confirm provider state before releasing a long-running or delayed payment.
                from payments import gateway, record_verified_session
                session = await gateway(order.get('provider', 'stripe')).retrieve(order['provider_session_id'])
                await record_verified_session(order.get('provider', 'stripe'), session)
                if session.get('payment_status') != 'paid' and session.get('status') != 'expired':
                    continue
            except Exception as exc:
                logging.warning('promotion_claim_reconciliation_failed error_type=%s', type(exc).__name__)
                continue
        elif order and order.get('status') not in ('setup_required', 'expired'):
            continue
        await set_claim_status(claim['order_id'], 'released')


def _view(row):
    return {key: value for key, value in row.items() if key not in ('usage_revision', 'created_by', 'active_by')}


async def _validate_target(body):
    if body.scope == 'product' and not await db.products.find_one({'id': body.target_id}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_PROMOTION_TARGET', 'Choose an existing product.')
    if body.scope == 'category' and not await db.product_categories.find_one({'id': body.target_id, 'status': 'active'}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_PROMOTION_TARGET', 'Choose an active product category.')
    if body.scope == 'collection' and not await db.product_collections.find_one({'id': body.target_id, 'status': 'active'}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_PROMOTION_TARGET', 'Choose an active collection.')
    if body.scope == 'dealer' and not await db.organizations.find_one({'id': body.target_id, 'type': {'$in': ['dealer', 'reseller']}}, {'_id': 0, 'id': 1}):
        fail(422, 'INVALID_PROMOTION_TARGET', 'Choose an existing dealer organization.')
    for product_id in body.excluded_product_ids:
        if not await db.products.find_one({'id': product_id}, {'_id': 0, 'id': 1}):
            fail(422, 'INVALID_PROMOTION_EXCLUSION', 'An excluded product no longer exists.')


@router.get('/promotions', response_model=list[Result])
async def promotions(user=Depends(current_user)):
    await action(user, 'shop.promotions.manage')
    rows = await db.shop_promotions.find({}, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).limit(500).to_list(500)
    return [_view(row) for row in rows]


@router.get('/management/promotions/performance', response_model=Result)
async def promotion_performance(start: date | None = Query(None), end: date | None = Query(None), user=Depends(current_user)):
    await action(user, 'shop.promotions.manage')
    start_day, end_day, start_at, end_at = promotion_performance_window(start, end, user)
    rows = await db.checkout_orders.aggregate(promotion_performance_pipeline(start_at, end_at), allowDiskUse=True).to_list(1000)
    return {'period': {'start': start_day.isoformat(), 'end': end_day.isoformat()}, 'items': rows,
            'definition': 'Verified paid, partially refunded, and refunded provider orders in the selected local-calendar period. Discounts are immutable coupon amounts recorded at checkout; currency totals are separate.'}


@router.post('/promotions', response_model=Result)
async def create_promotion(body: Promotion, user=Depends(current_user)):
    await action(user, 'shop.promotions.manage')
    cfg = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1}) or {'currency': 'EUR'}
    if body.currency != cfg.get('currency', 'EUR'):
        fail(422, 'UNSUPPORTED_CURRENCY', 'Only the configured Shop currency is enabled.')
    await _validate_target(body)
    row = document(**body.model_dump(exclude={'revision'}), revision=1, usage_revision=0,
        created_by=user['id'], active_by=user['id'] if body.status == 'active' else None)
    row['created_at'] = row['updated_at'] = now()
    try:
        await db.shop_promotions.insert_one(row.copy())
    except DuplicateKeyError:
        fail(409, 'DUPLICATE_COUPON_CODE', 'A promotion already uses this coupon code.')
    await audit(user, 'shop.promotion_created', 'shop_promotion', row['id'], after=_view(row))
    return _view(row)


@router.put('/promotions/{promotion_id}', response_model=Result)
async def update_promotion(promotion_id: str, body: Promotion, user=Depends(current_user)):
    await action(user, 'shop.promotions.manage')
    old = await db.shop_promotions.find_one({'id': promotion_id}, {'_id': 0})
    if not old:
        fail(404, 'PROMOTION_NOT_FOUND', 'Promotion not found.')
    cfg = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'currency': 1}) or {'currency': 'EUR'}
    if body.currency != cfg.get('currency', 'EUR'):
        fail(422, 'UNSUPPORTED_CURRENCY', 'Only the configured Shop currency is enabled.')
    await _validate_target(body)
    data = body.model_dump(exclude={'revision'})
    try:
        result = await db.shop_promotions.update_one({'id': promotion_id, 'revision': body.revision},
            {'$set': {**data, 'updated_at': now(), 'active_by': user['id'] if body.status == 'active' else None}, '$inc': {'revision': 1}})
    except DuplicateKeyError:
        fail(409, 'DUPLICATE_COUPON_CODE', 'A promotion already uses this coupon code.')
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Promotion changed. Reload before saving.')
    row = await db.shop_promotions.find_one({'id': promotion_id}, {'_id': 0})
    await audit(user, 'shop.promotion_updated', 'shop_promotion', promotion_id,
        before=_view(old), after=_view(row))
    return _view(row)
