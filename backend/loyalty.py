"""Customer loyalty points, kept separate from the monetary token wallet."""
import hashlib
import json
from datetime import datetime, timezone
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import Field, field_validator, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, client, customer_record, customer_scope, db, document, fail, now, require, staff, audit

router = APIRouter(prefix='/loyalty')
PROGRAM_ID = 'default'
POSTING_GATES = [
    'paid_order_and_refund_source_not_connected',
    'automatic_earning_posting_not_implemented',
    'reward_redemption_not_implemented',
    'tier_evaluation_not_implemented',
]


class PointsAdjustment(Input):
    direction: Literal['credit', 'debit']
    points: int = Field(gt=0, le=1000000)
    reason: str = Field(min_length=8, max_length=500)
    customer_note: str = Field(min_length=3, max_length=180)

    @field_validator('reason', 'customer_note')
    @classmethod
    def nonblank_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Enter a reason.')
        return value


class EarningPolicy(Input):
    """Configurable policy only; automatic posting remains gated on a verified order source."""
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    minor_units_per_currency_unit: int | None = Field(default=None, ge=1, le=10000)
    spend_basis: Literal['after_discounts_excluding_tax', 'after_discounts_including_tax',
        'before_discounts_excluding_tax'] | None = None
    points_per_currency_unit: int | None = Field(default=None, ge=1, le=1000000)
    minimum_order_value_minor: int | None = Field(default=None, ge=0, le=1000000000)
    maximum_points_per_order: int | None = Field(default=None, ge=1, le=1000000000)
    eligible_order_types: list[Literal['products', 'services', 'bundles']] = Field(default_factory=list, max_length=3)
    eligible_service_ids: list[str] = Field(default_factory=list, max_length=500)
    excluded_product_ids: list[str] = Field(default_factory=list, max_length=500)
    availability_delay_hours: int | None = Field(default=None, ge=0, le=8760)
    expiry_days: int | None = Field(default=None, ge=1, le=3650)
    refund_policy: Literal['reverse_proportionally', 'reverse_whole_order', 'manual_review'] | None = None
    wallet_payment_eligible: bool = False

    @field_validator('currency')
    @classmethod
    def normalize_currency(cls, value):
        value = value.upper() if value else value
        if value and not re.fullmatch(r'[A-Z]{3}', value):
            raise ValueError('Currency must be a three-letter ISO code.')
        return value

    @field_validator('eligible_service_ids', 'excluded_product_ids')
    @classmethod
    def normalize_ids(cls, values):
        values = [value.strip() for value in values]
        if any(not value for value in values) or len(set(values)) != len(values):
            raise ValueError('IDs must be nonblank and unique.')
        return values

    @model_validator(mode='after')
    def require_complete_rate(self):
        if len(set(self.eligible_order_types)) != len(self.eligible_order_types):
            raise ValueError('Eligible order types must not contain duplicates.')
        rate_fields = (self.currency, self.minor_units_per_currency_unit,
            self.spend_basis, self.points_per_currency_unit)
        if any(value is not None for value in rate_fields) and not all(value is not None for value in rate_fields):
            raise ValueError('Currency, minor-unit scale, spend basis, and earning rate must be configured together.')
        return self


class LoyaltyTier(Input):
    name_en: str = Field(min_length=2, max_length=60)
    name_el: str = Field(default='', max_length=60)
    qualification_spend_minor: int | None = Field(default=None, ge=0, le=100000000000)
    points_multiplier_bps: int | None = Field(default=None, ge=1, le=1000000)
    benefits_en: str = Field(default='', max_length=1000)
    benefits_el: str = Field(default='', max_length=1000)

    @field_validator('name_en', 'name_el', 'benefits_en', 'benefits_el')
    @classmethod
    def trim_tier_text(cls, value):
        return value.strip()

    @model_validator(mode='after')
    def tier_name_required(self):
        if not self.name_en:
            raise ValueError('Enter a tier name.')
        return self


class LoyaltyTierPolicy(Input):
    qualification_currency: str | None = Field(default=None, min_length=3, max_length=3)
    evaluation_period: Literal['lifetime', 'rolling_12_months', 'calendar_year'] | None = None
    renewal_method: Literal['requalify_at_period_end', 'grace_period'] | None = None
    renewal_grace_period_days: int | None = Field(default=None, ge=1, le=365)
    tiers: list[LoyaltyTier] = Field(default_factory=list, max_length=12)

    @field_validator('qualification_currency')
    @classmethod
    def normalize_currency(cls, value):
        value = value.upper() if value else value
        if value and not re.fullmatch(r'[A-Z]{3}', value):
            raise ValueError('Currency must be a three-letter ISO code.')
        return value

    @model_validator(mode='after')
    def validate_tier_policy(self):
        if self.renewal_method == 'grace_period' and self.renewal_grace_period_days is None:
            raise ValueError('Enter the tier renewal grace period.')
        if self.renewal_method != 'grace_period' and self.renewal_grace_period_days is not None:
            raise ValueError('A grace period requires the grace-period renewal method.')
        if self.tiers and self.evaluation_period is None:
            raise ValueError('Select an evaluation period for the loyalty tiers.')
        if any(tier.qualification_spend_minor is not None for tier in self.tiers) and self.qualification_currency is None:
            raise ValueError('Set the qualification currency when spend thresholds are used.')
        names = [tier.name_en.casefold() for tier in self.tiers]
        if len(set(names)) != len(names):
            raise ValueError('Tier names must be unique.')
        thresholds = [tier.qualification_spend_minor for tier in self.tiers if tier.qualification_spend_minor is not None]
        if len(set(thresholds)) != len(thresholds):
            raise ValueError('Tier spend thresholds must be unique.')
        return self


class LoyaltyProgramUpdate(Input):
    expected_record_version: int = Field(ge=0)
    earning: EarningPolicy
    tier_policy: LoyaltyTierPolicy = Field(default_factory=LoyaltyTierPolicy)


class LoyaltyReward(Input):
    name_en: str = Field(min_length=2, max_length=100)
    name_el: str = Field(default='', max_length=100)
    reward_type: Literal['fixed_reward', 'points_discount']
    points_cost: int = Field(gt=0, le=1000000000)
    value_minor_units: int | None = Field(default=None, gt=0, le=1000000000)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    maximum_order_discount_bps: int | None = Field(default=None, ge=1, le=10000)
    eligible_service_ids: list[str] = Field(default_factory=list, max_length=500)
    starts_at: str | None = Field(default=None, max_length=40)
    ends_at: str | None = Field(default=None, max_length=40)
    redemption_limit: int | None = Field(default=None, ge=1, le=1000000000)
    stackable: bool = False
    status: Literal['draft', 'archived'] = 'draft'

    @field_validator('currency')
    @classmethod
    def normalize_currency(cls, value):
        value = value.upper() if value else value
        if value and not re.fullmatch(r'[A-Z]{3}', value):
            raise ValueError('Currency must be a three-letter ISO code.')
        return value

    @field_validator('name_en', 'name_el')
    @classmethod
    def normalize_reward_name(cls, value):
        return value.strip()

    @field_validator('eligible_service_ids')
    @classmethod
    def normalize_service_ids(cls, values):
        values = [value.strip() for value in values]
        if any(not value for value in values) or len(set(values)) != len(values):
            raise ValueError('Service IDs must be nonblank and unique.')
        return values

    @field_validator('starts_at', 'ends_at')
    @classmethod
    def validate_date(cls, value):
        if value is not None:
            try:
                datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError as exc:
                raise ValueError('Enter a valid ISO date or datetime.') from exc
        return value

    @model_validator(mode='after')
    def validate_reward_fields(self):
        if not self.name_en.strip():
            raise ValueError('Enter a reward name.')
        if self.starts_at and self.ends_at:
            start = datetime.fromisoformat(self.starts_at.replace('Z', '+00:00'))
            end = datetime.fromisoformat(self.ends_at.replace('Z', '+00:00'))
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if end.tzinfo is None:
                end = end.replace(tzinfo=timezone.utc)
        else:
            start = end = None
        if start and end and end.astimezone(timezone.utc) < start.astimezone(timezone.utc):
            raise ValueError('Reward end must not be before its start.')
        if self.reward_type == 'fixed_reward':
            if self.currency is not None or self.maximum_order_discount_bps is not None:
                raise ValueError('Fixed rewards cannot include discount currency or percentage fields.')
        elif self.value_minor_units is None or self.currency is None or self.maximum_order_discount_bps is None:
            raise ValueError('Points discounts require a value, currency, and order discount cap.')
        return self


class LoyaltyRewardUpdate(LoyaltyReward):
    expected_record_version: int = Field(ge=1)


def loyalty_entry_delta(entry):
    value = entry.get('points_delta')
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError('Loyalty ledger contains an invalid points entry.')
    return value


def loyalty_balance_from_entries(entries):
    return sum(loyalty_entry_delta(entry) for entry in entries)


def adjustment_request_hash(body):
    return hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


async def _customer_for_points(user, customer_id):
    if not staff(user):
        return await customer_record(user, customer_id, 'self.read')
    await require(user, 'tuning.points.read')
    scope = await customer_scope(user, 'tuning.points.read')
    row = await db.customers.find_one({'$and': [scope, {'id': customer_id, 'onboarding_state': {'$ne': 'pending'}}]},
        {'_id': 0, 'id': 1, 'business_name': 1, 'status': 1, 'portal_enabled': 1})
    if not row:
        fail(404, 'NOT_FOUND', 'Customer not found.')
    return row


async def _ledger_entries(customer_id):
    return await db.loyalty_entries.find({'customer_id': customer_id}, {'_id': 0}).sort(
        [('created_at', -1), ('id', -1)]).limit(200).to_list(200)


async def _ledger_balance(customer_id, session=None):
    invalid = await db.loyalty_entries.count_documents({'customer_id': customer_id,
        'points_delta': {'$not': {'$type': 'number'}}}, session=session)
    if invalid:
        raise ValueError('Loyalty ledger contains a non-numeric points entry.')
    result = await db.loyalty_entries.aggregate([
        {'$match': {'customer_id': customer_id}},
        {'$group': {'_id': None, 'balance': {'$sum': '$points_delta'}}},
    ], session=session).to_list(1)
    balance = result[0]['balance'] if result else 0
    if isinstance(balance, bool) or not isinstance(balance, (int, float)) or int(balance) != balance:
        raise ValueError('Loyalty ledger contains an invalid points total.')
    return int(balance)


def _customer_entry_view(entry, include_internal=False):
    fields = ('id', 'type', 'points_delta', 'customer_note', 'reference_id', 'expires_at', 'created_at')
    row = {key: entry[key] for key in fields if key in entry}
    if include_internal:
        row.update({key: entry[key] for key in ('reason', 'actor_user_id', 'rule_version') if key in entry})
    return row


def _default_program():
    return {'id': PROGRAM_ID, 'record_version': 0,
        'earning': EarningPolicy().model_dump(),
        'tier_policy': LoyaltyTierPolicy().model_dump(),
        'earning_effective': False, 'redemption_effective': False, 'tier_evaluation_effective': False,
        'posting_gates': POSTING_GATES}


async def _promotion_manager(user, write=False):
    await require(user, 'tuning.promotions.manage')
    if write and not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to change loyalty program settings.')


@router.get('/program', response_model=Result)
async def loyalty_program(user=Depends(current_user)):
    await _promotion_manager(user)
    row = await db.loyalty_programs.find_one({'id': PROGRAM_ID}, {'_id': 0})
    return {**_default_program(), **(row or {}),
        'tier_policy': (row or {}).get('tier_policy', LoyaltyTierPolicy().model_dump()),
        'earning_effective': False, 'redemption_effective': False, 'tier_evaluation_effective': False,
        'posting_gates': POSTING_GATES}


@router.put('/program', response_model=Result)
async def update_loyalty_program(body: LoyaltyProgramUpdate, user=Depends(current_user)):
    await _promotion_manager(user, write=True)
    existing = await db.loyalty_programs.find_one({'id': PROGRAM_ID}, {'_id': 0})
    if body.expected_record_version == 0:
        if existing:
            fail(409, 'VERSION_CONFLICT', 'The loyalty program changed. Refresh before saving it.')
        row = document(id=PROGRAM_ID, earning=body.earning.model_dump(),
            tier_policy=body.tier_policy.model_dump(), updated_by=user['id'])
        try:
            await db.loyalty_programs.insert_one(row.copy())
        except DuplicateKeyError:
            fail(409, 'VERSION_CONFLICT', 'The loyalty program changed. Refresh before saving it.')
        before = None
    else:
        if not existing or existing.get('record_version') != body.expected_record_version:
            fail(409, 'VERSION_CONFLICT', 'The loyalty program changed. Refresh before saving it.')
        saved = await db.loyalty_programs.update_one(
            {'id': PROGRAM_ID, 'record_version': body.expected_record_version},
            {'$set': {'earning': body.earning.model_dump(), 'tier_policy': body.tier_policy.model_dump(),
                'updated_by': user['id'], 'updated_at': now()},
             '$inc': {'record_version': 1}})
        if not saved.modified_count:
            fail(409, 'VERSION_CONFLICT', 'The loyalty program changed. Refresh before saving it.')
        before = {'earning': existing.get('earning'), 'tier_policy': existing.get('tier_policy')}
    after = await db.loyalty_programs.find_one({'id': PROGRAM_ID}, {'_id': 0})
    await audit(user, 'loyalty.program_updated', 'loyalty_program', PROGRAM_ID,
        before=before, after={'earning': after['earning'], 'tier_policy': after['tier_policy'],
            'record_version': after['record_version']})
    return {**after, 'earning_effective': False, 'redemption_effective': False, 'tier_evaluation_effective': False,
        'posting_gates': POSTING_GATES}


@router.get('/rewards', response_model=Result)
async def list_loyalty_rewards(user=Depends(current_user)):
    await _promotion_manager(user)
    rows = await db.loyalty_rewards.find({}, {'_id': 0}).sort([('created_at', -1), ('id', -1)]).limit(500).to_list(500)
    return {'items': rows, 'redemption_effective': False, 'posting_gates': POSTING_GATES}


@router.post('/rewards', response_model=Result)
async def create_loyalty_reward(body: LoyaltyReward, user=Depends(current_user)):
    await _promotion_manager(user, write=True)
    row = document(**body.model_dump(), created_by=user['id'], updated_by=user['id'])
    await db.loyalty_rewards.insert_one(row.copy())
    await audit(user, 'loyalty.reward_drafted', 'loyalty_reward', row['id'],
        after={'reward_type': row['reward_type'], 'status': row['status'], 'points_cost': row['points_cost']})
    return {key: value for key, value in row.items() if key != '_id'}


@router.put('/rewards/{reward_id}', response_model=Result)
async def update_loyalty_reward(reward_id: str, body: LoyaltyRewardUpdate, user=Depends(current_user)):
    await _promotion_manager(user, write=True)
    existing = await db.loyalty_rewards.find_one({'id': reward_id}, {'_id': 0})
    if not existing or existing.get('record_version') != body.expected_record_version:
        fail(409 if existing else 404, 'VERSION_CONFLICT' if existing else 'NOT_FOUND',
            'The reward changed. Refresh before saving it.' if existing else 'Reward not found.')
    values = body.model_dump(exclude={'expected_record_version'})
    result = await db.loyalty_rewards.update_one(
        {'id': reward_id, 'record_version': body.expected_record_version},
        {'$set': {**values, 'updated_by': user['id'], 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'The reward changed. Refresh before saving it.')
    row = await db.loyalty_rewards.find_one({'id': reward_id}, {'_id': 0})
    await audit(user, 'loyalty.reward_updated', 'loyalty_reward', reward_id,
        before={'status': existing.get('status'), 'points_cost': existing.get('points_cost')},
        after={'status': row['status'], 'points_cost': row['points_cost']})
    return row


@router.get('/{customer_id}', response_model=Result)
async def points_summary(customer_id: str, user=Depends(current_user)):
    await _customer_for_points(user, customer_id)
    account = await db.loyalty_accounts.find_one({'customer_id': customer_id}, {'_id': 0})
    rows = await _ledger_entries(customer_id)
    try:
        ledger_balance = await _ledger_balance(customer_id)
        reconciled = (account is None and ledger_balance == 0) or (
            account is not None and account.get('balance_points') == ledger_balance)
    except ValueError:
        ledger_balance, reconciled = None, False
    internal = staff(user) and 'tuning.points.read' in user.get('permissions', [])
    program = await db.loyalty_programs.find_one({'id': PROGRAM_ID}, {'_id': 0, 'id': 1})
    return {
        'customer_id': customer_id,
        'points_balance': ledger_balance if reconciled else None,
        'record_version': account.get('record_version', 0) if account else 0,
        'ledger_reconciled': reconciled,
        'program_state': 'configured_but_posting_gated' if program else 'rules_not_configured',
        'earning_enabled': False,
        'redemption_enabled': False,
        'tier_evaluation_effective': False,
        'posting_gates': POSTING_GATES,
        'currency_conversion': None,
        'entries': [_customer_entry_view(row, include_internal=internal) for row in rows],
    }


@router.post('/{customer_id}/adjustments', response_model=Result)
async def adjust_points(customer_id: str, body: PointsAdjustment,
                        idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
                        user=Depends(current_user)):
    await require(user, 'tuning.points.manage')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to adjust loyalty points.')
    await customer_record(user, customer_id, 'customer.read')
    if not idempotency_key or not 8 <= len(idempotency_key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')

    data = body.model_dump()
    request_key = hashlib.sha256(f"{customer_id}:{user['id']}:{idempotency_key}".encode()).hexdigest()
    request_hash = adjustment_request_hash(body)
    previous = await db.loyalty_entries.find_one({'idempotency_key': request_key}, {'_id': 0})
    if previous:
        if previous.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different details.')
        return {'ok': True, 'entry_id': previous['id'], 'points_delta': previous['points_delta'], 'replayed': True}

    if body.direction == 'debit':
        delta = -body.points
        entry_type = 'adjustment_debit'
    else:
        delta = body.points
        entry_type = 'adjustment_credit'

    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'A transaction-capable database is required for points adjustments.')

    async def commit(session):
        old = await db.loyalty_entries.find_one({'idempotency_key': request_key}, {'_id': 0}, session=session)
        if old:
            if old.get('request_hash') != request_hash:
                fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different details.')
            return {'ok': True, 'entry_id': old['id'], 'points_delta': old['points_delta'], 'replayed': True}

        await db.loyalty_accounts.update_one({'customer_id': customer_id}, {'$setOnInsert': document(
            customer_id=customer_id, balance_points=0)}, upsert=True, session=session)
        account = await db.loyalty_accounts.find_one({'customer_id': customer_id}, {'_id': 0}, session=session)
        try:
            ledger_balance = await _ledger_balance(customer_id, session)
        except ValueError:
            fail(409, 'LOYALTY_LEDGER_INVALID', 'The points ledger could not be reconciled. Contact an administrator.')
        if account.get('balance_points') != ledger_balance:
            fail(409, 'LOYALTY_RECONCILIATION_REQUIRED', 'The points balance does not match its ledger. Contact an administrator.')
        next_balance = ledger_balance + delta
        if next_balance < 0:
            fail(409, 'INSUFFICIENT_POINTS', 'The adjustment cannot make the points balance negative.')

        version = account.get('record_version', 1)
        saved = await db.loyalty_accounts.update_one({'customer_id': customer_id, 'record_version': version},
            {'$set': {'balance_points': next_balance, 'updated_at': now()}, '$inc': {'record_version': 1}}, session=session)
        if not saved.modified_count:
            fail(409, 'VERSION_CONFLICT', 'The points account changed. Refresh before adjusting it.')
        entry = document(customer_id=customer_id, type=entry_type, points_delta=delta,
            source='manual_adjustment', reference_id=None, reason=body.reason,
            customer_note=body.customer_note, actor_user_id=user['id'],
            idempotency_key=request_key, request_hash=request_hash)
        await db.loyalty_entries.insert_one(entry.copy(), session=session)
        await audit(user, 'loyalty.points_adjusted', 'loyalty_account', customer_id,
            before={'balance_points': ledger_balance},
            after={'balance_points': next_balance, 'points_delta': delta, 'entry_id': entry['id'],
                'reason': body.reason}, session=session)
        return {'ok': True, 'entry_id': entry['id'], 'points_delta': delta,
            'points_balance': next_balance, 'replayed': False}

    async with await client.start_session() as session:
        return await session.with_transaction(commit)
