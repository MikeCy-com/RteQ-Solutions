"""Focused checks for the sanitized Stripe event envelope and permissions."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_payment_event_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from core import permissions
from payments import line_taxonomy_snapshot, normalize_stripe_event, _event_error_code


def test_checkout_event_keeps_only_the_session_reference():
    event = normalize_stripe_event({
        'type': 'checkout.session.completed',
        'data': {'object': {'id': 'cs_test_123', 'customer_email': 'private@example.com', 'amount_total': 1234}},
    })
    assert event == {'object_id': 'cs_test_123'}
    assert 'customer_email' not in repr(event)


def test_refund_event_keeps_only_fields_needed_to_update_order_totals():
    event = normalize_stripe_event({
        'type': 'charge.refunded',
        'data': {'object': {'id': 'ch_123', 'payment_intent': 'pi_123', 'amount_refunded': 250, 'billing_details': {'email': 'private@example.com'}}},
    })
    assert event == {'object_id': 'ch_123', 'payment_intent': 'pi_123', 'amount_refunded': 250}


@pytest.mark.parametrize('event', [
    {'type': 'checkout.session.completed', 'data': {'object': {'id': 'bad'}}},
    {'type': 'charge.refunded', 'data': {'object': {'id': 'ch_123', 'payment_intent': 'pi_123', 'amount_refunded': True}}},
])
def test_malformed_financial_event_is_rejected(event):
    with pytest.raises(HTTPException):
        normalize_stripe_event(event)


def test_event_queue_permissions_separate_read_from_manual_retry():
    assert 'payments.events.view' in permissions({'roles': ['finance']})
    assert 'payments.events.retry' not in permissions({'roles': ['finance']})
    assert {'payments.events.view', 'payments.events.retry'} <= permissions({'roles': ['finance_manager']})
    assert not (permissions({'roles': ['customer']}) & {'payments.events.view', 'payments.events.retry'})


def test_internal_error_text_is_not_saved_as_an_event_error_code():
    assert _event_error_code(ValueError('private provider response')) == 'PROCESSING_FAILED'


def test_checkout_line_taxonomy_snapshot_keeps_brand_and_deduplicates_categories():
    assert line_taxonomy_snapshot({
        'brand_id': 'brand-1',
        'category_ids': ['category-1', 'category-1', '', None, 'category-2'],
    }) == {'brand_id': 'brand-1', 'category_ids': ['category-1', 'category-2']}
