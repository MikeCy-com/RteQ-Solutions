"""Shop view of the authoritative Customer 360 license records."""
import re
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query

from auth import current_user
from core import Result, customer_scope, db, now, rate_limit, fail
from shop_policy import action, order_scope
from customer360_policy import authorize
from shop_license_fulfilment import LicenseFulfil, fulfil_paid_license, KINDS, _expiry
from datetime import datetime, timezone
from shop_license_refund import LicenceCorrection, correct_refunded_licence

router = APIRouter(prefix='/shop/management')

LICENSE_COLLECTIONS = {
    'updates': 'update_licenses',
    'support-licenses': 'entitlements',
    'subscriptions': 'subscriptions',
}
LICENSE_FIELDS = {
    '_id': 0,
    'id': 1,
    'customer_id': 1,
    'name': 1,
    'license_type': 1,
    'tool_id': 1,
    'starts_at': 1,
    'ends_at': 1,
    'status': 1,
    'purchase_reference': 1,
    'created_at': 1,
}


def _record_query(customer_ids, kind, status, search, at):
    clauses = [{'customer_id': {'$in': customer_ids}}]
    if kind == 'support-licenses':
        clauses.extend(({'type': {'$in': ['support', 'Support']}}, {'migrated_to': {'$exists': False}}))
    if status in ('expiring_7', 'expiring_30', 'expiring_60', 'expiring_90'):
        until = datetime.fromisoformat(at) + timedelta(days=int(status.split('_')[1]))
        clauses.extend(({'status': 'active'}, {'starts_at': {'$lte': at}},
                        {'ends_at': {'$gt': at, '$lte': until.isoformat()}}))
    elif status == 'active':
        clauses.extend(({'status': 'active'}, {'starts_at': {'$lte': at}}, {'ends_at': {'$gt': at}}))
    elif status == 'scheduled':
        clauses.extend(({'status': 'active'}, {'starts_at': {'$gt': at}}))
    elif status == 'expired':
        clauses.append({'$or': [{'status': 'expired'}, {'status': 'active', 'ends_at': {'$lte': at}}]})
    elif status in ('suspended', 'cancelled'):
        clauses.append({'status': status})
    if search:
        expression = re.compile(re.escape(search), re.IGNORECASE)
        clauses.append({'$or': [
            {'name': expression}, {'purchase_reference': expression},
            {'customer_id': expression}, {'id': expression},
        ]})
    return {'$and': clauses}


def _effective_status(row, at):
    if row.get('status') == 'active':
        if row.get('starts_at', '') > at:
            return 'scheduled'
        if row.get('ends_at', '9999') <= at:
            return 'expired'
    return row.get('status', 'active')


@router.get('/licenses', response_model=Result)
async def shop_license_records(
    kind: Literal['all', 'updates', 'support-licenses', 'subscriptions'] = 'all',
    status: Literal['', 'active', 'scheduled', 'expired', 'suspended', 'cancelled', 'expiring_7', 'expiring_30', 'expiring_60', 'expiring_90'] = '',
    q: str = Query(default='', max_length=100),
    skip: int = Query(default=0, ge=0, le=2000),
    limit: int = Query(default=50, ge=1, le=100),
    user=Depends(current_user),
):
    """Return a minimal cross-customer projection within existing license access scope."""
    await action(user, 'shop.licenses.view')
    customer_query = await customer_scope(user, 'licenses.read')
    customer_filter = {'$and': [customer_query, {'onboarding_state': {'$ne': 'pending'}}]}
    customer_ids = await db.customers.distinct('id', customer_filter)
    if not customer_ids:
        return {'items': [], 'total': 0, 'skip': skip, 'limit': limit, 'has_more': False}

    search = q.strip()
    matching_customer_ids = []
    if search:
        expression = re.compile(re.escape(search), re.IGNORECASE)
        matching_customer_ids = await db.customers.distinct('id', {'$and': [customer_filter, {'$or': [
            {'id': expression}, {'business_name': expression}, {'full_name': expression}, {'name': expression},
        ]}]})

    at = now()
    kinds = [kind] if kind != 'all' else list(LICENSE_COLLECTIONS)
    rows = []
    total = 0
    fetch_count = skip + limit
    expiring = status.startswith('expiring_')
    order = [('ends_at', 1), ('id', 1)] if expiring else [('created_at', -1), ('id', -1)]
    for record_kind in kinds:
        query = _record_query(customer_ids, record_kind, status, '', at)
        if search:
            expression = re.compile(re.escape(search), re.IGNORECASE)
            query['$and'].append({'$or': [
                {'name': expression}, {'purchase_reference': expression},
                {'customer_id': expression}, {'id': expression},
                {'customer_id': {'$in': matching_customer_ids}},
            ]})
        collection = db[LICENSE_COLLECTIONS[record_kind]]
        total += await collection.count_documents(query)
        found = await collection.find(query, LICENSE_FIELDS).sort(order).limit(fetch_count).to_list(fetch_count)
        for row in found:
            row['kind'] = record_kind
            row['effective_status'] = _effective_status(row, at)
            rows.append(row)

    sort_field = 'ends_at' if expiring else 'created_at'
    rows.sort(key=lambda row: (row.get(sort_field) or '', row['kind'], row['id']), reverse=not expiring)
    page = rows[skip:skip + limit]
    customer_names = await db.customers.find(
        {'id': {'$in': list({row['customer_id'] for row in page})}},
        {'_id': 0, 'id': 1, 'business_name': 1, 'full_name': 1, 'name': 1},
    ).to_list(len(page)) if page else []
    names = {row['id']: row.get('business_name') or row.get('full_name') or row.get('name') or row['id'] for row in customer_names}
    # A licence reader can see the same minimal tool name as in Customer 360.
    # Join on both identifiers, even when two customers share a legacy tool ID.
    pairs = [{'customer_id': row['customer_id'], 'id': row['tool_id']} for row in page if row.get('tool_id')]
    tools = await db.customer_tools.find({'$or': pairs}, {'_id': 0, 'id': 1, 'customer_id': 1, 'name': 1}).to_list(len(pairs)) if pairs else []
    tool_names = {(tool['customer_id'], tool['id']): tool.get('name') for tool in tools}
    for row in page:
        row['tool_name'] = tool_names.get((row['customer_id'], row.get('tool_id')))
        row['customer_name'] = names.get(row['customer_id'], row['customer_id'])
    return {'items': page, 'total': total, 'skip': skip, 'limit': limit, 'has_more': skip + len(page) < total}


@router.get('/orders/{order_id}/license-grants', response_model=Result)
async def order_license_grants(order_id:str,user=Depends(current_user)):
    scope=await order_scope(user,'shop.licenses.assign')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0,
        'customer_id':1,'license_grants':1,'license_fulfilments':1,'license_fulfilment_status':1,'payment_status':1,
        'license_auto_review_required':1,'license_refund_corrections':1,'fulfilment_status':1})
    if not order:
        fail(404,'NOT_FOUND','Order not found.')
    await authorize(user,order['customer_id'],'licenses.write')
    order['license_fulfilments']=[_receipt_view(item) for item in order.get('license_fulfilments') or []]
    return order


def _receipt_view(item):
    return {k:item[k] for k in ('grant_key','kind','license_id','tool_id','renew_license_id','ends_at','fulfilled_at')
            if k in item}


@router.get('/orders/{order_id}/license-grants/options',response_model=Result)
async def grant_options(order_id:str,grant_key:str=Query(min_length=1,max_length=240),
                        tool_id:str|None=Query(default=None,max_length=128),
                        q:str=Query(default='',max_length=100),user=Depends(current_user)):
    """Read-only suggestions. The activation transaction separately verifies the selection."""
    scope=await order_scope(user,'shop.licenses.assign')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},
        {'_id':0,'customer_id':1,'payment_status':1,'license_grants':1,'license_fulfilments.grant_key':1})
    if not order:
        fail(404,'NOT_FOUND','Order not found.')
    cid=order['customer_id']
    await authorize(user,cid,'licenses.write')
    grant=next((g for g in order.get('license_grants',[]) if g['key']==grant_key),None)
    if not grant or grant.get('kind') not in KINDS:
        fail(404,'LICENSE_GRANT_NOT_FOUND','Purchased entitlement not found.')
    if order.get('payment_status')!='paid' or any(r.get('grant_key')==grant_key for r in order.get('license_fulfilments',[])):
        fail(409,'LICENSE_ORDER_CHANGED','Refresh the order before reviewing activation.')
    if grant['requires_tool']:
        query={'customer_id':cid,'status':'active','product_id':{'$in':grant['eligible_product_ids']}}
        if not tool_id:
            if q.strip():
                term=re.compile(re.escape(q.strip()),re.IGNORECASE)
                query['$or']=[{'name':term},{'serial_number':term},{'id':term}]
            tools=await db.customer_tools.find(query,{'_id':0,'id':1,'name':1,'serial_number':1}).sort(
                [('name',1),('id',1)]).limit(51).to_list(51)
            return {'tools':tools[:50],'more':len(tools)>50}
        if not await db.customer_tools.find_one({**query,'id':tool_id},{'_id':0,'id':1}):
            fail(404,'TOOL_NOT_ELIGIBLE','An active compatible purchased tool was not found.')
    elif tool_id is not None:
        fail(422,'TOOL_NOT_REQUIRED','This coverage is customer-wide.')
    collection=db[KINDS[grant['kind']]]
    definition=grant['definition_id']
    target={'customer_id':cid,'tool_id':tool_id}
    overlap=await collection.find_one({**target,'status':'active','ends_at':{'$gt':now()},
        '$or':[{'license_definition_id':definition},{'name':grant['name']}]},{'_id':0,'id':1})
    candidates=[]
    if grant['renewal_behavior'] in ('extend','restart'):
        match={**target,'license_definition_id':definition,'license_type':definition,
               'name':grant['name'],'status':{'$in':['active','expired']}}
        if overlap:
            match['id']=overlap['id']
        rows=await collection.find(match,{'_id':0,'id':1,'ends_at':1}).sort(
            [('ends_at',-1),('id',1)]).limit(51).to_list(51)
        for row in rows:
            end=_expiry(row.get('ends_at'))
            if grant['renewal_behavior']=='restart' and end>datetime.now(timezone.utc):
                continue
            candidates.append({'id':row['id'],'ends_at':end.isoformat()})
    return {'renewals':candidates[:50],'more':len(candidates)>50,'requires_renewal':bool(overlap)}


@router.post('/orders/{order_id}/license-grants/fulfil',response_model=Result)
async def fulfil_order_license(order_id:str,body:LicenseFulfil,user=Depends(current_user)):
    scope=await order_scope(user,'shop.licenses.assign')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0,'customer_id':1})
    if not order:
        fail(404,'NOT_FOUND','Order not found.')
    await authorize(user,order['customer_id'],'licenses.write')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','A verified MFA session is required.')
    await rate_limit('shop-license-fulfil:'+user['id'],20,60)
    return _receipt_view(await fulfil_paid_license(order_id,body,user,{'$and':[scope,{'customer_id':order['customer_id']}]}))


@router.post('/orders/{order_id}/license-grants/refund-correction',response_model=Result)
async def correct_order_license(order_id:str,body:LicenceCorrection,user=Depends(current_user)):
    scope=await order_scope(user,'shop.licenses.revoke')
    order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0,'customer_id':1})
    if not order:fail(404,'NOT_FOUND','Order not found.')
    await authorize(user,order['customer_id'],'licenses.write')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','A verified MFA session is required.')
    await rate_limit('shop-license-correction:'+user['id'],20,60)
    return await correct_refunded_licence(order_id,body,user,{'$and':[scope,{'customer_id':order['customer_id']}]})
