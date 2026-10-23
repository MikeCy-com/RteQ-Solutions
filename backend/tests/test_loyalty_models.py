import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_loyalty_model_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from loyalty import (EarningPolicy, LoyaltyReward, LoyaltyTierPolicy, PointsAdjustment, _customer_entry_view,
    adjustment_request_hash, loyalty_balance_from_entries)


def test_points_ledger_uses_signed_integer_deltas_only():
    assert loyalty_balance_from_entries([
        {'points_delta': 120}, {'points_delta': -25}, {'points_delta': -10},
    ]) == 85


@pytest.mark.parametrize('value', [True, 1.5, '12', None])
def test_points_ledger_rejects_non_integer_entries(value):
    with pytest.raises(ValueError):
        loyalty_balance_from_entries([{'points_delta': value}])


def test_adjustment_requires_reason_and_customer_facing_description():
    body = PointsAdjustment(direction='credit', points=25,
        reason='Approved goodwill correction', customer_note='Goodwill points adjustment')
    assert body.points == 25
    assert body.direction == 'credit'

    with pytest.raises(ValidationError):
        PointsAdjustment(direction='debit', points=0, reason='Short', customer_note='No')


def test_adjustment_idempotency_hash_is_order_independent_and_changes_with_request():
    first = PointsAdjustment(direction='credit', points=25,
        reason='Approved goodwill correction', customer_note='Goodwill points adjustment')
    repeated = PointsAdjustment(customer_note='Goodwill points adjustment', reason='Approved goodwill correction',
        points=25, direction='credit')
    changed = PointsAdjustment(direction='credit', points=26,
        reason='Approved goodwill correction', customer_note='Goodwill points adjustment')

    assert adjustment_request_hash(first) == adjustment_request_hash(repeated)
    assert adjustment_request_hash(first) != adjustment_request_hash(changed)


def test_customer_points_history_hides_internal_adjustment_reason_and_actor():
    entry = {'id': 'entry-1', 'type': 'adjustment_credit', 'points_delta': 25,
        'customer_note': 'Goodwill points adjustment', 'reason': 'Staff-only review detail',
        'actor_user_id': 'staff-1', 'created_at': '2026-10-23T10:00:00Z'}

    customer_view = _customer_entry_view(entry)
    staff_view = _customer_entry_view(entry, include_internal=True)

    assert customer_view['customer_note'] == 'Goodwill points adjustment'
    assert 'reason' not in customer_view and 'actor_user_id' not in customer_view
    assert staff_view['reason'] == 'Staff-only review detail'


def test_earning_policy_defaults_to_unconfigured_and_requires_complete_rate():
    empty = EarningPolicy()
    assert empty.currency is None
    assert empty.points_per_currency_unit is None
    assert empty.eligible_order_types == []
    assert empty.wallet_payment_eligible is False

    policy = EarningPolicy(currency='eur', minor_units_per_currency_unit=100,
        spend_basis='after_discounts_excluding_tax', points_per_currency_unit=5,
        eligible_order_types=['products', 'services'], refund_policy='manual_review')
    assert policy.currency == 'EUR'
    assert policy.points_per_currency_unit == 5

    with pytest.raises(ValidationError):
        EarningPolicy(currency='EUR', points_per_currency_unit=5)


def test_reward_catalog_only_allows_draft_or_archived_rewards():
    reward = LoyaltyReward(name_en='Workshop credit', reward_type='fixed_reward', points_cost=500)
    assert reward.status == 'draft'
    assert reward.value_minor_units is None

    discount = LoyaltyReward(name_en='Order discount', reward_type='points_discount', points_cost=100,
        value_minor_units=250, currency='eur', maximum_order_discount_bps=1500)
    assert discount.currency == 'EUR'

    with pytest.raises(ValidationError):
        LoyaltyReward(name_en='Ready reward', reward_type='fixed_reward', points_cost=100, status='active')
    with pytest.raises(ValidationError):
        LoyaltyReward(name_en='Incomplete discount', reward_type='points_discount', points_cost=100)


def test_tier_policy_requires_explicit_evaluation_and_consistent_renewal_rules():
    assert LoyaltyTierPolicy().tiers == []
    policy = LoyaltyTierPolicy(qualification_currency='eur', evaluation_period='rolling_12_months',
        renewal_method='grace_period', renewal_grace_period_days=30, tiers=[
            {'name_en':'Bronze','qualification_spend_minor':10000,'points_multiplier_bps':10000},
            {'name_en':'Gold','qualification_spend_minor':50000,'points_multiplier_bps':12500},
        ])
    assert policy.qualification_currency == 'EUR'
    assert policy.tiers[1].points_multiplier_bps == 12500

    with pytest.raises(ValidationError):
        LoyaltyTierPolicy(tiers=[{'name_en':'Bronze'}])
    with pytest.raises(ValidationError):
        LoyaltyTierPolicy(evaluation_period='calendar_year', renewal_method='grace_period',
            tiers=[{'name_en':'Bronze'}])
    with pytest.raises(ValidationError):
        LoyaltyTierPolicy(qualification_currency='EUR', evaluation_period='lifetime', tiers=[
            {'name_en':'Bronze','qualification_spend_minor':100},
            {'name_en':'Silver','qualification_spend_minor':100},
        ])
