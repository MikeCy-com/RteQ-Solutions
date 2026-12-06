"""Customer returns, staff inspection, and transaction-backed restocking."""
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, client, db, document, fail, now, permissions, staff
from shop_policy import action, order_record, order_scope
from business_notification_events import emit_business_notice
from shop_refund_reconciliation import ReturnRefundAllocation, allocate_return_refund
from shop_refund_execution import RefundCreate, RefundApproval, RefundExecute, RefundVerify, create_refund, approve_refund, execute_refund, verify_refund, prepare_refund_credit
from core import rate_limit

router = APIRouter(prefix='/shop')

ACTIVE_STATES = {'requested', 'approved', 'received', 'inspected'}


def _line_key(product_id, variant_id=None):
    return (product_id, variant_id or '')


def remaining_returnable_quantities(order, previous_requests):
    """Return quantity remaining for each immutable order product/variant line."""
    remaining = {}
    for item in order.get('items', []):
        key = _line_key(item.get('product_id'), item.get('variant_id'))
        if not key[0]:
            continue
        remaining[key] = remaining.get(key, 0) + max(0, int(item.get('quantity') or 0))
    for request in previous_requests:
        if request.get('status') == 'declined':
            continue
        for item in request.get('items', []):
            key = _line_key(item.get('product_id'), item.get('variant_id'))
            if key in remaining:
                reserved_quantity = item.get('received_quantity') if request.get('status') == 'closed' else item.get('requested_quantity')
                remaining[key] = max(0, remaining[key] - int(reserved_quantity or 0))
    return remaining


def customer_return_projection(row):
    return {
        key: row.get(key) for key in ('id', 'return_no', 'order_id', 'order_no', 'currency', 'reason', 'status', 'decision_reason', 'created_at', 'updated_at')
    } | {
        'items': [{key: item.get(key) for key in ('product_id', 'variant_id', 'title', 'sku', 'requested_quantity', 'received_quantity', 'inspection_outcome')}
                  for item in row.get('items', [])],
        'status_history': [{key: event.get(key) for key in ('status', 'occurred_at', 'reason')} for event in row.get('status_history', [])],
    }


def customer_sales_order_projection(row):
    """Expose only the accepted package and customer-safe status fields."""
    return {
        'id': row['id'], 'order_no': row['id'], 'created_at': row.get('accepted_at') or row.get('created_at'),
        'items': [{key: line.get(source) for key, source in (
            ('title', 'title'), ('quantity', 'quantity'),
            ('unit_price_minor', 'unit_price_minor'), ('line_total_minor', 'subtotal_minor'),
        ) if line.get(source) is not None} for line in row.get('lines', [])],
        'currency': row.get('currency', 'EUR'), 'payment_status': row.get('payment_status', 'not_requested'),
        'fulfilment_status': row.get('fulfillment_status', 'blocked_pending_tax_review'),
        'status': row.get('status', 'pending_tax_review'), 'tax_status': row.get('tax_status', 'pending_review'),
        'is_sales_order': True, 'sales_order_option_title': row.get('source_quote_option_title'),
        'subtotal_minor': row.get('subtotal_minor', 0), 'discount_minor': row.get('discount_minor', 0),
        'tax_minor': None, 'shipping_minor': None, 'total_minor': None,
        'net_subtotal_minor': row.get('net_subtotal_minor', 0), 'return_request_eligible': False,
    }


def staff_return_projection(row, user):
    allowed = ('id', 'return_no', 'order_id', 'order_no', 'customer_id', 'customer_name', 'dealer_org_id',
               'currency', 'reason', 'status', 'decision_reason', 'created_at', 'updated_at', 'revision',
               'items', 'status_history', 'closed_without_refund_reason')
    result = {key: row.get(key) for key in allowed}
    result['refund_linked'] = bool(row.get('refund_event_id') or row.get('refund_allocation'))
    if 'shop.refunds.view' in permissions(user):
        result['provider_event_amount_refunded_minor'] = row.get('provider_event_amount_refunded_minor')
        result['refund_event_id'] = row.get('refund_event_id')
        allocation=row.get('refund_allocation') or {}
        result['refund_allocated_minor']=allocation.get('amount_minor')
        result['refund_verified_source']=allocation.get('verified_source')
    return result


def require_customer_portal(user):
    if staff(user):
        fail(403, 'CUSTOMER_PORTAL_REQUIRED', 'Use the staff Shop workspace for order review.')


class ReturnLine(Input):
    product_id: str = Field(min_length=1, max_length=128)
    variant_id: str | None = Field(default=None, max_length=128)
    quantity: int = Field(ge=1, le=20)


class ReturnRequest(Input):
    order_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=5, max_length=2000)
    items: list[ReturnLine] = Field(min_length=1, max_length=30)


class ReturnDecision(Input):
    revision: int = Field(ge=1)
    decision: Literal['approve', 'decline']
    reason: str = Field(min_length=5, max_length=1000)


class ReceivedLine(Input):
    product_id: str = Field(min_length=1, max_length=128)
    variant_id: str | None = Field(default=None, max_length=128)
    quantity: int = Field(ge=0, le=20)
    condition_note: str = Field(default='', max_length=500)


class ReturnReceived(Input):
    revision: int = Field(ge=1)
    items: list[ReceivedLine] = Field(min_length=1, max_length=30)
    reason: str = Field(min_length=5, max_length=1000)


class InspectionLine(Input):
    product_id: str = Field(min_length=1, max_length=128)
    variant_id: str | None = Field(default=None, max_length=128)
    outcome: str = Field(min_length=2, max_length=500)
    restocking_decision: Literal['not_received', 'restock', 'do_not_restock', 'quarantine']


class ReturnInspection(Input):
    revision: int = Field(ge=1)
    items: list[InspectionLine] = Field(min_length=1, max_length=30)
    reason: str = Field(min_length=5, max_length=1000)


class RefundEventLink(Input):
    revision: int = Field(ge=1)
    provider_event_id: str = Field(min_length=1, max_length=200)


class CloseReturn(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=1000)


async def _return_record(return_id, user, manage=False):
    if manage:
        await action(user, 'shop.returns.manage')
        row = await db.shop_return_requests.find_one({'id': return_id}, {'_id': 0})
    else:
        row = await db.shop_return_requests.find_one({'id': return_id}, {'_id': 0, 'internal_notes': 0})
        if row:
            scope = await order_scope(user, 'shop.orders.view')
            order = await db.checkout_orders.find_one({'$and': [scope, {'id': row['order_id']}]}, {'_id': 0, 'id': 1})
            if not order:
                row = None
    if not row:
        fail(404, 'NOT_FOUND', 'Return request not found.')
    return row


@router.get('/customer/orders', response_model=list[Result])
async def customer_shop_orders(user=Depends(current_user)):
    require_customer_portal(user)
    scope = await order_scope(user, 'shop.orders.view')
    rows = await db.checkout_orders.find(scope, {'_id': 0}).sort([('created_at', -1), ('id', -1)]).limit(200).to_list(200)
    from shop_policy import order_projection
    customer_rows = [{**order_projection(row, user), 'is_sales_order': False,
        'return_request_eligible': row.get('verified_source') == 'provider_api'
            and row.get('payment_status') in ('paid', 'partially_refunded') and bool(row.get('items'))}
        for row in rows]
    sales_rows = []
    # Direct sales must use the same authorized IDs as online orders.
    customer_ids = scope.get('customer_id', {}).get('$in', [])
    if customer_ids and 'dealer' not in user.get('roles', []):
        sales_orders = await db.sales_orders.find({'customer_id': {'$in': customer_ids}}, {'_id': 0}).sort(
            [('created_at', -1), ('id', -1)]).limit(200).to_list(200)
        sales_rows = [customer_sales_order_projection(row) for row in sales_orders]
    combined = customer_rows + sales_rows
    combined.sort(key=lambda row: (str(row.get('created_at') or ''), row.get('id', '')), reverse=True)
    return combined[:200]


@router.get('/customer/returns', response_model=list[Result])
async def customer_return_requests(user=Depends(current_user)):
    require_customer_portal(user)
    scope = await order_scope(user, 'shop.orders.view')
    order_ids = await db.checkout_orders.distinct('id', scope)
    query = {'order_id': {'$in': order_ids}}
    rows = await db.shop_return_requests.find(query, {'_id': 0}).sort([('created_at', -1), ('id', -1)]).limit(200).to_list(200)
    return [customer_return_projection(row) for row in rows]


@router.post('/customer/returns', response_model=Result)
async def create_return_request(body: ReturnRequest, user=Depends(current_user), idempotency_key: str = Header(..., alias='Idempotency-Key')):
    require_customer_portal(user)
    if len(idempotency_key) < 8 or len(idempotency_key) > 120:
        fail(422, 'INVALID_IDEMPOTENCY_KEY', 'Invalid return request identifier.')
    order = await order_record(user, body.order_id, 'shop.returns.create')
    if order.get('verified_source') != 'provider_api' or order.get('payment_status') not in ('paid', 'partially_refunded'):
        fail(409, 'RETURN_NOT_ELIGIBLE', 'Only a provider-verified paid order can be submitted for return review.')
    if not order.get('items'):
        fail(409, 'RETURN_NOT_ELIGIBLE', 'This order has no returnable line items.')
    if len({_line_key(line.product_id, line.variant_id) for line in body.items}) != len(body.items):
        fail(422, 'DUPLICATE_RETURN_LINE', 'Each product configuration may appear only once in a return request.')
    request_hash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    customer_id = order.get('buyer_customer_id') or order.get('customer_id')
    previous = await db.shop_return_requests.find_one({'customer_id': customer_id, 'idempotency_key': idempotency_key}, {'_id': 0})
    if previous:
        if previous.get('request_hash') != request_hash:
            fail(409, 'IDEMPOTENCY_CONFLICT', 'This request identifier belongs to a different return request.')
        return customer_return_projection(previous)
    previous_requests = await db.shop_return_requests.find({'order_id': order['id'], 'status': {'$in': list(ACTIVE_STATES) + ['closed']}}, {'_id': 0, 'status': 1, 'items': 1}).to_list(500)
    remaining = remaining_returnable_quantities(order, previous_requests)
    snapshots = []
    order_items = {_line_key(item.get('product_id'), item.get('variant_id')): item for item in order['items']}
    for line in body.items:
        key = _line_key(line.product_id, line.variant_id)
        source = order_items.get(key)
        if not source or line.quantity > remaining.get(key, 0):
            fail(409, 'RETURN_QUANTITY_UNAVAILABLE', 'Requested quantity exceeds the unreturned quantity on this order.')
        snapshots.append({
            'product_id': source['product_id'], 'variant_id': source.get('variant_id'),
            'title': source.get('title') or source.get('name') or '', 'sku': source.get('variant_sku') or source.get('sku') or '',
            'product_type': source.get('product_type'),
            'requested_quantity': line.quantity, 'received_quantity': 0, 'condition_note': '',
            'inspection_outcome': '', 'restocking_decision': 'pending',
        })
    created_at = now()
    row = document(order_id=order['id'], order_no=order.get('order_no'), customer_id=customer_id,
        buyer_customer_id=order.get('buyer_customer_id') or customer_id, dealer_org_id=order.get('dealer_org_id'),
        customer_name=order.get('customer_name',''), provider=order.get('provider'), payment_intent=order.get('payment_intent'),
        currency=order.get('currency','EUR'), items=snapshots, reason=body.reason.strip(), status='requested',
        active_order_id=order['id'], revision=1, idempotency_key=idempotency_key, request_hash=request_hash,
        status_history=[{'status':'requested','actor_user_id':user['id'],'occurred_at':created_at,'reason':body.reason.strip()}],
        created_at=created_at, updated_at=created_at)
    row['return_no'] = 'RET-' + row['id'][:12].upper()
    try:
        await db.shop_return_requests.insert_one(row.copy())
    except DuplicateKeyError:
        previous = await db.shop_return_requests.find_one({'customer_id': customer_id, 'idempotency_key': idempotency_key}, {'_id': 0})
        if previous:
            if previous.get('request_hash') == request_hash:
                return customer_return_projection(previous)
            fail(409, 'IDEMPOTENCY_CONFLICT', 'This request identifier belongs to a different return request.')
        fail(409, 'RETURN_ALREADY_OPEN', 'An active return request already exists for this order.')
    await audit(user, 'shop.return_requested', 'shop_return_request', row['id'], after={'order_id': order['id'], 'line_count': len(snapshots)})
    await emit_business_notice('shop.return_requested',customer_id,row['id'])
    return customer_return_projection(row)


@router.get('/management/returns', response_model=list[Result])
async def return_queue(status: Literal['', 'requested', 'approved', 'declined', 'received', 'inspected', 'closed'] = '', limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.returns.view')
    query = {'status': status} if status else {}
    rows = await db.shop_return_requests.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', -1)]).limit(limit).to_list(limit)
    return [staff_return_projection(row, user) for row in rows]


@router.get('/management/returns/{return_id}', response_model=Result)
async def return_detail(return_id: str, user=Depends(current_user)):
    await action(user, 'shop.returns.view')
    row = await db.shop_return_requests.find_one({'id': return_id}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Return request not found.')
    return staff_return_projection(row, user)


def _checked_items(row, supplied, field, maximum_field):
    indexed = {_line_key(item['product_id'], item.get('variant_id')): item for item in row.get('items', [])}
    if len({_line_key(item.product_id, item.variant_id) for item in supplied}) != len(supplied):
        fail(422, 'DUPLICATE_RETURN_LINE', 'Each returned product configuration may appear only once.')
    if set(_line_key(item.product_id, item.variant_id) for item in supplied) != set(indexed):
        fail(422, 'RETURN_LINES_MISMATCH', 'Review every requested line item.')
    if field == 'quantity':
        for item in supplied:
            key = _line_key(item.product_id, item.variant_id)
            if getattr(item, field) > indexed[key][maximum_field]:
                fail(422, 'RETURN_QUANTITY_INVALID', 'A received quantity exceeds the amount requested.')
    elif field == 'restocking_decision':
        for item in supplied:
            key = _line_key(item.product_id, item.variant_id)
            was_received = int(indexed[key].get('received_quantity') or 0) > 0
            if was_received == (item.restocking_decision == 'not_received'):
                fail(422, 'RETURN_INSPECTION_RECEIPT_MISMATCH', 'Restocking decisions must match the recorded received quantity.')


def _restock_plan(item, product):
    if item.get('restocking_decision') != 'restock':
        return None
    quantity = int(item.get('received_quantity') or 0)
    if quantity < 1:
        fail(409, 'RETURN_RESTOCK_NOT_RECEIVED', 'Only physically received quantities can be restocked.')
    if item.get('product_type') not in ('physical', 'accessory') or not product or product.get('product_type') not in ('physical', 'accessory'):
        fail(409, 'RETURN_STOCK_UNAVAILABLE', 'Only an order-snapshotted physical product or accessory can be restocked.')
    variant_id = item.get('variant_id')
    if variant_id:
        variant = next((row for row in product.get('variants', []) if row.get('id') == variant_id), None)
        if not variant or not variant.get('stock_tracking'):
            fail(409, 'RETURN_STOCK_UNAVAILABLE', 'Enable stock tracking for the returned product variant before restocking it.')
        sku = variant.get('sku') or product.get('sku', '')
        variant_name = variant.get('name') or {}
        name = variant_name.get('en') or variant_name.get('el') or sku
    else:
        if not product.get('stock_tracking'):
            fail(409, 'RETURN_STOCK_UNAVAILABLE', 'Enable stock tracking for the returned product before restocking it.')
        sku = product.get('sku', '')
        name = ''
    title = product.get('title') or {}
    product_name = title.get('en') or title.get('el') or product.get('id', '')
    if name:
        product_name = f'{product_name} · {name}'
    stock_key = f"{product['id']}:variant:{variant_id}" if variant_id else f"{product['id']}:base"
    return {'stock_key': stock_key, 'product_id': product['id'], 'variant_id': variant_id,
        'quantity': quantity, 'product_name': product_name, 'sku': sku}


def _restock_request_key(return_id, stock_id):
    return hashlib.sha256(f'shop-return-restock:{return_id}:{stock_id}'.encode()).hexdigest()


async def _inspect_return_with_restock(return_id, body, items, user):
    await action(user, 'shop.inventory.adjust')
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Return restocking requires a transaction-capable database.')
    stamp = now()

    async def commit(session):
        current = await db.shop_return_requests.find_one({'id': return_id, 'status': 'received', 'revision': body.revision},
            {'_id': 0}, session=session)
        if not current:
            fail(409, 'VERSION_CONFLICT', 'The return request changed. Reload before inspecting it.')
        current_items = {_line_key(item['product_id'], item.get('variant_id')): item for item in current.get('items', [])}
        updated_items = []
        for item in items:
            key = _line_key(item['product_id'], item.get('variant_id'))
            saved = dict(item)
            if saved.get('restocking_decision') == 'restock':
                source = current_items.get(key)
                if not source or int(source.get('received_quantity') or 0) != int(saved.get('received_quantity') or 0):
                    fail(409, 'RETURN_LINES_CHANGED', 'The received quantities changed. Reload the return before inspection.')
                product = await db.products.find_one({'id': saved['product_id']},
                    {'_id': 0, 'id': 1, 'revision': 1, 'title': 1, 'sku': 1, 'product_type': 1,
                        'stock_tracking': 1, 'variants': 1}, session=session)
                plan = _restock_plan(saved, product)
                request_key = _restock_request_key(return_id, plan['stock_key'])
                request_payload = {'return_id': return_id, 'stock_key': plan['stock_key'], 'quantity': plan['quantity']}
                request_hash = hashlib.sha256(json.dumps(request_payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                replay = await db.inventory_movements.find_one({'request_key': request_key}, {'_id': 0}, session=session)
                if replay:
                    if replay.get('request_hash') != request_hash or replay.get('return_request_id') != return_id:
                        fail(409, 'RETURN_STOCK_CONFLICT', 'A stock movement already exists for this returned item.')
                    saved['restock_movement_id'] = replay['id']
                    updated_items.append(saved)
                    continue
                product_lock = await db.products.update_one({'id': plan['product_id'], 'revision': product.get('revision')},
                    {'$inc': {'inventory_revision': 1}}, session=session)
                if not product_lock.modified_count:
                    fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload the return before restocking it.')
                account = await db.inventory_accounts.find_one({'stock_key': plan['stock_key'], 'location_id': 'main'}, {'_id': 0}, session=session)
                current_revision = int(account.get('revision', 0)) if account else 0
                before = int(account.get('on_hand', 0)) if account else 0
                after = before + plan['quantity']
                if account:
                    result = await db.inventory_accounts.update_one({'stock_key': plan['stock_key'], 'location_id': 'main', 'revision': current_revision},
                        {'$set': {'on_hand': after, 'updated_at': stamp, 'updated_by': user['id']}, '$inc': {'revision': 1}}, session=session)
                    if not result.modified_count:
                        fail(409, 'VERSION_CONFLICT', 'Inventory changed. Reload before recording the return.')
                    revision_after = current_revision + 1
                else:
                    await db.inventory_accounts.insert_one(document(stock_key=plan['stock_key'], location_id='main', product_id=plan['product_id'],
                        variant_id=plan['variant_id'], on_hand=after, reserved=0, revision=1, updated_by=user['id']), session=session)
                    revision_after = 1
                movement = document(stock_key=plan['stock_key'], location_id='main', product_id=plan['product_id'], variant_id=plan['variant_id'],
                    product_name=plan['product_name'], sku=plan['sku'], quantity_delta=plan['quantity'], quantity_before=before,
                    quantity_after=after, revision_before=current_revision, revision_after=revision_after,
                    reason=f"Return restock {current.get('return_no', return_id)}: {body.reason.strip()}"[:500],
                    actor_user_id=user['id'], return_request_id=return_id, return_no=current.get('return_no'),
                    return_received_quantity=int((source or {}).get('received_quantity') or plan['quantity']),
                    request_key=request_key, request_hash=request_hash)
                await db.inventory_movements.insert_one(movement, session=session)
                await audit(user, 'shop.inventory.return_restocked', 'inventory', plan['stock_key'],
                    before={'on_hand': before, 'revision': current_revision},
                    after={'on_hand': after, 'quantity_delta': plan['quantity'], 'return_id': return_id}, session=session)
                saved['restock_movement_id'] = movement['id']
            updated_items.append(saved)
        status_event = {'status': 'inspected', 'actor_user_id': user['id'], 'actor_name': user.get('name', ''),
            'occurred_at': stamp, 'reason': body.reason.strip()}
        result = await db.shop_return_requests.update_one(
            {'id': return_id, 'status': 'received', 'revision': body.revision},
            {'$set': {'status': 'inspected', 'items': updated_items, 'inspected_by': user['id'], 'updated_at': stamp},
                '$inc': {'revision': 1}, '$push': {'status_history': status_event}}, session=session)
        if not result.modified_count:
            fail(409, 'VERSION_CONFLICT', 'The return request changed. Reload before inspecting it.')
        await audit(user, 'shop.return_inspected', 'shop_return_request', return_id,
            before={'status': current['status']}, after={'status': 'inspected', 'reason': body.reason.strip()}, session=session)
        return await db.shop_return_requests.find_one({'id': return_id}, {'_id': 0}, session=session)

    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError:
        saved = await db.shop_return_requests.find_one({'id': return_id, 'status': 'inspected'}, {'_id': 0})
        if saved:
            return saved
        fail(409, 'VERSION_CONFLICT', 'The return request changed. Reload before inspecting it.')


async def _update_staff_return(return_id, user, body, expected_status, set_values, audit_action, reason):
    await action(user, 'shop.returns.manage')
    row = await _return_record(return_id, user, manage=True)
    if row.get('status') != expected_status:
        fail(409, 'INVALID_RETURN_STATE', 'This return request is no longer in the expected state.')
    revision = row.get('revision', 1)
    if revision != body.revision:
        fail(409, 'VERSION_CONFLICT', 'The return request changed. Reload before reviewing it.')
    stamp = now()
    updates = {**set_values, 'updated_at': stamp}
    update = {'$set': updates, '$inc': {'revision': 1}, '$push': {'status_history': {
        'status': set_values.get('status', expected_status), 'actor_user_id': user['id'], 'actor_name': user.get('name',''),
        'occurred_at': stamp, 'reason': reason.strip(),
    }}}
    if set_values.get('status') in ('declined', 'closed'):
        update['$unset'] = {'active_order_id': ''}
    result = await db.shop_return_requests.update_one({'id': return_id, 'status': expected_status, 'revision': revision}, update)
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'The return request changed. Reload before reviewing it.')
    await audit(user, audit_action, 'shop_return_request', return_id, before={'status': row['status']}, after={'status': set_values.get('status', expected_status), 'reason': reason.strip()})
    return await db.shop_return_requests.find_one({'id': return_id}, {'_id': 0})


@router.post('/management/returns/{return_id}/decision', response_model=Result)
async def decide_return(return_id: str, body: ReturnDecision, user=Depends(current_user)):
    status = 'approved' if body.decision == 'approve' else 'declined'
    row = await _update_staff_return(return_id, user, body, 'requested', {'status': status, 'decision_reason': body.reason.strip(), 'decided_by': user['id']}, 'shop.return_decided', body.reason)
    return staff_return_projection(row, user)


@router.post('/management/returns/{return_id}/received', response_model=Result)
async def record_return_received(return_id: str, body: ReturnReceived, user=Depends(current_user)):
    row = await _return_record(return_id, user, manage=True)
    _checked_items(row, body.items, 'quantity', 'requested_quantity')
    received = {_line_key(item.product_id, item.variant_id): item for item in body.items}
    items = [{**item, 'received_quantity': received[_line_key(item['product_id'], item.get('variant_id'))].quantity,
        'condition_note': received[_line_key(item['product_id'], item.get('variant_id'))].condition_note} for item in row['items']]
    row = await _update_staff_return(return_id, user, body, 'approved', {'status': 'received', 'items': items, 'received_by': user['id']}, 'shop.return_received', body.reason)
    return staff_return_projection(row, user)


@router.post('/management/returns/{return_id}/inspection', response_model=Result)
async def inspect_return(return_id: str, body: ReturnInspection, user=Depends(current_user)):
    row = await _return_record(return_id, user, manage=True)
    _checked_items(row, body.items, 'restocking_decision', 'restocking_decision')
    decisions = {_line_key(item.product_id, item.variant_id): item for item in body.items}
    items = [{**item, 'inspection_outcome': decisions[_line_key(item['product_id'], item.get('variant_id'))].outcome,
        'restocking_decision': decisions[_line_key(item['product_id'], item.get('variant_id'))].restocking_decision} for item in row['items']]
    if not any(item.get('received_quantity', 0) > 0 for item in items):
        fail(409, 'RETURN_NOT_RECEIVED', 'Record at least one received item before inspection.')
    if any(item.get('restocking_decision') == 'restock' for item in items):
        row = await _inspect_return_with_restock(return_id, body, items, user)
        return staff_return_projection(row, user)
    row = await _update_staff_return(return_id, user, body, 'received', {'status': 'inspected', 'items': items, 'inspected_by': user['id']}, 'shop.return_inspected', body.reason)
    return staff_return_projection(row, user)


@router.get('/management/returns/{return_id}/refund-events', response_model=list[Result])
async def eligible_refund_events(return_id: str, user=Depends(current_user)):
    await action(user, 'shop.returns.manage')
    row = await _return_record(return_id, user, manage=True)
    if row.get('status') != 'inspected':
        fail(409, 'INVALID_RETURN_STATE', 'Inspect the received return before linking a refund.')
    order = await db.checkout_orders.find_one({'id': row['order_id']}, {'_id': 0, 'payment_intent': 1, 'refunded_minor': 1})
    if not order or not order.get('payment_intent') or not order.get('refunded_minor'):
        return []
    linked = await db.shop_return_requests.distinct('refund_event_id', {'refund_event_id': {'$type': 'string'}})
    rows = await db.payment_events.find({
        'provider': 'stripe', 'event_type': 'charge.refunded', 'processed': True,
        'event_data.payment_intent': order['payment_intent'],
    }, {'_id': 0, 'event_id': 1, 'event_data': 1, 'processed_at': 1}).sort([('processed_at', -1), ('event_id', 1)]).limit(100).to_list(100)
    can_view_amount = 'shop.refunds.view' in permissions(user)
    return [{'event_id': event['event_id'], **({'amount_refunded_minor': event.get('event_data', {}).get('amount_refunded')} if can_view_amount else {}),
             'processed_at': event.get('processed_at'), 'already_linked': event['event_id'] in linked and event['event_id'] != row.get('refund_event_id')}
            for event in rows]


@router.post('/management/returns/{return_id}/refund-link', response_model=Result)
async def link_provider_refund(return_id: str, body: RefundEventLink, user=Depends(current_user)):
    await action(user, 'shop.returns.manage')
    # A signed cumulative charge webhook is not a uniquely allocatable refund.
    fail(409, 'REFUND_ALLOCATION_REQUIRED', 'Allocate an amount from the verified provider refund balance instead.')


@router.get('/management/returns/{return_id}/refund-balance', response_model=Result)
async def return_refund_balance(return_id: str, user=Depends(current_user)):
    await action(user, 'shop.refunds.view')
    row=await _return_record(return_id,user)
    scope=await order_scope(user,'shop.refunds.view')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':row['order_id']}]},{'_id':0,
        'livemode':1,'verified_source':1,'refund_verified_source':1,'refunded_minor':1,
        'return_refund_allocated_minor':1,'currency':1})
    if not order:
        fail(404,'NOT_FOUND','Return request not found.')
    verified=(order.get('livemode') is True and order.get('verified_source')=='provider_api'
        and order.get('refund_verified_source') in ('stripe_charge_api','revolut_merchant_api'))
    total=order.get('refunded_minor',0) if verified else 0
    allocated=order.get('return_refund_allocated_minor',0)
    return {'verified':verified,'refunded_minor':total,'allocated_minor':allocated,
        'available_minor':max(0,total-allocated),'currency':order.get('currency','EUR').upper()}


@router.post('/management/returns/{return_id}/refund-allocation', response_model=Result)
async def allocate_verified_return_refund(return_id: str, body: ReturnRefundAllocation, user=Depends(current_user)):
    await action(user,'shop.returns.manage')
    scope=await order_scope(user,'shop.refunds.approve')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','A verified MFA session is required.')
    row=await allocate_return_refund(return_id,body,user,scope)
    return staff_return_projection(row,user)


@router.post('/management/returns/{return_id}/close', response_model=Result)
async def close_return_without_refund(return_id: str, body: CloseReturn, user=Depends(current_user)):
    row = await _update_staff_return(return_id, user, body, 'inspected', {
        'status': 'closed', 'closed_by': user['id'], 'closed_without_refund_reason': body.reason.strip(),
    }, 'shop.return_closed_without_refund', body.reason)
    return staff_return_projection(row, user)


async def _refund_command_scope(user, permission):
    scope=await order_scope(user,permission)
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','A verified MFA session is required.')
    await rate_limit('shop-refund-command:'+user['id'],20,60)
    return scope


@router.get('/management/orders/{order_id}/refund-operation',response_model=Result)
async def refund_operation_detail(order_id:str,user=Depends(current_user)):
    order=await order_record(user,order_id,'shop.refunds.view')
    return {'operation':order.get('refund_operation'),'history':order.get('refund_operation_history',[]),
        'remaining_minor':max(0,(order.get('amount_total_minor') or 0)-(order.get('refunded_minor') or 0)),
        'eligible':order.get('livemode') is True and order.get('verified_source')=='provider_api'
                   and order.get('payment_status') in ('paid','partially_refunded'),
        'currency':order.get('currency','EUR').upper()}


@router.post('/management/orders/{order_id}/refund-operation',response_model=Result)
async def request_order_refund(order_id:str,body:RefundCreate,user=Depends(current_user)):
    return await create_refund(order_id,body,user,await _refund_command_scope(user,'shop.refunds.create'))


@router.post('/management/orders/{order_id}/refund-operation/approval',response_model=Result)
async def review_order_refund(order_id:str,body:RefundApproval,user=Depends(current_user)):
    return await approve_refund(order_id,body,user,await _refund_command_scope(user,'shop.refunds.approve'))


@router.post('/management/orders/{order_id}/refund-operation/execute',response_model=Result)
async def execute_order_refund(order_id:str,body:RefundExecute,user=Depends(current_user)):
    return await execute_refund(order_id,body,user,await _refund_command_scope(user,'shop.refunds.approve'))


@router.post('/management/orders/{order_id}/refund-operation/verify',response_model=Result)
async def verify_order_refund(order_id:str,body:RefundVerify,user=Depends(current_user)):
    return await verify_refund(order_id,body,user,await _refund_command_scope(user,'shop.refunds.approve'))


@router.post('/management/orders/{order_id}/refund-operation/credit-note',response_model=Result)
async def prepare_order_refund_credit(order_id:str,body:RefundExecute,user=Depends(current_user)):
    from customer360_policy import authorize
    scope=await _refund_command_scope(user,'shop.refunds.approve')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0,'customer_id':1})
    if not order:
        fail(404,'NOT_FOUND','Order not found.')
    await authorize(user,order['customer_id'],'finance.write')
    return await prepare_refund_credit(order_id,body,user,{'$and':[scope,{'customer_id':order['customer_id']}]})
