from datetime import date,datetime,time,timezone,timedelta
from fastapi import APIRouter,Depends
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

@router.get('/orders',response_model=list[Result])
async def orders(customer_id:str='',payment_status:str='',user=Depends(current_user)):
    scope=await order_scope(user);query={'$and':[scope]}
    if customer_id:query['$and'].append({'customer_id':customer_id})
    if payment_status:query['$and'].append({'payment_status':payment_status})
    rows=await db.checkout_orders.find(query,{'_id':0}).sort('created_at',-1).limit(200).to_list(200)
    return [order_projection(r,user) for r in rows]

@router.get('/orders/{id}',response_model=Result)
async def order(id:str,user=Depends(current_user)):return order_projection(await order_record(user,id),user)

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