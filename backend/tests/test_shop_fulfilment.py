"""Shipment tracking rules are auditable and preserve the paid-fulfilment gate."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_fulfilment_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

import pytest
from pydantic import ValidationError

from shop_fulfilment import (
    ShipmentCreate, ShipmentStatusUpdate, _destination_country, _derive_fulfilment_status,
    _tracking_url, remaining_physical_quantities, shipment_projection,
)


def test_shipment_requires_provider_verified_checkout_shipping_address():
    address={'country_code':'CY','line1':'1 Example Street'}

    assert _destination_country({'shipping_address':address,'shipping_address_verified':True,'shipping_address_source':'stripe_checkout'})=='CY'
    assert _destination_country({'shipping_address':address,'shipping_address_verified':False,'shipping_address_source':'stripe_checkout'})==''
    assert _destination_country({'shipping_address':address})==''


def test_remaining_quantities_subtract_shipped_physical_lines_only():
    order = {'items': [
        {'product_id': 'product-1', 'variant_id': 'red', 'product_type': 'physical', 'quantity': 3},
        {'product_id': 'product-2', 'product_type': 'software', 'quantity': 1},
    ]}
    shipments = [
        {'status': 'in_transit', 'items': [{'product_id': 'product-1', 'variant_id': 'red', 'quantity': 1}]},
        {'status': 'exception', 'items': [{'product_id': 'product-1', 'variant_id': 'red', 'quantity': 1}]},
    ]

    assert remaining_physical_quantities(order, shipments) == {('product-1', 'red'): 1}


def test_fulfilment_status_moves_from_partial_to_shipped_to_completed():
    order = {'items': [{'product_id': 'physical-1', 'product_type': 'physical', 'quantity': 2}]}
    partial = [{'status': 'shipped', 'items': [{'product_id': 'physical-1', 'quantity': 1}]}]
    complete_shipment = [{'status': 'shipped', 'items': [{'product_id': 'physical-1', 'quantity': 2}]}]
    delivered = [{'status': 'delivered', 'items': [{'product_id': 'physical-1', 'quantity': 2}]}]

    assert _derive_fulfilment_status(order, partial) == 'partially_fulfilled'
    assert _derive_fulfilment_status(order, complete_shipment) == 'shipped'
    assert _derive_fulfilment_status(order, delivered) == 'completed'


def test_mixed_physical_and_digital_order_is_not_marked_complete_by_shipping():
    order = {'items': [
        {'product_id': 'physical-1', 'product_type': 'accessory', 'quantity': 1},
        {'product_id': 'digital-1', 'product_type': 'software', 'quantity': 1},
    ]}
    delivered = [{'status': 'delivered', 'items': [{'product_id': 'physical-1', 'quantity': 1}]}]

    assert _derive_fulfilment_status(order, delivered) == 'shipped'


def test_cancelled_fulfilment_is_terminal():
    assert _derive_fulfilment_status({'fulfilment_status': 'cancelled', 'items': []}, []) == 'cancelled'


def test_shipment_projection_removes_customer_and_internal_audit_fields():
    row = {
        'id': 'shipment-1', 'order_id': 'order-1', 'shipment_no': 'SHP-1', 'customer_id': 'customer-1',
        'idempotency_key': 'secret-key', 'tracking_number': 'TRACK-1', 'status': 'shipped',
        'status_history': [{'status': 'shipped', 'occurred_at': 'now', 'customer_message': 'On its way',
                            'internal_reason': 'staff note', 'actor_user_id': 'staff-1'}],
    }

    view = shipment_projection(row)
    assert view['shipment_no'] == 'SHP-1'
    assert view['tracking_number'] == 'TRACK-1'
    assert view['status_history'] == [{'status': 'shipped', 'occurred_at': 'now', 'customer_message': 'On its way'}]
    assert 'customer_id' not in view and 'idempotency_key' not in view


def test_shipment_requires_confirmed_carrier_handover_and_unique_lines():
    base = {
        'method_id': 'method-1', 'tracking_number': 'TRACK-1', 'revision': 0,
        'handover_confirmed': True, 'reason': 'Carrier receipt was confirmed.',
        'items': [{'product_id': 'product-1', 'quantity': 1}],
    }
    assert ShipmentCreate(**base).handover_confirmed is True
    with pytest.raises(ValidationError):
        ShipmentCreate(**{**base, 'handover_confirmed': False})
    with pytest.raises(ValidationError):
        ShipmentCreate(**{**base, 'items': base['items'] * 2})


def test_exception_status_requires_customer_message():
    with pytest.raises(ValidationError):
        ShipmentStatusUpdate(status='exception', revision=1, reason='Carrier could not deliver today.')


def test_tracking_url_must_be_https_without_credentials():
    assert _tracking_url({'tracking_url_template': 'https://carrier.example/track/{tracking_number}'}, 'A B') == 'https://carrier.example/track/A%20B'
    assert _tracking_url({'tracking_url_template': 'javascript:alert({tracking_number})'}, 'TRACK') == ''
    assert _tracking_url({'tracking_url_template': 'https://user:pass@carrier.example/{tracking_number}'}, 'TRACK') == ''
