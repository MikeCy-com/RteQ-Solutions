"""Stripe Checkout receives shipping countries only for physical order snapshots."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_payment_gateway_shipping_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

from payment_gateway import StripeGateway


def test_stripe_checkout_collects_shipping_address_for_configured_destinations():
    stripe_session = SimpleNamespace(id='cs_test_123', url='https://checkout.stripe.com/session', livemode=False)
    order = {
        'id': 'order-1', 'customer_id': 'customer-1', 'currency': 'eur',
        'shipping_address_countries': ['CY', 'GR'],
        'items': [{'title': 'Diagnostic tool', 'price_minor': 1000, 'quantity': 1}],
    }

    with patch.object(StripeGateway, 'is_live', return_value=False), \
         patch.object(StripeGateway, 'key', return_value='sk_test_fixture'), \
         patch('payment_gateway.stripe.checkout.Session.create', return_value=stripe_session) as create:
        result = asyncio.run(StripeGateway().checkout(order, 'https://example.test/success', 'https://example.test/cancel', 'diy'))

    assert result == {'session_id': 'cs_test_123', 'checkout_url': 'https://checkout.stripe.com/session', 'livemode': False}
    assert create.call_args.kwargs['shipping_address_collection'] == {'allowed_countries': ['CY', 'GR']}


def test_digital_stripe_checkout_does_not_request_shipping_address():
    stripe_session = SimpleNamespace(id='cs_test_456', url='https://checkout.stripe.com/session', livemode=False)
    order = {
        'id': 'order-2', 'customer_id': 'customer-1', 'currency': 'eur',
        'items': [{'title': 'Software license', 'price_minor': 1000, 'quantity': 1}],
    }

    with patch.object(StripeGateway, 'is_live', return_value=False), \
         patch.object(StripeGateway, 'key', return_value='sk_test_fixture'), \
         patch('payment_gateway.stripe.checkout.Session.create', return_value=stripe_session) as create:
        asyncio.run(StripeGateway().checkout(order, 'https://example.test/success', 'https://example.test/cancel', 'diy'))

    assert 'shipping_address_collection' not in create.call_args.kwargs

