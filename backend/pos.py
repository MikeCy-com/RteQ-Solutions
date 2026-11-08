"""POS terminal, shift and durable draft APIs; checkout remains release-gated."""
import re
import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field, model_validator
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import db, client, Input, Result, document, now, uid, fail, audit, require, staff, permissions
from shop_pricing import resolve_price
from shop_inventory import stock_key, _stock_status
from payment_gateway import gateway

router = APIRouter(prefix='/pos')


class TerminalCreate(Input):
    name: str = Field(min_length=2, max_length=100)
    location_name: str = Field(min_length=2, max_length=120)
    location_country: Literal['CY'] = 'CY'
    timezone: Literal['Europe/Nicosia'] = 'Europe/Nicosia'
    receipt_printer_name: str = Field(default='', max_length=160)
    receipt_width_mm: Literal[58, 80] = 80
    inventory_location_id: str = Field(default='main', min_length=1, max_length=100)


class TerminalStatus(Input):
    status: Literal['active', 'disabled']
    revision: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)
    inventory_location_id: str | None = Field(default=None, min_length=1, max_length=100)


class RevolutTerminalBinding(Input):
    location_id: str = Field(pattern=r'^[0-9a-fA-F-]{36}
    opening_float_minor: int = Field(ge=0, le=10000000000)


class ShiftClose(Input):
    counted_cash_minor: int = Field(ge=0, le=10000000000)
    revision: int = Field(ge=1)
    reason: str = Field(default='', max_length=1000)


class CashMovement(Input):
    direction: Literal['in', 'out']
    amount_minor: int = Field(gt=0, le=10000000000)
    reason: str = Field(min_length=3, max_length=500)


class CartLine(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1, le=10000)


class CartUpdate(Input):
    revision: int = Field(ge=1)
    lines: list[CartLine] = Field(max_length=100)

    @model_validator(mode='after')
    def unique_product_variants(self):
        keys=[(line.product_id,line.variant_id) for line in self.lines]
        if len(keys)!=len(set(keys)):
            raise ValueError('Each product and variant must appear at most once in a sale draft.')
        return self


class Heartbeat(Input):
    app_version: str = Field(min_length=1, max_length=40)


def expected_cash(opening_float_minor, cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0):
    """Cash drawer expectation only; card and other tenders never enter this total."""
    return opening_float_minor + cash_sales_minor + cash_in_minor - cash_out_minor


def normalize_query(value):
    return re.escape(value.strip())[:100]


def normalize_scan_identifier(value):
    return str(value or '').strip().casefold()


def resolve_scan_match(products, query):
    """Return a unique base/variant target, or mark the exact identifier ambiguous."""
    needle = normalize_scan_identifier(query)
    candidates = set()

    def matches(record):
        values = [record.get('sku', ''), record.get('barcode', ''), record.get('manufacturer_part_number', '')]
        values.extend(record.get('barcodes', []) or [])
        return needle and needle in {normalize_scan_identifier(value) for value in values if value}

    for product in products:
        product_id = product.get('id') or product.get('product_id')
        if not product_id:
            continue
        if matches(product):
            candidates.add((product_id, None))
        for variant in product.get('variants', []):
            if variant.get('status', 'active') != 'active':
                continue
            if matches(variant):
                candidates.add((product_id, variant.get('id')))
    if len(candidates) == 1:
        product_id, variant_id = next(iter(candidates))
        return {'product_id': product_id, 'variant_id': variant_id}, False
    return None, len(candidates) > 1


def cash_movement_idempotency_key(user_id, request_key):
    return hashlib.sha256(f'pos.cash:{user_id}:{request_key}'.encode()).hexdigest()


def checkout_blockers(gates):
    return [gate['id'] for gate in gates['gates'] if not gate['ready']]


def terminal_status_blocker(status, has_open_shift):
    if status == 'disabled' and has_open_shift:
        return 'Close the active cashier shift before disabling this terminal.'
    return None


def terminal_report_view(row):
    """Safe terminal status fields for Finance and read-only accountant reports."""
    fields = ('id', 'name', 'location_name', 'location_country', 'timezone', 'status', 'app_version', 'last_seen_at', 'created_at','payment_provider','revolut_terminal_name')
    return {field: row[field] for field in fields if field in row}


async def authorize(user, permission):
    if not staff(user):
        fail(403, 'POS_STAFF_REQUIRED', 'POS is available to authorized RTEQ staff only.')
    await require(user, permission)


async def get_terminal(terminal_id, include_disabled=False):
    query = {'id': terminal_id}
    if not include_disabled:
        query['status'] = 'active'
    row = await db.pos_terminals.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_TERMINAL_NOT_FOUND', 'POS terminal not found or disabled.')
    return row


async def owned_shift(user, shift_id, allow_closed=False):
    query = {'id': shift_id}
    if not allow_closed:
        query['status'] = 'open'
    row = await db.pos_shifts.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Open cashier shift not found.')
    if row.get('cashier_user_id') != user['id']:
        await authorize(user, 'pos.manage')
    return row


async def release_gates():
    approved = set(await db.launch_approvals.distinct('gate', {
        'status': 'approved', 'evidence_reference': {'$type': 'string', '$ne': ''}
    }))
    try:
        hello = await client.admin.command('hello')
    except Exception:
        hello = None
    transaction_db = bool(hello and (hello.get('setName') or hello.get('msg') == 'isdbgrid'))
    gates = [
        {'id': 'cyprus_vat', 'ready': 'pos_cyprus_vat' in approved, 'description': 'Accountant-approved Cyprus VAT cases and effective tax rules'},
        {'id': 'hardware', 'ready': 'pos_hardware' in approved, 'description': 'Selected scanner and printer compatibility tested on the target PC'},
        {'id': 'receipt_archive', 'ready': 'pos_receipt_archive' in approved, 'description': 'Immutable receipt snapshot and durable central archive verified'},
        {'id': 'accounting_reconciliation', 'ready': 'pos_accounting' in approved, 'description': 'Built-in RTEQ Finance posting and POS reconciliation rules approved'},
        {'id': 'database_transactions', 'ready': transaction_db, 'description': 'MongoDB replica set or sharded cluster transaction support'},
        {'id': 'financial_approvals', 'ready': {'wallet_policy', 'tax_policy', 'lawful_catalog'}.issubset(approved), 'description': 'Existing signed finance, tax and lawful catalogue approvals'},
        {'id': 'checkout_implementation', 'ready': False, 'description': 'Central idempotent sale, tender, stock movement and receipt posting implementation'},
    ]
    return {'sales_finalization_enabled': False, 'offline_sales_enabled': False, 'gates': gates}


@router.get('/bootstrap', response_model=Result)
async def bootstrap(terminal_id: str = '', user=Depends(current_user)):
    user_permissions = permissions(user)
    await authorize(user, 'pos.read' if 'pos.read' in user_permissions else 'pos.sell')
    terminal = await get_terminal(terminal_id) if terminal_id else None
    shift = None
    available = []
    if terminal:
        shift = await db.pos_shifts.find_one({'terminal_id': terminal['id'], 'cashier_user_id': user['id'], 'status': 'open'}, {'_id': 0})
    if 'pos.sell' in user_permissions:
        available = await db.pos_terminals.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1, 'location_country': 1, 'timezone': 1, 'receipt_width_mm': 1, 'inventory_location_id': 1}).sort('location_name', 1).limit(100).to_list(100)
    return {
        'country': 'CY', 'timezone': 'Europe/Nicosia', 'currency': 'EUR',
        'terminal': terminal, 'available_terminals': available, 'shift': shift, 'gates': await release_gates(),
        'offline_policy': 'No offline sale finalization. Drafts are stored centrally and require connectivity.',
        'capabilities': {'keyboard_wedge_scanner': True, 'windows_printer_selection': True, 'cash_drawer': False,
            'card_terminal': False,'revolut_terminal_binding': True,
            'revolut_terminal_bound': bool(terminal and terminal.get('revolut_terminal_id'))},
    }


@router.get('/terminals', response_model=list[Result])
async def terminals(user=Depends(current_user)):
    if 'pos.manage' in permissions(user):
        await authorize(user, 'pos.manage')
        return await db.pos_terminals.find({}, {'_id': 0}).sort('created_at', -1).limit(200).to_list(200)
    await authorize(user, 'pos.report.read')
    rows = await db.pos_terminals.find({}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1,
        'location_country': 1, 'timezone': 1, 'status': 1, 'app_version': 1, 'last_seen_at': 1,
        'created_at': 1}).sort('created_at', -1).limit(200).to_list(200)
    return [terminal_report_view(row) for row in rows]



@router.get('/revolut/locations/{location_id}/terminals', response_model=Result)
async def discover_revolut_terminals(location_id: str, user=Depends(current_user)):
    """Merchant-managed device discovery; does not authorize any charge."""
    await authorize(user, 'pos.manage')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to configure card terminals.')
    devices=await gateway('revolut').list_pos_terminals(location_id)
    return {'location_id':location_id, 'provider':'revolut',
            'terminal_type':'Revolut Terminal', 'terminals':devices,
            'payments_enabled':False}

@router.put('/terminals/{terminal_id}/revolut-binding', response_model=Result)
async def bind_revolut_terminal(terminal_id: str, body: RevolutTerminalBinding, user=Depends(current_user)):
    """Bind a Revolut Terminal in Pay at Counter mode to this RTEQ register."""
    await authorize(user, 'pos.manage')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to pair payment terminals.')
    current=await get_terminal(terminal_id)
    if await db.pos_shifts.find_one({'terminal_id':terminal_id,'status':'open'},{'_id':1}):
        fail(409,'POS_SHIFT_OPEN','Close the cashier shift before modifying the payment terminal.')
    location=gateway('revolut').merchant_uuid(body.location_id,'Location')
    provider_terminal=gateway('revolut').merchant_uuid(body.provider_terminal_id,'Terminal')
    devices=await gateway('revolut').list_pos_terminals(location)
    device=next((device for device in devices if device['id']==provider_terminal),None)
    if not device:
        fail(409,'REVOLUT_TERMINAL_NOT_FOUND','Select a terminal belonging to the approved merchant location in Pay at Counter mode.')
    other=await db.pos_terminals.find_one({'id':{'$ne':terminal_id},
        'status':'active','revolut_terminal_id':provider_terminal},{'_id':0,'id':1})
    if other:
        fail(409,'REVOLUT_TERMINAL_ALREADY_BOUND','This card terminal is paired to another RTEQ register.')
    change={'payment_provider':'revolut','revolut_location_id':location,
        'revolut_terminal_id':provider_terminal,
        'revolut_terminal_name':device['name'],'revolut_terminal_online':device['online'],
        'payment_terminal_verified_at':now(),'updated_at':now()}
    result=await db.pos_terminals.update_one(
        {'id':terminal_id,'revision':body.revision,'status':'active'},
        {'$set':change,'$inc':{'revision':1}})
    if not result.modified_count:
        fail(409,'VERSION_CONFLICT','Register settings changed. Reload and retry pairing.')
    await audit(user,'pos.revolut_terminal_bound','pos_terminal',terminal_id,
                before={'provider':current.get('payment_provider')},
                after={'provider':'revolut','location_id':location,'terminal_id':provider_terminal,'reason':body.reason})
    return await get_terminal(terminal_id)

@router.post('/terminals/{terminal_id}/revolut-unbind', response_model=Result)
async def unbind_revolut_terminal(terminal_id: str, body: RevolutTerminalUnbind, user=Depends(current_user)):
    await authorize(user,'pos.manage')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to unpair a payment terminal.')
    old=await get_terminal(terminal_id,include_disabled=True)
    if await db.pos_shifts.find_one({'terminal_id':terminal_id,'status':'open'},{'_id':1}):
        fail(409,'POS_SHIFT_OPEN','Close the cashier shift before changing terminals.')
    result=await db.pos_terminals.update_one({'id':terminal_id,'revision':body.revision},
        {'$unset':{'payment_provider':'','revolut_location_id':'','revolut_terminal_id':'',
                   'revolut_terminal_name':'','revolut_terminal_online':'','payment_terminal_verified_at':''},
         '$inc':{'revision':1},'$set':{'updated_at':now()}})
    if not result.modified_count:
        fail(409,'VERSION_CONFLICT','Register settings changed. Reload and retry.')
    await audit(user,'pos.revolut_terminal_unbound','pos_terminal',terminal_id,
                before={'provider':old.get('payment_provider'),'terminal_id':old.get('revolut_terminal_id')},
                after={'provider':None,'reason':body.reason})
    return await get_terminal(terminal_id,include_disabled=True)

@router.get('/terminals/{terminal_id}/revolut-status', response_model=Result)
async def revolut_binding_status(terminal_id: str, user=Depends(current_user)):
    required='pos.read' if 'pos.read' in permissions(user) else 'pos.sell'
    await authorize(user,required)
    row=await get_terminal(terminal_id)
    loc=row.get('revolut_location_id'); ref=row.get('revolut_terminal_id')
    if not loc or not ref:
        return {'provider':'revolut','bound':False,'connected':False,'payments_enabled':False}
    try:
        devices=await gateway('revolut').list_pos_terminals(loc)
    except Exception:
        return {'provider':'revolut','bound':True,'connected':False,
                'terminal_name':row.get('revolut_terminal_name'),'payments_enabled':False}
    device=next((d for d in devices if d['id']==ref),None)
    return {'provider':'revolut','bound':True,
        'connected':bool(device and device['online']),
        'terminal_name':(device or {}).get('name') or row.get('revolut_terminal_name'),
        'payments_enabled':False}

@router.get('/inventory-locations', response_model=list[Result])
async def pos_inventory_locations(user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    return await db.inventory_locations.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'code': 1, 'is_default': 1}).sort([('is_default', -1), ('name', 1)]).limit(200).to_list(200)


@router.post('/terminals', response_model=Result)
async def register_terminal(body: TerminalCreate, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    inventory_location = await db.inventory_locations.find_one({'id': body.inventory_location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    name = body.name.strip()
    location_name = body.location_name.strip()
    duplicate = await db.pos_terminals.find_one({'name_key': name.casefold(), 'location_name_key': location_name.casefold(), 'status': 'active'}, {'_id': 0, 'id': 1})
    if duplicate:
        fail(409, 'POS_TERMINAL_DUPLICATE', 'An active terminal with that name already exists at this location.')
    row = document(
        name=name, name_key=name.casefold(), location_name=location_name,
        location_name_key=location_name.casefold(), location_country='CY',
        timezone='Europe/Nicosia', receipt_printer_name=body.receipt_printer_name.strip(),
        receipt_width_mm=body.receipt_width_mm, inventory_location_id=body.inventory_location_id, scanner_mode='keyboard_wedge',
        status='active', last_seen_at=None, app_version=None, last_user_id=None,
        created_by=user['id'], revision=1,
    )
    await db.pos_terminals.insert_one(row.copy())
    await audit(user, 'pos.terminal_registered', 'pos_terminal', row['id'], after={'name': name, 'location_country': 'CY'})
    return row


@router.patch('/terminals/{terminal_id}', response_model=Result)
async def change_terminal(terminal_id: str, body: TerminalStatus, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    old = await get_terminal(terminal_id, include_disabled=True)
    open_shift = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 1})
    blocker = terminal_status_blocker(body.status, bool(open_shift))
    if blocker:
        fail(409, 'POS_TERMINAL_SHIFT_OPEN', blocker)
    location_id = body.inventory_location_id or old.get('inventory_location_id', 'main')
    inventory_location = await db.inventory_locations.find_one({'id': location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    if location_id != old.get('inventory_location_id', 'main'):
        if open_shift:
            fail(409, 'POS_TERMINAL_SHIFT_OPEN', 'Close the active cashier shift before changing its inventory location.')
    result = await db.pos_terminals.update_one(
        {'id': terminal_id, 'revision': body.revision},
        {'$set': {'status': body.status, 'inventory_location_id': location_id, 'updated_at': now(), 'updated_by': user['id'], 'status_reason': body.reason}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Terminal changed. Reload before updating it.')
    await audit(user, 'pos.terminal_status_changed', 'pos_terminal', terminal_id, before={'status': old['status'], 'inventory_location_id': old.get('inventory_location_id', 'main')}, after={'status': body.status, 'inventory_location_id': location_id, 'reason': body.reason})
    return await get_terminal(terminal_id, include_disabled=True)


@router.post('/terminals/{terminal_id}/heartbeat', response_model=Result)
async def heartbeat(terminal_id: str, body: Heartbeat, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    await get_terminal(terminal_id)
    timestamp = now()
    await db.pos_terminals.update_one({'id': terminal_id, 'status': 'active'}, {'$set': {
        'last_seen_at': timestamp, 'app_version': body.app_version,
        'last_user_id': user['id'], 'updated_at': timestamp,
    }})
    return {'terminal_id': terminal_id, 'last_seen_at': timestamp, 'app_version': body.app_version}


@router.get('/catalog/search', response_model=Result)
async def catalog_search(q: str = Query(..., min_length=1, max_length=100), limit: int = Query(20, ge=1, le=50), terminal_id: str = Query('', max_length=100), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    inventory_location_id = 'main'
    if terminal_id:
        terminal = await get_terminal(terminal_id)
        inventory_location_id = terminal.get('inventory_location_id', 'main')
    raw = q.strip()
    escaped = normalize_query(raw)
    exact_value = {'$regex': '^' + re.escape(raw) + '$', '$options': 'i'}
    code = normalize_scan_identifier(raw)
    exact_fields = [
        {'barcode_keys': code}, {'barcode': exact_value}, {'barcodes': exact_value}, {'sku': exact_value},
        {'manufacturer_part_number': exact_value},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': exact_value}, {'barcode': exact_value}, {'barcodes': exact_value},
            {'manufacturer_part_number': exact_value},
        ]}}},
    ]
    exact = {'$or': exact_fields}
    prefix = {'$regex': f'^{escaped}', '$options': 'i'}
    pattern = {'$or': [
        {'title.en': {'$regex': escaped, '$options': 'i'}}, {'title.el': {'$regex': escaped, '$options': 'i'}},
        {'publication.title.en': {'$regex': escaped, '$options': 'i'}}, {'publication.title.el': {'$regex': escaped, '$options': 'i'}},
        {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        ]}}},
    ]}
    category_rows = await db.product_categories.find({'status': {'$ne': 'archived'}, '$or': [
        {'slug': {'$regex': escaped, '$options': 'i'}}, {'title.en': {'$regex': escaped, '$options': 'i'}},
        {'title.el': {'$regex': escaped, '$options': 'i'}},
    ]}, {'_id': 0, 'id': 1}).limit(100).to_list(100)
    category_ids = [row['id'] for row in category_rows]
    clauses = [*exact['$or'], *pattern['$or']]
    if category_ids:
        clauses.append({'category_ids': {'$in': category_ids}})
    base_query = {'status': 'published', 'purchase_mode': 'purchase'}
    query = {**base_query, '$or': clauses}
    projection = {'_id': 0, 'id': 1, 'title': 1, 'publication.title': 1, 'sku': 1, 'barcode': 1, 'barcodes': 1,
                 'manufacturer_part_number': 1, 'category_ids': 1, 'variants': 1, 'price_minor': 1, 'currency': 1,
                 'tax_category_id': 1, 'price_includes_tax': 1, 'stock_tracking': 1, 'low_stock_threshold': 1, 'product_type': 1}
    exact_rows = await db.products.find({**base_query, '$or': exact_fields}, projection).limit(1001).to_list(1001)
    scan_match, scan_ambiguous = resolve_scan_match(exact_rows, raw)
    if len(exact_rows) > 1000:
        scan_match, scan_ambiguous = None, True
    broad_rows = await db.products.find(query, projection).limit(limit).to_list(limit)
    rows = list({row['id']: row for row in [*exact_rows[:limit], *broad_rows]}.values())[:limit]
    stock_keys = set()
    for product in rows:
        if product.get('stock_tracking'):
            stock_keys.add(stock_key(product['id']))
        for variant in product.get('variants', []):
            if variant.get('stock_tracking'):
                stock_keys.add(stock_key(product['id'], variant.get('id')))
    stock_rows = await db.inventory_accounts.find({'stock_key': {'$in': list(stock_keys)}, 'location_id': inventory_location_id}, {'_id': 0, 'stock_key': 1, 'on_hand': 1, 'reserved': 1}).to_list(len(stock_keys)) if stock_keys else []
    stock_accounts = {row['stock_key']: row for row in stock_rows}

    def availability(product_id, variant_id, tracked, threshold):
        if not tracked:
            return {'tracked': False, 'status': 'not_tracked'}
        account = stock_accounts.get(stock_key(product_id, variant_id), {})
        available = int(account.get('on_hand', 0)) - int(account.get('reserved', 0))
        return {'tracked': True, 'available': available, 'status': _stock_status(available, int(threshold or 0))}

    items = []
    for product in rows:
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        product_name = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        variants = [v for v in product.get('variants', []) if v.get('status', 'active') == 'active']
        items.append({
            'product_id': product['id'], 'name': product_name, 'sku': product.get('sku', ''),
            'barcode': product.get('barcode', ''), 'barcodes': product.get('barcodes', []),
            'manufacturer_part_number': product.get('manufacturer_part_number', ''), 'price_minor': product.get('price_minor', 0),
            'currency': product.get('currency', 'EUR'), 'tax_category_id': product.get('tax_category_id'),
            'price_includes_tax': product.get('price_includes_tax', False), 'stock_tracking': product.get('stock_tracking', False),
            'availability': availability(product['id'], None, product.get('stock_tracking', False), product.get('low_stock_threshold', 0)),
            'variants': [{'id': v['id'], 'name': v.get('name', {}), 'sku': v.get('sku', ''),
                          'barcode': v.get('barcode', ''), 'barcodes': v.get('barcodes', []),
                          'manufacturer_part_number': v.get('manufacturer_part_number', ''), 'price_minor': v.get('price_minor', 0),
                          'availability': availability(product['id'], v['id'], v.get('stock_tracking', False), v.get('low_stock_threshold', 0))} for v in variants],
            'tax_status': 'pending_review', 'sale_finalization_enabled': False,
        })
    return {'items': items, 'query': raw, 'scan_match': scan_match, 'scan_ambiguous': scan_ambiguous, 'sale_finalization_enabled': False}


@router.get('/shifts', response_model=list[Result])
async def shifts(status: Literal['open', 'closed', 'all'] = 'open', limit: int = Query(100, ge=1, le=500), user=Depends(current_user)):
    await authorize(user, 'pos.read')
    query = {} if status == 'all' else {'status': status}
    if not permissions(user) & {'pos.manage', 'pos.report.read'}:
        query['cashier_user_id'] = user['id']
    return await db.pos_shifts.find(query, {'_id': 0}).sort('opened_at', -1).limit(limit).to_list(limit)


@router.post('/terminals/{terminal_id}/shifts', response_model=Result)
async def open_shift(terminal_id: str, body: ShiftOpen, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    current = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 0})
    if current:
        if current['cashier_user_id'] == user['id']:
            return current
        fail(409, 'POS_SHIFT_ALREADY_OPEN', 'Another cashier has an open shift on this terminal.')
    row = document(
        terminal_id=terminal_id, terminal_name=terminal['name'], location_name=terminal['location_name'],
        location_country='CY', currency='EUR', cashier_user_id=user['id'], cashier_name=user.get('name', ''),
        opened_at=now(), closed_at=None, status='open', opening_float_minor=body.opening_float_minor,
        cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0, expected_cash_minor=None,
        counted_cash_minor=None, variance_minor=None, reason='', revision=1,
    )
    await db.pos_shifts.insert_one(row.copy())
    await audit(user, 'pos.shift_opened', 'pos_shift', row['id'], after={'terminal_id': terminal_id, 'opening_float_minor': body.opening_float_minor})
    return row


@router.post('/shifts/{shift_id}/cash-movements', response_model=Result)
async def cash_movement(shift_id: str, body: CashMovement,
                        idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120),
                        user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    key = cash_movement_idempotency_key(user['id'], idempotency_key)

    async def previous_movement():
        old = await db.pos_cash_movements.find_one({'shift_id': shift_id, 'idempotency_key': key}, {'_id': 0})
        if old and (old.get('direction') != body.direction or old.get('amount_minor') != body.amount_minor or old.get('reason') != body.reason):
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different cash movement.')
        return old

    async def ensure_movement_audit(movement_row):
        action = 'pos.cash_movement_recorded'
        if await db.audit_events.find_one({'action': action, 'entity_id': movement_row['id']}, {'_id': 1}):
            return
        try:
            await audit(user, action, 'pos_cash_movement', movement_row['id'], after={
                'shift_id': shift_id, 'direction': body.direction,
                'amount_minor': body.amount_minor, 'reason': body.reason,
            })
        except DuplicateKeyError:
            pass

    old = await previous_movement()
    if old:
        await ensure_movement_audit(old)
        return old
    row = document(shift_id=shift_id, terminal_id=shift['terminal_id'], cashier_user_id=shift['cashier_user_id'],
        idempotency_key=key,
        direction=body.direction, amount_minor=body.amount_minor, reason=body.reason.strip(), created_by=user['id'])
    try:
        await db.pos_cash_movements.insert_one(row.copy())
    except DuplicateKeyError:
        old = await previous_movement()
        if old:
            await ensure_movement_audit(old)
            return old
        raise
    await ensure_movement_audit(row)
    return row


@router.get('/shifts/{shift_id}/cash-movements', response_model=list[Result])
async def cash_movements(shift_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.read')
    shift = await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0, 'id': 1, 'cashier_user_id': 1})
    if not shift:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    if shift['cashier_user_id'] != user['id'] and not permissions(user) & {'pos.manage', 'pos.report.read'}:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    return await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0}).sort('created_at', 1).limit(10000).to_list(10000)


@router.post('/shifts/{shift_id}/close', response_model=Result)
async def close_shift(shift_id: str, body: ShiftClose, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    pending = await db.pos_carts.find_one({'shift_id': shift_id, 'status': 'draft'}, {'_id': 0, 'id': 1})
    if pending:
        fail(409, 'POS_DRAFTS_REMAIN', 'Resume or abandon this cashier’s open sale drafts before closing the shift.')
    movements = await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0, 'direction': 1, 'amount_minor': 1}).to_list(10000)
    cash_in = sum(r['amount_minor'] for r in movements if r['direction'] == 'in')
    cash_out = sum(r['amount_minor'] for r in movements if r['direction'] == 'out')
    expected = expected_cash(shift['opening_float_minor'], shift.get('cash_sales_minor', 0), cash_in, cash_out)
    variance = body.counted_cash_minor - expected
    reason = body.reason.strip()
    if variance != 0 and len(reason) < 3:
        fail(422, 'POS_VARIANCE_REASON_REQUIRED', 'Add a reason for a cash overage or shortage.')
    result = await db.pos_shifts.update_one({'id': shift_id, 'status': 'open', 'revision': body.revision}, {'$set': {
        'status': 'closed', 'closed_at': now(), 'closed_by': user['id'], 'cash_in_minor': cash_in,
        'cash_out_minor': cash_out, 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor,
        'variance_minor': variance, 'reason': reason, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Shift changed. Reload before closing it.')
    await audit(user, 'pos.shift_closed', 'pos_shift', shift_id, before={'status': 'open'}, after={'status': 'closed', 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor, 'variance_minor': variance, 'reason': reason})
    return await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0})


@router.post('/carts', response_model=Result)
async def create_cart(terminal_id: str, shift_id: str, idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    shift = await owned_shift(user, shift_id)
    if shift['terminal_id'] != terminal_id:
        fail(422, 'POS_SHIFT_TERMINAL_MISMATCH', 'Select a shift opened on this terminal.')
    idem = __import__('hashlib').sha256(f"{user['id']}:{idempotency_key}".encode()).hexdigest()
    old = await db.pos_carts.find_one({'idempotency_key': idem}, {'_id': 0})
    if old:
        if old['terminal_id'] != terminal_id or old['shift_id'] != shift_id:
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different sale draft.')
        return old
    row = document(terminal_id=terminal_id, terminal_name=terminal['name'], shift_id=shift_id,
        cashier_user_id=user['id'], customer_id=None, idempotency_key=idem, status='draft', revision=1,
        lines=[], subtotal_minor=0, discount_minor=0, tax_minor=None, amount_total_minor=None,
        currency='EUR', tax_status='pending_review', sale_finalization_enabled=False,
        blockers=['cyprus_vat_review_required', 'checkout_not_implemented'])
    await db.pos_carts.insert_one(row.copy())
    await audit(user, 'pos.cart_created', 'pos_cart', row['id'], after={'terminal_id': terminal_id, 'shift_id': shift_id})
    return row


async def prepare_cart_lines(body, user):
    lines = []
    for request_line in body.lines:
        product = await db.products.find_one({'id': request_line.product_id, 'status': 'published', 'purchase_mode': 'purchase'}, {'_id': 0})
        if not product:
            fail(422, 'POS_PRODUCT_UNAVAILABLE', 'One or more products are not published and available for purchase.')
        variant = None
        if request_line.variant_id:
            variant = next((v for v in product.get('variants', []) if v.get('id') == request_line.variant_id and v.get('status', 'active') == 'active'), None)
            if not variant:
                fail(422, 'POS_VARIANT_UNAVAILABLE', 'Select an active variant for each product.')
        price = await resolve_price(product, variant, request_line.quantity, None, None)
        if price['unit_price_minor'] <= 0:
            fail(422, 'POS_PRICE_REQUIRED', 'A positive approved retail price is required before adding this product.')
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        title = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        lines.append({
            'id': uid(), 'product_id': product['id'], 'variant_id': (variant or {}).get('id'),
            'name': title, 'sku': (variant or product).get('sku', product.get('sku', '')),
            'barcode': product.get('barcode', ''), 'quantity': request_line.quantity,
            'unit_price_minor': price['unit_price_minor'], 'discount_minor': 0,
            'subtotal_minor': price['unit_price_minor'] * request_line.quantity,
            'price_source': price['price_source'], 'price_rule_id': price.get('rule_id'),
            'currency': price['currency'], 'price_includes_tax': product.get('price_includes_tax', False),
            'tax_category_id': product.get('tax_category_id'), 'tax_status': 'pending_review',
            'stock_tracking': (variant or {}).get('stock_tracking', product.get('stock_tracking', False)),
        })
    currencies = {line['currency'].upper() for line in lines}
    if currencies and currencies != {'EUR'}:
        fail(422, 'POS_UNSUPPORTED_CURRENCY', 'Cyprus POS drafts must use the configured EUR retail currency.')
    return lines


@router.get('/carts/{cart_id}', response_model=Result)
async def get_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    return row


@router.get('/carts', response_model=list[Result])
async def carts(shift_id: str = '', status: Literal['draft', 'abandoned', 'all'] = 'draft', user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    query = {'cashier_user_id': user['id']}
    if shift_id:
        query['shift_id'] = shift_id
    if status != 'all':
        query['status'] = status
    return await db.pos_carts.find(query, {'_id': 0}).sort('updated_at', -1).limit(100).to_list(100)


@router.put('/carts/{cart_id}', response_model=Result)
async def update_cart(cart_id: str, body: CartUpdate, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    await owned_shift(user, old['shift_id'])
    lines = await prepare_cart_lines(body, user)
    subtotal = sum(line['subtotal_minor'] for line in lines)
    blockers = ['cyprus_vat_review_required', 'checkout_not_implemented']
    if any(line['stock_tracking'] for line in lines):
        blockers.append('inventory_reservation_not_implemented')
    result = await db.pos_carts.update_one({'id': cart_id, 'revision': body.revision, 'status': 'draft'}, {'$set': {
        'lines': lines, 'subtotal_minor': subtotal, 'discount_minor': 0,
        'tax_minor': None, 'amount_total_minor': None, 'currency': 'EUR',
        'tax_status': 'pending_review', 'blockers': blockers, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before updating it.')
    await audit(user, 'pos.cart_updated', 'pos_cart', cart_id, before={'revision': old['revision']}, after={'line_count': len(lines), 'subtotal_minor': subtotal})
    return await db.pos_carts.find_one({'id': cart_id}, {'_id': 0})


@router.post('/carts/{cart_id}/abandon', response_model=Result)
async def abandon_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    result = await db.pos_carts.update_one({'id': cart_id, 'status': 'draft', 'revision': old['revision']}, {'$set': {'status': 'abandoned', 'abandoned_at': now(), 'abandoned_by': user['id']}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before abandoning it.')
    await audit(user, 'pos.cart_abandoned', 'pos_cart', cart_id, before={'status': 'draft'}, after={'status': 'abandoned'})
    return {'id': cart_id, 'status': 'abandoned'}


@router.post('/carts/{cart_id}/finalize', response_model=Result)
async def finalize_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    gates = await release_gates()
    blockers = checkout_blockers(gates)
    fail(503, 'POS_RELEASE_GATED', 'POS sales cannot be finalized until Cyprus tax, devices, receipt archive, accounting and secure checkout gates are implemented and approved. ' + ', '.join(blockers))
)
    provider_terminal_id: str = Field(pattern=r'^[0-9a-fA-F-]{36}
    opening_float_minor: int = Field(ge=0, le=10000000000)


class ShiftClose(Input):
    counted_cash_minor: int = Field(ge=0, le=10000000000)
    revision: int = Field(ge=1)
    reason: str = Field(default='', max_length=1000)


class CashMovement(Input):
    direction: Literal['in', 'out']
    amount_minor: int = Field(gt=0, le=10000000000)
    reason: str = Field(min_length=3, max_length=500)


class CartLine(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1, le=10000)


class CartUpdate(Input):
    revision: int = Field(ge=1)
    lines: list[CartLine] = Field(max_length=100)

    @model_validator(mode='after')
    def unique_product_variants(self):
        keys=[(line.product_id,line.variant_id) for line in self.lines]
        if len(keys)!=len(set(keys)):
            raise ValueError('Each product and variant must appear at most once in a sale draft.')
        return self


class Heartbeat(Input):
    app_version: str = Field(min_length=1, max_length=40)


def expected_cash(opening_float_minor, cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0):
    """Cash drawer expectation only; card and other tenders never enter this total."""
    return opening_float_minor + cash_sales_minor + cash_in_minor - cash_out_minor


def normalize_query(value):
    return re.escape(value.strip())[:100]


def normalize_scan_identifier(value):
    return str(value or '').strip().casefold()


def resolve_scan_match(products, query):
    """Return a unique base/variant target, or mark the exact identifier ambiguous."""
    needle = normalize_scan_identifier(query)
    candidates = set()

    def matches(record):
        values = [record.get('sku', ''), record.get('barcode', ''), record.get('manufacturer_part_number', '')]
        values.extend(record.get('barcodes', []) or [])
        return needle and needle in {normalize_scan_identifier(value) for value in values if value}

    for product in products:
        product_id = product.get('id') or product.get('product_id')
        if not product_id:
            continue
        if matches(product):
            candidates.add((product_id, None))
        for variant in product.get('variants', []):
            if variant.get('status', 'active') != 'active':
                continue
            if matches(variant):
                candidates.add((product_id, variant.get('id')))
    if len(candidates) == 1:
        product_id, variant_id = next(iter(candidates))
        return {'product_id': product_id, 'variant_id': variant_id}, False
    return None, len(candidates) > 1


def cash_movement_idempotency_key(user_id, request_key):
    return hashlib.sha256(f'pos.cash:{user_id}:{request_key}'.encode()).hexdigest()


def checkout_blockers(gates):
    return [gate['id'] for gate in gates['gates'] if not gate['ready']]


def terminal_status_blocker(status, has_open_shift):
    if status == 'disabled' and has_open_shift:
        return 'Close the active cashier shift before disabling this terminal.'
    return None


def terminal_report_view(row):
    """Safe terminal status fields for Finance and read-only accountant reports."""
    fields = ('id', 'name', 'location_name', 'location_country', 'timezone', 'status', 'app_version', 'last_seen_at', 'created_at')
    return {field: row[field] for field in fields if field in row}


async def authorize(user, permission):
    if not staff(user):
        fail(403, 'POS_STAFF_REQUIRED', 'POS is available to authorized RTEQ staff only.')
    await require(user, permission)


async def get_terminal(terminal_id, include_disabled=False):
    query = {'id': terminal_id}
    if not include_disabled:
        query['status'] = 'active'
    row = await db.pos_terminals.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_TERMINAL_NOT_FOUND', 'POS terminal not found or disabled.')
    return row


async def owned_shift(user, shift_id, allow_closed=False):
    query = {'id': shift_id}
    if not allow_closed:
        query['status'] = 'open'
    row = await db.pos_shifts.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Open cashier shift not found.')
    if row.get('cashier_user_id') != user['id']:
        await authorize(user, 'pos.manage')
    return row


async def release_gates():
    approved = set(await db.launch_approvals.distinct('gate', {
        'status': 'approved', 'evidence_reference': {'$type': 'string', '$ne': ''}
    }))
    try:
        hello = await client.admin.command('hello')
    except Exception:
        hello = None
    transaction_db = bool(hello and (hello.get('setName') or hello.get('msg') == 'isdbgrid'))
    gates = [
        {'id': 'cyprus_vat', 'ready': 'pos_cyprus_vat' in approved, 'description': 'Accountant-approved Cyprus VAT cases and effective tax rules'},
        {'id': 'hardware', 'ready': 'pos_hardware' in approved, 'description': 'Selected scanner and printer compatibility tested on the target PC'},
        {'id': 'receipt_archive', 'ready': 'pos_receipt_archive' in approved, 'description': 'Immutable receipt snapshot and durable central archive verified'},
        {'id': 'accounting_reconciliation', 'ready': 'pos_accounting' in approved, 'description': 'Built-in RTEQ Finance posting and POS reconciliation rules approved'},
        {'id': 'database_transactions', 'ready': transaction_db, 'description': 'MongoDB replica set or sharded cluster transaction support'},
        {'id': 'financial_approvals', 'ready': {'wallet_policy', 'tax_policy', 'lawful_catalog'}.issubset(approved), 'description': 'Existing signed finance, tax and lawful catalogue approvals'},
        {'id': 'checkout_implementation', 'ready': False, 'description': 'Central idempotent sale, tender, stock movement and receipt posting implementation'},
    ]
    return {'sales_finalization_enabled': False, 'offline_sales_enabled': False, 'gates': gates}


@router.get('/bootstrap', response_model=Result)
async def bootstrap(terminal_id: str = '', user=Depends(current_user)):
    user_permissions = permissions(user)
    await authorize(user, 'pos.read' if 'pos.read' in user_permissions else 'pos.sell')
    terminal = await get_terminal(terminal_id) if terminal_id else None
    shift = None
    available = []
    if terminal:
        shift = await db.pos_shifts.find_one({'terminal_id': terminal['id'], 'cashier_user_id': user['id'], 'status': 'open'}, {'_id': 0})
    if 'pos.sell' in user_permissions:
        available = await db.pos_terminals.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1, 'location_country': 1, 'timezone': 1, 'receipt_width_mm': 1, 'inventory_location_id': 1}).sort('location_name', 1).limit(100).to_list(100)
    return {
        'country': 'CY', 'timezone': 'Europe/Nicosia', 'currency': 'EUR',
        'terminal': terminal, 'available_terminals': available, 'shift': shift, 'gates': await release_gates(),
        'offline_policy': 'No offline sale finalization. Drafts are stored centrally and require connectivity.',
        'capabilities': {'keyboard_wedge_scanner': True, 'windows_printer_selection': True, 'cash_drawer': False, 'card_terminal': False},
    }


@router.get('/terminals', response_model=list[Result])
async def terminals(user=Depends(current_user)):
    if 'pos.manage' in permissions(user):
        await authorize(user, 'pos.manage')
        return await db.pos_terminals.find({}, {'_id': 0}).sort('created_at', -1).limit(200).to_list(200)
    await authorize(user, 'pos.report.read')
    rows = await db.pos_terminals.find({}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1,
        'location_country': 1, 'timezone': 1, 'status': 1, 'app_version': 1, 'last_seen_at': 1,
        'created_at': 1}).sort('created_at', -1).limit(200).to_list(200)
    return [terminal_report_view(row) for row in rows]


@router.get('/inventory-locations', response_model=list[Result])
async def pos_inventory_locations(user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    return await db.inventory_locations.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'code': 1, 'is_default': 1}).sort([('is_default', -1), ('name', 1)]).limit(200).to_list(200)


@router.post('/terminals', response_model=Result)
async def register_terminal(body: TerminalCreate, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    inventory_location = await db.inventory_locations.find_one({'id': body.inventory_location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    name = body.name.strip()
    location_name = body.location_name.strip()
    duplicate = await db.pos_terminals.find_one({'name_key': name.casefold(), 'location_name_key': location_name.casefold(), 'status': 'active'}, {'_id': 0, 'id': 1})
    if duplicate:
        fail(409, 'POS_TERMINAL_DUPLICATE', 'An active terminal with that name already exists at this location.')
    row = document(
        name=name, name_key=name.casefold(), location_name=location_name,
        location_name_key=location_name.casefold(), location_country='CY',
        timezone='Europe/Nicosia', receipt_printer_name=body.receipt_printer_name.strip(),
        receipt_width_mm=body.receipt_width_mm, inventory_location_id=body.inventory_location_id, scanner_mode='keyboard_wedge',
        status='active', last_seen_at=None, app_version=None, last_user_id=None,
        created_by=user['id'], revision=1,
    )
    await db.pos_terminals.insert_one(row.copy())
    await audit(user, 'pos.terminal_registered', 'pos_terminal', row['id'], after={'name': name, 'location_country': 'CY'})
    return row


@router.patch('/terminals/{terminal_id}', response_model=Result)
async def change_terminal(terminal_id: str, body: TerminalStatus, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    old = await get_terminal(terminal_id, include_disabled=True)
    open_shift = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 1})
    blocker = terminal_status_blocker(body.status, bool(open_shift))
    if blocker:
        fail(409, 'POS_TERMINAL_SHIFT_OPEN', blocker)
    location_id = body.inventory_location_id or old.get('inventory_location_id', 'main')
    inventory_location = await db.inventory_locations.find_one({'id': location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    if location_id != old.get('inventory_location_id', 'main'):
        if open_shift:
            fail(409, 'POS_TERMINAL_SHIFT_OPEN', 'Close the active cashier shift before changing its inventory location.')
    result = await db.pos_terminals.update_one(
        {'id': terminal_id, 'revision': body.revision},
        {'$set': {'status': body.status, 'inventory_location_id': location_id, 'updated_at': now(), 'updated_by': user['id'], 'status_reason': body.reason}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Terminal changed. Reload before updating it.')
    await audit(user, 'pos.terminal_status_changed', 'pos_terminal', terminal_id, before={'status': old['status'], 'inventory_location_id': old.get('inventory_location_id', 'main')}, after={'status': body.status, 'inventory_location_id': location_id, 'reason': body.reason})
    return await get_terminal(terminal_id, include_disabled=True)


@router.post('/terminals/{terminal_id}/heartbeat', response_model=Result)
async def heartbeat(terminal_id: str, body: Heartbeat, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    await get_terminal(terminal_id)
    timestamp = now()
    await db.pos_terminals.update_one({'id': terminal_id, 'status': 'active'}, {'$set': {
        'last_seen_at': timestamp, 'app_version': body.app_version,
        'last_user_id': user['id'], 'updated_at': timestamp,
    }})
    return {'terminal_id': terminal_id, 'last_seen_at': timestamp, 'app_version': body.app_version}


@router.get('/catalog/search', response_model=Result)
async def catalog_search(q: str = Query(..., min_length=1, max_length=100), limit: int = Query(20, ge=1, le=50), terminal_id: str = Query('', max_length=100), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    inventory_location_id = 'main'
    if terminal_id:
        terminal = await get_terminal(terminal_id)
        inventory_location_id = terminal.get('inventory_location_id', 'main')
    raw = q.strip()
    escaped = normalize_query(raw)
    exact_value = {'$regex': '^' + re.escape(raw) + '$', '$options': 'i'}
    code = normalize_scan_identifier(raw)
    exact_fields = [
        {'barcode_keys': code}, {'barcode': exact_value}, {'barcodes': exact_value}, {'sku': exact_value},
        {'manufacturer_part_number': exact_value},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': exact_value}, {'barcode': exact_value}, {'barcodes': exact_value},
            {'manufacturer_part_number': exact_value},
        ]}}},
    ]
    exact = {'$or': exact_fields}
    prefix = {'$regex': f'^{escaped}', '$options': 'i'}
    pattern = {'$or': [
        {'title.en': {'$regex': escaped, '$options': 'i'}}, {'title.el': {'$regex': escaped, '$options': 'i'}},
        {'publication.title.en': {'$regex': escaped, '$options': 'i'}}, {'publication.title.el': {'$regex': escaped, '$options': 'i'}},
        {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        ]}}},
    ]}
    category_rows = await db.product_categories.find({'status': {'$ne': 'archived'}, '$or': [
        {'slug': {'$regex': escaped, '$options': 'i'}}, {'title.en': {'$regex': escaped, '$options': 'i'}},
        {'title.el': {'$regex': escaped, '$options': 'i'}},
    ]}, {'_id': 0, 'id': 1}).limit(100).to_list(100)
    category_ids = [row['id'] for row in category_rows]
    clauses = [*exact['$or'], *pattern['$or']]
    if category_ids:
        clauses.append({'category_ids': {'$in': category_ids}})
    base_query = {'status': 'published', 'purchase_mode': 'purchase'}
    query = {**base_query, '$or': clauses}
    projection = {'_id': 0, 'id': 1, 'title': 1, 'publication.title': 1, 'sku': 1, 'barcode': 1, 'barcodes': 1,
                 'manufacturer_part_number': 1, 'category_ids': 1, 'variants': 1, 'price_minor': 1, 'currency': 1,
                 'tax_category_id': 1, 'price_includes_tax': 1, 'stock_tracking': 1, 'low_stock_threshold': 1, 'product_type': 1}
    exact_rows = await db.products.find({**base_query, '$or': exact_fields}, projection).limit(1001).to_list(1001)
    scan_match, scan_ambiguous = resolve_scan_match(exact_rows, raw)
    if len(exact_rows) > 1000:
        scan_match, scan_ambiguous = None, True
    broad_rows = await db.products.find(query, projection).limit(limit).to_list(limit)
    rows = list({row['id']: row for row in [*exact_rows[:limit], *broad_rows]}.values())[:limit]
    stock_keys = set()
    for product in rows:
        if product.get('stock_tracking'):
            stock_keys.add(stock_key(product['id']))
        for variant in product.get('variants', []):
            if variant.get('stock_tracking'):
                stock_keys.add(stock_key(product['id'], variant.get('id')))
    stock_rows = await db.inventory_accounts.find({'stock_key': {'$in': list(stock_keys)}, 'location_id': inventory_location_id}, {'_id': 0, 'stock_key': 1, 'on_hand': 1, 'reserved': 1}).to_list(len(stock_keys)) if stock_keys else []
    stock_accounts = {row['stock_key']: row for row in stock_rows}

    def availability(product_id, variant_id, tracked, threshold):
        if not tracked:
            return {'tracked': False, 'status': 'not_tracked'}
        account = stock_accounts.get(stock_key(product_id, variant_id), {})
        available = int(account.get('on_hand', 0)) - int(account.get('reserved', 0))
        return {'tracked': True, 'available': available, 'status': _stock_status(available, int(threshold or 0))}

    items = []
    for product in rows:
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        product_name = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        variants = [v for v in product.get('variants', []) if v.get('status', 'active') == 'active']
        items.append({
            'product_id': product['id'], 'name': product_name, 'sku': product.get('sku', ''),
            'barcode': product.get('barcode', ''), 'barcodes': product.get('barcodes', []),
            'manufacturer_part_number': product.get('manufacturer_part_number', ''), 'price_minor': product.get('price_minor', 0),
            'currency': product.get('currency', 'EUR'), 'tax_category_id': product.get('tax_category_id'),
            'price_includes_tax': product.get('price_includes_tax', False), 'stock_tracking': product.get('stock_tracking', False),
            'availability': availability(product['id'], None, product.get('stock_tracking', False), product.get('low_stock_threshold', 0)),
            'variants': [{'id': v['id'], 'name': v.get('name', {}), 'sku': v.get('sku', ''),
                          'barcode': v.get('barcode', ''), 'barcodes': v.get('barcodes', []),
                          'manufacturer_part_number': v.get('manufacturer_part_number', ''), 'price_minor': v.get('price_minor', 0),
                          'availability': availability(product['id'], v['id'], v.get('stock_tracking', False), v.get('low_stock_threshold', 0))} for v in variants],
            'tax_status': 'pending_review', 'sale_finalization_enabled': False,
        })
    return {'items': items, 'query': raw, 'scan_match': scan_match, 'scan_ambiguous': scan_ambiguous, 'sale_finalization_enabled': False}


@router.get('/shifts', response_model=list[Result])
async def shifts(status: Literal['open', 'closed', 'all'] = 'open', limit: int = Query(100, ge=1, le=500), user=Depends(current_user)):
    await authorize(user, 'pos.read')
    query = {} if status == 'all' else {'status': status}
    if not permissions(user) & {'pos.manage', 'pos.report.read'}:
        query['cashier_user_id'] = user['id']
    return await db.pos_shifts.find(query, {'_id': 0}).sort('opened_at', -1).limit(limit).to_list(limit)


@router.post('/terminals/{terminal_id}/shifts', response_model=Result)
async def open_shift(terminal_id: str, body: ShiftOpen, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    current = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 0})
    if current:
        if current['cashier_user_id'] == user['id']:
            return current
        fail(409, 'POS_SHIFT_ALREADY_OPEN', 'Another cashier has an open shift on this terminal.')
    row = document(
        terminal_id=terminal_id, terminal_name=terminal['name'], location_name=terminal['location_name'],
        location_country='CY', currency='EUR', cashier_user_id=user['id'], cashier_name=user.get('name', ''),
        opened_at=now(), closed_at=None, status='open', opening_float_minor=body.opening_float_minor,
        cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0, expected_cash_minor=None,
        counted_cash_minor=None, variance_minor=None, reason='', revision=1,
    )
    await db.pos_shifts.insert_one(row.copy())
    await audit(user, 'pos.shift_opened', 'pos_shift', row['id'], after={'terminal_id': terminal_id, 'opening_float_minor': body.opening_float_minor})
    return row


@router.post('/shifts/{shift_id}/cash-movements', response_model=Result)
async def cash_movement(shift_id: str, body: CashMovement,
                        idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120),
                        user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    key = cash_movement_idempotency_key(user['id'], idempotency_key)

    async def previous_movement():
        old = await db.pos_cash_movements.find_one({'shift_id': shift_id, 'idempotency_key': key}, {'_id': 0})
        if old and (old.get('direction') != body.direction or old.get('amount_minor') != body.amount_minor or old.get('reason') != body.reason):
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different cash movement.')
        return old

    async def ensure_movement_audit(movement_row):
        action = 'pos.cash_movement_recorded'
        if await db.audit_events.find_one({'action': action, 'entity_id': movement_row['id']}, {'_id': 1}):
            return
        try:
            await audit(user, action, 'pos_cash_movement', movement_row['id'], after={
                'shift_id': shift_id, 'direction': body.direction,
                'amount_minor': body.amount_minor, 'reason': body.reason,
            })
        except DuplicateKeyError:
            pass

    old = await previous_movement()
    if old:
        await ensure_movement_audit(old)
        return old
    row = document(shift_id=shift_id, terminal_id=shift['terminal_id'], cashier_user_id=shift['cashier_user_id'],
        idempotency_key=key,
        direction=body.direction, amount_minor=body.amount_minor, reason=body.reason.strip(), created_by=user['id'])
    try:
        await db.pos_cash_movements.insert_one(row.copy())
    except DuplicateKeyError:
        old = await previous_movement()
        if old:
            await ensure_movement_audit(old)
            return old
        raise
    await ensure_movement_audit(row)
    return row


@router.get('/shifts/{shift_id}/cash-movements', response_model=list[Result])
async def cash_movements(shift_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.read')
    shift = await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0, 'id': 1, 'cashier_user_id': 1})
    if not shift:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    if shift['cashier_user_id'] != user['id'] and not permissions(user) & {'pos.manage', 'pos.report.read'}:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    return await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0}).sort('created_at', 1).limit(10000).to_list(10000)


@router.post('/shifts/{shift_id}/close', response_model=Result)
async def close_shift(shift_id: str, body: ShiftClose, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    pending = await db.pos_carts.find_one({'shift_id': shift_id, 'status': 'draft'}, {'_id': 0, 'id': 1})
    if pending:
        fail(409, 'POS_DRAFTS_REMAIN', 'Resume or abandon this cashier’s open sale drafts before closing the shift.')
    movements = await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0, 'direction': 1, 'amount_minor': 1}).to_list(10000)
    cash_in = sum(r['amount_minor'] for r in movements if r['direction'] == 'in')
    cash_out = sum(r['amount_minor'] for r in movements if r['direction'] == 'out')
    expected = expected_cash(shift['opening_float_minor'], shift.get('cash_sales_minor', 0), cash_in, cash_out)
    variance = body.counted_cash_minor - expected
    reason = body.reason.strip()
    if variance != 0 and len(reason) < 3:
        fail(422, 'POS_VARIANCE_REASON_REQUIRED', 'Add a reason for a cash overage or shortage.')
    result = await db.pos_shifts.update_one({'id': shift_id, 'status': 'open', 'revision': body.revision}, {'$set': {
        'status': 'closed', 'closed_at': now(), 'closed_by': user['id'], 'cash_in_minor': cash_in,
        'cash_out_minor': cash_out, 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor,
        'variance_minor': variance, 'reason': reason, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Shift changed. Reload before closing it.')
    await audit(user, 'pos.shift_closed', 'pos_shift', shift_id, before={'status': 'open'}, after={'status': 'closed', 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor, 'variance_minor': variance, 'reason': reason})
    return await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0})


@router.post('/carts', response_model=Result)
async def create_cart(terminal_id: str, shift_id: str, idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    shift = await owned_shift(user, shift_id)
    if shift['terminal_id'] != terminal_id:
        fail(422, 'POS_SHIFT_TERMINAL_MISMATCH', 'Select a shift opened on this terminal.')
    idem = __import__('hashlib').sha256(f"{user['id']}:{idempotency_key}".encode()).hexdigest()
    old = await db.pos_carts.find_one({'idempotency_key': idem}, {'_id': 0})
    if old:
        if old['terminal_id'] != terminal_id or old['shift_id'] != shift_id:
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different sale draft.')
        return old
    row = document(terminal_id=terminal_id, terminal_name=terminal['name'], shift_id=shift_id,
        cashier_user_id=user['id'], customer_id=None, idempotency_key=idem, status='draft', revision=1,
        lines=[], subtotal_minor=0, discount_minor=0, tax_minor=None, amount_total_minor=None,
        currency='EUR', tax_status='pending_review', sale_finalization_enabled=False,
        blockers=['cyprus_vat_review_required', 'checkout_not_implemented'])
    await db.pos_carts.insert_one(row.copy())
    await audit(user, 'pos.cart_created', 'pos_cart', row['id'], after={'terminal_id': terminal_id, 'shift_id': shift_id})
    return row


async def prepare_cart_lines(body, user):
    lines = []
    for request_line in body.lines:
        product = await db.products.find_one({'id': request_line.product_id, 'status': 'published', 'purchase_mode': 'purchase'}, {'_id': 0})
        if not product:
            fail(422, 'POS_PRODUCT_UNAVAILABLE', 'One or more products are not published and available for purchase.')
        variant = None
        if request_line.variant_id:
            variant = next((v for v in product.get('variants', []) if v.get('id') == request_line.variant_id and v.get('status', 'active') == 'active'), None)
            if not variant:
                fail(422, 'POS_VARIANT_UNAVAILABLE', 'Select an active variant for each product.')
        price = await resolve_price(product, variant, request_line.quantity, None, None)
        if price['unit_price_minor'] <= 0:
            fail(422, 'POS_PRICE_REQUIRED', 'A positive approved retail price is required before adding this product.')
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        title = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        lines.append({
            'id': uid(), 'product_id': product['id'], 'variant_id': (variant or {}).get('id'),
            'name': title, 'sku': (variant or product).get('sku', product.get('sku', '')),
            'barcode': product.get('barcode', ''), 'quantity': request_line.quantity,
            'unit_price_minor': price['unit_price_minor'], 'discount_minor': 0,
            'subtotal_minor': price['unit_price_minor'] * request_line.quantity,
            'price_source': price['price_source'], 'price_rule_id': price.get('rule_id'),
            'currency': price['currency'], 'price_includes_tax': product.get('price_includes_tax', False),
            'tax_category_id': product.get('tax_category_id'), 'tax_status': 'pending_review',
            'stock_tracking': (variant or {}).get('stock_tracking', product.get('stock_tracking', False)),
        })
    currencies = {line['currency'].upper() for line in lines}
    if currencies and currencies != {'EUR'}:
        fail(422, 'POS_UNSUPPORTED_CURRENCY', 'Cyprus POS drafts must use the configured EUR retail currency.')
    return lines


@router.get('/carts/{cart_id}', response_model=Result)
async def get_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    return row


@router.get('/carts', response_model=list[Result])
async def carts(shift_id: str = '', status: Literal['draft', 'abandoned', 'all'] = 'draft', user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    query = {'cashier_user_id': user['id']}
    if shift_id:
        query['shift_id'] = shift_id
    if status != 'all':
        query['status'] = status
    return await db.pos_carts.find(query, {'_id': 0}).sort('updated_at', -1).limit(100).to_list(100)


@router.put('/carts/{cart_id}', response_model=Result)
async def update_cart(cart_id: str, body: CartUpdate, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    await owned_shift(user, old['shift_id'])
    lines = await prepare_cart_lines(body, user)
    subtotal = sum(line['subtotal_minor'] for line in lines)
    blockers = ['cyprus_vat_review_required', 'checkout_not_implemented']
    if any(line['stock_tracking'] for line in lines):
        blockers.append('inventory_reservation_not_implemented')
    result = await db.pos_carts.update_one({'id': cart_id, 'revision': body.revision, 'status': 'draft'}, {'$set': {
        'lines': lines, 'subtotal_minor': subtotal, 'discount_minor': 0,
        'tax_minor': None, 'amount_total_minor': None, 'currency': 'EUR',
        'tax_status': 'pending_review', 'blockers': blockers, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before updating it.')
    await audit(user, 'pos.cart_updated', 'pos_cart', cart_id, before={'revision': old['revision']}, after={'line_count': len(lines), 'subtotal_minor': subtotal})
    return await db.pos_carts.find_one({'id': cart_id}, {'_id': 0})


@router.post('/carts/{cart_id}/abandon', response_model=Result)
async def abandon_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    result = await db.pos_carts.update_one({'id': cart_id, 'status': 'draft', 'revision': old['revision']}, {'$set': {'status': 'abandoned', 'abandoned_at': now(), 'abandoned_by': user['id']}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before abandoning it.')
    await audit(user, 'pos.cart_abandoned', 'pos_cart', cart_id, before={'status': 'draft'}, after={'status': 'abandoned'})
    return {'id': cart_id, 'status': 'abandoned'}


@router.post('/carts/{cart_id}/finalize', response_model=Result)
async def finalize_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    gates = await release_gates()
    blockers = checkout_blockers(gates)
    fail(503, 'POS_RELEASE_GATED', 'POS sales cannot be finalized until Cyprus tax, devices, receipt archive, accounting and secure checkout gates are implemented and approved. ' + ', '.join(blockers))
)
    revision: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)

class RevolutTerminalUnbind(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)

class ShiftOpen(Input):
    opening_float_minor: int = Field(ge=0, le=10000000000)


class ShiftClose(Input):
    counted_cash_minor: int = Field(ge=0, le=10000000000)
    revision: int = Field(ge=1)
    reason: str = Field(default='', max_length=1000)


class CashMovement(Input):
    direction: Literal['in', 'out']
    amount_minor: int = Field(gt=0, le=10000000000)
    reason: str = Field(min_length=3, max_length=500)


class CartLine(Input):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1, le=10000)


class CartUpdate(Input):
    revision: int = Field(ge=1)
    lines: list[CartLine] = Field(max_length=100)

    @model_validator(mode='after')
    def unique_product_variants(self):
        keys=[(line.product_id,line.variant_id) for line in self.lines]
        if len(keys)!=len(set(keys)):
            raise ValueError('Each product and variant must appear at most once in a sale draft.')
        return self


class Heartbeat(Input):
    app_version: str = Field(min_length=1, max_length=40)


def expected_cash(opening_float_minor, cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0):
    """Cash drawer expectation only; card and other tenders never enter this total."""
    return opening_float_minor + cash_sales_minor + cash_in_minor - cash_out_minor


def normalize_query(value):
    return re.escape(value.strip())[:100]


def normalize_scan_identifier(value):
    return str(value or '').strip().casefold()


def resolve_scan_match(products, query):
    """Return a unique base/variant target, or mark the exact identifier ambiguous."""
    needle = normalize_scan_identifier(query)
    candidates = set()

    def matches(record):
        values = [record.get('sku', ''), record.get('barcode', ''), record.get('manufacturer_part_number', '')]
        values.extend(record.get('barcodes', []) or [])
        return needle and needle in {normalize_scan_identifier(value) for value in values if value}

    for product in products:
        product_id = product.get('id') or product.get('product_id')
        if not product_id:
            continue
        if matches(product):
            candidates.add((product_id, None))
        for variant in product.get('variants', []):
            if variant.get('status', 'active') != 'active':
                continue
            if matches(variant):
                candidates.add((product_id, variant.get('id')))
    if len(candidates) == 1:
        product_id, variant_id = next(iter(candidates))
        return {'product_id': product_id, 'variant_id': variant_id}, False
    return None, len(candidates) > 1


def cash_movement_idempotency_key(user_id, request_key):
    return hashlib.sha256(f'pos.cash:{user_id}:{request_key}'.encode()).hexdigest()


def checkout_blockers(gates):
    return [gate['id'] for gate in gates['gates'] if not gate['ready']]


def terminal_status_blocker(status, has_open_shift):
    if status == 'disabled' and has_open_shift:
        return 'Close the active cashier shift before disabling this terminal.'
    return None


def terminal_report_view(row):
    """Safe terminal status fields for Finance and read-only accountant reports."""
    fields = ('id', 'name', 'location_name', 'location_country', 'timezone', 'status', 'app_version', 'last_seen_at', 'created_at')
    return {field: row[field] for field in fields if field in row}


async def authorize(user, permission):
    if not staff(user):
        fail(403, 'POS_STAFF_REQUIRED', 'POS is available to authorized RTEQ staff only.')
    await require(user, permission)


async def get_terminal(terminal_id, include_disabled=False):
    query = {'id': terminal_id}
    if not include_disabled:
        query['status'] = 'active'
    row = await db.pos_terminals.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_TERMINAL_NOT_FOUND', 'POS terminal not found or disabled.')
    return row


async def owned_shift(user, shift_id, allow_closed=False):
    query = {'id': shift_id}
    if not allow_closed:
        query['status'] = 'open'
    row = await db.pos_shifts.find_one(query, {'_id': 0})
    if not row:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Open cashier shift not found.')
    if row.get('cashier_user_id') != user['id']:
        await authorize(user, 'pos.manage')
    return row


async def release_gates():
    approved = set(await db.launch_approvals.distinct('gate', {
        'status': 'approved', 'evidence_reference': {'$type': 'string', '$ne': ''}
    }))
    try:
        hello = await client.admin.command('hello')
    except Exception:
        hello = None
    transaction_db = bool(hello and (hello.get('setName') or hello.get('msg') == 'isdbgrid'))
    gates = [
        {'id': 'cyprus_vat', 'ready': 'pos_cyprus_vat' in approved, 'description': 'Accountant-approved Cyprus VAT cases and effective tax rules'},
        {'id': 'hardware', 'ready': 'pos_hardware' in approved, 'description': 'Selected scanner and printer compatibility tested on the target PC'},
        {'id': 'receipt_archive', 'ready': 'pos_receipt_archive' in approved, 'description': 'Immutable receipt snapshot and durable central archive verified'},
        {'id': 'accounting_reconciliation', 'ready': 'pos_accounting' in approved, 'description': 'Built-in RTEQ Finance posting and POS reconciliation rules approved'},
        {'id': 'database_transactions', 'ready': transaction_db, 'description': 'MongoDB replica set or sharded cluster transaction support'},
        {'id': 'financial_approvals', 'ready': {'wallet_policy', 'tax_policy', 'lawful_catalog'}.issubset(approved), 'description': 'Existing signed finance, tax and lawful catalogue approvals'},
        {'id': 'checkout_implementation', 'ready': False, 'description': 'Central idempotent sale, tender, stock movement and receipt posting implementation'},
    ]
    return {'sales_finalization_enabled': False, 'offline_sales_enabled': False, 'gates': gates}


@router.get('/bootstrap', response_model=Result)
async def bootstrap(terminal_id: str = '', user=Depends(current_user)):
    user_permissions = permissions(user)
    await authorize(user, 'pos.read' if 'pos.read' in user_permissions else 'pos.sell')
    terminal = await get_terminal(terminal_id) if terminal_id else None
    shift = None
    available = []
    if terminal:
        shift = await db.pos_shifts.find_one({'terminal_id': terminal['id'], 'cashier_user_id': user['id'], 'status': 'open'}, {'_id': 0})
    if 'pos.sell' in user_permissions:
        available = await db.pos_terminals.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1, 'location_country': 1, 'timezone': 1, 'receipt_width_mm': 1, 'inventory_location_id': 1}).sort('location_name', 1).limit(100).to_list(100)
    return {
        'country': 'CY', 'timezone': 'Europe/Nicosia', 'currency': 'EUR',
        'terminal': terminal, 'available_terminals': available, 'shift': shift, 'gates': await release_gates(),
        'offline_policy': 'No offline sale finalization. Drafts are stored centrally and require connectivity.',
        'capabilities': {'keyboard_wedge_scanner': True, 'windows_printer_selection': True, 'cash_drawer': False, 'card_terminal': False},
    }


@router.get('/terminals', response_model=list[Result])
async def terminals(user=Depends(current_user)):
    if 'pos.manage' in permissions(user):
        await authorize(user, 'pos.manage')
        return await db.pos_terminals.find({}, {'_id': 0}).sort('created_at', -1).limit(200).to_list(200)
    await authorize(user, 'pos.report.read')
    rows = await db.pos_terminals.find({}, {'_id': 0, 'id': 1, 'name': 1, 'location_name': 1,
        'location_country': 1, 'timezone': 1, 'status': 1, 'app_version': 1, 'last_seen_at': 1,
        'created_at': 1}).sort('created_at', -1).limit(200).to_list(200)
    return [terminal_report_view(row) for row in rows]


@router.get('/inventory-locations', response_model=list[Result])
async def pos_inventory_locations(user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    return await db.inventory_locations.find({'status': 'active'}, {'_id': 0, 'id': 1, 'name': 1, 'code': 1, 'is_default': 1}).sort([('is_default', -1), ('name', 1)]).limit(200).to_list(200)


@router.post('/terminals', response_model=Result)
async def register_terminal(body: TerminalCreate, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    inventory_location = await db.inventory_locations.find_one({'id': body.inventory_location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    name = body.name.strip()
    location_name = body.location_name.strip()
    duplicate = await db.pos_terminals.find_one({'name_key': name.casefold(), 'location_name_key': location_name.casefold(), 'status': 'active'}, {'_id': 0, 'id': 1})
    if duplicate:
        fail(409, 'POS_TERMINAL_DUPLICATE', 'An active terminal with that name already exists at this location.')
    row = document(
        name=name, name_key=name.casefold(), location_name=location_name,
        location_name_key=location_name.casefold(), location_country='CY',
        timezone='Europe/Nicosia', receipt_printer_name=body.receipt_printer_name.strip(),
        receipt_width_mm=body.receipt_width_mm, inventory_location_id=body.inventory_location_id, scanner_mode='keyboard_wedge',
        status='active', last_seen_at=None, app_version=None, last_user_id=None,
        created_by=user['id'], revision=1,
    )
    await db.pos_terminals.insert_one(row.copy())
    await audit(user, 'pos.terminal_registered', 'pos_terminal', row['id'], after={'name': name, 'location_country': 'CY'})
    return row


@router.patch('/terminals/{terminal_id}', response_model=Result)
async def change_terminal(terminal_id: str, body: TerminalStatus, user=Depends(current_user)):
    await authorize(user, 'pos.manage')
    old = await get_terminal(terminal_id, include_disabled=True)
    open_shift = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 1})
    blocker = terminal_status_blocker(body.status, bool(open_shift))
    if blocker:
        fail(409, 'POS_TERMINAL_SHIFT_OPEN', blocker)
    location_id = body.inventory_location_id or old.get('inventory_location_id', 'main')
    inventory_location = await db.inventory_locations.find_one({'id': location_id, 'status': 'active'}, {'_id': 0, 'id': 1})
    if not inventory_location:
        fail(422, 'INVENTORY_LOCATION_INACTIVE', 'Choose an active inventory location for this terminal.')
    if location_id != old.get('inventory_location_id', 'main'):
        if open_shift:
            fail(409, 'POS_TERMINAL_SHIFT_OPEN', 'Close the active cashier shift before changing its inventory location.')
    result = await db.pos_terminals.update_one(
        {'id': terminal_id, 'revision': body.revision},
        {'$set': {'status': body.status, 'inventory_location_id': location_id, 'updated_at': now(), 'updated_by': user['id'], 'status_reason': body.reason}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Terminal changed. Reload before updating it.')
    await audit(user, 'pos.terminal_status_changed', 'pos_terminal', terminal_id, before={'status': old['status'], 'inventory_location_id': old.get('inventory_location_id', 'main')}, after={'status': body.status, 'inventory_location_id': location_id, 'reason': body.reason})
    return await get_terminal(terminal_id, include_disabled=True)


@router.post('/terminals/{terminal_id}/heartbeat', response_model=Result)
async def heartbeat(terminal_id: str, body: Heartbeat, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    await get_terminal(terminal_id)
    timestamp = now()
    await db.pos_terminals.update_one({'id': terminal_id, 'status': 'active'}, {'$set': {
        'last_seen_at': timestamp, 'app_version': body.app_version,
        'last_user_id': user['id'], 'updated_at': timestamp,
    }})
    return {'terminal_id': terminal_id, 'last_seen_at': timestamp, 'app_version': body.app_version}


@router.get('/catalog/search', response_model=Result)
async def catalog_search(q: str = Query(..., min_length=1, max_length=100), limit: int = Query(20, ge=1, le=50), terminal_id: str = Query('', max_length=100), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    inventory_location_id = 'main'
    if terminal_id:
        terminal = await get_terminal(terminal_id)
        inventory_location_id = terminal.get('inventory_location_id', 'main')
    raw = q.strip()
    escaped = normalize_query(raw)
    exact_value = {'$regex': '^' + re.escape(raw) + '$', '$options': 'i'}
    code = normalize_scan_identifier(raw)
    exact_fields = [
        {'barcode_keys': code}, {'barcode': exact_value}, {'barcodes': exact_value}, {'sku': exact_value},
        {'manufacturer_part_number': exact_value},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': exact_value}, {'barcode': exact_value}, {'barcodes': exact_value},
            {'manufacturer_part_number': exact_value},
        ]}}},
    ]
    exact = {'$or': exact_fields}
    prefix = {'$regex': f'^{escaped}', '$options': 'i'}
    pattern = {'$or': [
        {'title.en': {'$regex': escaped, '$options': 'i'}}, {'title.el': {'$regex': escaped, '$options': 'i'}},
        {'publication.title.en': {'$regex': escaped, '$options': 'i'}}, {'publication.title.el': {'$regex': escaped, '$options': 'i'}},
        {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        {'variants': {'$elemMatch': {'status': {'$ne': 'archived'}, '$or': [
            {'sku': prefix}, {'manufacturer_part_number': prefix}, {'barcode': prefix}, {'barcodes': prefix},
        ]}}},
    ]}
    category_rows = await db.product_categories.find({'status': {'$ne': 'archived'}, '$or': [
        {'slug': {'$regex': escaped, '$options': 'i'}}, {'title.en': {'$regex': escaped, '$options': 'i'}},
        {'title.el': {'$regex': escaped, '$options': 'i'}},
    ]}, {'_id': 0, 'id': 1}).limit(100).to_list(100)
    category_ids = [row['id'] for row in category_rows]
    clauses = [*exact['$or'], *pattern['$or']]
    if category_ids:
        clauses.append({'category_ids': {'$in': category_ids}})
    base_query = {'status': 'published', 'purchase_mode': 'purchase'}
    query = {**base_query, '$or': clauses}
    projection = {'_id': 0, 'id': 1, 'title': 1, 'publication.title': 1, 'sku': 1, 'barcode': 1, 'barcodes': 1,
                 'manufacturer_part_number': 1, 'category_ids': 1, 'variants': 1, 'price_minor': 1, 'currency': 1,
                 'tax_category_id': 1, 'price_includes_tax': 1, 'stock_tracking': 1, 'low_stock_threshold': 1, 'product_type': 1}
    exact_rows = await db.products.find({**base_query, '$or': exact_fields}, projection).limit(1001).to_list(1001)
    scan_match, scan_ambiguous = resolve_scan_match(exact_rows, raw)
    if len(exact_rows) > 1000:
        scan_match, scan_ambiguous = None, True
    broad_rows = await db.products.find(query, projection).limit(limit).to_list(limit)
    rows = list({row['id']: row for row in [*exact_rows[:limit], *broad_rows]}.values())[:limit]
    stock_keys = set()
    for product in rows:
        if product.get('stock_tracking'):
            stock_keys.add(stock_key(product['id']))
        for variant in product.get('variants', []):
            if variant.get('stock_tracking'):
                stock_keys.add(stock_key(product['id'], variant.get('id')))
    stock_rows = await db.inventory_accounts.find({'stock_key': {'$in': list(stock_keys)}, 'location_id': inventory_location_id}, {'_id': 0, 'stock_key': 1, 'on_hand': 1, 'reserved': 1}).to_list(len(stock_keys)) if stock_keys else []
    stock_accounts = {row['stock_key']: row for row in stock_rows}

    def availability(product_id, variant_id, tracked, threshold):
        if not tracked:
            return {'tracked': False, 'status': 'not_tracked'}
        account = stock_accounts.get(stock_key(product_id, variant_id), {})
        available = int(account.get('on_hand', 0)) - int(account.get('reserved', 0))
        return {'tracked': True, 'available': available, 'status': _stock_status(available, int(threshold or 0))}

    items = []
    for product in rows:
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        product_name = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        variants = [v for v in product.get('variants', []) if v.get('status', 'active') == 'active']
        items.append({
            'product_id': product['id'], 'name': product_name, 'sku': product.get('sku', ''),
            'barcode': product.get('barcode', ''), 'barcodes': product.get('barcodes', []),
            'manufacturer_part_number': product.get('manufacturer_part_number', ''), 'price_minor': product.get('price_minor', 0),
            'currency': product.get('currency', 'EUR'), 'tax_category_id': product.get('tax_category_id'),
            'price_includes_tax': product.get('price_includes_tax', False), 'stock_tracking': product.get('stock_tracking', False),
            'availability': availability(product['id'], None, product.get('stock_tracking', False), product.get('low_stock_threshold', 0)),
            'variants': [{'id': v['id'], 'name': v.get('name', {}), 'sku': v.get('sku', ''),
                          'barcode': v.get('barcode', ''), 'barcodes': v.get('barcodes', []),
                          'manufacturer_part_number': v.get('manufacturer_part_number', ''), 'price_minor': v.get('price_minor', 0),
                          'availability': availability(product['id'], v['id'], v.get('stock_tracking', False), v.get('low_stock_threshold', 0))} for v in variants],
            'tax_status': 'pending_review', 'sale_finalization_enabled': False,
        })
    return {'items': items, 'query': raw, 'scan_match': scan_match, 'scan_ambiguous': scan_ambiguous, 'sale_finalization_enabled': False}


@router.get('/shifts', response_model=list[Result])
async def shifts(status: Literal['open', 'closed', 'all'] = 'open', limit: int = Query(100, ge=1, le=500), user=Depends(current_user)):
    await authorize(user, 'pos.read')
    query = {} if status == 'all' else {'status': status}
    if not permissions(user) & {'pos.manage', 'pos.report.read'}:
        query['cashier_user_id'] = user['id']
    return await db.pos_shifts.find(query, {'_id': 0}).sort('opened_at', -1).limit(limit).to_list(limit)


@router.post('/terminals/{terminal_id}/shifts', response_model=Result)
async def open_shift(terminal_id: str, body: ShiftOpen, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    current = await db.pos_shifts.find_one({'terminal_id': terminal_id, 'status': 'open'}, {'_id': 0})
    if current:
        if current['cashier_user_id'] == user['id']:
            return current
        fail(409, 'POS_SHIFT_ALREADY_OPEN', 'Another cashier has an open shift on this terminal.')
    row = document(
        terminal_id=terminal_id, terminal_name=terminal['name'], location_name=terminal['location_name'],
        location_country='CY', currency='EUR', cashier_user_id=user['id'], cashier_name=user.get('name', ''),
        opened_at=now(), closed_at=None, status='open', opening_float_minor=body.opening_float_minor,
        cash_sales_minor=0, cash_in_minor=0, cash_out_minor=0, expected_cash_minor=None,
        counted_cash_minor=None, variance_minor=None, reason='', revision=1,
    )
    await db.pos_shifts.insert_one(row.copy())
    await audit(user, 'pos.shift_opened', 'pos_shift', row['id'], after={'terminal_id': terminal_id, 'opening_float_minor': body.opening_float_minor})
    return row


@router.post('/shifts/{shift_id}/cash-movements', response_model=Result)
async def cash_movement(shift_id: str, body: CashMovement,
                        idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120),
                        user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    key = cash_movement_idempotency_key(user['id'], idempotency_key)

    async def previous_movement():
        old = await db.pos_cash_movements.find_one({'shift_id': shift_id, 'idempotency_key': key}, {'_id': 0})
        if old and (old.get('direction') != body.direction or old.get('amount_minor') != body.amount_minor or old.get('reason') != body.reason):
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different cash movement.')
        return old

    async def ensure_movement_audit(movement_row):
        action = 'pos.cash_movement_recorded'
        if await db.audit_events.find_one({'action': action, 'entity_id': movement_row['id']}, {'_id': 1}):
            return
        try:
            await audit(user, action, 'pos_cash_movement', movement_row['id'], after={
                'shift_id': shift_id, 'direction': body.direction,
                'amount_minor': body.amount_minor, 'reason': body.reason,
            })
        except DuplicateKeyError:
            pass

    old = await previous_movement()
    if old:
        await ensure_movement_audit(old)
        return old
    row = document(shift_id=shift_id, terminal_id=shift['terminal_id'], cashier_user_id=shift['cashier_user_id'],
        idempotency_key=key,
        direction=body.direction, amount_minor=body.amount_minor, reason=body.reason.strip(), created_by=user['id'])
    try:
        await db.pos_cash_movements.insert_one(row.copy())
    except DuplicateKeyError:
        old = await previous_movement()
        if old:
            await ensure_movement_audit(old)
            return old
        raise
    await ensure_movement_audit(row)
    return row


@router.get('/shifts/{shift_id}/cash-movements', response_model=list[Result])
async def cash_movements(shift_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.read')
    shift = await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0, 'id': 1, 'cashier_user_id': 1})
    if not shift:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    if shift['cashier_user_id'] != user['id'] and not permissions(user) & {'pos.manage', 'pos.report.read'}:
        fail(404, 'POS_SHIFT_NOT_FOUND', 'Cashier shift not found.')
    return await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0}).sort('created_at', 1).limit(10000).to_list(10000)


@router.post('/shifts/{shift_id}/close', response_model=Result)
async def close_shift(shift_id: str, body: ShiftClose, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    shift = await owned_shift(user, shift_id)
    pending = await db.pos_carts.find_one({'shift_id': shift_id, 'status': 'draft'}, {'_id': 0, 'id': 1})
    if pending:
        fail(409, 'POS_DRAFTS_REMAIN', 'Resume or abandon this cashier’s open sale drafts before closing the shift.')
    movements = await db.pos_cash_movements.find({'shift_id': shift_id}, {'_id': 0, 'direction': 1, 'amount_minor': 1}).to_list(10000)
    cash_in = sum(r['amount_minor'] for r in movements if r['direction'] == 'in')
    cash_out = sum(r['amount_minor'] for r in movements if r['direction'] == 'out')
    expected = expected_cash(shift['opening_float_minor'], shift.get('cash_sales_minor', 0), cash_in, cash_out)
    variance = body.counted_cash_minor - expected
    reason = body.reason.strip()
    if variance != 0 and len(reason) < 3:
        fail(422, 'POS_VARIANCE_REASON_REQUIRED', 'Add a reason for a cash overage or shortage.')
    result = await db.pos_shifts.update_one({'id': shift_id, 'status': 'open', 'revision': body.revision}, {'$set': {
        'status': 'closed', 'closed_at': now(), 'closed_by': user['id'], 'cash_in_minor': cash_in,
        'cash_out_minor': cash_out, 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor,
        'variance_minor': variance, 'reason': reason, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Shift changed. Reload before closing it.')
    await audit(user, 'pos.shift_closed', 'pos_shift', shift_id, before={'status': 'open'}, after={'status': 'closed', 'expected_cash_minor': expected, 'counted_cash_minor': body.counted_cash_minor, 'variance_minor': variance, 'reason': reason})
    return await db.pos_shifts.find_one({'id': shift_id}, {'_id': 0})


@router.post('/carts', response_model=Result)
async def create_cart(terminal_id: str, shift_id: str, idempotency_key: str = Header(..., alias='Idempotency-Key', min_length=8, max_length=120), user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    terminal = await get_terminal(terminal_id)
    shift = await owned_shift(user, shift_id)
    if shift['terminal_id'] != terminal_id:
        fail(422, 'POS_SHIFT_TERMINAL_MISMATCH', 'Select a shift opened on this terminal.')
    idem = __import__('hashlib').sha256(f"{user['id']}:{idempotency_key}".encode()).hexdigest()
    old = await db.pos_carts.find_one({'idempotency_key': idem}, {'_id': 0})
    if old:
        if old['terminal_id'] != terminal_id or old['shift_id'] != shift_id:
            fail(409, 'IDEMPOTENCY_KEY_REUSE', 'That request key was already used for a different sale draft.')
        return old
    row = document(terminal_id=terminal_id, terminal_name=terminal['name'], shift_id=shift_id,
        cashier_user_id=user['id'], customer_id=None, idempotency_key=idem, status='draft', revision=1,
        lines=[], subtotal_minor=0, discount_minor=0, tax_minor=None, amount_total_minor=None,
        currency='EUR', tax_status='pending_review', sale_finalization_enabled=False,
        blockers=['cyprus_vat_review_required', 'checkout_not_implemented'])
    await db.pos_carts.insert_one(row.copy())
    await audit(user, 'pos.cart_created', 'pos_cart', row['id'], after={'terminal_id': terminal_id, 'shift_id': shift_id})
    return row


async def prepare_cart_lines(body, user):
    lines = []
    for request_line in body.lines:
        product = await db.products.find_one({'id': request_line.product_id, 'status': 'published', 'purchase_mode': 'purchase'}, {'_id': 0})
        if not product:
            fail(422, 'POS_PRODUCT_UNAVAILABLE', 'One or more products are not published and available for purchase.')
        variant = None
        if request_line.variant_id:
            variant = next((v for v in product.get('variants', []) if v.get('id') == request_line.variant_id and v.get('status', 'active') == 'active'), None)
            if not variant:
                fail(422, 'POS_VARIANT_UNAVAILABLE', 'Select an active variant for each product.')
        price = await resolve_price(product, variant, request_line.quantity, None, None)
        if price['unit_price_minor'] <= 0:
            fail(422, 'POS_PRICE_REQUIRED', 'A positive approved retail price is required before adding this product.')
        title = product.get('publication', {}).get('title') or product.get('title') or {}
        title = title.get('en') or title.get('el') or product.get('sku', 'Product') if isinstance(title, dict) else str(title)
        lines.append({
            'id': uid(), 'product_id': product['id'], 'variant_id': (variant or {}).get('id'),
            'name': title, 'sku': (variant or product).get('sku', product.get('sku', '')),
            'barcode': product.get('barcode', ''), 'quantity': request_line.quantity,
            'unit_price_minor': price['unit_price_minor'], 'discount_minor': 0,
            'subtotal_minor': price['unit_price_minor'] * request_line.quantity,
            'price_source': price['price_source'], 'price_rule_id': price.get('rule_id'),
            'currency': price['currency'], 'price_includes_tax': product.get('price_includes_tax', False),
            'tax_category_id': product.get('tax_category_id'), 'tax_status': 'pending_review',
            'stock_tracking': (variant or {}).get('stock_tracking', product.get('stock_tracking', False)),
        })
    currencies = {line['currency'].upper() for line in lines}
    if currencies and currencies != {'EUR'}:
        fail(422, 'POS_UNSUPPORTED_CURRENCY', 'Cyprus POS drafts must use the configured EUR retail currency.')
    return lines


@router.get('/carts/{cart_id}', response_model=Result)
async def get_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    return row


@router.get('/carts', response_model=list[Result])
async def carts(shift_id: str = '', status: Literal['draft', 'abandoned', 'all'] = 'draft', user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    query = {'cashier_user_id': user['id']}
    if shift_id:
        query['shift_id'] = shift_id
    if status != 'all':
        query['status'] = status
    return await db.pos_carts.find(query, {'_id': 0}).sort('updated_at', -1).limit(100).to_list(100)


@router.put('/carts/{cart_id}', response_model=Result)
async def update_cart(cart_id: str, body: CartUpdate, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    await owned_shift(user, old['shift_id'])
    lines = await prepare_cart_lines(body, user)
    subtotal = sum(line['subtotal_minor'] for line in lines)
    blockers = ['cyprus_vat_review_required', 'checkout_not_implemented']
    if any(line['stock_tracking'] for line in lines):
        blockers.append('inventory_reservation_not_implemented')
    result = await db.pos_carts.update_one({'id': cart_id, 'revision': body.revision, 'status': 'draft'}, {'$set': {
        'lines': lines, 'subtotal_minor': subtotal, 'discount_minor': 0,
        'tax_minor': None, 'amount_total_minor': None, 'currency': 'EUR',
        'tax_status': 'pending_review', 'blockers': blockers, 'updated_at': now(),
    }, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before updating it.')
    await audit(user, 'pos.cart_updated', 'pos_cart', cart_id, before={'revision': old['revision']}, after={'line_count': len(lines), 'subtotal_minor': subtotal})
    return await db.pos_carts.find_one({'id': cart_id}, {'_id': 0})


@router.post('/carts/{cart_id}/abandon', response_model=Result)
async def abandon_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    old = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not old:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    result = await db.pos_carts.update_one({'id': cart_id, 'status': 'draft', 'revision': old['revision']}, {'$set': {'status': 'abandoned', 'abandoned_at': now(), 'abandoned_by': user['id']}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Sale draft changed. Reload before abandoning it.')
    await audit(user, 'pos.cart_abandoned', 'pos_cart', cart_id, before={'status': 'draft'}, after={'status': 'abandoned'})
    return {'id': cart_id, 'status': 'abandoned'}


@router.post('/carts/{cart_id}/finalize', response_model=Result)
async def finalize_cart(cart_id: str, user=Depends(current_user)):
    await authorize(user, 'pos.sell')
    row = await db.pos_carts.find_one({'id': cart_id, 'cashier_user_id': user['id'], 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'POS_CART_NOT_FOUND', 'Sale draft not found.')
    gates = await release_gates()
    blockers = checkout_blockers(gates)
    fail(503, 'POS_RELEASE_GATED', 'POS sales cannot be finalized until Cyprus tax, devices, receipt archive, accounting and secure checkout gates are implemented and approved. ' + ', '.join(blockers))
