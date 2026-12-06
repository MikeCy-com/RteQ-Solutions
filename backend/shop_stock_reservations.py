"""Internal transactional checkout stock operations; no public mutation endpoint.

Call in the same MongoDB transaction as the corresponding order transition.
Provider calls must never execute inside the transaction. The caller must
establish authoritative payment/expiration evidence before changing order state.
Online inventory uses the existing main location, as does the public catalogue.
"""
from core import audit, db, document, fail, now
from shop_inventory import DEFAULT_LOCATION_ID, stock_key

PHYSICAL_TYPES = frozenset(('physical', 'accessory'))


def _quantity(value):
    if type(value) is not int or not 1 <= value <= 600:
        fail(409, 'INVALID_STOCK_QUANTITY', 'The order has an invalid stock quantity.')
    return value


async def _order(order_id, session):
    if session is None or not session.in_transaction:
        raise ValueError('Stock operations require an active database transaction.')
    order = await db.checkout_orders.find_one({'id': order_id}, {'_id': 0}, session=session)
    if not order:
        fail(404, 'ORDER_NOT_FOUND', 'Order not found.')
    return order


async def _lock_product(line, session):
    product = await db.products.find_one({'id': line['product_id']}, {'_id': 0}, session=session)
    if not product or not isinstance(product.get('publication'), dict):
        fail(409, 'PRODUCT_CHANGED', 'A product is no longer published.')
    published = product['publication']
    if product.get('product_type') != line.get('product_type') or published.get('purchase_mode') != 'purchase':
        fail(409, 'PRODUCT_CHANGED', 'Product availability changed.')
    variant_id = line.get('variant_id')
    if variant_id:
        def variant(row):
            return next((v for v in row.get('variants', []) if v.get('id') == variant_id
                         and v.get('status', 'active') == 'active'), None)
        current, public = variant(product), variant(published)
        if current is None or public is None:
            fail(409, 'PRODUCT_CHANGED', 'A product configuration is no longer available.')
    else:
        current, public = product, published
        if any(v.get('status', 'active') == 'active' for v in published.get('variants', [])):
            fail(409, 'VARIANT_REQUIRED', 'Choose a product configuration.')
    tracked = current.get('stock_tracking')
    if type(tracked) is not bool or tracked is not public.get('stock_tracking'):
        fail(409, 'STOCK_CONFIGURATION_CHANGED', 'Stock tracking must be reviewed before checkout.')
    # Synchronize with existing catalogue edits and warehouse adjustments.
    result = await db.products.update_one({'id': product['id'], 'revision': product.get('revision')},
        {'$inc': {'inventory_revision': 1}}, session=session)
    if not result.modified_count:
        fail(409, 'PRODUCT_CHANGED', 'Product availability changed.')
    return tracked


async def _move(order, line, action, actor, session):
    stock_id = stock_key(line['product_id'], line.get('variant_id'))
    quantity = _quantity(line['quantity'])
    account = await db.inventory_accounts.find_one(
        {'stock_key': stock_id, 'location_id': DEFAULT_LOCATION_ID}, {'_id': 0}, session=session)
    if not account:
        fail(409, 'INSUFFICIENT_AVAILABLE_STOCK', 'Stock is not available.')
    on_hand, reserved = account.get('on_hand'), account.get('reserved')
    if type(on_hand) is not int or type(reserved) is not int or not 0 <= reserved <= on_hand:
        fail(409, 'STOCK_REVIEW_REQUIRED', 'The inventory balance requires review.')
    if action == 'reserve':
        if on_hand - reserved < quantity:
            fail(409, 'INSUFFICIENT_AVAILABLE_STOCK', 'There is not enough unreserved stock.')
        delta, reserved_delta = 0, quantity
    else:
        if reserved < quantity:
            fail(409, 'STOCK_REVIEW_REQUIRED', 'The reserved stock requires review.')
        delta, reserved_delta = (-quantity if action == 'capture' else 0), -quantity
    result = await db.inventory_accounts.update_one(
        {'id': account['id'], 'revision': account['revision']},
        {'$inc': {'on_hand': delta, 'reserved': reserved_delta, 'revision': 1},
         '$set': {'updated_at': now(), 'updated_by': actor['id']}}, session=session)
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Stock changed. Retry the transaction.')
    await db.inventory_movements.insert_one(document(
        stock_key=stock_id, location_id=DEFAULT_LOCATION_ID, product_id=line['product_id'],
        variant_id=line.get('variant_id'), product_name=line.get('title', ''),
        sku=line.get('variant_sku') or line.get('sku', ''),
        quantity_delta=delta, quantity_before=on_hand, quantity_after=on_hand + delta,
        reserved_delta=reserved_delta, reserved_before=reserved, reserved_after=reserved + reserved_delta,
        revision_before=account['revision'], revision_after=account['revision'] + 1,
        reason='Checkout stock ' + action, movement_type='checkout_' + action,
        order_id=order['id'], actor_user_id=actor['id']), session=session)


async def _transition(order, old, new, lines, actor, session):
    query = {'id': order['id'], 'payment_status': order['payment_status']}
    if old is None:
        query['stock_reservation'] = {'$exists': False}
    else:
        query['stock_reservation.state'] = old
    result = await db.checkout_orders.update_one(query, {'$set': {
        'stock_reservation': {'state': new, 'location_id': DEFAULT_LOCATION_ID,
                              'items': lines, 'updated_at': now()} }}, session=session)
    if not result.modified_count:
        fail(409, 'STOCK_RESERVATION_CONFLICT', 'The order stock state changed.')
    await audit(actor, 'shop.stock.' + new, 'checkout_order', order['id'],
                before={'state': old}, after={'state': new, 'items': lines}, session=session)
    return new


async def reserve_checkout_stock(order_id, actor, session):
    order = await _order(order_id, session)
    existing = order.get('stock_reservation')
    if existing is not None:
        if existing.get('state') == 'reserved' and order.get('payment_status') == 'pending':
            return 'reserved'
        fail(409, 'STOCK_RESERVATION_CLOSED', 'This order cannot reserve stock again.')
    if order.get('payment_status') != 'pending' or order.get('status') != 'initiated':
        fail(409, 'ORDER_NOT_RESERVABLE', 'Only a new unpaid order can reserve stock.')
    lines = []
    seen = set()
    for line in order.get('items', []):
        if line.get('product_type') not in PHYSICAL_TYPES:
            continue
        _quantity(line.get('quantity'))
        key = stock_key(line['product_id'], line.get('variant_id'))
        if key in seen:
            fail(409, 'DUPLICATE_STOCK_LINE', 'Duplicate stock configuration in order.')
        seen.add(key)
        if await _lock_product(line, session):
            lines.append({k: line[k] for k in ('product_id', 'variant_id', 'quantity', 'title', 'sku', 'variant_sku') if k in line})
    for line in sorted(lines, key=lambda x: stock_key(x['product_id'], x.get('variant_id'))):
        await _move(order, line, 'reserve', actor, session)
    return await _transition(order, None, 'reserved', lines, actor, session)


async def settle_checkout_stock(order_id, actor, action, session):
    if action not in ('release', 'capture'):
        raise ValueError('Unsupported stock settlement action.')
    order = await _order(order_id, session)
    new = 'captured' if action == 'capture' else 'released'
    if action == 'capture':
        if order.get('payment_status') != 'paid' or order.get('verified_source') != 'provider_api':
            fail(409, 'PAYMENT_NOT_VERIFIED', 'Stock capture requires verified payment.')
    elif order.get('payment_status') not in ('expired', 'cancelled'):
        fail(409, 'ORDER_NOT_RELEASEABLE', 'Stock release requires an authoritative terminal unpaid state.')
    reservation = order.get('stock_reservation') or {}
    if reservation.get('state') == new:
        return new
    if reservation.get('state') != 'reserved' or reservation.get('location_id') != DEFAULT_LOCATION_ID:
        fail(409, 'STOCK_RESERVATION_CONFLICT', 'The order stock state requires review.')
    lines = reservation['items']
    for line in sorted(lines, key=lambda x: stock_key(x['product_id'], x.get('variant_id'))):
        await _move(order, line, action, actor, session)
    return await _transition(order, 'reserved', new, lines, actor, session)
