"""Procurement profiles on the canonical company records and supplier catalogue links.

Quoted costs are internal reference data, never a retail price or stock valuation.
Writes and their audit records commit together; no financial approval is implied.
"""
import hashlib
import json
import re
import unicodedata
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import EmailStr, Field, field_validator, model_validator
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from auth import current_user
from id_index_migration import ensure_document_id_index
from core import Input, Result, audit, client, db, digest, document, fail, now, permissions
from shop_policy import action

router = APIRouter(prefix='/shop/management/suppliers')


class SupplierFields(Input):
    code: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{1,39}$')
    contact_name: str = Field(default='', max_length=120)
    contact_email: EmailStr | None = None
    phone: str = Field(default='', max_length=50)
    default_currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    lead_time_days: int | None = Field(default=None, ge=0, le=3650, strict=True)
    payment_terms: str = Field(default='', max_length=1000)
    notes: str = Field(default='', max_length=2000)

    @field_validator('code', mode='before')
    @classmethod
    def normalize_code(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class SupplierCreate(SupplierFields):
    organization_id: str | None = Field(default=None, min_length=1, max_length=100)
    company_name: str | None = Field(default=None, min_length=2, max_length=200)
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode='after')
    def one_company_source(self):
        if bool(self.organization_id) == bool(self.company_name):
            raise ValueError('Choose an existing company or enter a new company name.')
        return self


class SupplierEdit(SupplierFields):
    status: Literal['active', 'inactive']
    revision: int = Field(ge=1, strict=True)
    reason: str = Field(min_length=5, max_length=500)


class SupplierProductFields(Input):
    supplier_sku: str = Field(min_length=1, max_length=100)
    lead_time_days: int | None = Field(default=None, ge=0, le=3650, strict=True)
    minimum_order_quantity: int = Field(default=1, ge=1, le=1000000, strict=True)
    status: Literal['active', 'inactive'] = 'active'
    quoted_cost_minor: int | None = Field(default=None, ge=0, le=10000000000, strict=True)
    cost_currency: str | None = Field(default=None, pattern=r'^[A-Z]{3}$')
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode='after')
    def complete_cost(self):
        if bool(self.quoted_cost_minor is not None) != bool(self.cost_currency is not None):
            raise ValueError('Enter both quoted cost and currency, or clear both.')
        return self


class SupplierProductCreate(SupplierProductFields):
    product_id: str = Field(min_length=1, max_length=100)
    variant_id: str | None = Field(default=None, min_length=1, max_length=100)


class SupplierProductEdit(SupplierProductFields):
    revision: int = Field(ge=1, strict=True)


async def initialize_suppliers():
    await ensure_document_id_index(db.shop_supplier_invoices)
    await db.shop_supplier_invoices.create_index('request_key',unique=True)
    await db.shop_supplier_invoices.create_index('invoice_identity',unique=True)
    await db.shop_supplier_invoices.create_index([('supplier_id',1),('created_at',-1),('id',-1)])
    await db.shop_supplier_payment_evidence.create_index('evidence_key',unique=True)
    await db.shop_supplier_payment_evidence.create_index('request_key',unique=True)
    await ensure_document_id_index(db.shop_purchase_orders)
    await db.shop_purchase_orders.create_index('request_key',unique=True)
    await db.shop_purchase_orders.create_index([('supplier_id',1),('created_at',-1),('id',-1)])
    await db.organizations.create_index('supplier_identity_key', unique=True,
        partialFilterExpression={'supplier_identity_key': {'$type': 'string'}}, name='supplier_company_identity_unique')
    await db.organizations.create_index('supplier_profile.code', unique=True,
        partialFilterExpression={'supplier_profile.code': {'$type': 'string'}}, name='supplier_code_unique')
    await db.organizations.create_index('supplier_profile.request_key', unique=True,
        partialFilterExpression={'supplier_profile.request_key': {'$type': 'string'}}, name='supplier_create_request_unique')
    await db.organizations.create_index([('supplier_profile.status', 1), ('updated_at', -1), ('id', -1)], name='supplier_directory')
    await db.shop_supplier_products.create_index([('supplier_id', 1), ('product_id', 1), ('variant_key', 1)],
        unique=True, name='supplier_product_variant_unique')
    await db.shop_supplier_products.create_index([('supplier_id', 1), ('supplier_sku_key', 1)],
        unique=True, name='supplier_sku_unique')
    await db.shop_supplier_products.create_index('request_key', unique=True, name='supplier_product_request_unique')
    await db.shop_supplier_products.create_index([('supplier_id', 1), ('updated_at', -1), ('id', -1)], name='supplier_catalogue')
    await db.shop_supplier_products.create_index([('product_id', 1), ('variant_key', 1), ('status', 1), ('supplier_id', 1)], name='supplier_receipt_options')


def supplier_view(company):
    profile = company['supplier_profile']
    return {'id': company['id'], 'organization_id': company['id'], 'company_name': company.get('name', ''),
        **{key: profile.get(key) for key in ('code', 'contact_name', 'contact_email', 'phone', 'default_currency',
            'lead_time_days', 'payment_terms', 'notes', 'status', 'revision', 'created_at', 'updated_at')}}


def supplier_product_view(row, user, product=None):
    result = {key: row.get(key) for key in ('id', 'supplier_id', 'product_id', 'variant_id', 'supplier_sku',
        'lead_time_days', 'minimum_order_quantity', 'status', 'revision', 'created_at', 'updated_at')}
    result['can_view_cost'] = 'shop.cost.view' in permissions(user)
    if result['can_view_cost']:
        result.update({key: row.get(key) for key in ('quoted_cost_minor', 'cost_currency', 'cost_updated_at')})
    if product:
        variant = next((item for item in product.get('variants', []) if item.get('id') == row.get('variant_id')), None)
        result.update(product_title=product.get('title') or {}, product_sku=product.get('sku', ''),
            variant_name=(variant or {}).get('name'), product_status=product.get('status', 'draft'))
    return result


async def _supplier(supplier_id, session=None, active=False):
    query = {'id': supplier_id, 'supplier_profile': {'$type': 'object'}}
    if active:
        query['supplier_profile.status'] = 'active'
        query['status'] = {'$nin': ['archived', 'inactive']}
    row = await db.organizations.find_one(query, {'_id': 0}, session=session)
    if not row:
        fail(404, 'SUPPLIER_NOT_FOUND', 'An eligible supplier was not found.')
    return row


async def _write(callback, recover_duplicate=None):
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'Supplier changes require a transaction-capable database.')
    try:
        async with await client.start_session() as session:
            return await session.with_transaction(callback)
    except DuplicateKeyError:
        if recover_duplicate:
            replay = await recover_duplicate()
            if replay is not None:
                return replay
        fail(409, 'SUPPLIER_CONFLICT', 'The supplier code, supplier SKU or product link already exists. Reload the supplier.')


def _request(key, user, kind, body):
    if not key or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', key):
        fail(422, 'IDEMPOTENCY_KEY_REQUIRED', 'A valid request identifier is required.')
    payload = json.dumps(body.model_dump(mode='json'), sort_keys=True, separators=(',', ':'))
    return digest(user['id'] + ':' + kind + ':' + key), hashlib.sha256(payload.encode()).hexdigest()


def _check_replay(row, request_hash, profile=False):
    saved = row['supplier_profile'] if profile else row
    if saved.get('request_hash') != request_hash:
        fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different supplier data.')


@router.get('', response_model=Result)
async def suppliers(q: str = Query('', max_length=100), status: Literal['active', 'inactive'] | None = None,
                    page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.suppliers.view')
    query = {'supplier_profile': {'$type': 'object'}}
    if status:
        query['supplier_profile.status'] = status
    if q.strip():
        term = {'$regex': re.escape(q.strip()), '$options': 'i'}
        query['$or'] = [{key: term} for key in ('name', 'supplier_profile.code', 'supplier_profile.contact_name', 'supplier_profile.contact_email')]
    rows = await db.organizations.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', -1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {'items': [supplier_view(row) for row in rows], 'total': await db.organizations.count_documents(query), 'page': page, 'page_size': page_size}


@router.get('/options/companies', response_model=list[Result])
async def company_options(q: str = Query('', max_length=100), user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')
    query = {'type': {'$ne': 'rteq'}, 'status': {'$nin': ['archived', 'inactive']}, 'supplier_profile': {'$not': {'$type': 'object'}}}
    if q.strip():
        query['name'] = {'$regex': re.escape(q.strip()), '$options': 'i'}
    return await db.organizations.find(query, {'_id': 0, 'id': 1, 'name': 1}).sort([('name', 1), ('id', 1)]).limit(25).to_list(25)


@router.get('/options/products', response_model=list[Result])
async def product_options(q: str = Query('', max_length=100), user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')
    query = {'status': {'$nin': ['archived', 'discontinued']}}
    if q.strip():
        term = {'$regex': re.escape(q.strip()), '$options': 'i'}
        query['$or'] = [{key: term} for key in ('sku', 'title.en', 'title.el', 'variants.sku')]
    rows = await db.products.find(query, {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'variants.id': 1, 'variants.name': 1, 'variants.sku': 1, 'variants.status': 1}).sort([('sku', 1), ('id', 1)]).limit(25).to_list(25)
    for row in rows:
        row['variants'] = [item for item in row.get('variants', []) if item.get('status', 'active') == 'active']
    return rows


@router.post('', response_model=Result)
async def create_supplier(body: SupplierCreate, key: str | None = Header(None, alias='Idempotency-Key'), user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')
    request_key, request_hash = _request(key, user, 'supplier-create', body)

    async def recover(session=None):
        replay = await db.organizations.find_one({'supplier_profile.request_key': request_key}, {'_id': 0}, session=session)
        if replay:
            _check_replay(replay, request_hash, True)
            return supplier_view(replay)

    async def commit(session):
        replay = await recover(session)
        if replay:
            return replay
        values = body.model_dump(mode='json', exclude={'organization_id', 'company_name', 'reason'})
        profile = dict(values, status='active', revision=1, created_at=now(), updated_at=now(),
            request_key=request_key, request_hash=request_hash)
        if body.organization_id:
            company = await db.organizations.find_one({'id': body.organization_id, 'type': {'$ne': 'rteq'},
                'status': {'$nin': ['archived', 'inactive']}}, {'_id': 0}, session=session)
            if not company:
                fail(404, 'COMPANY_NOT_FOUND', 'Choose an existing active company.')
            if isinstance(company.get('supplier_profile'), dict):
                fail(409, 'SUPPLIER_EXISTS', 'This company already has a supplier profile.')
            updated = await db.organizations.update_one({'id': company['id'], 'supplier_profile': {'$not': {'$type': 'object'}}},
                {'$set': {'supplier_profile': profile, 'updated_at': now()}, '$inc': {'record_version': 1}}, session=session)
            if updated.modified_count != 1:
                fail(409, 'SUPPLIER_CONFLICT', 'The company changed. Reload before adding a supplier profile.')
            company['supplier_profile'] = profile
        else:
            duplicate = await db.organizations.find_one({'name': {'$regex': '^' + re.escape(body.company_name) + '$', '$options': 'i'}}, {'_id': 0, 'id': 1}, session=session)
            if duplicate:
                fail(409, 'COMPANY_EXISTS', 'A company with this name already exists. Link its existing record instead.')
            company = document(name=body.company_name, type='supplier', status='active', supplier_profile=profile,
                supplier_identity_key=unicodedata.normalize('NFKC', body.company_name).casefold())
            await db.organizations.insert_one(company.copy(), session=session)
        await audit(user, 'shop.supplier.created', 'organization', company['id'],
            after={'supplier_code': body.code, 'existing_company': bool(body.organization_id), 'reason': body.reason}, session=session)
        return supplier_view(company)
    return await _write(commit, recover)


@router.patch('/{supplier_id}', response_model=Result)
async def edit_supplier(supplier_id: str, body: SupplierEdit, user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')

    async def commit(session):
        old = await _supplier(supplier_id, session)
        if body.status == 'active' and old.get('status') in {'archived', 'inactive'}:
            fail(409, 'COMPANY_INACTIVE', 'The company must be active before its supplier profile can be activated.')
        values = body.model_dump(mode='json', exclude={'revision', 'reason'})
        profile = {**old['supplier_profile'], **values, 'revision': body.revision + 1, 'updated_at': now()}
        row = await db.organizations.find_one_and_update({'id': supplier_id, 'supplier_profile.revision': body.revision},
            {'$set': {'supplier_profile': profile, 'updated_at': now()}, '$inc': {'record_version': 1}},
            return_document=ReturnDocument.AFTER, projection={'_id': 0}, session=session)
        if not row:
            fail(409, 'VERSION_CONFLICT', 'The supplier changed. Reload before saving.')
        await audit(user, 'shop.supplier.updated', 'organization', supplier_id,
            before={'revision': body.revision, 'status': old['supplier_profile']['status']},
            after={'revision': profile['revision'], 'status': body.status, 'reason': body.reason}, session=session)
        return supplier_view(row)
    return await _write(commit)


@router.get('/{supplier_id}/products', response_model=Result)
async def supplier_products(supplier_id: str, q: str = Query('', max_length=100),
                            page: int = Query(1, ge=1, le=10000), page_size: int = Query(25, ge=1, le=100), user=Depends(current_user)):
    await action(user, 'shop.suppliers.view')
    company = await _supplier(supplier_id)
    query = {'supplier_id': supplier_id}
    if q.strip():
        query['supplier_sku'] = {'$regex': re.escape(q.strip()), '$options': 'i'}
    rows = await db.shop_supplier_products.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', -1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    products = await db.products.find({'id': {'$in': list({row['product_id'] for row in rows})}},
        {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'status': 1, 'variants.id': 1, 'variants.name': 1}).to_list(page_size)
    lookup = {product['id']: product for product in products}
    return {'supplier': supplier_view(company), 'items': [supplier_product_view(row, user, lookup.get(row['product_id'])) for row in rows],
        'total': await db.shop_supplier_products.count_documents(query), 'page': page, 'page_size': page_size}


def _product_values(body, user, old=None):
    fields = body.model_fields_set
    cost_supplied = bool({'quoted_cost_minor', 'cost_currency'} & fields)
    if cost_supplied and 'shop.cost.view' not in permissions(user):
        fail(403, 'COST_ACCESS_REQUIRED', 'Supplier quoted costs require cost access.')
    cost_changed = cost_supplied and (body.quoted_cost_minor != (old or {}).get('quoted_cost_minor')
        or body.cost_currency != (old or {}).get('cost_currency'))
    values = body.model_dump(exclude={'reason', 'revision', 'product_id', 'variant_id', 'quoted_cost_minor', 'cost_currency'})
    values['supplier_sku_key'] = body.supplier_sku.casefold()
    if cost_supplied:
        values.update(quoted_cost_minor=body.quoted_cost_minor, cost_currency=body.cost_currency,
            cost_updated_at=now() if cost_changed else (old or {}).get('cost_updated_at'))
    elif old is None:
        values.update(quoted_cost_minor=None, cost_currency=None, cost_updated_at=None)
    return values, cost_changed


async def _catalogue_item(product_id, variant_id, session):
    product = await db.products.find_one({'id': product_id, 'status': {'$nin': ['archived', 'discontinued']}},
        {'_id': 0, 'id': 1, 'title': 1, 'sku': 1, 'status': 1, 'variants.id': 1, 'variants.name': 1, 'variants.status': 1}, session=session)
    if not product:
        fail(404, 'PRODUCT_NOT_FOUND', 'Choose a current catalogue product.')
    if variant_id and not any(item['id'] == variant_id and item.get('status', 'active') == 'active' for item in product.get('variants', [])):
        fail(404, 'VARIANT_NOT_FOUND', 'Choose an active variant belonging to this product.')
    # Serialize with concurrent catalogue edits/archiving; a stale snapshot must
    # not create an active association after its product became unavailable.
    await db.products.update_one({'id': product_id}, {'$inc': {'supplier_catalogue_revision': 1}}, session=session)
    return product


async def _touch_supplier(supplier_id, session, active=True):
    await _supplier(supplier_id, session, active=active)
    await db.organizations.update_one({'id': supplier_id},
        {'$inc': {'supplier_profile.catalogue_revision': 1}}, session=session)


async def inventory_supplier_snapshot(link_id, product_id, variant_id, link_revision, supplier_revision, session):
    """Validate the selected procurement identity inside the stock transaction.

    Both source documents are written so concurrent deactivation/SKU changes
    cause a transaction retry and cannot pass using stale snapshots. Costs and
    supplier contact/internal notes are never copied into inventory history.
    """
    link = await db.shop_supplier_products.find_one({'id': link_id, 'product_id': product_id,
        'variant_key': variant_id or ''}, {'_id': 0, 'id': 1, 'supplier_id': 1, 'supplier_sku': 1,
        'status': 1, 'revision': 1}, session=session)
    if not link:
        fail(404, 'SUPPLIER_PRODUCT_NOT_FOUND', 'Choose a supplier item matching the received product and variant.')
    if link['status'] != 'active' or link['revision'] != link_revision:
        fail(409, 'SUPPLIER_PRODUCT_CHANGED', 'The supplier item changed. Reload its reference before receiving stock.')
    company = await _supplier(link['supplier_id'], session, active=True)
    profile = company['supplier_profile']
    if profile['revision'] != supplier_revision:
        fail(409, 'SUPPLIER_CHANGED', 'The supplier changed. Reload its reference before receiving stock.')
    await db.shop_supplier_products.update_one({'id': link_id}, {'$inc': {'receipt_revision': 1}}, session=session)
    await db.organizations.update_one({'id': company['id']}, {'$inc': {'supplier_profile.catalogue_revision': 1}}, session=session)
    return {'organization_id': company['id'], 'company_name': company.get('name', ''), 'supplier_code': profile['code'],
        'supplier_product_id': link_id, 'supplier_sku': link['supplier_sku'],
        'supplier_revision': supplier_revision, 'supplier_product_revision': link_revision}


@router.post('/{supplier_id}/products', response_model=Result)
async def create_supplier_product(supplier_id: str, body: SupplierProductCreate,
                                  key: str | None = Header(None, alias='Idempotency-Key'), user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')
    values, _ = _product_values(body, user)
    request_key, request_hash = _request(key, user, 'supplier-product:' + supplier_id, body)

    async def recover(session=None):
        replay = await db.shop_supplier_products.find_one({'request_key': request_key}, {'_id': 0}, session=session)
        if replay:
            _check_replay(replay, request_hash)
            return supplier_product_view(replay, user)

    async def commit(session):
        replay = await recover(session)
        if replay:
            return replay
        await _touch_supplier(supplier_id, session)
        product = await _catalogue_item(body.product_id, body.variant_id, session)
        row = document(supplier_id=supplier_id, product_id=body.product_id, variant_id=body.variant_id,
            variant_key=body.variant_id or '', revision=1, request_key=request_key, request_hash=request_hash, **values)
        await db.shop_supplier_products.insert_one(row.copy(), session=session)
        await audit(user, 'shop.supplier_product.created', 'supplier_product', row['id'],
            after={'supplier_id': supplier_id, 'product_id': body.product_id, 'variant_id': body.variant_id,
                'has_quoted_cost': row.get('quoted_cost_minor') is not None, 'reason': body.reason}, session=session)
        return supplier_product_view(row, user, product)
    return await _write(commit, recover)


@router.patch('/{supplier_id}/products/{link_id}', response_model=Result)
async def edit_supplier_product(supplier_id: str, link_id: str, body: SupplierProductEdit, user=Depends(current_user)):
    await action(user, 'shop.suppliers.manage')

    async def commit(session):
        await _touch_supplier(supplier_id, session, active=body.status == 'active')
        old = await db.shop_supplier_products.find_one({'id': link_id, 'supplier_id': supplier_id}, {'_id': 0}, session=session)
        if not old:
            fail(404, 'SUPPLIER_PRODUCT_NOT_FOUND', 'Supplier product link not found.')
        values, cost_changed = _product_values(body, user, old)
        if body.status == 'active':
            await _catalogue_item(old['product_id'], old.get('variant_id'), session)
        row = await db.shop_supplier_products.find_one_and_update({'id': link_id, 'supplier_id': supplier_id, 'revision': body.revision},
            {'$set': {**values, 'updated_at': now()}, '$inc': {'revision': 1, 'record_version': 1}},
            return_document=ReturnDocument.AFTER, projection={'_id': 0}, session=session)
        if not row:
            fail(409, 'VERSION_CONFLICT', 'The supplier product changed. Reload before saving.')
        await audit(user, 'shop.supplier_product.updated', 'supplier_product', link_id,
            before={'revision': body.revision, 'status': old['status']}, after={'supplier_id': supplier_id,
                'revision': row['revision'], 'status': body.status, 'quoted_cost_changed': cost_changed, 'reason': body.reason}, session=session)
        return supplier_product_view(row, user)
    return await _write(commit)


@router.get('/{supplier_id}/purchase-orders',response_model=Result)
async def supplier_purchase_orders(supplier_id:str,page:int=Query(1,ge=1,le=10000),user=Depends(current_user)):
    from shop_purchase_orders import po_view
    await action(user,'shop.suppliers.view')
    await _supplier(supplier_id)
    query={'supplier_id':supplier_id}
    rows=await db.shop_purchase_orders.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).skip((page-1)*25).limit(25).to_list(25)
    return {'items':[po_view(row,user) for row in rows],'total':await db.shop_purchase_orders.count_documents(query)}


# Import after supplier helpers are defined; purchase-order service reuses them.
from shop_purchase_orders import PurchaseCreate,PurchaseDecision,create_purchase,decide_purchase


@router.post('/{supplier_id}/purchase-orders',response_model=Result)
async def create_supplier_purchase(supplier_id:str,body:PurchaseCreate,user=Depends(current_user)):
    return await create_purchase(supplier_id,body,user)


@router.post('/{supplier_id}/purchase-orders/{po_id}/decision',response_model=Result)
async def review_supplier_purchase(supplier_id:str,po_id:str,body:PurchaseDecision,user=Depends(current_user)):
    return await decide_purchase(supplier_id,po_id,body,user)


from shop_supplier_invoices import SupplierBillCreate,SupplierBillDecision,create_bill,decide_bill,bill_access,bill_view


@router.get('/{supplier_id}/invoices',response_model=Result)
async def supplier_invoice_list(supplier_id:str,page:int=Query(1,ge=1,le=10000),user=Depends(current_user)):
    await bill_access(user)
    await _supplier(supplier_id)
    query={'supplier_id':supplier_id}
    rows=await db.shop_supplier_invoices.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).skip((page-1)*25).limit(25).to_list(25)
    totals=await db.shop_supplier_invoices.aggregate([
        {'$match':{'supplier_id':supplier_id,'status':'approved'}},
        {'$group':{'_id':'$currency','gross_minor':{'$sum':'$gross_minor'},'paid_minor':{'$sum':'$paid_minor'}}},
        {'$project':{'_id':0,'currency':'$_id','gross_minor':1,'paid_minor':1,
            'outstanding_minor':{'$subtract':['$gross_minor','$paid_minor']}}}]).to_list(100)
    return {'items':[bill_view(row) for row in rows],'total':await db.shop_supplier_invoices.count_documents(query),'balances':totals}


@router.post('/{supplier_id}/invoices',response_model=Result)
async def supplier_invoice_create(supplier_id:str,body:SupplierBillCreate,user=Depends(current_user)):
    return await create_bill(supplier_id,body,user)


@router.post('/{supplier_id}/invoices/{bill_id}/decision',response_model=Result)
async def supplier_invoice_decision(supplier_id:str,bill_id:str,body:SupplierBillDecision,user=Depends(current_user)):
    return await decide_bill(supplier_id,bill_id,body,user)


from shop_supplier_invoices import SupplierPaymentRecord,SupplierPaymentDecision,record_supplier_payment,decide_supplier_payment


@router.get('/{supplier_id}/invoices/{bill_id}/payments',response_model=Result)
async def supplier_invoice_payments(supplier_id:str,bill_id:str,page:int=Query(1,ge=1,le=10000),user=Depends(current_user)):
    await bill_access(user)
    if not await db.shop_supplier_invoices.find_one({'id':bill_id,'supplier_id':supplier_id},{'_id':0,'id':1}):
        fail(404,'SUPPLIER_INVOICE_NOT_FOUND','Supplier invoice not found.')
    query={'supplier_id':supplier_id,'bill_id':bill_id}
    rows=await db.shop_supplier_payment_evidence.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).skip((page-1)*25).limit(25).to_list(25)
    return {'items':[bill_view(row) for row in rows],'total':await db.shop_supplier_payment_evidence.count_documents(query)}


@router.post('/{supplier_id}/invoices/{bill_id}/payments',response_model=Result)
async def supplier_payment_create(supplier_id:str,bill_id:str,body:SupplierPaymentRecord,user=Depends(current_user)):
    return await record_supplier_payment(supplier_id,bill_id,body,user)


@router.post('/{supplier_id}/invoices/{bill_id}/payments/{payment_id}/decision',response_model=Result)
async def supplier_payment_decision(supplier_id:str,bill_id:str,payment_id:str,body:SupplierPaymentDecision,user=Depends(current_user)):
    return await decide_supplier_payment(supplier_id,bill_id,payment_id,body,user)
