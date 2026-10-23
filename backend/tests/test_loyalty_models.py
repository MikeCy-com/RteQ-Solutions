import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_loyalty_model_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from loyalty import PointsAdjustment, _customer_entry_view, adjustment_request_hash, loyalty_balance_from_entries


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
