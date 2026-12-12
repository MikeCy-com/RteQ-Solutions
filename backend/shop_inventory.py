"""Audited Shop stock counts and manual inventory movements.

Inventory adjustments are operational only. This module does not reserve stock
for checkout or create financial/valuation entries.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field, field_validator, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, client, db, digest, document, fail, now, permissions
from shop_policy import action
from shop_suppliers import inventory_supplier_snapshot

router = APIRouter(prefix='/shop/management')
DEFAULT_LOCATION_ID = 'main'


class InventoryLocationCreate(Input):
    code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=120)

    @field_validator('code')
    @classmethod
    def normalize_code(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,29}', value):
            raise ValueError('Use 2–30 lowercase letters, numbers, or hyphens for the location code.')
        return value

    @field_validator('name')
    @classmethod
    def normalize_name(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError('Enter a location name.')
        return value


class InventoryLocationEdit(Input):
    name: str = Field(min_length=2, max_length=120)
    status: Literal['active', 'inactive']
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)


class InventoryTransfer(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=100)
    source_location_id: str = Field(min_length=1, max_length=100)
    destination_location_id: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=1000000)
    source_revision: int = Field(ge=0)
    destination_revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode='after')
    def distinct_locations(self):
        if self.source_location_id == self.destination_location_id:
            raise ValueError('Choose two different inventory locations.')
        return self


class InventoryAdjustment(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=100)
    location_id: str = Field(default=DEFAULT_LOCATION_ID, min_length=1, max_length=100)
    quantity_delta: int = Field(ge=-1000000, le=1000000)
    revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode='after')
    def nonzero_change(self):
        if self.quantity_delta == 0:
            raise ValueError('Stock adjustment must change the quantity.')
        return self


class InventoryReceipt(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=100)
    location_id: str = Field(default=DEFAULT_LOCATION_ID, min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=1000000)
    revision: int = Field(ge=0)
    reference: str | None = Field(default=None, max_length=120)
    reason: str = Field(min_length=5, max_length=500)
    purchase_order_id: str | None = Field(default=None,min_length=1,max_length=100)
    purchase_line_id: str | None = Field(default=None,min_length=1,max_length=100)
    purchase_order_revision: int | None = Field(default=None,ge=1,strict=True)
    supplier_product_id: str | None = Field(default=None, min_length=1, max_length=100)
    supplier_product_revision: int | None = Field(default=None, ge=1, strict=True)
    supplier_revision: int | None = Field(default=None, ge=1, strict=True)

    @model_validator(mode='after')
    def supplier_reference_is_complete(self):
        if any(v is not None for v in (self.purchase_order_id,self.purchase_line_id,self.purchase_order_revision)):
            if not all(v is not None for v in (self.purchase_order_id,self.purchase_line_id,self.purchase_order_revision)) or self.supplier_product_id:
                raise ValueError('Select a complete purchase order line without a separate supplier reference.')
        if self.supplier_product_id:
            if self.supplier_product_revision is None or self.supplier_revision is None:
                raise ValueError('Reload the supplier reference before receiving stock.')
        elif self.supplier_product_revision is not None or self.supplier_revision is not None:
            raise ValueError('Choose a supplier item before specifying its revision.')
        return self

    @field_validator('reference')
    @classmethod
    def normalize_reference(cls, value):
        value = (value or '').strip()
        return value or None

    @field_validator('reason')
    @classmethod
    def normalize_receipt_reason(cls, value):
        value = value.strip()
        if len(value) < 5:
            raise ValueError('Enter a reason for receiving this stock.')
        return value


def stock_key(product_id, variant_id=None):
    return f'{product_id}:variant:{variant_id}' if variant_id else f'{product_id}:base'


def _movement_projection(row, user=None):
    result = {key: value for key, value in row.items() if key not in ('request_key', 'request_hash')}
    if 'shop.suppliers.view' not in permissions(user or {}):
        result.pop('supplier_snapshot', None)
        for key in ('purchase_order_id','purchase_no','purchase_line_id'):
            result.pop(key,None)
    return result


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


def stock_items_pipeline(query=None, location_id=DEFAULT_LOCATION_ID):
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
        {'$lookup': {'from': 'inventory_accounts', 'let': {'stock_key': '$stock_items.stock_key'}, 'pipeline': [
            {'$match': {'$expr': {'$eq': ['$stock_key', '$$stock_key']}}},
            *([{'$match': {'location_id': location_id}}] if location_id else []),
            {'$lookup': {'from': 'inventory_locations', 'localField': 'location_id', 'foreignField': 'id', 'as': 'location'}},
            {'$unwind': {'path': '$location', 'preserveNullAndEmptyArrays': True}},
            {'$group': {'_id': None, 'on_hand': {'$sum': '$on_hand'}, 'reserved': {'$sum': '$reserved'},
                        'revision': {'$max': '$revision'}, 'location_name': {'$first': '$location.name'}}},
        ], 'as': 'stock_account'}},
        {'$set': {
            'stock_items.on_hand': {'$ifNull': [{'$arrayElemAt': ['$stock_account.on_hand', 0]}, 0]},
            'stock_items.reserved': {'$ifNull': [{'$arrayElemAt': ['$stock_account.reserved', 0]}, 0]},
            'stock_items.revision': {'$ifNull': [{'$arrayElemAt': ['$stock_account.revision', 0]}, 0]},
        }},
        {'$set': {
            'stock_items.location_id': location_id or 'all',
            'stock_items.location_name': 'All locations' if not location_id else {'$ifNull': [{'$arrayElemAt': ['$stock_account.location_name', 0]}, 'Unknown location']},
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
    async for row in db.products.aggregate([*stock_items_pipeline(location_id=None), {'$group': {'_id': '$status', 'count': {'$sum': 1}}}]):
        if row.get('_id') in counts:
            counts[row['_id']] = row.get('count', 0)
    return {'tracked_items': sum(counts.values()), **counts}


def inventory_location_view(row):
    return {key: row.get(key) for key in ('id', 'code', 'name', 'status', 'is_default', 'revision', 'created_at', 'updated_at')}


@router.get('/inventory/locations', response_model=list[Result])
async def inventory_locations(user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    rows = await db.inventory_locations.find({}, {'_id': 0}).sort([('is_default', -1), ('name', 1), ('id', 1)]).limit(200).to_list(200)
    return [inventory_location_view(row) for row in rows]


@router.post('/inventory/locations', response_model=Result)
async def create_inventory_location(body: InventoryLocationCreate, user=Depends(current_user)):
    await action(user, 'shop.inventory.adjust')
    row = document(code=body.code, name=body.name, status='active', is_default=False, revision=1,
                   created_by=user['id'], updated_by=user['id'])
    try:
        await db.inventory_locations.insert_one(row.copy())
    except DuplicateKeyError:
        fail(409, 'INVENTORY_LOCATION_CODE_EXISTS', 'An inventory location already uses that code.')
    await audit(user, 'shop.inventory_location_created', 'inventory_location', row['id'],
                after={'code': row['code'], 'name': row['name'], 'status': row['status']})
    return inventory_location_view(row)


@router.patch('/inventory/locations/{location_id}', response_model=Result)
async def edit_inventory_location(location_id: str, body: InventoryLocationEdit, user=Depends(current_user)):
    await action(user, 'shop.inventory.adjust')
    old = await db.inventory_locations.find_one({'id': location_id}, {'_id': 0})
    if not old:
        fail(404, 'INVENTORY_LOCATION_NOT_FOUND', 'Inventory location not found.')
    if old.get('is_default') and body.status != 'active':
        fail(409, 'DEFAULT_LOCATION_REQUIRED', 'The default inventory location cannot be deactivated.')
    if old['status'] == 'active' and body.status == 'inactive':
        stock = await db.inventory_accounts.find_one({'location_id': location_id, '$or': [
            {'on_hand': {'$gt': 0}}, {'reserved': {'$gt': 0}},
        ]}, {'_id': 0, 'id': 1})
        if stock:
            fail(409, 'LOCATION_STOCK_REMAINS', 'Move or reconcile all stock at this location before deactivating it.')
        terminal = await db.pos_terminals.find_one({'inventory_location_id': location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
        if terminal:
            fail(409, 'LOCATION_HAS_ACTIVE_TERMINALS', 'Move or disable active POS terminals assigned to this location first.')
    name = body.name.strip()
    if len(name) < 2:
        fail(422, 'INVALID_LOCATION_NAME', 'Enter a location name.')
    result = await db.inventory_locations.update_one(
        {'id': location_id, 'revision': body.revision},
        {'$set': {'name': name, 'status': body.status, 'updated_at': now(), 'updated_by': user['id'],
                  'status_reason': body.reason.strip()}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Inventory location changed. Reload before saving.')
    await audit(user, 'shop.inventory_location_updated', 'inventory_location', location_id,
                before={'name': old['name'], 'status': old['status'], 'revision': body.revision},
                after={'name': name, 'status': body.status, 'reason': body.reason.strip()})
    return inventory_location_view(await db.inventory_locations.find_one({'id': location_id}, {'_id': 0}))


@router.get('/inventory/balances', response_model=list[Result])
async def inventory_balances(product_id: str = Query(..., min_length=1, max_length=100),
                             variant_id: str | None = Query(None, min_length=1, max_length=100),
                             user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    product = await db.products.find_one({'id': product_id}, {'_id': 0, 'id': 1, 'stock_tracking': 1, 'variants': 1})
    if not product:
        fail(404, 'PRODUCT_NOT_FOUND', 'Product not found.')
    variant = None
    if variant_id:
        variant = next((row for row in product.get('variants', []) if row.get('id') == variant_id), None)
        if not variant:
            fail(404, 'VARIANT_NOT_FOUND', 'Product variant not found.')
    tracked = bool(variant.get('stock_tracking')) if variant else bool(product.get('stock_tracking'))
    if not tracked:
        fail(409, 'STOCK_TRACKING_DISABLED', 'Enable stock tracking for this product or variant first.')
    locations = await db.inventory_locations.find({'status': 'active'}, {'_id': 0, 'id': 1, 'code': 1, 'name': 1, 'is_default': 1}).sort([('is_default', -1), ('name', 1)]).limit(200).to_list(200)
    accounts = await db.inventory_accounts.find(
        {'stock_key': stock_key(product_id, variant_id), 'location_id': {'$in': [row['id'] for row in locations]}},
        {'_id': 0, 'location_id': 1, 'on_hand': 1, 'reserved': 1, 'revision': 1},
    ).to_list(len(locations)) if locations else []
    indexed = {row['location_id']: row for row in accounts}
    return [{**location, 'on_hand': int(indexed.get(location['id'], {}).get('on_hand', 0)),
             'reserved': int(indexed.get(location['id'], {}).get('reserved', 0)),
             'available': int(indexed.get(location['id'], {}).get('on_hand', 0)) - int(indexed.get(location['id'], {}).get('reserved', 0)),
             'revision': int(indexed.get(location['id'], {}).get('revision', 0))} for location in locations]


async def add_restock_estimates(items, location_id):
    """Measure gross outbound sale units for this page only. Never place orders."""
    if not items:
        return
    end = datetime.now(timezone.utc)
    pipeline = [
        {'$match': {'stock_key': {'$in': [item['stock_key'] for item in items]},
                    'location_id': location_id, 'movement_type': {'$in': ['checkout_capture', 'pos_sale']},
                    'created_at': {'$gte': (end - timedelta(days=30)).isoformat(), '$lt': end.isoformat()},
                    'quantity_delta': {'$lt': 0}}},
        {'$group': {'_id': '$stock_key', 'units': {'$sum': {'$multiply': [-1, '$quantity_delta']}}}},
    ]
    volumes = await db.inventory_movements.aggregate(pipeline).to_list(len(items))
    sold = {row['_id']: row['units'] for row in volumes}
    for item in items:
        units = sold.get(item['stock_key'], 0)
        # Round two weeks' demand up, and clear the configured low stock warning.
        target = max(item['threshold'] + 1, (units * 14 + 29) // 30)
        item['sold_30d'] = units
        item['restock_units'] = max(0, target - item['available'])


@router.get('/inventory', response_model=Result)
async def inventory(q: str = '', status: Literal['', 'in_stock', 'low_stock', 'out_of_stock', 'restock'] = '',
                    location_id: str = Query(DEFAULT_LOCATION_ID, min_length=1, max_length=100),
                    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    location = await db.inventory_locations.find_one({'id': location_id}, {'_id': 0, 'id': 1, 'name': 1, 'status': 1})
    if not location:
        fail(404, 'INVENTORY_LOCATION_NOT_FOUND', 'Inventory location not found.')
    pipeline = stock_items_pipeline(_tracked_product_query(q), location_id)
    sort = {'name': 1, 'stock_key': 1}
    if status == 'restock':
        pipeline.append({'$match': {'status': {'$in': ['low_stock', 'out_of_stock']}}})
        sort = {'available': 1, **sort}
    elif status:
        pipeline.append({'$match': {'status': status}})
    pipeline.append({'$facet': {
        'items': [{'$sort': sort}, {'$skip': (page - 1) * page_size}, {'$limit': page_size}],
        'total_items': [{'$count': 'count'}],
        'total_products': [{'$group': {'_id': '$product_id'}}, {'$count': 'count'}],
    }})
    result = (await db.products.aggregate(pipeline, allowDiskUse=True).to_list(1))[0]
    if status == 'restock':
        await add_restock_estimates(result['items'], location_id)
    total_items = result['total_items'][0]['count'] if result['total_items'] else 0
    total_products = result['total_products'][0]['count'] if result['total_products'] else 0
    return {'items': result['items'], 'total_items': total_items, 'total_products': total_products,
            'page': page, 'page_size': page_size, 'status': status,
            'location': location}


@router.get('/inventory/movements', response_model=list[Result])
async def inventory_movements(product_id: str, variant_id: str | None = None,
                              location_id: str = Query(DEFAULT_LOCATION_ID, min_length=1, max_length=100),
                              limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.inventory.view')
    query = {'stock_key': stock_key(product_id, variant_id), 'location_id': location_id}
    rows = await db.inventory_movements.find(query, {'_id': 0, 'request_key': 0, 'request_hash': 0}).sort('created_at', -1).limit(limit).to_list(limit)
    return [_movement_projection(row, user) for row in rows]


@router.get('/inventory/supplier-options', response_model=Result)
async def inventory_supplier_options(product_id: str = Query(..., min_length=1, max_length=100),
                                     variant_id: str | None = Query(None, min_length=1, max_length=100),
                                     q: str = Query('', max_length=100), page: int = Query(1, ge=1, le=10000),
                                     page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.inventory.adjust')
    await action(user, 'shop.suppliers.view')
    pipeline = [
        {'$match': {'product_id': product_id, 'variant_key': variant_id or '', 'status': 'active'}},
        {'$project': {'_id': 0, 'id': 1, 'supplier_id': 1, 'supplier_sku': 1, 'revision': 1}},
        {'$lookup': {'from': 'organizations', 'let': {'supplier_id': '$supplier_id'}, 'pipeline': [
            {'$match': {'$expr': {'$eq': ['$id', '$$supplier_id']}, 'supplier_profile.status': 'active',
                        'status': {'$nin': ['archived', 'inactive']}}},
            {'$project': {'_id': 0, 'name': 1, 'supplier_profile.code': 1, 'supplier_profile.revision': 1}},
        ], 'as': 'company'}},
        {'$unwind': '$company'},
        {'$project': {'_id': 0, 'id': 1, 'supplier_id': 1, 'supplier_sku': 1,
            'supplier_product_revision': '$revision', 'supplier_revision': '$company.supplier_profile.revision',
            'company_name': '$company.name', 'supplier_code': '$company.supplier_profile.code'}},
    ]
    if q.strip():
        term = {'$regex': re.escape(q.strip()), '$options': 'i'}
        pipeline.append({'$match': {'$or': [{field: term} for field in ('company_name', 'supplier_code', 'supplier_sku')]}})
    pipeline.append({'$facet': {'items': [{'$sort': {'company_name': 1, 'id': 1}},
        {'$skip': (page - 1) * page_size}, {'$limit': page_size}], 'count': [{'$count': 'total'}]}})
    result = (await db.shop_supplier_products.aggregate(pipeline).to_list(1))[0]
    return {'items': result['items'], 'total': result['count'][0]['total'] if result['count'] else 0,
        'page': page, 'page_size': page_size}


@router.post('/inventory/transfers', response_model=Result)
async def transfer_inventory(body: InventoryTransfer, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    await action(user, 'shop.inventory.adjust')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')
    request_key = digest(user['id'] + ':shop-inventory-transfer:' + key)
    request_hash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    existing = await db.inventory_transfers.find_one({'request_key': request_key}, {'_id': 0})
    if existing:
        if existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock transfer.')
        return {field: value for field, value in existing.items() if field not in ('request_key', 'request_hash')}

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

    locations = await db.inventory_locations.find(
        {'id': {'$in': [body.source_location_id, body.destination_location_id]}, 'status': 'active'},
        {'_id': 0, 'id': 1, 'name': 1},
    ).to_list(2)
    location_names = {row['id']: row.get('name', '') for row in locations}
    if set(location_names) != {body.source_location_id, body.destination_location_id}:
        fail(409, 'INVENTORY_LOCATION_INACTIVE', 'Both source and destination locations must be active.')

    stock_id = stock_key(body.product_id, body.variant_id)
    label = product.get('title', {}).get('en') or product.get('title', {}).get('el') or product['id']
    sku = product.get('sku', '')
    if variant:
        label = f"{label} · {variant.get('name', {}).get('en') or variant.get('name', {}).get('el') or variant.get('sku', '')}"
        sku = variant.get('sku', sku)

    async def commit(session):
        replay = await db.inventory_transfers.find_one({'request_key': request_key}, {'_id': 0}, session=session)
        if replay:
            if replay.get('request_hash') != request_hash:
                fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock transfer.')
            return {field: value for field, value in replay.items() if field not in ('request_key', 'request_hash')}
        current_locations = await db.inventory_locations.find(
            {'id': {'$in': [body.source_location_id, body.destination_location_id]}, 'status': 'active'},
            {'_id': 0, 'id': 1, 'name': 1}, session=session,
        ).to_list(2)
        current_names = {row['id']: row.get('name', '') for row in current_locations}
        if set(current_names) != {body.source_location_id, body.destination_location_id}:
            fail(409, 'INVENTORY_LOCATION_INACTIVE', 'Both source and destination locations must remain active.')
        current_product = await db.products.find_one({'id': body.product_id},
            {'_id': 0, 'id': 1, 'revision': 1, 'product_type': 1, 'stock_tracking': 1, 'variants': 1}, session=session)
        if not current_product or current_product.get('product_type') not in ('physical', 'accessory'):
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before transferring stock.')
        if body.variant_id:
            current_variant = next((item for item in current_product.get('variants', []) if item.get('id') == body.variant_id), None)
            if not current_variant or not current_variant.get('stock_tracking'):
                fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before transferring stock.')
        elif not current_product.get('stock_tracking'):
            fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before transferring stock.')

        source = await db.inventory_accounts.find_one(
            {'stock_key': stock_id, 'location_id': body.source_location_id}, {'_id': 0}, session=session)
        destination = await db.inventory_accounts.find_one(
            {'stock_key': stock_id, 'location_id': body.destination_location_id}, {'_id': 0}, session=session)
        source_revision = int(source.get('revision', 0)) if source else 0
        destination_revision = int(destination.get('revision', 0)) if destination else 0
        if source_revision != body.source_revision or destination_revision != body.destination_revision:
            fail(409, 'VERSION_CONFLICT', 'Stock changed at one of these locations. Reload before transferring.')
        source_before = int(source.get('on_hand', 0)) if source else 0
        source_reserved = int(source.get('reserved', 0)) if source else 0
        if source_before - source_reserved < body.quantity:
            fail(422, 'INSUFFICIENT_AVAILABLE_STOCK', 'The source location does not have enough unreserved stock.')
        destination_before = int(destination.get('on_hand', 0)) if destination else 0
        source_after = source_before - body.quantity
        destination_after = destination_before + body.quantity

        product_lock = await db.products.update_one({'id': body.product_id, 'revision': current_product.get('revision')},
            {'$inc': {'inventory_revision': 1}}, session=session)
        if not product_lock.modified_count:
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before transferring stock.')

        source_update = await db.inventory_accounts.update_one(
            {'stock_key': stock_id, 'location_id': body.source_location_id, 'revision': source_revision},
            {'$set': {'on_hand': source_after, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}},
            session=session,
        ) if source else None
        if source and not source_update.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Source stock changed. Reload before transferring.')
        if not source:
            fail(422, 'INSUFFICIENT_AVAILABLE_STOCK', 'The source location has no recorded stock to transfer.')
        if destination:
            destination_update = await db.inventory_accounts.update_one(
                {'stock_key': stock_id, 'location_id': body.destination_location_id, 'revision': destination_revision},
                {'$set': {'on_hand': destination_after, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}},
                session=session,
            )
            if not destination_update.modified_count:
                fail(409, 'VERSION_CONFLICT', 'Destination stock changed. Reload before transferring.')
            destination_revision_after = destination_revision + 1
        else:
            await db.inventory_accounts.insert_one(document(
                stock_key=stock_id, location_id=body.destination_location_id, product_id=body.product_id,
                variant_id=body.variant_id, on_hand=destination_after, reserved=0, revision=1, updated_by=user['id']), session=session)
            destination_revision_after = 1

        stamp = now()
        transfer = document(stock_key=stock_id, product_id=body.product_id, variant_id=body.variant_id,
            product_name=label, sku=sku, quantity=body.quantity,
            source_location_id=body.source_location_id, source_location_name=current_names[body.source_location_id],
            destination_location_id=body.destination_location_id, destination_location_name=current_names[body.destination_location_id],
            source_before=source_before, source_after=source_after, destination_before=destination_before,
            destination_after=destination_after, source_revision_before=source_revision,
            source_revision_after=source_revision + 1, destination_revision_before=destination_revision,
            destination_revision_after=destination_revision_after, reason=body.reason.strip(), actor_user_id=user['id'],
            created_at=stamp, updated_at=stamp, request_key=request_key, request_hash=request_hash)
        await db.inventory_transfers.insert_one(transfer.copy(), session=session)
        source_movement = document(stock_key=stock_id, location_id=body.source_location_id, product_id=body.product_id,
            variant_id=body.variant_id, product_name=label, sku=sku, quantity_delta=-body.quantity,
            quantity_before=source_before, quantity_after=source_after, revision_before=source_revision,
            revision_after=source_revision + 1, reason=body.reason.strip(), actor_user_id=user['id'],
            transfer_id=transfer['id'], transfer_side='source', transfer_location_id=body.destination_location_id,
            transfer_location_name=current_names[body.destination_location_id],
            request_key=digest(request_key + ':source'), request_hash=request_hash)
        destination_movement = document(stock_key=stock_id, location_id=body.destination_location_id, product_id=body.product_id,
            variant_id=body.variant_id, product_name=label, sku=sku, quantity_delta=body.quantity,
            quantity_before=destination_before, quantity_after=destination_after, revision_before=destination_revision,
            revision_after=destination_revision_after, reason=body.reason.strip(), actor_user_id=user['id'],
            transfer_id=transfer['id'], transfer_side='destination', transfer_location_id=body.source_location_id,
            transfer_location_name=current_names[body.source_location_id],
            request_key=digest(request_key + ':destination'), request_hash=request_hash)
        await db.inventory_movements.insert_one(source_movement, session=session)
        await db.inventory_movements.insert_one(destination_movement, session=session)
        await audit(user, 'shop.inventory.transferred', 'inventory_transfer', transfer['id'],
            before={'source_location_id': body.source_location_id, 'source_on_hand': source_before,
                    'destination_location_id': body.destination_location_id, 'destination_on_hand': destination_before},
            after={'quantity': body.quantity, 'source_on_hand': source_after,
                   'destination_on_hand': destination_after, 'reason': body.reason.strip()}, session=session)
        return {field: value for field, value in transfer.items() if field not in ('request_key', 'request_hash')}

    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Inventory transfers require a transaction-capable database.')
    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError:
        replay = await db.inventory_transfers.find_one({'request_key': request_key}, {'_id': 0})
        if replay and replay.get('request_hash') == request_hash:
            return {field: value for field, value in replay.items() if field not in ('request_key', 'request_hash')}
        fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload both locations before transferring.')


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

    location = await db.inventory_locations.find_one({'id': body.location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not location:
        fail(409, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location.')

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

        account = await db.inventory_accounts.find_one({'stock_key': stock_id, 'location_id': body.location_id}, {'_id': 0}, session=session)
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
            result = await db.inventory_accounts.update_one({'stock_key': stock_id, 'location_id': body.location_id, 'revision': body.revision},
                {'$set': {'on_hand': after, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}}, session=session)
            if not result.modified_count:
                fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before adjusting it.')
            revision_after = body.revision + 1
        else:
            account_row = document(stock_key=stock_id, location_id=body.location_id, product_id=body.product_id, variant_id=body.variant_id,
                                   on_hand=after, reserved=0, revision=1, updated_by=user['id'])
            await db.inventory_accounts.insert_one(account_row, session=session)
            revision_after = 1

        movement = document(stock_key=stock_id, location_id=body.location_id, product_id=body.product_id, variant_id=body.variant_id,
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


@router.post('/inventory/receipts', response_model=Result)
async def receive_inventory(body: InventoryReceipt, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    """Record an audited, idempotent inbound stock receipt without financial posting."""
    await action(user, 'shop.inventory.adjust')
    if body.supplier_product_id:
        await action(user, 'shop.suppliers.view')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')

    request_key = digest(user['id'] + ':shop-inventory-receipt:' + key)
    # Preserve the hash of historical manual-receipt requests, which did not
    # contain the newly added optional supplier fields.
    exclude={'supplier_product_id','supplier_product_revision','supplier_revision'} if body.supplier_product_id is None else set()
    if body.purchase_order_id is None:exclude.update({'purchase_order_id','purchase_line_id','purchase_order_revision'})
    payload=body.model_dump(exclude=exclude)
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    existing = await db.inventory_receipts.find_one({'request_key': request_key}, {'_id': 0})
    if existing:
        if existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock receipt.')
        return _movement_projection(existing, user)

    product = await db.products.find_one({'id': body.product_id},
        {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'product_type': 1, 'stock_tracking': 1, 'variants': 1})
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

    location = await db.inventory_locations.find_one({'id': body.location_id, 'status': 'active'},
        {'_id': 0, 'id': 1, 'name': 1})
    if not location:
        fail(409, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location.')

    stock_id = stock_key(body.product_id, body.variant_id)
    async def commit(session):
        replay = await db.inventory_receipts.find_one({'request_key': request_key}, {'_id': 0}, session=session)
        if replay:
            if replay.get('request_hash') != request_hash:
                fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for a different stock receipt.')
            return _movement_projection(replay, user)

        supplier = None
        if body.purchase_order_id:
            from shop_purchase_orders import receive_purchase_line
            supplier=await receive_purchase_line(body,user,session)
        elif body.supplier_product_id:
            supplier = await inventory_supplier_snapshot(body.supplier_product_id, body.product_id, body.variant_id,
                body.supplier_product_revision, body.supplier_revision, session)

        current_location = await db.inventory_locations.find_one(
            {'id': body.location_id, 'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1}, session=session)
        if not current_location:
            fail(409, 'INVENTORY_LOCATION_INACTIVE', 'The inventory location must remain active while receiving stock.')
        current_product = await db.products.find_one({'id': body.product_id},
            {'_id': 0, 'id': 1, 'revision': 1, 'title': 1, 'sku': 1, 'product_type': 1, 'stock_tracking': 1, 'variants': 1}, session=session)
        if not current_product or current_product.get('product_type') not in ('physical', 'accessory'):
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before receiving stock.')
        if body.variant_id:
            current_variant = next((item for item in current_product.get('variants', []) if item.get('id') == body.variant_id), None)
            if not current_variant or not current_variant.get('stock_tracking'):
                fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before receiving stock.')
        elif not current_product.get('stock_tracking'):
            fail(409, 'PRODUCT_CHANGED', 'Stock tracking changed. Reload inventory before receiving stock.')

        label = current_product.get('title', {}).get('en') or current_product.get('title', {}).get('el') or current_product['id']
        sku = current_product.get('sku', '')
        if body.variant_id:
            label = f"{label} · {current_variant.get('name', {}).get('en') or current_variant.get('name', {}).get('el') or current_variant.get('sku', '')}"
            sku = current_variant.get('sku', sku)

        account = await db.inventory_accounts.find_one(
            {'stock_key': stock_id, 'location_id': body.location_id}, {'_id': 0}, session=session)
        current_revision = int(account.get('revision', 0)) if account else 0
        if current_revision != body.revision:
            fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before receiving stock.')
        before = int(account.get('on_hand', 0)) if account else 0
        after = before + body.quantity

        product_lock = await db.products.update_one({'id': body.product_id, 'revision': current_product.get('revision')},
            {'$inc': {'inventory_revision': 1}}, session=session)
        if not product_lock.modified_count:
            fail(409, 'PRODUCT_CHANGED', 'Product changed. Reload inventory before receiving stock.')

        if account:
            result = await db.inventory_accounts.update_one(
                {'stock_key': stock_id, 'location_id': body.location_id, 'revision': body.revision},
                {'$set': {'on_hand': after, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}},
                session=session)
            if not result.modified_count:
                fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before receiving stock.')
            revision_after = body.revision + 1
        else:
            await db.inventory_accounts.insert_one(document(
                stock_key=stock_id, location_id=body.location_id, product_id=body.product_id,
                variant_id=body.variant_id, on_hand=after, reserved=0, revision=1, updated_by=user['id']), session=session)
            revision_after = 1

        stamp = now()
        receipt = document(stock_key=stock_id, product_id=body.product_id, variant_id=body.variant_id,
            product_name=label, sku=sku, location_id=body.location_id, location_name=current_location.get('name', ''),
            quantity=body.quantity, quantity_before=before, quantity_after=after,
            revision_before=current_revision, revision_after=revision_after,
            reference=body.reference, reason=body.reason, actor_user_id=user['id'],
            received_at=stamp, created_at=stamp, updated_at=stamp,
            request_key=request_key, request_hash=request_hash)
        movement = document(stock_key=stock_id, location_id=body.location_id, product_id=body.product_id,
            variant_id=body.variant_id, product_name=label, sku=sku, movement_type='receipt',
            quantity_delta=body.quantity, quantity_before=before, quantity_after=after,
            revision_before=current_revision, revision_after=revision_after, reason=body.reason,
            receipt_id=receipt['id'], receipt_reference=body.reference, actor_user_id=user['id'],
            request_key=digest(request_key + ':movement'), request_hash=request_hash)
        if supplier:
            purchase_reference={k:supplier[k] for k in ('purchase_order_id','purchase_no','purchase_line_id') if k in supplier}
            snapshot={k:v for k,v in supplier.items() if k not in purchase_reference}
            receipt['supplier_snapshot'] = snapshot
            movement['supplier_snapshot'] = snapshot
            receipt.update(purchase_reference)
            movement.update(purchase_reference)
        await db.inventory_receipts.insert_one(receipt.copy(), session=session)
        await db.inventory_movements.insert_one(movement, session=session)
        await audit(user, 'shop.inventory.received', 'inventory_receipt', receipt['id'],
            before={'on_hand': before, 'revision': current_revision},
            after={'on_hand': after, 'quantity': body.quantity, 'location_id': body.location_id,
                   'reference': body.reference, 'reason': body.reason, 'supplier_linked': supplier is not None}, session=session)
        return _movement_projection(receipt, user)

    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Stock receiving requires a transaction-capable database.')
    try:
        async with await client.start_session() as session:
            return await session.with_transaction(commit)
    except DuplicateKeyError:
        replay = await db.inventory_receipts.find_one({'request_key': request_key}, {'_id': 0})
        if replay and replay.get('request_hash') == request_hash:
            return _movement_projection(replay, user)
        fail(409, 'VERSION_CONFLICT', 'Stock changed. Reload the inventory count before receiving stock.')
