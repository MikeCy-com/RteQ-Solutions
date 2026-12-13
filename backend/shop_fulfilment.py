"""Recorded carrier hand-off and shipment tracking for verified-paid Shop orders."""
import hashlib
import json
import re
from typing import Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Header
from pymongo.errors import DuplicateKeyError
from pydantic import Field, model_validator

from auth import current_user
from customer360_models import Tool
from core import customer_record, digest, event, require
from core import Input, Result, audit, db, document, fail, now, staff, transaction, uid
from shop_policy import order_record, order_scope

router = APIRouter(prefix='/shop/management')
customer_router = APIRouter(prefix='/shop')

SHIPPED_STATES = {'shipped', 'in_transit', 'out_for_delivery', 'delivered', 'exception'}
NEXT_SHIPMENT_STATES = {
    'shipped': {'in_transit', 'out_for_delivery', 'delivered', 'exception'},
    'in_transit': {'out_for_delivery', 'delivered', 'exception'},
    'out_for_delivery': {'in_transit', 'delivered', 'exception'},
    'exception': {'in_transit', 'out_for_delivery', 'delivered'},
    'delivered': set(),
}
FULFILMENT_APPROVALS = {'wallet_policy', 'tax_policy', 'lawful_catalog', 'shop_fulfilment'}


def _line_key(product_id, variant_id=None):
    return (str(product_id or ''), str(variant_id or ''))


def _destination_country(order):
    if order.get('shipping_address_verified') is not True or order.get('shipping_address_source')!='stripe_checkout':
        return ''
    address = order.get('shipping_address') or {}
    value = address.get('country_code') or address.get('country') or ''
    value = str(value).strip().upper()
    if value in ('CYPRUS', 'ΚΥΠΡΟΣ'):
        return 'CY'
    return value if re.fullmatch(r'[A-Z]{2}', value) else ''


def _tracking_url(method, tracking_number):
    template = str(method.get('tracking_url_template') or '')
    if not template:
        return ''
    value = template.replace('{tracking_number}', quote(tracking_number, safe=''))
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ''
    return value if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password else ''


def shipment_projection(row):
    allowed = (
        'id', 'order_id', 'order_no', 'shipment_no', 'method_code', 'carrier', 'service_level',
        'name_en', 'name_el', 'destination_country', 'tracking_number', 'tracking_url',
        'status', 'items', 'created_at', 'updated_at', 'revision',
    )
    out = {key: row[key] for key in allowed if key in row}
    out['status_history'] = [
        {key: event[key] for key in ('status', 'occurred_at', 'customer_message') if event.get(key)}
        for event in row.get('status_history', [])
    ]
    return out


async def shipments_for_order(order):
    rows = await db.shop_shipments.find({'order_id': order['id']}, {'_id': 0}).sort(
        [('created_at', 1), ('id', 1)]).limit(100).to_list(100)
    return [shipment_projection(row) for row in rows]


async def _fulfilment_gate_status():
    approvals = set(await db.launch_approvals.distinct(
        'gate', {'status': 'approved', 'evidence_reference': {'$type': 'string', '$ne': ''}}))
    missing = sorted(FULFILMENT_APPROVALS - approvals)
    try:
        from core import client
        hello = await client.admin.command('hello')
        transactional_database = bool(hello.get('setName') or hello.get('msg') == 'isdbgrid')
    except Exception:
        transactional_database = False
    if not transactional_database:
        missing.append('transaction_capable_database')
    return {'ready': not missing, 'missing': missing}


async def _require_fulfilment_gate():
    state = await _fulfilment_gate_status()
    if not state['ready']:
        fail(503, 'PAID_FULFILMENT_GATED', 'Paid fulfilment requires approved finance, tax, lawful catalogue and Shop fulfilment evidence plus transaction-capable MongoDB.')


def _shipment_quantities(shipments):
    totals = {}
    for shipment in shipments:
        if shipment.get('status') not in SHIPPED_STATES:
            continue
        for item in shipment.get('items', []):
            key = _line_key(item.get('product_id'), item.get('variant_id'))
            totals[key] = totals.get(key, 0) + int(item.get('quantity', 0))
    return totals


def remaining_physical_quantities(order, shipments):
    remaining = {}
    for item in order.get('items', []):
        if item.get('product_type') not in ('physical', 'accessory'):
            continue
        key = _line_key(item.get('product_id'), item.get('variant_id'))
        remaining[key] = remaining.get(key, 0) + max(0, int(item.get('quantity', 0)))
    shipped = _shipment_quantities(shipments)
    return {key: max(0, quantity - shipped.get(key, 0)) for key, quantity in remaining.items()}


def _derive_fulfilment_status(order, shipments):
    if order.get('fulfilment_status') in ('cancelled', 'completed'):
        return order['fulfilment_status']
    items = order.get('items', [])
    physical = [item for item in items if item.get('product_type') in ('physical', 'accessory')]
    if not physical:
        return order.get('fulfilment_status') or 'not_started'
    requested = {}
    for item in physical:
        key = _line_key(item.get('product_id'), item.get('variant_id'))
        requested[key] = requested.get(key, 0) + int(item.get('quantity', 0))
    shipped = _shipment_quantities(shipments)
    shipped_count = sum(min(quantity, shipped.get(key, 0)) for key, quantity in requested.items())
    if shipped_count == 0:
        return order.get('fulfilment_status') or 'not_started'
    all_physical_shipped = all(shipped.get(key, 0) >= quantity for key, quantity in requested.items())
    delivered = {}
    for shipment in shipments:
        if shipment.get('status') != 'delivered':
            continue
        for line in shipment.get('items', []):
            key = _line_key(line.get('product_id'), line.get('variant_id'))
            delivered[key] = delivered.get(key, 0) + int(line.get('quantity', 0))
    if all_physical_shipped and all(delivered.get(key, 0) >= quantity for key, quantity in requested.items()):
        return 'completed' if len(physical) == len(items) else 'shipped'
    if all_physical_shipped:
        return 'shipped'
    return 'partially_fulfilled'


async def _scoped_order(user, order_id):
    scope = await order_scope(user, 'shop.orders.fulfil')
    row = await db.checkout_orders.find_one({'$and': [scope, {'id': order_id}]}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Shop order not found.')
    return scope, row


class ToolRegistration(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=128)
    unit: int = Field(strict=True, ge=1, le=20)
    brand: str = Field(min_length=1, max_length=120)
    serial_number: str = Field(min_length=2, max_length=160)


def _registered_units(order, key):
    return {entry['unit'] for entry in order.get('tool_registrations', [])
            if _line_key(entry['product_id'], entry.get('variant_id')) == key}


def _registration_line(order, body):
    if (order.get('payment_status') != 'paid' or order.get('verified_source') != 'provider_api'
            or order.get('livemode') is not True or order.get('refunded_minor')
            or order.get('status') in ('cancelled', 'canceled')
            or order.get('fulfilment_status') == 'cancelled'
            or order.get('tool_registration_status') not in ('pending', 'partial', 'complete')):
        fail(409, 'TOOL_PAYMENT_REQUIRED', 'Only verified, paid tool orders can be registered.')
    key = _line_key(body.product_id, body.variant_id)
    matches = [line for line in order['items'] if line.get('product_type') == 'physical' and line.get('requires_tool_registration')
               and _line_key(line['product_id'], line.get('variant_id')) == key]
    if len(matches) != 1 or body.unit > matches[0]['quantity']:
        fail(422, 'TOOL_UNIT_INVALID', 'Select a purchased tool and unit.')
    if body.unit in _registered_units(order, key):
        fail(409, 'TOOL_UNIT_REGISTERED', 'This order unit has already been registered.')
    return matches[0]


def _check_tool_shipment(order, source, remaining, quantity):
    # Existing orders predate registration tracking. Never block their delivery.
    if order.get('livemode') is not True or not source.get('requires_tool_registration'):
        return
    key = _line_key(source['product_id'], source.get('variant_id'))
    shipped = source['quantity'] - remaining
    if len(_registered_units(order, key)) < shipped + quantity:
        fail(409, 'TOOL_REGISTRATION_REQUIRED', 'Register each tool being shipped to the purchasing account first.')


@router.post('/orders/{order_id}/tools', response_model=Result)
async def register_order_tool(order_id: str, body: ToolRegistration, user=Depends(current_user)):
    scope, order = await _scoped_order(user, order_id)
    await require(user, 'tools.write')
    await require(user, 'tools.read')
    _registration_line(order, body)
    cid = order.get('customer_id')
    if not cid:
        fail(409, 'TOOL_OWNER_REQUIRED', 'This order has no purchasing account.')
    await customer_record(user, cid, 'tools.write')
    await _require_fulfilment_gate()

    async def work(session):
        current = await db.checkout_orders.find_one(
            {'$and': [scope, {'id': order_id, 'customer_id': cid}]}, {'_id': 0}, session=session)
        if not current:
            fail(409, 'ORDER_CHANGED', 'Reload the order before registration.')
        line = _registration_line(current, body)
        customer = await db.customers.find_one({'id': cid, 'status': 'active', 'onboarding_state': {'$ne': 'pending'}},
                                               {'_id': 0, 'id': 1}, session=session)
        if not customer:
            fail(409, 'CUSTOMER_INACTIVE', 'The purchasing account must be active.')
        # Check older CRM records too. Avoid disclosing any other customer's details.
        serial = {'$regex': '^' + re.escape(body.serial_number) + '$', '$options': 'i'}
        brand = {'$regex': '^' + re.escape(body.brand) + '$', '$options': 'i'}
        if await db.customer_tools.find_one({'serial_number': serial, '$or': [
                {'brand': brand}, {'product_id': body.product_id}]}, {'_id': 1}, session=session):
            fail(409, 'DUPLICATE_TOOL', 'This tool is already registered. Review the existing record.')
        title = (line.get('title') or '').strip()
        sku = line.get('variant_sku') or line.get('sku') or ''
        # A published display name can be a single character. CRM names require two.
        name = title if len(title) >= 2 else (sku if len(sku) >= 2 else 'Tool')
        data = Tool(name=name[:180], brand=body.brand, serial_number=body.serial_number,
                    sku=sku, product_id=line['product_id'],
                    purchase_reference=order_id, purchase_date=current['verified_at'][:10]).model_dump(exclude={'record_version'})
        identity = body.brand.casefold() + ':' + body.serial_number.casefold()
        tool = document(**data, customer_id=cid, created_by=user['id'], dedupe_key=digest(cid + ':' + identity),
                        shop_order_id=order_id, shop_variant_id=body.variant_id, shop_unit=body.unit)
        # Mongo's unique _id also protects concurrent registrations on different orders.
        await db.customer_tools.insert_one({'_id': 'shop:' + digest(identity), **tool}, session=session)
        receipt = {'product_id': body.product_id, 'variant_id': body.variant_id, 'unit': body.unit,
                   'tool_id': tool['id'], 'registered_at': now(), 'registered_by': user['id']}
        registrations = [*current.get('tool_registrations', []), receipt]
        total = sum(row['quantity'] for row in current['items'] if row.get('requires_tool_registration'))
        status = 'complete' if len(registrations) == total else 'partial'
        changed = await db.checkout_orders.update_one(
            {'id': order_id, 'customer_id': cid, 'payment_status': 'paid'},
            {'$push': {'tool_registrations': receipt}, '$set': {'tool_registration_status': status, 'updated_at': now()}},
            session=session)
        if not changed.modified_count:
            fail(409, 'ORDER_CHANGED', 'Reload the order before registration.')
        await audit(user, 'shop.tool_registered', 'checkout_order', order_id,
                    after={'customer_id': cid, 'tool_id': tool['id'], 'unit': body.unit}, session=session)
        await event('tools.updated', cid, tool['id'], session=session)
        return {'tool_registration_status': status, 'tool_registrations': registrations}

    try:
        return await transaction(work)
    except DuplicateKeyError:
        fail(409, 'DUPLICATE_TOOL', 'This tool has already been registered.')


@router.get('/orders/{order_id}/shipments', response_model=Result)
async def staff_order_shipments(order_id: str, user=Depends(current_user)):
    if not staff(user):
        fail(403, 'STAFF_REQUIRED', 'Shop shipment review is restricted to staff accounts.')
    scope = await order_scope(user, 'shop.orders.view')
    order = await db.checkout_orders.find_one({'$and': [scope, {'id': order_id}]}, {'_id': 0})
    if not order:
        fail(404, 'NOT_FOUND', 'Shop order not found.')
    return {'items': await shipments_for_order(order),
            'fulfilment_revision': int(order.get('fulfilment_revision', 0)),
            'fulfilment_status': order.get('fulfilment_status') or 'not_started'}


@customer_router.get('/customer/orders/{order_id}/shipments', response_model=list[Result])
async def customer_order_shipments(order_id: str, user=Depends(current_user)):
    if any(role not in ('customer', 'dealer') for role in user.get('roles', [])):
        fail(403, 'CUSTOMER_ONLY', 'Customer shipment tracking is available from customer accounts only.')
    order = await order_record(user, order_id, 'shop.orders.view')
    return await shipments_for_order(order)


@router.get('/fulfilment-readiness', response_model=Result)
async def fulfilment_readiness(user=Depends(current_user)):
    await order_scope(user, 'shop.orders.fulfil')
    return await _fulfilment_gate_status()


@router.get('/shipping-methods', response_model=list[Result])
async def shipping_methods(user=Depends(current_user)):
    await order_scope(user, 'shop.orders.fulfil')
    settings = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'shipping_methods': 1}) or {}
    return [method for method in settings.get('shipping_methods', []) if method.get('enabled')]


class ShipmentItem(Input):
    product_id: str = Field(min_length=1, max_length=128)
    variant_id: str | None = Field(default=None, max_length=128)
    quantity: int = Field(ge=1, le=20)


class ShipmentCreate(Input):
    method_id: str = Field(min_length=1, max_length=128)
    tracking_number: str = Field(min_length=1, max_length=120)
    items: list[ShipmentItem] = Field(min_length=1, max_length=50)
    revision: int = Field(ge=0)
    handover_confirmed: Literal[True]
    customer_message: str = Field(default='', max_length=500)
    reason: str = Field(min_length=5, max_length=1000)

    @model_validator(mode='after')
    def normalize_and_validate_lines(self):
        self.tracking_number = self.tracking_number.strip()
        self.reason = self.reason.strip()
        self.customer_message = self.customer_message.strip()
        keys = [_line_key(item.product_id, item.variant_id) for item in self.items]
        if not self.tracking_number or len(keys) != len(set(keys)):
            raise ValueError('Enter a tracking number and list each product configuration once.')
        return self


class ShipmentStatusUpdate(Input):
    status: Literal['in_transit', 'out_for_delivery', 'delivered', 'exception']
    revision: int = Field(ge=1)
    customer_message: str = Field(default='', max_length=500)
    reason: str = Field(min_length=5, max_length=1000)

    @model_validator(mode='after')
    def normalize_message(self):
        self.customer_message = self.customer_message.strip()
        self.reason = self.reason.strip()
        if self.status == 'exception' and not self.customer_message:
            raise ValueError('Add a customer-visible explanation for a delivery exception.')
        return self


def _shipment_request_hash(body):
    raw = json.dumps(body.model_dump(exclude={'revision'}), sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def _append_fulfilment_history(order, status, actor_id, shipment_id, reason, occurred_at):
    return {'status': status, 'actor_user_id': actor_id, 'shipment_id': shipment_id,
            'occurred_at': occurred_at, 'internal_reason': reason[:1000]}


async def _save_order_fulfilment(order, scope, shipments, event_shipment_id, user, reason, session):
    occurred_at = now()
    new_status = _derive_fulfilment_status(order, shipments)
    current_revision = int(order.get('fulfilment_revision', 0))
    revision_filter = {'fulfilment_revision': current_revision} if current_revision else {
        '$or': [{'fulfilment_revision': 0}, {'fulfilment_revision': {'$exists': False}}]}
    query = {'$and': [scope, {'id': order['id']}, revision_filter]}
    event = _append_fulfilment_history(order, new_status, user['id'], event_shipment_id, reason, occurred_at)
    result = await db.checkout_orders.update_one(query, {
        '$set': {'fulfilment_status': new_status, 'updated_at': occurred_at},
        '$addToSet': {'shipment_ids': event_shipment_id},
        '$inc': {'fulfilment_revision': 1},
        '$push': {'fulfilment_history': {'$each': [event], '$slice': -200}},
    }, session=session)
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Order fulfilment changed. Reload and retry.')
    return new_status


async def _record_notice(order, shipment, user, revision, session):
    from customer360_notifications import create_shop_shipment_notice
    await create_shop_shipment_notice(order, shipment, revision, session=session)


@router.post('/orders/{order_id}/shipments', response_model=Result)
async def create_shipment(order_id: str, body: ShipmentCreate, user=Depends(current_user),
                          idempotency_key: str = Header(..., alias='Idempotency-Key')):
    if len(idempotency_key) < 8 or len(idempotency_key) > 120:
        fail(422, 'INVALID_IDEMPOTENCY_KEY', 'Invalid shipment request identifier.')
    scope, order = await _scoped_order(user, order_id)
    request_hash = _shipment_request_hash(body)
    previous = await db.shop_shipments.find_one({'idempotency_key': idempotency_key}, {'_id': 0})
    if previous:
        if previous.get('order_id') != order_id or previous.get('request_hash') != request_hash:
            fail(409, 'IDEMPOTENCY_CONFLICT', 'This request identifier belongs to a different shipment.')
        return shipment_projection(previous)
    await _require_fulfilment_gate()

    async def work(session):
        existing = await db.shop_shipments.find_one({'idempotency_key': idempotency_key}, {'_id': 0}, session=session)
        if existing:
            if existing.get('order_id') != order_id or existing.get('request_hash') != request_hash:
                fail(409, 'IDEMPOTENCY_CONFLICT', 'This request identifier belongs to a different shipment.')
            return existing
        current = await db.checkout_orders.find_one({'$and': [scope, {'id': order_id}]}, {'_id': 0}, session=session)
        if not current:
            fail(404, 'NOT_FOUND', 'Shop order not found.')
        if int(current.get('fulfilment_revision', 0)) != body.revision:
            fail(409, 'VERSION_CONFLICT', 'Order fulfilment changed. Reload before creating a shipment.')
        if current.get('verified_source') != 'provider_api' or current.get('payment_status') != 'paid':
            fail(409, 'SHIPMENT_PAYMENT_REQUIRED', 'Only provider-verified, fully paid orders can be shipped.')
        if current.get('fulfilment_status') in ('cancelled', 'completed'):
            fail(409, 'ORDER_NOT_SHIPPABLE', 'This order is already complete or cancelled.')
        if current.get('status') in ('cancelled', 'canceled'):
            fail(409, 'ORDER_NOT_SHIPPABLE', 'This order has been cancelled.')
        country = _destination_country(current)
        if not country:
            fail(409, 'SHIPPING_ADDRESS_REQUIRED', 'A verified two-letter destination country is required before shipment tracking can be recorded.')
        if current.get('shipping_method_id') and current['shipping_method_id'] != body.method_id:
            fail(409, 'SHIPPING_METHOD_MISMATCH', 'Select the delivery method agreed at checkout.')
        settings = await db.shop_settings.find_one({'id': 'shop'}, {'_id': 0, 'shipping_methods': 1}, session=session) or {}
        method = next((row for row in settings.get('shipping_methods', [])
                       if row.get('id') == body.method_id and row.get('enabled')), None)
        if not method:
            fail(409, 'SHIPPING_METHOD_UNAVAILABLE', 'Select an enabled shipping method.')
        if country not in method.get('countries', []):
            fail(409, 'SHIPPING_DESTINATION_UNAVAILABLE', 'This shipping method is not configured for the order destination.')
        saved_items = {_line_key(row.get('product_id'), row.get('variant_id')): row for row in current.get('items', [])}
        for row in current.get('items', []):
            if not row.get('product_type'):
                fail(409, 'ORDER_LINE_TYPE_UNVERIFIED', 'This historical order lacks an immutable product type; review it before shipping.')
        remaining = remaining_physical_quantities(current, await db.shop_shipments.find(
            {'order_id': order_id}, {'_id': 0, 'status': 1, 'items': 1}, session=session).to_list(500))
        snapshot = []
        for line in body.items:
            key = _line_key(line.product_id, line.variant_id)
            source = saved_items.get(key)
            if not source or source.get('product_type') not in ('physical', 'accessory'):
                fail(422, 'SHIPMENT_LINE_NOT_PHYSICAL', 'Only physical products and accessories can be included in a carrier shipment.')
            if line.quantity > remaining.get(key, 0):
                fail(409, 'SHIPMENT_QUANTITY_UNAVAILABLE', 'Shipment quantity exceeds the unshipped quantity on this order.')
            _check_tool_shipment(current, source, remaining[key], line.quantity)
            snapshot.append({'product_id': source['product_id'], 'variant_id': source.get('variant_id'),
                             'title': source.get('title') or '', 'sku': source.get('variant_sku') or source.get('sku') or '',
                             'quantity': line.quantity})
        created_at = now()
        shipment = document(order_id=order_id, order_no=current.get('order_no'),
            customer_id=current.get('buyer_customer_id') or current.get('customer_id'),
            method_id=method['id'], method_code=method['code'], carrier=method['carrier'],
            service_level=method['service_level'], name_en=method['name_en'], name_el=method['name_el'],
            destination_country=country, tracking_number=body.tracking_number,
            tracking_url=_tracking_url(method, body.tracking_number), status='shipped', revision=1,
            items=snapshot, idempotency_key=idempotency_key, request_hash=request_hash,
            status_history=[{'status': 'shipped', 'occurred_at': created_at, 'actor_user_id': user['id'],
                             'customer_message': body.customer_message, 'internal_reason': body.reason}])
        shipment['shipment_no'] = 'SHP-' + shipment['id'][:12].upper()
        await db.shop_shipments.insert_one(shipment.copy(), session=session)
        next_status = await _save_order_fulfilment(current, scope, [shipment], shipment['id'], user, body.reason, session)
        await audit(user, 'shop.shipment_recorded', 'shop_shipment', shipment['id'],
                    after={'order_id': order_id, 'method_code': method['code'], 'status': 'shipped',
                           'line_count': len(snapshot), 'fulfilment_status': next_status}, session=session)
        await _record_notice(current, shipment, user, 1, session)
        return shipment

    try:
        saved = await transaction(work)
    except DuplicateKeyError:
        previous = await db.shop_shipments.find_one({'idempotency_key': idempotency_key}, {'_id': 0})
        if not previous or previous.get('order_id') != order_id or previous.get('request_hash') != request_hash:
            raise
        saved = previous
    return shipment_projection(saved)


@router.post('/orders/{order_id}/shipments/{shipment_id}/status', response_model=Result)
async def update_shipment_status(order_id: str, shipment_id: str, body: ShipmentStatusUpdate, user=Depends(current_user)):
    scope, _ = await _scoped_order(user, order_id)
    await _require_fulfilment_gate()

    async def work(session):
        current_order = await db.checkout_orders.find_one({'$and': [scope, {'id': order_id}]}, {'_id': 0}, session=session)
        if not current_order:
            fail(404, 'NOT_FOUND', 'Shop order not found.')
        if current_order.get('fulfilment_status') == 'cancelled' or current_order.get('status') in ('cancelled', 'canceled'):
            fail(409, 'ORDER_NOT_SHIPPABLE', 'This order has been cancelled.')
        shipment = await db.shop_shipments.find_one({'order_id': order_id, 'id': shipment_id}, {'_id': 0}, session=session)
        if not shipment:
            fail(404, 'NOT_FOUND', 'Shipment not found.')
        if int(shipment.get('revision', 0)) != body.revision:
            fail(409, 'VERSION_CONFLICT', 'Shipment status changed. Reload before updating it.')
        previous_status = shipment.get('status')
        if body.status not in NEXT_SHIPMENT_STATES.get(previous_status, set()):
            fail(409, 'INVALID_SHIPMENT_TRANSITION', 'This shipment status transition is not allowed.')
        occurred_at = now()
        history_event = {'status': body.status, 'occurred_at': occurred_at, 'actor_user_id': user['id'],
                         'customer_message': body.customer_message, 'internal_reason': body.reason}
        result = await db.shop_shipments.update_one(
            {'id': shipment_id, 'order_id': order_id, 'revision': body.revision},
            {'$set': {'status': body.status, 'updated_at': occurred_at}, '$inc': {'revision': 1},
             '$push': {'status_history': {'$each': [history_event], '$slice': -100}}}, session=session)
        if not result.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Shipment status changed. Reload before updating it.')
        shipment['status'] = body.status
        shipment['revision'] = body.revision + 1
        shipment['updated_at'] = occurred_at
        shipment['status_history'] = [*shipment.get('status_history', []), history_event][-100:]
        all_shipments = await db.shop_shipments.find({'order_id': order_id}, {'_id': 0}, session=session).to_list(500)
        all_shipments = [shipment if row.get('id') == shipment_id else row for row in all_shipments]
        next_status = await _save_order_fulfilment(current_order, scope, all_shipments, shipment_id, user, body.reason, session)
        await audit(user, 'shop.shipment_status_updated', 'shop_shipment', shipment_id,
                    before={'status': previous_status}, after={'status': body.status, 'order_id': order_id,
                            'fulfilment_status': next_status}, session=session)
        await _record_notice(current_order, shipment, user, shipment['revision'], session)
        return shipment

    saved = await transaction(work)
    return shipment_projection(saved)
