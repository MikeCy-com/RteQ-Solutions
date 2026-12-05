import re
from datetime import date,datetime,time,timezone,timedelta
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from fastapi import APIRouter,Depends,Query
from pydantic import Field,model_validator
from core import db,Input,Result,now,fail,audit,permissions,uid
from auth import current_user
from shop_policy import action,order_scope,order_record,order_projection,PROFILES
from shop_inventory import inventory_status_counts

router=APIRouter(prefix='/shop/management')


def _net_collected_minor(order):
    total=order.get('amount_total_minor')
    if total is None:total=order.get('total_minor',0)
    return (total or 0)-(order.get('refunded_minor',0) or 0)


def _report_zone(user):
    try:return ZoneInfo(user.get('timezone') or 'Europe/Nicosia')
    except (ZoneInfoNotFoundError,TypeError):return ZoneInfo('Europe/Nicosia')


def _report_window(start,end,user):
    zone=_report_zone(user)
    first=datetime.combine(start,time.min,tzinfo=zone).astimezone(timezone.utc)
    after=datetime.combine(end+timedelta(days=1),time.min,tzinfo=zone).astimezone(timezone.utc)
    return first.isoformat(),after.isoformat()


def _best_sellers_pipeline(scope,start_at,end_at,include_amounts=True):
    group={'_id': {
        'product_id': '$items.product_id',
        'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}},
    },
        'title': {'$first': {
            'en': {'$ifNull': ['$items.title_localized.en', '$items.title']},
            'el': {'$ifNull': ['$items.title_localized.el', '$items.title']},
        }},
        'sku': {'$first': {'$ifNull': ['$items.sku', '']}},
        'units_sold': {'$sum': {'$ifNull': ['$items.quantity', 0]}},
    }
    if include_amounts:
        group['gross_merchandise_minor']={'$sum': {'$multiply': [
            {'$ifNull': ['$items.price_minor', 0]}, {'$ifNull': ['$items.quantity', 0]},
        ]}}
    sort={'units_sold': -1}
    if include_amounts:
        sort['gross_merchandise_minor']=-1
    sort['_id.product_id']=1
    sort['_id.currency']=1
    return [
        {'$match': {'$and': [scope, {'created_at': {'$gte': start_at, '$lt': end_at}},
                             {'verified_source': 'provider_api'}, {'payment_status': 'paid'}]}},
        {'$unwind': '$items'},
        {'$match': {'items.product_id': {'$type': 'string'}}},
        {'$group': group},
        {'$sort': sort},
        {'$limit': 10},
        {'$project': {
            '_id': 0, 'product_id': '$_id.product_id', 'currency': '$_id.currency',
            'title': 1, 'sku': 1, 'units_sold': 1,
            **({'gross_merchandise_minor': 1} if include_amounts else {}),
        }},
    ]


def _taxonomy_sales_pipeline(scope,start_at,end_at,dimension,include_amounts=True):
    if dimension=='brand':
        taxonomy_field='brand_id';collection='brands';unassigned={'en':'Unassigned brand','el':'Χωρίς μάρκα'}
    elif dimension=='category':
        taxonomy_field='category_ids';collection='product_categories';unassigned={'en':'Unassigned category','el':'Χωρίς κατηγορία'}
    else:
        raise ValueError('Unsupported Shop taxonomy report dimension.')
    group={'_id': {
        'taxonomy_id': f'$items.{taxonomy_field}' if dimension=='brand' else '$items.category_ids',
        'currency': {'$toUpper': {'$ifNull': ['$currency', 'EUR']}},
    }, 'units_sold': {'$sum': {'$ifNull': ['$items.quantity', 0]}}}
    if include_amounts:
        group['gross_merchandise_minor']={'$sum': {'$multiply': [
            {'$ifNull': ['$items.price_minor', 0]}, {'$ifNull': ['$items.quantity', 0]},
        ]}}
    sort={'units_sold': -1}
    if include_amounts:
        sort['gross_merchandise_minor']=-1
    sort['_id.taxonomy_id']=1;sort['_id.currency']=1
    pipeline=[
        {'$match': {'$and': [scope, {'created_at': {'$gte': start_at, '$lt': end_at}},
                             {'verified_source': 'provider_api'}, {'payment_status': 'paid'}]}},
        {'$unwind': '$items'},
        {'$match': {'items.product_id': {'$type': 'string'}}},
    ]
    if dimension=='category':
        pipeline.extend([
            {'$set': {'items.category_ids': {'$setUnion': [{'$ifNull': ['$items.category_ids', []]}, []]}}},
            {'$unwind': {'path': '$items.category_ids', 'preserveNullAndEmptyArrays': True}},
        ])
    pipeline.extend([
        {'$group': group},
        {'$sort': sort},
        {'$lookup': {'from': collection, 'localField': '_id.taxonomy_id', 'foreignField': 'id', 'as': 'taxonomy_record'}},
        {'$set': {'taxonomy_record': {'$arrayElemAt': ['$taxonomy_record', 0]}}},
        {'$project': {
            '_id': 0, 'taxonomy_id': '$_id.taxonomy_id', 'title': {'$ifNull': ['$taxonomy_record.title', unassigned]},
            'currency': '$_id.currency', 'units_sold': 1,
            **({'gross_merchandise_minor': 1} if include_amounts else {}),
        }},
    ])
    return pipeline


def _add_dealer_revenue(totals,order,currency):
    dealer_id=order.get('dealer_org_id')
    if not dealer_id:return
    dealer=totals.setdefault((dealer_id,currency),{'dealer_org_id':dealer_id,'currency':currency,'orders':0,'net_collected_minor':0})
    dealer['orders']+=1;dealer['net_collected_minor']+=_net_collected_minor(order)


@router.get('/dashboard',response_model=Result)
async def dashboard(start:date|None=None,end:date|None=None,user=Depends(current_user)):
    await action(user,'shop.view');zone=_report_zone(user);end=end or datetime.now(zone).date();start=start or end-timedelta(days=29)
    if start>end:fail(422,'INVALID_PERIOD','Start date must not follow the end date.')
    data={'period':{'start':start.isoformat(),'end':end.isoformat()},'products':{},'orders':{},'inventory':None,'best_sellers':None,'taxonomy_sales':None,'finance':None,'dealer_revenue':[],'provider_collections':[]}
    if 'shop.products.view' in permissions(user):
        for status in ('published','draft','archived','discontinued'):data['products'][status]=await db.products.count_documents({'status':status})
        data['products']['unclassified']=await db.products.count_documents({'product_type':'unclassified'})
    if 'shop.orders.view' in permissions(user):
        scope=await order_scope(user);start_at,end_at=_report_window(start,end,user);period={'created_at':{'$gte':start_at,'$lt':end_at}}
        query={'$and':[scope,period]};data['orders']['total']=await db.checkout_orders.count_documents(query)
        for status in ('pending','paid','failed','expired','refunded','partially_refunded'):data['orders'][status]=await db.checkout_orders.count_documents({'$and':[query,{'payment_status':status}]})
        if 'shop.pricing.view' in permissions(user):
            totals={};dealer_totals={};provider_totals={}
            async for row in db.checkout_orders.find({'$and':[query,{'payment_status':{'$in':['paid','refunded','partially_refunded']}}]},{'_id':0}):
                currency=row.get('currency','EUR').upper();v=totals.setdefault(currency,{'gross_merchandise_minor':0,'discount_minor':0,'tax_minor':0,'refunded_minor':0,'net_collected_minor':0})
                net_collected=_net_collected_minor(row)
                v['gross_merchandise_minor']+=row.get('subtotal_minor',0);v['discount_minor']+=row.get('discount_minor',0);v['tax_minor']+=row.get('tax_minor',0);v['refunded_minor']+=row.get('refunded_minor',0)
                v['net_collected_minor']+=net_collected
                _add_dealer_revenue(dealer_totals,row,currency)
                provider=row.get('provider')
                if provider in ('stripe','revolut'):
                    key=(provider,currency)
                    bucket=provider_totals.setdefault(key,{
                        'provider':provider,'provider_name':'Revolut Business' if provider=='revolut' else 'Stripe',
                        'currency':currency,'orders':0,'gross_collected_minor':0,
                        'refunded_minor':0,'net_collected_minor':0,
                    })
                    bucket['orders']+=1
                    bucket['gross_collected_minor']+=row.get('amount_total_minor') or row.get('checkout_subtotal_minor',0)
                    bucket['refunded_minor']+=row.get('refunded_minor',0) or 0
                    bucket['net_collected_minor']+=net_collected
            data['finance']=totals
            data['provider_collections']=[item for _,item in sorted(provider_totals.items())]
            dealer_ids=list({dealer_id for dealer_id,_currency in dealer_totals})
            organizations=await db.organizations.find({'id':{'$in':dealer_ids}},{'_id':0,'id':1,'name':1}).to_list(len(dealer_ids)) if dealer_ids else []
            organization_names={organization['id']:organization.get('name') or organization['id'] for organization in organizations}
            data['dealer_revenue']=[{**dealer,'dealer_name':organization_names.get(dealer['dealer_org_id'],dealer['dealer_org_id'])}
                for dealer in sorted(dealer_totals.values(),key=lambda item:(organization_names.get(item['dealer_org_id'],item['dealer_org_id']).casefold(),item['currency']))]
        if 'shop.reports.view' in permissions(user):
            data['best_sellers']=await db.checkout_orders.aggregate(
                _best_sellers_pipeline(scope,start_at,end_at,'shop.pricing.view' in permissions(user)),
                allowDiskUse=True,
            ).to_list(10)
            data['taxonomy_sales']={}
            for dimension in ('category','brand'):
                data['taxonomy_sales'][dimension]=await db.checkout_orders.aggregate(
                    _taxonomy_sales_pipeline(scope,start_at,end_at,dimension,'shop.pricing.view' in permissions(user)),
                    allowDiskUse=True,
                ).to_list(None)
    if 'shop.inventory.view' in permissions(user):
        data['inventory']=await inventory_status_counts()
    data['definitions']={'gross_merchandise':'Sum of immutable merchandise subtotals on verified-paid/refunded orders created in the selected period.','net_collected':'Verified collected total including tax and shipping, less provider-confirmed refunds. Not a tax-exclusive net-sales figure.','dealer_revenue':'Net collected on verified-paid/refunded dealer-channel orders. Includes tax and shipping and is not a dealer payout, commission, or revenue-share calculation.','best_sellers':'Top items by units on provider-verified paid online-shop orders in the selected period. Fully or partially refunded orders are excluded; product quantities and merchandise value use immutable checkout line snapshots and are not adjusted by product-level returns. Currency amounts are shown separately.','taxonomy_sales':'Sales by brand or product category on provider-verified paid online-shop orders. Brand and category IDs come from the checkout line snapshot. Older lines without taxonomy IDs appear as unassigned. Current directory labels are displayed. Products assigned to multiple categories count once in each category, so category totals are not additive. Fully or partially refunded orders are excluded. Currency amounts are shown separately.','currency':'Currencies are never added together.','provider_collections':'Verified online Shop collections by Stripe or Revolut; excludes invoice links and POS sales. Amounts are order totals less confirmed refunds, not payouts or merchant settlement.'}
    data['gates']={'checkout':False,'financial_posting':False,'paid_fulfilment':False,'guest_checkout':False}
    return data

def _order_query(scope,q='',customer_id='',dealer_org_id='',product_id='',assigned_user_id='',payment_status='',fulfilment_status='',start_date=None,end_date=None,zone=timezone.utc,provider_verified=False,brand_id='',category_id='',brand_unassigned=False,category_unassigned=False):
    clauses=[scope]
    if q.strip():
        term={'$regex':re.escape(q.strip()[:100]),'$options':'i'}
        clauses.append({'$or':[{'id':term},{'order_no':term},{'customer_id':term},{'buyer_customer_id':term},{'dealer_org_id':term},
            {'items.sku':term},{'items.title':term},{'items.name':term}]})
    if customer_id:clauses.append({'$or':[{'customer_id':customer_id},{'buyer_customer_id':customer_id}]})
    if dealer_org_id:clauses.append({'dealer_org_id':dealer_org_id})
    if product_id:clauses.append({'items.product_id':product_id})
    if brand_id:clauses.append({'items.brand_id':brand_id})
    if category_id:clauses.append({'items.category_ids':category_id})
    if brand_unassigned:clauses.append({'$or':[{'items.brand_id':None},{'items.brand_id':{'$exists':False}}]})
    if category_unassigned:clauses.append({'$or':[{'items.category_ids':None},{'items.category_ids':{'$exists':False}},{'items.category_ids':[]}]})
    if assigned_user_id:clauses.append({'assigned_user_id':assigned_user_id})
    if payment_status:clauses.append({'payment_status':payment_status})
    if provider_verified:clauses.append({'verified_source':'provider_api'})
    if fulfilment_status:clauses.append({'fulfilment_status':fulfilment_status})
    if start_date:clauses.append({'created_at':{'$gte':datetime.combine(start_date,time.min,zone).astimezone(timezone.utc).isoformat()}})
    if end_date:clauses.append({'created_at':{'$lt':datetime.combine(end_date+timedelta(days=1),time.min,zone).astimezone(timezone.utc).isoformat()}})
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
    provider_verified:bool=False,
    brand_id:str=Query(default='',max_length=128),category_id:str=Query(default='',max_length=128),brand_unassigned:bool=False,category_unassigned:bool=False,
    fulfilment_status:Literal['','not_started','pending','processing','partially_fulfilled','fulfilled','shipped','completed','cancelled']='',
    start_date:date|None=None,end_date:date|None=None,page:int|None=Query(default=None,ge=1),page_size:int|None=Query(default=None,ge=1,le=100),user=Depends(current_user)):
    if start_date and end_date and start_date>end_date:fail(422,'INVALID_PERIOD','Start date must not follow the end date.')
    scope=await order_scope(user)
    query=_order_query(scope,q,customer_id,dealer_org_id,product_id,assigned_user_id,payment_status,fulfilment_status,start_date,end_date,_report_zone(user),provider_verified,brand_id,category_id,brand_unassigned,category_unassigned)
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
    await action(user,'shop.settings.manage')
    row=await db.shop_settings.find_one({'id':'shop'},{'_id':0}) or {}
    row['shipping_methods']=row.get('shipping_methods',[])
    return {**row,'permission_profiles':{k:sorted(v) for k,v in PROFILES.items()}}

class ShippingMethod(Input):
    id:str|None=Field(default=None,min_length=1,max_length=128)
    code:str=Field(min_length=2,max_length=32)
    name_en:str=Field(min_length=1,max_length=100)
    name_el:str=Field(min_length=1,max_length=100)
    carrier:str=Field(min_length=1,max_length=80)
    service_level:str=Field(min_length=1,max_length=80)
    countries:list[str]=Field(default_factory=lambda:['CY'],max_length=50)
    tracking_url_template:str=Field(default='',max_length=500)
    enabled:bool=False
    flat_rate_minor:int|None=Field(default=None,strict=True,ge=0,le=10000000)
    free_shipping_from_minor:int|None=Field(default=None,strict=True,gt=0,le=1000000000)
    rate_currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    @model_validator(mode='after')
    def validate_shipping_method(self):
        if self.free_shipping_from_minor is not None and self.flat_rate_minor is None:
            raise ValueError('Set a flat delivery rate before configuring free shipping.')
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{1,31}',self.code):raise ValueError('Use a lowercase shipping code with letters, numbers, hyphens or underscores.')
        for key in ('name_en','name_el','carrier','service_level'):
            value=getattr(self,key).strip()
            if not value:raise ValueError(f'{key} is required.')
            setattr(self,key,value)
        countries=[str(country).strip().upper() for country in self.countries]
        if not countries or len(set(countries))!=len(countries) or any(not re.fullmatch(r'[A-Z]{2}',country) for country in countries):raise ValueError('Use a unique list of two-letter destination country codes.')
        self.countries=countries
        template=self.tracking_url_template.strip()
        self.tracking_url_template=template
        if template:
            if template.count('{tracking_number}')!=1:raise ValueError('Tracking URL must contain exactly one {tracking_number} placeholder.')
            try:parsed=urlsplit(template.replace('{tracking_number}','RTEQ123'))
            except ValueError:raise ValueError('Enter a valid HTTPS tracking URL.')
            if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:raise ValueError('Tracking URL must use HTTPS and must not contain credentials.')
        return self

class ShippingMethodsUpdate(Input):
    revision:int=Field(ge=1)
    methods:list[ShippingMethod]=Field(max_length=40)
    reason:str=Field(min_length=5,max_length=1000)
    @model_validator(mode='after')
    def unique_methods(self):
        codes=[method.code for method in self.methods]
        ids=[method.id for method in self.methods if method.id]
        if len(codes)!=len(set(codes)) or len(ids)!=len(set(ids)):raise ValueError('Shipping method codes and IDs must be unique.')
        return self

@router.put('/settings/shipping-methods',response_model=Result)
async def save_shipping_methods(body:ShippingMethodsUpdate,user=Depends(current_user)):
    await action(user,'shop.settings.manage')
    current=await db.shop_settings.find_one({'id':'shop','revision':body.revision},{'_id':0,'revision':1,'shipping_methods':1})
    if not current:fail(409,'VERSION_CONFLICT','Shop settings changed. Reload before saving shipping methods.')
    methods=[]
    for method in body.methods:
        row=method.model_dump()
        if not row.get('id'):row['id']=uid()
        methods.append(row)
    previous=current.get('shipping_methods',[])
    if methods==previous:return await settings(user)
    result=await db.shop_settings.update_one({'id':'shop','revision':body.revision},{'$set':{'shipping_methods':methods,'updated_at':now()},'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Shop settings changed. Reload before saving shipping methods.')
    summary=lambda rows:[{k:method.get(k) for k in ('id','code','carrier','countries','enabled','flat_rate_minor','free_shipping_from_minor','rate_currency')} for method in rows]
    await audit(user,'shop.shipping_methods_updated','shop_settings','shop',before=summary(previous),after={'methods':summary(methods),'reason':body.reason})
    return await settings(user)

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
)
    @model_validator(mode='after')
    def validate_shipping_method(self):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{1,31}',self.code):raise ValueError('Use a lowercase shipping code with letters, numbers, hyphens or underscores.')
        for key in ('name_en','name_el','carrier','service_level'):
            value=getattr(self,key).strip()
            if not value:raise ValueError(f'{key} is required.')
            setattr(self,key,value)
        countries=[str(country).strip().upper() for country in self.countries]
        if not countries or len(set(countries))!=len(countries) or any(not re.fullmatch(r'[A-Z]{2}',country) for country in countries):raise ValueError('Use a unique list of two-letter destination country codes.')
        self.countries=countries
        template=self.tracking_url_template.strip()
        self.tracking_url_template=template
        if template:
            if template.count('{tracking_number}')!=1:raise ValueError('Tracking URL must contain exactly one {tracking_number} placeholder.')
            try:parsed=urlsplit(template.replace('{tracking_number}','RTEQ123'))
            except ValueError:raise ValueError('Enter a valid HTTPS tracking URL.')
            if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:raise ValueError('Tracking URL must use HTTPS and must not contain credentials.')
        return self

class ShippingMethodsUpdate(Input):
    revision:int=Field(ge=1)
    methods:list[ShippingMethod]=Field(max_length=40)
    reason:str=Field(min_length=5,max_length=1000)
    @model_validator(mode='after')
    def unique_methods(self):
        codes=[method.code for method in self.methods]
        ids=[method.id for method in self.methods if method.id]
        if len(codes)!=len(set(codes)) or len(ids)!=len(set(ids)):raise ValueError('Shipping method codes and IDs must be unique.')
        return self

@router.put('/settings/shipping-methods',response_model=Result)
async def save_shipping_methods(body:ShippingMethodsUpdate,user=Depends(current_user)):
    await action(user,'shop.settings.manage')
    current=await db.shop_settings.find_one({'id':'shop','revision':body.revision},{'_id':0,'revision':1,'shipping_methods':1})
    if not current:fail(409,'VERSION_CONFLICT','Shop settings changed. Reload before saving shipping methods.')
    methods=[]
    for method in body.methods:
        row=method.model_dump()
        if not row.get('id'):row['id']=uid()
        methods.append(row)
    previous=current.get('shipping_methods',[])
    if methods==previous:return await settings(user)
    result=await db.shop_settings.update_one({'id':'shop','revision':body.revision},{'$set':{'shipping_methods':methods,'updated_at':now()},'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Shop settings changed. Reload before saving shipping methods.')
    summary=lambda rows:[{k:method.get(k) for k in ('id','code','carrier','countries','enabled')} for method in rows]
    await audit(user,'shop.shipping_methods_updated','shop_settings','shop',before=summary(previous),after={'methods':summary(methods),'reason':body.reason})
    return await settings(user)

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
