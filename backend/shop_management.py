import re
from datetime import date,datetime,time,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Depends,Query
from pydantic import Field,model_validator
from core import db,Input,Result,now,fail,audit,permissions
from auth import current_user
from shop_policy import action,order_scope,order_record,order_projection,PROFILES

router=APIRouter(prefix='/shop/management')

@router.get('/dashboard',response_model=Result)
async def dashboard(start:date|None=None,end:date|None=None,user=Depends(current_user)):
    await action(user,'shop.view');end=end or datetime.now(timezone.utc).date();start=start or end-timedelta(days=29)
    if start>end:fail(422,'INVALID_PERIOD','Start date must not follow the end date.')
    data={'period':{'start':start.isoformat(),'end':end.isoformat()},'products':{},'orders':{},'finance':None}
    if 'shop.products.view' in permissions(user):
        for status in ('published','draft','archived','discontinued'):data['products'][status]=await db.products.count_documents({'status':status})
        data['products']['unclassified']=await db.products.count_documents({'product_type':'unclassified'})
    if 'shop.orders.view' in permissions(user):
        scope=await order_scope(user);period={'created_at':{'$gte':datetime.combine(start,time.min,timezone.utc).isoformat(),'$lt':datetime.combine(end+timedelta(days=1),time.min,timezone.utc).isoformat()}}
        query={'$and':[scope,period]};data['orders']['total']=await db.checkout_orders.count_documents(query)
        for status in ('pending','paid','failed','expired','refunded','partially_refunded'):data['orders'][status]=await db.checkout_orders.count_documents({'$and':[query,{'payment_status':status}]})
        if 'shop.pricing.view' in permissions(user):
            totals={}
            async for row in db.checkout_orders.find({'$and':[query,{'payment_status':{'$in':['paid','refunded','partially_refunded']}}]},{'_id':0}):
                currency=row.get('currency','EUR').upper();v=totals.setdefault(currency,{'gross_merchandise_minor':0,'discount_minor':0,'tax_minor':0,'refunded_minor':0,'net_collected_minor':0})
                v['gross_merchandise_minor']+=row.get('subtotal_minor',0);v['discount_minor']+=row.get('discount_minor',0);v['tax_minor']+=row.get('tax_minor',0);v['refunded_minor']+=row.get('refunded_minor',0)
                v['net_collected_minor']+=row.get('amount_total_minor',row.get('total_minor',0))-row.get('refunded_minor',0)
            data['finance']=totals
    data['definitions']={'gross_merchandise':'Sum of immutable merchandise subtotals on verified-paid/refunded orders created in the selected period.','net_collected':'Verified collected total including tax and shipping, less provider-confirmed refunds. Not a tax-exclusive net-sales figure.','currency':'Currencies are never added together.'}
    data['gates']={'checkout':False,'financial_posting':False,'paid_fulfilment':False,'guest_checkout':False}
    return data

def _order_query(scope,q='',customer_id='',dealer_org_id='',product_id='',assigned_user_id='',payment_status='',fulfilment_status='',start_date=None,end_date=None):
    clauses=[scope]
    if q.strip():
        term={'$regex':re.escape(q.strip()[:100]),'$options':'i'}
        clauses.append({'$or':[{'id':term},{'order_no':term},{'customer_id':term},{'buyer_customer_id':term},{'dealer_org_id':term},
            {'items.sku':term},{'items.title':term},{'items.name':term}]})
    if customer_id:clauses.append({'$or':[{'customer_id':customer_id},{'buyer_customer_id':customer_id}]})
    if dealer_org_id:clauses.append({'dealer_org_id':dealer_org_id})
    if product_id:clauses.append({'items.product_id':product_id})
    if assigned_user_id:clauses.append({'assigned_user_id':assigned_user_id})
    if payment_status:clauses.append({'payment_status':payment_status})
    if fulfilment_status:clauses.append({'fulfilment_status':fulfilment_status})
    if start_date:clauses.append({'created_at':{'$gte':datetime.combine(start_date,time.min,timezone.utc).isoformat()}})
    if end_date:clauses.append({'created_at':{'$lt':datetime.combine(end_date+timedelta(days=1),time.min,timezone.utc).isoformat()}})
    return {'$and':clauses}


async def _order_view(row,user):
    result=order_projection(row,user)
    if 'customer.read' in permissions(user):
        customer_id=row.get('buyer_customer_id') or row.get('customer_id')
        if customer_id:
            customer=await db.customers.find_one({'id':customer_id},{'_id':0,'business_name':1,'full_name':1})
            if customer:result['customer_name']=customer.get('business_name') or customer.get('full_name') or ''
    return result


@router.get('/orders')
async def orders(q:str=Query(default='',max_length=100),customer_id:str=Query(default='',max_length=128),dealer_org_id:str=Query(default='',max_length=128),product_id:str=Query(default='',max_length=128),assigned_user_id:str=Query(default='',max_length=128),
    payment_status:Literal['','pending','paid','failed','expired','refunded','partially_refunded']='',
    fulfilment_status:Literal['','not_started','pending','processing','partially_fulfilled','fulfilled','shipped','completed','cancelled']='',
    start_date:date|None=None,end_date:date|None=None,page:int|None=Query(default=None,ge=1),page_size:int|None=Query(default=None,ge=1,le=100),user=Depends(current_user)):
    if start_date and end_date and start_date>end_date:fail(422,'INVALID_PERIOD','Start date must not follow the end date.')
    scope=await order_scope(user)
    query=_order_query(scope,q,customer_id,dealer_org_id,product_id,assigned_user_id,payment_status,fulfilment_status,start_date,end_date)
    total=await db.checkout_orders.count_documents(query)
    paginated=page is not None or page_size is not None
    if not paginated:
        rows=await db.checkout_orders.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).limit(200).to_list(200)
        return [await _order_view(row,user) for row in rows]
    page=page or 1;page_size=page_size or 25
    rows=await db.checkout_orders.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).skip((page-1)*page_size).limit(page_size).to_list(page_size)
    return {'items':[await _order_view(row,user) for row in rows],'total':total,'page':page,'page_size':page_size}

@router.get('/orders/{id}',response_model=Result)
async def order(id:str,user=Depends(current_user)):return await _order_view(await order_record(user,id),user)


class OrderInternalNote(Input):
    note:str=Field(default='',max_length=4000)
    revision:int=Field(ge=0)


@router.put('/orders/{id}/internal-note',response_model=Result)
async def update_order_internal_note(id:str,body:OrderInternalNote,user=Depends(current_user)):
    scope=await order_scope(user,'shop.orders.manage')
    old=await db.checkout_orders.find_one({'$and':[scope,{'id':id}]},{'_id':0,'id':1,'internal_note':1,'note_revision':1})
    if not old:fail(404,'NOT_FOUND','Order not found.')
    revision=int(old.get('note_revision',0))
    if revision!=body.revision:fail(409,'VERSION_CONFLICT','Order notes changed. Reload before saving.')
    note=body.note.strip()
    query={'id':id}
    if revision==0:query['$or']=[{'note_revision':0},{'note_revision':{'$exists':False}}]
    else:query['note_revision']=revision
    result=await db.checkout_orders.update_one({'$and':[scope,query]},{'$set':{'internal_note':note,'updated_at':now()},'$inc':{'note_revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Order notes changed. Reload before saving.')
    await audit(user,'shop.order_internal_note_updated','checkout_order',id,before={'note':old.get('internal_note','')},after={'note':note})
    row=await db.checkout_orders.find_one({'$and':[scope,{'id':id}]},{'_id':0})
    return await _order_view(row,user)

@router.get('/settings',response_model=Result)
async def settings(user=Depends(current_user)):
    await action(user,'shop.settings.manage');r=await db.shop_settings.find_one({'id':'shop'},{'_id':0});return {**r,'permission_profiles':{k:sorted(v) for k,v in PROFILES.items()}}

class ShopSettings(Input):
    revision:int=Field(ge=1)
    storefront_enabled:bool
    price_precedence:list[str]
    reason:str=Field(min_length=5,max_length=1000)
    @model_validator(mode='after')
    def precedence(self):
        if len(self.price_precedence)!=6 or set(self.price_precedence)!={'customer','dealer','tier','quantity','promotion','retail'} or self.price_precedence[-1]!='retail':raise ValueError('Use each pricing source once; retail is the final fallback.')
        return self

@router.put('/settings',response_model=Result)
async def save_settings(body:ShopSettings,user=Depends(current_user)):
    await action(user,'shop.settings.manage')
    result=await db.shop_settings.update_one({'id':'shop','revision':body.revision},{'$set':{'storefront_enabled':body.storefront_enabled,'price_precedence':body.price_precedence,'updated_at':now()},'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Shop settings changed. Reload first.')
    await audit(user,'shop.settings_updated','shop_settings','shop',after={'reason':body.reason});return await settings(user)
