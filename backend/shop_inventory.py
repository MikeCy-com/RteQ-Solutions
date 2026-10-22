"""Audited Shop stock counts and manual inventory movements.

Inventory adjustments are operational only. This module does not reserve stock
for checkout or create financial/valuation entries.
"""
import hashlib
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, client, db, digest, document, fail, now
from shop_policy import action

router = APIRouter(prefix='/shop/management')


class InventoryAdjustment(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=100)
    quantity_delta: int = Field(ge=-1000000, le=1000000)
    revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode='after')
    def nonzero_change(self):
        if self.quantity_delta == 0:
            raise ValueError('Stock adjustment must change the quantity.')
        return self


def stock_key(product_id, variant_id=None):
    return f'{product_id}:variant:{variant_id}' if variant_id else f'{product_id}:base'


def _movement_projection(row):
    return {key: value for key, value in row.items() if key not in ('request_key', 'request_hash')}


def _stock_status(available, threshold):
    if available <= 0:
        return 'out_of_stock'
    if available <= threshold:
        return 'low_stock'
    return 'in_stock'


def _tracked_product_query(q=''):
    query = {'$and': [{'product_type': {'$in': ['physical', 'accessory']}},
                      {'$or': [{'stock_tracking': True}, {'variants.stock_tracking': True}]}]}
    if q.strip():
        term = {'$regex': re.escape(q.strip()[:100]), '$options': 'i'}
        query = {'$and': [query, {'$or': [{'title.en': term}, {'title.el': term}, {'sku': term}, {'variants.sku': term}]}]}
    return query


def stock_items_pipeline(query=None):
    product_title = {'$ifNull': ['$title.en', {'$ifNull': ['$title.el', '$id']}]}
    variant_title = {'$ifNull': ['$$variant.name.en', {'$ifNull': ['$$variant.name.el', {'$ifNull': ['$$variant.sku', '']}]}]}
    base_entry = {'product_id': '$id', 'variant_id': None, 'name': product_title,
                  'sku': {'$ifNull': ['$sku', '']}, 'threshold': {'$ifNull': ['$low_stock_threshold', 0]},
                  'stock_key': {'$concat': ['$id', ':base']}}
    variant_entries = {'$map': {
        'input': {'$filter': {'input': {'$ifNull': ['$variants', []]}, 'as': 'variant',
                              'cond': {'$eq': ['$$variant.stock_tracking', True]}}},
        'as': 'variant',
        'in': {'product_id': '$id', 'variant_id': '$$variant.id',
              'name': {'$concat': [product_title, ' · ', variant_title]},
              'sku': {'$ifNull': ['$$variant.sku', {'$ifNull': ['$sku', '']}]},
              'threshold': {'$ifNull': ['$$variant.low_stock_threshold', 0]},
              'stock_key': {'$concat': ['$id', ':variant:', {'$toString': '$$variant.id'}]}},
    }}
    return [
        {'$match': query or _tracked_product_query()},
        {'$project': {'_id': 0, 'stock_items': {'$concatArrays': [
            {'$cond': [{'$eq': ['$stock_tracking', True]}, [base_entry], []]}, variant_entries,
        ]}}},
        {'$unwind': '$stock_items'},
        {'$lookup': {'from': 'inventory_accounts', 'localField': 'stock_items.stock_key',
                     'foreignField': 'stock_key', 'as': 'stock_account'}},
        {'$set': {
            'stock_items.on_hand': {'$ifNull': [{'$arrayElemAt': ['$stock_account.on_hand', 0]}, 0]},
            'stock_items.reserved': {'$ifNull': [{'$arrayElemAt': ['$stock_account.reserved', 0]}, 0]},
            'stock_items.revision': {'$ifNull': [{'$arrayElemAt': ['$stock_account.revision', 0]}, 0]},
        }},
        {'$set': {
            'stock_items.available': {'$subtract': ['$stock_items.on_hand', '$stock_items.reserved']},
            'stock_items.status': {'$switch': {'branches': [
                {'case': {'$lte': [{'$subtract': ['$stock_items.on_hand', '$stock_items.reserved']}, 0]}, 'then': 'out_of_stock'},
                {'case': {'$lte': [{'$subtract': ['$stock_items.on_hand', '$stock_items.reserved']}, '$stock_items.threshold']}, 'then': 'low_stock'},
            ], 'default': 'in_stock'}},
        }},
        {'$replaceRoot': {'newRoot': '$stock_items'}},
    ]


async def inventory_status_counts():
    counts = {'in_stock': 0, 'low_stock': 0, 'out_of_stock': 0}
    async for row in db.products.aggregate([*stock_items_pipeline(), {'$group': {'_id': '$status', 'count': {'$sum': 1}}}]):
        if row.get('_id') in counts:
            counts[row['_id']] = row.get('count', 0)
    return {'tracked_items': sum(counts.values()), **counts}


@router.get('/inventory', response_model=Result)
async def inventory(q: str = '', status: Literal['', 'in_stock', 'low_stock', 'out_of_stock'] = '',
                    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    pipeline = stock_items_pipeline(_tracked_product_query(q))
    if status:
        pipeline.append({'$match': {'status': status}})
    pipeline.append({'$facet': {
        'items': [{'$sort': {'name': 1, 'stock_key': 1}}, {'$skip': (page - 1) * page_size}, {'$limit': page_size}],
        'total_items': [{'$count': 'count'}],
        'total_products': [{'$group': {'_id': '$product_id'}}, {'$count': 'count'}],
    }})
    result = (await db.products.aggregate(pipeline, allowDiskUse=True).to_list(1))[0]
    total_items = result['total_items'][0]['count'] if result['total_items'] else 0
    total_products = result['total_products'][0]['count'] if result['total_products'] else 0
    return {'items': result['items'], 'total_items': total_items, 'total_products': total_products,
            'page': page, 'page_size': page_size, 'status': status}


@router.get('/inventory/movements', response_model=list[Result])
async def inventory_movements(product_id: str, variant_id: str | None = None, limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    query = {'stock_key': stock_key(product_id, variant_id)}
    rows = await db.inventory_movements.find(query, {'_id': 0, 'request_key': 0, 'request_hash': 0}).sort('created_at', -1).limit(limit).to_list(limit)
    return rows


@router.post('/inventory/adjustments', response_model=Result)
async def adjust_inventory(body: InventoryAdjustment, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    await action(user, 'shop.inventory.adjust')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')

    product = await db.products.find_one({'id': body.product_id}, {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'product_type': 1, 'stock_tracking': 1, 'variants': 1})
    if not product:
        fail(404, 'PRODUCT_NOT_FOUND', 'Product not found.')
    if product.get('product_type') not in ('physical', 'accessory'):
        fail(422, 'STOCK_NOT_SUPPORTED', 'Only physical products and accessories can have tracked stock.')
    variant = None
    if body.variant_id:
        variant = next((item for item in product.get('variants', []) if item.get('id') == body.variant_id), None)
        if not variant:
            fail(404, 'VARIANT_NOT_FOUND', 'Product variant not found.')
        tracked = bool(variant.get('stock_tracking'))
    else:
        tracked = bool(product.get('stock_tracking'))
    if not tracked:
        fail(409, 'STOCK_TRACKING_DISABLED', 'Enable stock tracking for this product or variant first.')

    stock_id = stock_key(body.product_id, body.variant_id)
    request_key = digest(user['id'] + ':shop-inventory:' + key)
    payload = body.model_dump()
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    existing = await db.inventory_movements.find_one({'request_key': request_key}, {'_id': 0})
    if existing:
        if existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock adjustment.')
        return _movement_projection(existing)

    label = product.get('title', {}).get('en') or product.get('title', {}).get('el') or product['id']
    sku = product.get('sku', '')
    if variant:
        label = f"{label} · {variant.get('name', {}).get('en') or variant.get('name', {}).get('el') or variant.get('sku', '')}"
        sku = variant.get('sku', sku)

    async def commit(session):
        replay = await db.inventory_movements.find_one({'request_key': request_key}, {'_id': 0}, session=session)
        if replay:
            if replay.get('request_hash') != request_hash:
                fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock adjustment.')
            return _movement_projection(replay)

        current_product = await db.products.find_one({'id': body.product_id},
            {'_id': 0, 'revision': 1, 'product_type': 1, 'stock_tracking': 1, 'variants': 1}, session=session)
        if not current_product or current_product.get('product_type', product.get('product_type')) not in ('physical', 'accessory'):
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before adjusting it.')
        if body.variant_id:
            current_variant = next((item for item in current_product.get('variants', []) if item.get('id') == body.variant_id), None)
            if not current_variant or not current_variant.get('stock_tracking'):
                fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before adjusting it.')
        elif not current_product.get('stock_tracking'):
            fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before adjusting it.')

        account = await db.inventory_accounts.find_one({'stock_key': stock_id}, {'_id': 0}, session=session)
        current_revision = int(account.get('revision', 0)) if account else 0
        if current_revision != body.revision:
            fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before adjusting it.')
        before = int(account.get('on_hand', 0)) if account else 0
        reserved = int(account.get('reserved', 0)) if account else 0
        after = before + body.quantity_delta
        if after < reserved:
            fail(422, 'STOCK_BELOW_RESERVED', 'On-hand stock cannot be lower than reserved stock.')

        product_lock = await db.products.update_one({'id': body.product_id, 'revision': current_product.get('revision')},
            {'$inc': {'inventory_revision': 1}}, session=session)
        if not product_lock.modified_count:
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before adjusting it.')

        if account:
            result = await db.inventory_accounts.update_one({'stock_key': stock_id, 'revision': body.revision},
                {'$set': {'on_hand': after, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}}, session=session)
            if not result.modified_count:
                fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before adjusting it.')
            revision_after = body.revision + 1
        else:
            account_row = document(stock_key=stock_id, product_id=body.product_id, variant_id=body.variant_id,
                                   on_hand=after, reserved=0, revision=1, updated_by=user['id'])
            await db.inventory_accounts.insert_one(account_row, session=session)
            revision_after = 1

        movement = document(stock_key=stock_id, product_id=body.product_id, variant_id=body.variant_id,
                            product_name=label, sku=sku, quantity_delta=body.quantity_delta,
                            quantity_before=before, quantity_after=after, revision_before=current_revision,
                            revision_after=revision_after, reason=body.reason, actor_user_id=user['id'],
                            request_key=request_key, request_hash=request_hash)
        await db.inventory_movements.insert_one(movement, session=session)
        await audit(user, 'shop.inventory.adjusted', 'inventory', stock_id,
                    before={'on_hand': before, 'revision': current_revision},
                    after={'on_hand': after, 'quantity_delta': body.quantity_delta, 'reason': body.reason}, session=session)
        return _movement_projection(movement)

    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Stock adjustments require a transaction-capable database.')
    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError:
        replay = await db.inventory_movements.find_one({'request_key': request_key}, {'_id': 0})
        if replay and replay.get('request_hash') == request_hash:
            return _movement_projection(replay)
        fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before adjusting it.')
