"""Customer loyalty points, kept separate from the monetary token wallet."""
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import Field, field_validator

from auth import current_user
from core import Input, Result, client, customer_record, customer_scope, db, document, fail, now, require, staff, audit

router = APIRouter(prefix='/loyalty')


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
    return {
        'customer_id': customer_id,
        'points_balance': ledger_balance if reconciled else None,
        'record_version': account.get('record_version', 0) if account else 0,
        'ledger_reconciled': reconciled,
        'program_state': 'rules_not_configured',
        'earning_enabled': False,
        'redemption_enabled': False,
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
