import os,asyncio,hashlib,json,logging,re
from collections.abc import Mapping
from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Depends,Header,Request,Query,HTTPException
from pydantic import Field
from uuid import UUID
from urllib.parse import urlsplit
import stripe
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,client,Input,Result,document,now,fail,require,audit,customer_record,customer_scope,scoped_rows,ORIGIN,transaction,rate_limit,permissions,staff,digest
from payment_gateway import gateway,GATEWAYS,PaymentProviderError
from payment_status_policy import (claim_provider_poll,valid_public_session_id,status_client_key,
                                   PUBLIC_STATUS_IP_LIMIT,PROVIDER_STATUS_LIMIT)
from shop_pricing import resolve_price
from shop_promotions import apply_coupon, reserve_coupon, set_claim_status, release_expired_claims
from shop_stock_reservations import reserve_checkout_stock, settle_checkout_stock
from shop_finance import provider_tax_evidence, prepare_shop_finance

router=APIRouter();webhook_router=APIRouter()
class CartItem(Input):
    product_id:str
    variant_id:str|None=None
    quantity:int=Field(ge=1,le=20)
class CartShippingAddress(Input):
    name:str=Field(min_length=2,max_length=160)
    line1:str=Field(min_length=3,max_length=200)
    line2:str=Field(default='',max_length=200)
    city:str=Field(min_length=2,max_length=100)
    region:str=Field(default='',max_length=100)
    postal_code:str=Field(min_length=2,max_length=32)
    country_code:str=Field(pattern=r'^[A-Z]{2}$')

class Cart(Input):
    shipping_address:CartShippingAddress|None=None
    shipping_country:str|None=Field(default=None,pattern=r'^[A-Z]{2}list[CartItem]=Field(min_length=1,max_length=30)
    coupon_code:str|None=Field(default=None,min_length=3,max_length=40,pattern=r'^[A-Za-z0-9_-]+$')
    campaign_session_id:UUID|None=None
    campaign_consent:Literal[True]|None=None
    campaign_consent_version:Literal['v2']|None=None

class InvoicePaymentLinkCreate(Input):
    amount_minor:int|None=Field(default=None,ge=1,le=10000000000)
    expires_at:datetime|None=None

def line_taxonomy_snapshot(product):
    category_ids=product.get('category_ids') or []
    return {
        'brand_id':product.get('brand_id'),
        'category_ids':list(dict.fromkeys(value for value in category_ids if isinstance(value,str) and value)),
    }

SHIPPABLE_PRODUCT_TYPES={'physical','accessory'}

def checkout_shipping_countries(settings):
    """Return enabled carrier destinations in Stripe's ISO country-code format."""
    methods=settings.get('shipping_methods',[]) if isinstance(settings,dict) else []
    countries={
        str(country).strip().upper()
        for method in methods if isinstance(method,dict) and method.get('enabled')
        for country in method.get('countries',[])
        if isinstance(country,str) and re.fullmatch(r'[A-Za-z]{2}',country.strip())
    }
    return sorted(countries)

def verified_checkout_shipping_address(session,allowed_countries):
    """Normalize only a provider-collected shipping address; never use billing data."""
    def as_mapping(value):
        if isinstance(value,Mapping):return value
        converter=getattr(value,'to_dict_recursive',None)
        if callable(converter):
            try:value=converter()
            except Exception:return None
        return value if isinstance(value,Mapping) else None

    session=as_mapping(session)
    if session is None:return None
    details=as_mapping(session.get('shipping_details'))
    address=as_mapping(details.get('address')) if details is not None else None
    if address is None:return None
    country=str(address.get('country') or '').strip().upper()
    allowed={str(value).strip().upper() for value in allowed_countries if isinstance(value,str)}
    if not re.fullmatch(r'[A-Z]{2}',country) or country not in allowed:return None

    def clean(value,limit):
        if not isinstance(value,str):return ''
        value=value.strip()
        if any(ord(character)<32 and character not in '\t' for character in value):return ''
        return value[:limit]

    name=clean(details.get('name'),160)
    line1=clean(address.get('line1'),200)
    city=clean(address.get('city'),100)
    postal_code=clean(address.get('postal_code'),32)
    if not all((name,line1,city,postal_code)):return None
    return {
        'name':name,'line1':line1,'line2':clean(address.get('line2'),200),
        'city':city,'region':clean(address.get('state'),100),'postal_code':postal_code,
        'country':country,'country_code':country,
    }

async def quote_items(items,customer_id=None,dealer_org_id=None):
    if len({(x.product_id,x.variant_id) for x in items})!=len(items):fail(422,'DUPLICATE_ITEM','Each product configuration must appear only once.')
    lines=[]
    for item in items:
        row=await db.products.find_one({'id':item.product_id,'publication':{'$type':'object'}},{'_id':0,'id':1,'publication':1,'brand_id':1,'category_ids':1,'product_type':1})
        if not row:fail(409,'PRODUCT_UNAVAILABLE','A product is no longer published.')
        p=row['publication']
        variants=[v for v in p.get('variants',[]) if v.get('status','active')=='active']
        variant=next((v for v in variants if v.get('id')==item.variant_id),None) if item.variant_id else None
        if p.get('purchase_mode')!='purchase':fail(409,'ENQUIRY_ONLY','This product requires an approved quote before purchase.')
        if variants and not item.variant_id:fail(422,'VARIANT_REQUIRED','Choose a product configuration before purchase.')
        if item.variant_id and not variant:fail(409,'VARIANT_UNAVAILABLE','This product configuration is no longer available.')
        if not variant and not variants and p.get('price_minor',0)<=0:fail(409,'ENQUIRY_ONLY','This product requires an approved quote before purchase.')
        pricing=await resolve_price({**p,'id':row['id'],'category_ids':row.get('category_ids',[])},variant,item.quantity,customer_id,dealer_org_id)
        if pricing['unit_price_minor']<=0:fail(409,'PRICE_UNAVAILABLE','This product configuration does not have an approved purchase price.')
        lines.append({'product_id':item.product_id,'title':p['title']['en'],'title_localized':p['title'],'quantity':item.quantity,
            'product_type':row.get('product_type') or p.get('product_type') or 'unclassified',
            'price_minor':pricing['unit_price_minor'],'currency':pricing['currency'],'price_rule_id':pricing['rule_id'],'price_source':pricing['price_source'],
            'featured':bool(p.get('featured')),
            **({'variant_id':variant['id'],'variant_sku':variant.get('sku'),'variant_name':variant.get('name',{}),'variant_attributes':variant.get('attributes',{})} if variant else {}),
            'image':p.get('image'),'sku':p.get('sku'),**line_taxonomy_snapshot({**p,'brand_id':row.get('brand_id',p.get('brand_id')),'category_ids':row.get('category_ids',p.get('category_ids',[]))})})
    return lines

@router.post('/shop/quote',response_model=Result)
async def quote(body:Cart):
    if body.coupon_code:
        fail(401,'CUSTOMER_ACCOUNT_REQUIRED','Sign in to apply a coupon.')
    lines=await quote_items(body.items)
    lines,promotion=await apply_coupon(lines,None)
    return quote_projection(lines,promotion)

def quote_projection(lines,promotion):
    # Pricing rule identifiers are retained only on the eventual order snapshot.
    public_lines=[{key:value for key,value in line.items() if key not in ('price_rule_id','price_source','featured')} for line in lines]
    currency=lines[0]['currency'] if lines else 'EUR'
    if any(line['currency']!=currency for line in lines):fail(409,'MIXED_CURRENCY_CART','A cart must use one currency.')
    subtotal=sum(i['price_minor']*i['quantity'] for i in lines)
    discount=promotion.get('discount_minor',0)
    return {'items':public_lines,'subtotal_minor':subtotal,'discount_minor':discount,
        'payable_subtotal_minor':subtotal-discount,'promotion':promotion.get('promotion'),
        'currency':currency,'tax_calculated_at_checkout':True}

async def checkout_customer_context(user):
    cid=next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(403,'CUSTOMER_ACCOUNT_REQUIRED','Use a customer account to place an order.')
    customer=await customer_record(user,cid,'self.write')
    if customer['status']!='active':fail(403,'CUSTOMER_INACTIVE','Your customer account is inactive.')
    dealer_org_id=None
    if 'dealer' in user.get('roles',[]):
        dealer_org_id=user.get('organization_id')
        if not dealer_org_id or not await db.organizations.find_one({'id':dealer_org_id,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):
            fail(403,'DEALER_NOT_CONFIGURED','The dealer organization must be verified before checkout.')
    elif customer.get('owner_org_id') not in (None,'rteq'):
        dealer=await db.organizations.find_one({'id':customer['owner_org_id'],'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1})
        if not dealer:fail(409,'DEALER_NOT_FOUND','The customer dealer relationship must be reviewed before checkout.')
        dealer_org_id=dealer['id']
    customer_type='dealer' if dealer_org_id else customer.get('customer_type')
    return cid,customer,dealer_org_id,customer_type

@router.get('/payments/checkout-options',response_model=Result)
async def checkout_options():
    """Public display-only information. No credentials, provider mode or secrets."""
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0,'active_provider':1,'enabled':1,'tax_mode':1}) or {}
    provider=settings.get('active_provider','stripe')
    methods=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1}) or {}
    countries=checkout_shipping_countries(methods)
    return {'active_provider':provider if provider in ('stripe','revolut') else 'stripe',
            'provider_name':'Revolut Business' if provider=='revolut' else 'Stripe',
            'enabled':bool(settings.get('enabled')),'requires_shipping_address':provider=='revolut',
            'shipping_countries':countries,
            'tax_is_external':settings.get('tax_mode')=='diy'}

@router.post('/payments/quote',response_model=Result)
async def customer_quote(body:Cart,user=Depends(current_user)):
    await rate_limit('shop-coupon-quote:'+user['id'],20,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    return quote_projection(lines,promotion)

def shipping_rate_options(settings, country, currency, merchandise_minor):
    """Quote only explicit rates; missing prices never imply free delivery."""
    options=[]
    if type(merchandise_minor) is not int or merchandise_minor<0:
        fail(409,'SHIPPING_QUOTE_INVALID','The merchandise total requires review.')
    for method in settings.get('shipping_methods',[]):
        if not isinstance(method,dict) or method.get('enabled') is not True:
            continue
        if country not in (method.get('countries') or []) or method.get('rate_currency')!=currency:
            continue
        rate=method.get('flat_rate_minor')
        threshold=method.get('free_shipping_from_minor')
        if type(rate) is not int or not 0<=rate<=10000000 or not method.get('id'):
            continue
        if threshold is not None and (type(threshold) is not int or threshold<=0):
            continue
        charge=0 if threshold is not None and merchandise_minor>=threshold else rate
        options.append({**{k:method.get(k) for k in ('id','code','name_en','name_el','carrier','service_level')},
            'shipping_minor':charge,'currency':currency,'free_shipping_from_minor':threshold,
            'tax_status':'pending_review'})
    return sorted(options,key=lambda row:(row['shipping_minor'],row['id']))


@router.post('/payments/shipping-quote',response_model=Result)
async def customer_shipping_quote(body:Cart,user=Depends(current_user)):
    await rate_limit('shop-shipping-quote:'+user['id'],20,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    quote=quote_projection(lines,promotion)
    if not any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in lines):
        return {'shipping_required':False,'options':[],'currency':quote['currency'],'tax_status':'pending_review'}
    country=shipping_destination(body)
    settings=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1,'revision':1}) or {}
    options=shipping_rate_options(settings,country,quote['currency'].upper(),quote['payable_subtotal_minor'])
    return {'shipping_required':True,'options':options,'currency':quote['currency'],
        'settings_revision':settings.get('revision'),'tax_status':'pending_review',
        'checkout_shipping_charge_enabled':bool(options)}


def shipping_destination(body):
    country=body.shipping_country or (body.shipping_address.country_code if body.shipping_address else None)
    if not country:
        fail(422,'SHIPPING_ADDRESS_REQUIRED','Enter your delivery destination.')
    if body.shipping_address and body.shipping_address.country_code!=country:
        fail(409,'SHIPPING_COUNTRY_MISMATCH','Delivery address and selected country must match.')
    return country


def select_shipping_rate(body,settings,currency,merchandise_minor):
    country=shipping_destination(body)
    if not body.shipping_method_id or body.shipping_quote_minor is None or body.shipping_settings_revision is None:
        fail(422,'SHIPPING_METHOD_REQUIRED','Choose a quoted delivery method before checkout.')
    if body.shipping_settings_revision!=settings.get('revision'):
        fail(409,'SHIPPING_QUOTE_CHANGED','Delivery rates changed. Refresh your quote.')
    options=shipping_rate_options(settings,country,currency.upper(),merchandise_minor)
    selected=next((x for x in options if x['id']==body.shipping_method_id),None)
    if not selected or selected['shipping_minor']!=body.shipping_quote_minor:
        fail(409,'SHIPPING_QUOTE_CHANGED','Delivery rates changed. Refresh your quote.')
    return {**selected,'destination_country':country,'settings_revision':settings['revision']}


def _shop_checkout_response(order, session):
    """Only hand off to a known hosted checkout in the order's original mode."""
    if not isinstance(session, Mapping):
        return None
    provider_id=order.get('provider')
    session_id=session.get('session_id')
    valid_id=(provider_id=='stripe' and isinstance(session_id,str)
              and bool(re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',session_id))) or (
              provider_id=='revolut' and valid_revolut_uuid(session_id))
    url=_verified_checkout_url(session.get('checkout_url'),provider_id)
    if not valid_id or not url or type(session.get('livemode')) is not bool or session['livemode'] is not order.get('livemode'):
        return None
    return {'checkout_url':url,'session_id':session_id,'order_id':order['id']}


def _replay_shop_checkout(previous, request_hash):
    if previous.get('request_hash')!=request_hash:
        fail(409,'IDEMPOTENCY_CONFLICT','This checkout identifier belongs to a different cart.')
    if previous.get('payment_status')!='pending':
        fail(409,'CHECKOUT_CLOSED','This order is no longer awaiting payment. Review your order history.')
    if previous.get('status') in ('setup_required','review_required'):
        fail(409,'CHECKOUT_REVIEW_REQUIRED','This checkout requires review. Contact support before trying another payment.')
    if previous.get('status')=='initiated' and previous.get('checkout_url'):
        response=_shop_checkout_response(previous,{'checkout_url':previous.get('checkout_url'),
            'session_id':previous.get('provider_session_id'),'livemode':previous.get('livemode')})
        if response:
            return response
        fail(409,'CHECKOUT_REVIEW_REQUIRED','The saved payment session requires review.')
    fail(409,'CHECKOUT_PENDING','This checkout is being prepared. Retry shortly.')


async def _checkout_stock_transaction(callback):
    # This operation records a reservation, not financial posting. Existing
    # payment-provider and finance approvals remain independently enforced.
    hello=await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg')!='isdbgrid':
        fail(503,'TRANSACTIONS_REQUIRED','Stock and coupon checkout requires a transaction-capable database.')
    async with await client.start_session() as tx:
        return await tx.with_transaction(callback)


async def _create_checkout_order(order,user):
    physical=any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in order['items'])
    if not physical and not order.get('promotion_id'):
        await db.checkout_orders.insert_one(order.copy())
        return
    async def commit(tx):
        await db.checkout_orders.insert_one(order.copy(),session=tx)
        if physical:
            await reserve_checkout_stock(order['id'],user,tx)
        if order.get('promotion_id'):
            await reserve_coupon(order['promotion_id'],order['customer_id'],order['id'],session=tx)
    await _checkout_stock_transaction(commit)


async def _verified_order_transition(order,values):
    """Apply provider-confirmed status, coupon use and stock in one transaction."""
    async def commit(tx):
        result=await db.checkout_orders.update_one(
            {'id':order['id'],'payment_status':'pending'}, {'$set':values},session=tx)
        if not result.modified_count:
            return False
        paid=values['payment_status']=='paid'
        if order.get('stock_reservation'):
            await settle_checkout_stock(order['id'],{'id':'system:payment-provider'},
                'capture' if paid else 'release',tx)
        if order.get('promotion_id'):
            await set_claim_status(order['id'],'redeemed' if paid else 'released',session=tx)
        return True
    if order.get('stock_reservation') or order.get('promotion_id'):
        return await _checkout_stock_transaction(commit)
    result=await db.checkout_orders.update_one(
        {'id':order['id'],'payment_status':'pending'},{'$set':values})
    return bool(result.modified_count)


@router.post('/payments/checkout',response_model=Result)
async def checkout(body:Cart,user=Depends(current_user),idempotency_key:str=Header(...,alias='Idempotency-Key')):
    if len(idempotency_key)<8 or len(idempotency_key)>120:fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid checkout request identifier.')
    await rate_limit('checkout:'+user['id'],10,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    # Campaign attribution is optional analytics metadata and must not change cart idempotency.
    request_fields=body.model_dump(include={'items','coupon_code'})
    if body.shipping_address is not None:
        request_fields['shipping_address']=body.shipping_address.model_dump()
    for field in ('shipping_country','shipping_method_id','shipping_quote_minor','shipping_settings_revision'):
        value=getattr(body,field)
        if value is not None:request_fields[field]=value
    request_hash=hashlib.sha256(json.dumps(request_fields,sort_keys=True).encode()).hexdigest()
    previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
    if previous:
        return _replay_shop_checkout(previous,request_hash)
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    if not settings or not settings['enabled']:fail(503,'CHECKOUT_NOT_ENABLED','Online checkout awaits payment and tax setup. Please request a quote.')
    provider=gateway(settings['active_provider'])
    is_live=provider.is_live()
    if is_live:
        approvals=await db.launch_approvals.distinct('gate',{'status':'approved','evidence_reference':{'$type':'string','$ne':''}})
        if not {'tax_policy','lawful_catalog','payments'}.issubset(set(approvals)):fail(503,'LIVE_PAYMENTS_GATED','Live payments await the required approvals.')
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    currency=lines[0]['currency'].lower()
    if any(line['currency'].lower()!=currency for line in lines):fail(409,'MIXED_CURRENCY_CART','A cart must use one currency.')
    campaign_session_id=None
    if body.campaign_session_id and body.campaign_consent is True and body.campaign_consent_version=='v2':
        campaign_session_id=str(body.campaign_session_id)
    subtotal=sum(i['price_minor']*i['quantity'] for i in lines)
    discount=promotion.get('discount_minor',0)
    shipping_countries=[]
    shipping=None
    if any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in lines):
        shop_settings=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1,'revision':1}) or {}
        shipping=select_shipping_rate(body,shop_settings,currency,subtotal-discount)
        shipping_countries=[shipping['destination_country']]
        if is_live or (provider.id=='stripe' and settings['tax_mode']=='calc_only' and shipping['shipping_minor']>0):
            approval=await db.launch_approvals.find_one({'gate':'shop_shipping_checkout','status':'approved',
                'evidence_reference':{'$type':'string','$ne':''}},{'_id':0})
            if not approval:
                fail(503,'SHIPPING_CHECKOUT_GATED','Shipping charges await approved delivery and tax policy.')
            if provider.id=='stripe' and settings['tax_mode']=='calc_only' and shipping['shipping_minor']>0:
                code=approval.get('stripe_shipping_tax_code')
                if not isinstance(code,str) or not re.fullmatch(r'txcd_[0-9]{8}',code):
                    fail(503,'SHIPPING_TAX_GATED','Configure an approved shipping tax classification.')
                shipping['stripe_tax_code']=code
    elif any(getattr(body,k) is not None for k in ('shipping_method_id','shipping_quote_minor','shipping_settings_revision','shipping_address','shipping_country')):
        fail(422,'SHIPPING_NOT_REQUIRED','Digital-only orders do not need delivery.')
    shipping_minor=shipping['shipping_minor'] if shipping else 0
    order=document(customer_id=cid,created_by=user['id'],dealer_org_id=dealer_org_id,items=lines,subtotal_minor=subtotal,
        discount_minor=discount,checkout_subtotal_minor=subtotal-discount+shipping_minor,
        promotion_id=(promotion.get('promotion') or {}).get('id'),promotion_code=(promotion.get('promotion') or {}).get('code'),
        promotion_name=(promotion.get('promotion') or {}).get('name'),promotion_snapshot=promotion.get('promotion_snapshot'),currency=currency,
        provider=provider.id,status='initiated',payment_status='pending',idempotency_key=idempotency_key,request_hash=request_hash,tax_mode=settings['tax_mode'],livemode=is_live)
    # Hosted Revolut checkout does not collect a Stripe-compatible shipping
    # address. Collect it *before* redirect; require a warehouse review before
    # fulfilment rather than claiming the provider verified this address.
    revolut_shipping=None
    if provider.id=='revolut' and shipping_countries:
        if not body.shipping_address:
            fail(422,'SHIPPING_ADDRESS_REQUIRED','Enter your delivery address before Revolut checkout.')
        revolut_shipping=body.shipping_address.model_dump()
        if revolut_shipping['country_code'] not in shipping_countries:
            fail(409,'SHIPPING_COUNTRY_UNAVAILABLE','Delivery is not available for this country.')
        revolut_shipping['country']=revolut_shipping['country_code']
    if shipping_countries:
        order.update(shipping_address_countries=shipping_countries,shipping_quote=shipping,
                     shipping_minor=shipping_minor,shipping_method_id=shipping['id'])
    if revolut_shipping:
        order.update(shipping_address=revolut_shipping,shipping_address_verified=False,
                     shipping_address_source='customer_supplied',
                     shipping_address_issue='warehouse_review_required')
    # Persist identity and immutable quote BEFORE the external provider call; SDK retries use this ID.
    try:
        await _create_checkout_order(order,user)
    except DuplicateKeyError:
        # A concurrent request won the unique customer/idempotency-key index.
        # Never create a second hosted provider session for that request.
        previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
        if previous:
            return _replay_shop_checkout(previous,request_hash)
        raise
    if campaign_session_id:
        try:
            consented_session=await db.campaign_sessions.find_one({
                'id':campaign_session_id,'consent_version':'v2','expires_at':{'$gt':datetime.now(timezone.utc)},
            },{'_id':0,'id':1,'expires_at':1})
            if consented_session:
                attribution=document(session_id=campaign_session_id,order_id=order['id'],expires_at=consented_session['expires_at'])
                await db.campaign_order_attributions.update_one({'order_id':order['id']},{'$setOnInsert':attribution},upsert=True)
                still_consented=await db.campaign_sessions.find_one({
                    'id':campaign_session_id,'consent_version':'v2','expires_at':{'$gt':datetime.now(timezone.utc)},
                },{'_id':0,'id':1})
                if not still_consented:
                    await db.campaign_order_attributions.delete_one({'order_id':order['id'],'session_id':campaign_session_id})
        except Exception:
            logging.warning('campaign_order_attribution_capture_failed')
    try:
        session=await provider.checkout(order,ORIGIN+'/payment/success?session_id={CHECKOUT_SESSION_ID}',ORIGIN+'/cart?cancelled=1',settings['tax_mode'])
    except (stripe.StripeError,PaymentProviderError,HTTPException):
        # The request may have reached the provider even if the response was lost.
        # Never release the reservation or coupon without authoritative evidence.
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},
            {'$set':{'status':'review_required','provider_error_code':'PROVIDER_REQUEST_UNCERTAIN'}})
        fail(503,'CHECKOUT_REVIEW_REQUIRED','Payment setup could not be confirmed. Contact support before trying another payment.')
    response=_shop_checkout_response(order,session)
    if response is None:
        # Provider may have created an order even when its response is invalid.
        # Retain the immutable order and coupon claim for reconciliation.
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},
            {'$set':{'status':'review_required','provider_error_code':'PROVIDER_SESSION_INVALID'}})
        fail(503,'CHECKOUT_REVIEW_REQUIRED','The provider returned an invalid payment session. Contact support before trying another payment.')
    saved=await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending',
        '$or':[{'provider_session_id':{'$exists':False}},{'provider_session_id':None},
               {'provider_session_id':response['session_id']}]},{'$set':{
        'session_id':response['session_id'],'checkout_url':response['checkout_url'],
        'provider_session_id':response['session_id']}})
    if not saved.matched_count:
        fail(409,'CHECKOUT_REVIEW_REQUIRED','The order payment state changed. Check your order history.')
    await audit(user,'checkout.created','checkout_order',order['id'])
    return {**response,'livemode':is_live}

def valid_revolut_uuid(value):
    try:
        from uuid import UUID
        return isinstance(value,str) and str(UUID(value))==value.lower()
    except (TypeError,ValueError,AttributeError):
        return False

def _payment_link_public(row):
    return {key:row.get(key) for key in ('id','invoice_id','invoice_no','customer_id','customer_name','amount_minor',
        'currency','status','expires_at','provider','created_at','created_by','verified_at','review_code') if row.get(key) is not None}

def _verified_checkout_url(value,provider_id='stripe'):
    if not isinstance(value,str) or not value or any(ord(c)<33 or ord(c)==127 for c in value):
        return None
    try:
        parsed=urlsplit(value or '')
        port=parsed.port
    except (TypeError,ValueError):return None
    hosts={'stripe':{'checkout.stripe.com'},'revolut':{'checkout.revolut.com','sandbox-checkout.revolut.com'}}
    if parsed.scheme!='https' or parsed.hostname not in hosts.get(provider_id,set()) or parsed.username or parsed.password or port not in (None,443):
        return None
    return value

def _payment_link_expiry(value):
    current=datetime.now(timezone.utc)
    expiry=value or current+timedelta(hours=24)
    if expiry.tzinfo is None or expiry.utcoffset() is None:
        fail(422,'INVALID_EXPIRY','Payment link expiry must include a timezone.')
    expiry=expiry.astimezone(timezone.utc)
    if expiry<current+timedelta(minutes=30) or expiry>current+timedelta(hours=24):
        fail(422,'INVALID_EXPIRY','Payment link expiry must be between 30 minutes and 24 hours from now.')
    return expiry.isoformat()

async def _invoice_outstanding(invoice,session=None):
    allocations=await db.payment_allocations.aggregate([
        {'$match':{'invoice_id':invoice['id'],'customer_id':invoice['customer_id'],'status':{'$in':['confirmed','posted']}}},
        {'$group':{'_id':None,'total':{'$sum':'$amount_minor'}}}],session=session).to_list(1)
    credits=await db.credit_notes.aggregate([
        {'$match':{'invoice_id':invoice['id'],'customer_id':invoice['customer_id'],'status':'issued'}},
        {'$group':{'_id':None,'total':{'$sum':'$amount_total_minor'}}}],session=session).to_list(1)
    total=invoice.get('amount_total_minor') or invoice.get('total_minor')
    if isinstance(total,bool) or not isinstance(total,int) or total<=0:
        fail(409,'INVOICE_TOTAL_UNAVAILABLE','The invoice total must be verified before requesting payment.')
    paid=max(allocations[0]['total'] if allocations else 0,invoice.get('paid_minor',0) or 0)
    credited=credits[0]['total'] if credits else 0
    return max(0,total-paid-credited)

def _invoice_payment_revision_filter(invoice):
    revision=invoice.get('revision') or 1
    query={'id':invoice['id'],'status':invoice['status']}
    query['$or']=[{'revision':revision},{'revision':{'$exists':False}}] if revision==1 else [{'revision':revision}]
    return query,revision

async def _payment_link_settings():
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    if not settings or not settings.get('enabled'):
        fail(503,'PAYMENT_LINKS_NOT_ENABLED','Payment links await approved payment and tax setup.')
    provider=gateway(settings['active_provider'])
    live=provider.is_live()
    if live:
        approvals=await db.launch_approvals.distinct('gate',{'status':'approved','evidence_reference':{'$type':'string','$ne':''}})
        if not {'wallet_policy','tax_policy','lawful_catalog','payments'}.issubset(set(approvals)):
            fail(503,'LIVE_PAYMENTS_GATED','Live payment links await the required approvals.')
    return settings,provider,live

async def _create_payment_link_session(row,provider,actor):
    try:
        session=await provider.checkout_payment_request(row,
            ORIGIN+'/payment/success?session_id={CHECKOUT_SESSION_ID}',
            ORIGIN+'/workspace/accounting?payment_cancelled=1')
        checkout_url=_verified_checkout_url(session.get('checkout_url'),provider.id)
        session_id=session.get('session_id')
        valid_id=isinstance(session_id,str) and (
            session_id.startswith('cs_') if provider.id=='stripe' else valid_revolut_uuid(session_id))
        if (not valid_id or bool(session.get('livemode'))!=bool(row.get('provider_livemode'))
                or not checkout_url):
            await db.payment_links.update_one({'id':row['id'],'status':'creating'},{'$set':{'status':'review_required','review_code':'PROVIDER_URL_INVALID','updated_at':now()},'$unset':{'active_invoice_id':''}})
            fail(503,'PAYMENT_LINK_UNAVAILABLE','The payment provider returned an invalid hosted checkout URL.')
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['creating','setup_required']}},{'$set':{
            'status':'open','provider_session_id':session['session_id'],'provider_livemode':bool(session['livemode']),
            'provider_expires_at':session['expires_at'],'updated_at':now()},'$unset':{'review_code':''}})
        await audit(actor,'payment_link.created','payment_link',row['id'],after={
            'invoice_id':row['invoice_id'],'amount_minor':row['amount_minor'],'currency':row['currency'],'expires_at':row['expires_at']})
        return {'payment_link':_payment_link_public(await db.payment_links.find_one({'id':row['id']},{'_id':0})),
            'checkout_url':session['checkout_url']}
    except HTTPException:
        raise
    except (stripe.StripeError,PaymentProviderError) as exc:
        await db.payment_links.update_one({'id':row['id'],'status':'creating'},{'$set':{'status':'setup_required','updated_at':now()}})
        logging.warning('payment_link_provider_request_failed link_id=%s provider_exception=%s',row['id'],type(exc).__name__)
        fail(503,'PAYMENT_LINK_SETUP_REQUIRED','The payment provider could not prepare this link. Retry the same request or review provider settings.')

@router.post('/finance/accounting/invoices/{invoice_id}/payment-links',response_model=Result)
async def create_invoice_payment_link(invoice_id:str,body:InvoicePaymentLinkCreate,
        idempotency_key:str|None=Header(default=None,alias='Idempotency-Key'),user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to create a payment link.')
    if not idempotency_key or not 8<=len(idempotency_key)<=120:
        fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
    await rate_limit('invoice-payment-link:'+user['id'],10,300)
    customer_filter=await customer_scope(user,'finance.read')
    customer_ids=await db.customers.distinct('id',customer_filter)
    invoice=await db.invoices.find_one({'id':invoice_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not invoice:fail(404,'INVOICE_NOT_FOUND','Invoice not found.')
    if invoice.get('status') not in ('issued','partially_paid','overdue') or not invoice.get('invoice_no'):
        fail(409,'INVOICE_NOT_PAYABLE','A payment link can only be made for a legally issued invoice.')
    request_key=digest(user['id']+':invoice-payment-link:'+idempotency_key)
    request_hash=hashlib.sha256(json.dumps({'invoice_id':invoice_id,**body.model_dump(mode='json')},sort_keys=True).encode()).hexdigest()
    existing=await db.payment_links.find_one({'request_key':request_key},{'_id':0})
    if existing:
        if existing.get('request_hash')!=request_hash or existing.get('created_by')!=user['id']:
            fail(409,'REQUEST_CONFLICT','This request identifier was used for different payment-link details.')
        if existing.get('status') in ('creating','setup_required'):
            _,provider,_=await _payment_link_settings()
            if provider.id!=existing['provider']:
                fail(409,'PAYMENT_PROVIDER_CHANGED','Retry with the original payment provider.')
            return await _create_payment_link_session(existing,provider,user)
        if existing.get('status')=='open' and existing.get('provider_session_id'):
            provider=gateway(existing['provider'])
            session=await provider.retrieve(existing['provider_session_id'])
            await record_verified_session(existing['provider'],session)
            refreshed=await db.payment_links.find_one({'id':existing['id']},{'_id':0})
            checkout_url=_verified_checkout_url(session.get('url'),provider.id)
            if refreshed.get('status')=='open' and session.get('status')=='open' and checkout_url:
                return {'payment_link':_payment_link_public(refreshed),'checkout_url':checkout_url}
            return {'payment_link':_payment_link_public(refreshed or existing),'checkout_url':None}
        return {'payment_link':_payment_link_public(existing),'checkout_url':None}
    settings,provider,live=await _payment_link_settings()
    total=await _invoice_outstanding(invoice)
    amount=body.amount_minor if body.amount_minor is not None else total
    if total<=0:fail(409,'INVOICE_NO_BALANCE','This invoice has no remaining balance to collect.')
    if amount>total:fail(409,'PAYMENT_EXCEEDS_BALANCE','The requested amount exceeds the invoice balance.')
    currency=str(invoice.get('currency') or 'EUR').upper()
    if not re.fullmatch(r'[A-Z]{3}',currency):fail(409,'INVOICE_CURRENCY_INVALID','The invoice currency is not valid for a payment link.')
    expiry=_payment_link_expiry(body.expires_at)
    row=document(invoice_id=invoice['id'],invoice_no=invoice['invoice_no'],customer_id=invoice['customer_id'],
        customer_name=invoice.get('customer_name',''),amount_minor=amount,currency=currency,
        expires_at=expiry,provider=provider.id,provider_livemode=live,status='creating',created_by=user['id'],
        request_key=request_key,request_hash=request_hash,active_invoice_id=invoice['id'])
    try:
        await db.payment_links.insert_one(row.copy())
    except DuplicateKeyError:
        old=await db.payment_links.find_one({'request_key':request_key},{'_id':0})
        if old:
            if old.get('request_hash')!=request_hash:fail(409,'REQUEST_CONFLICT','This request identifier was used for different payment-link details.')
            if old.get('status') in ('creating','setup_required'):
                return await _create_payment_link_session(old,provider,user)
            return {'payment_link':_payment_link_public(old),'checkout_url':None}
        fail(409,'PAYMENT_LINK_ACTIVE','This invoice already has an active payment link. Expire or cancel it before creating another.')
    return await _create_payment_link_session(row,provider,user)

@router.get('/finance/accounting/invoices/{invoice_id}/payment-links',response_model=list[Result])
async def invoice_payment_links(invoice_id:str,user=Depends(current_user)):
    await require(user,'finance.read')
    scope=await customer_scope(user,'finance.read')
    customer_ids=await db.customers.distinct('id',scope)
    if not await db.invoices.find_one({'id':invoice_id,'customer_id':{'$in':customer_ids}},{'_id':0,'id':1}):
        fail(404,'INVOICE_NOT_FOUND','Invoice not found.')
    rows=await db.payment_links.find({'invoice_id':invoice_id},{'_id':0}).sort('created_at',-1).limit(50).to_list(50)
    return [_payment_link_public(row) for row in rows]

@router.post('/finance/payment-links/{link_id}/retry',response_model=Result)
async def retry_invoice_payment_link(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to retry payment setup.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='setup_required':fail(409,'PAYMENT_LINK_NOT_RETRYABLE','Only a payment link with failed provider setup can be retried.')
    _,provider,live=await _payment_link_settings()
    if provider.id!=row.get('provider') or live!=bool(row.get('provider_livemode')):
        fail(409,'PAYMENT_CONFIGURATION_CHANGED','The payment provider mode changed. Cancel this link before creating another.')
    return await _create_payment_link_session(row,provider,user)

@router.get('/finance/payment-links/{link_id}/url',response_model=Result)
async def invoice_payment_link_url(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to retrieve a payment link.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='open' or not row.get('provider_session_id'):
        fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    provider=gateway(row['provider']);session=await provider.retrieve(row['provider_session_id'])
    await record_verified_session(row['provider'],session)
    row=await db.payment_links.find_one({'id':link_id},{'_id':0})
    if row.get('status')!='open' or session.get('status')!='open':fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    checkout_url=_verified_checkout_url(session.get('url'),row['provider'])
    if not checkout_url:fail(503,'PAYMENT_LINK_UNAVAILABLE','The provider payment link could not be verified.')
    return {'payment_link':_payment_link_public(row),'checkout_url':checkout_url}

@router.post('/finance/payment-links/{link_id}/cancel',response_model=Result)
async def cancel_invoice_payment_link(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to cancel a payment link.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='open' or not row.get('provider_session_id'):fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    provider=gateway(row['provider'])
    try:session=await provider.expire(row['provider_session_id'])
    except (stripe.StripeError,PaymentProviderError):
        session=await provider.retrieve(row['provider_session_id'])
        if session.get('status')=='complete':
            await record_verified_session(row['provider'],session)
            fail(409,'PAYMENT_LINK_ALREADY_USED','The payment completed before the link could be cancelled.')
        if session.get('status')!='expired':raise
    await record_verified_session(row['provider'],session)
    latest=await db.payment_links.find_one({'id':link_id},{'_id':0})
    if latest and latest.get('status') in ('open','expired'):
        await db.payment_links.update_one({'id':link_id,'status':{'$in':['open','expired']}},{'$set':{
            'status':'cancelled','cancelled_at':now(),'cancelled_by':user['id'],'updated_at':now()},'$unset':{'active_invoice_id':''}})
    await audit(user,'payment_link.cancelled','payment_link',link_id,after={'invoice_id':row['invoice_id']})
    return _payment_link_public(await db.payment_links.find_one({'id':link_id},{'_id':0}))

async def _record_unallocated_payment_link_payment(row,session,reason_code):
    """Retain verified funds for Finance review when the invoice cannot be safely updated."""
    amount=session.get('amount_total')
    currency=str(session.get('currency') or '').upper()
    if isinstance(amount,bool) or not isinstance(amount,int) or amount<=0 or not re.fullmatch(r'[A-Z]{3}',currency):
        await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
            provider=row['provider'],provider_ref=row.get('provider_session_id'),payment_link_id=row['id'],invoice_id=row['invoice_id'],
            kind='invoice_payment_link',status='review_required',reason_code=reason_code,
            expected_amount_minor=row['amount_minor'],expected_currency=row['currency'])},upsert=True)
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required','review_required']}},{'$set':{
            'status':'review_required','payment_status':'paid','review_code':reason_code,'verified_at':now(),'updated_at':now()},
            '$unset':{'active_invoice_id':''}})
        return
    payment_intent=session.get('payment_intent')
    payment=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),
        amount_minor=amount,allocated_minor=0,currency=currency,status='confirmed',
        payment_date=now(),method='online',reference=row['invoice_no'],verified_by=row['provider'],verified_at=now(),
        provider=row['provider'],provider_session_id=row['provider_session_id'],payment_intent=payment_intent,
        payment_link_id=row['id'],review_reason=reason_code)
    await db.payments.update_one({'payment_link_id':row['id']},{'$setOnInsert':payment},upsert=True)
    await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
        provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
        kind='invoice_payment_link',status='review_required',reason_code=reason_code,amount_minor=amount,currency=currency,
        expected_amount_minor=row['amount_minor'],expected_currency=row['currency'])},upsert=True)
    await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required','review_required']}},{'$set':{
        'status':'review_required','payment_status':'paid','review_code':reason_code,'payment_intent':payment_intent,
        'verified_at':now(),'updated_at':now()},'$unset':{'active_invoice_id':''}})

def payment_link_session_matches(row,session):
    metadata=session.get('metadata') or {}
    return (session.get('client_reference_id')==row.get('id')
        and metadata.get('rteq_payment_link_id')==row.get('id')
        and metadata.get('invoice_id')==row.get('invoice_id')
        and metadata.get('customer_id')==row.get('customer_id')
        and session.get('mode')=='payment'
        and str(session.get('currency','')).upper()==row.get('currency')
        and bool(session.get('livemode'))==bool(row.get('provider_livemode'))
        and session.get('amount_subtotal')==row.get('amount_minor')
        and session.get('amount_total')==row.get('amount_minor'))

async def _record_verified_payment_link_session(provider_id,session,row):
    if provider_id!=row.get('provider') or session.get('id')!=row.get('provider_session_id'):
        fail(409,'PAYMENT_MISMATCH','Payment does not match the payment link.')
    if not payment_link_session_matches(row,session):
        await _record_unallocated_payment_link_payment(row,session,'PROVIDER_PAYMENT_MISMATCH') if session.get('payment_status')=='paid' else None
        if session.get('payment_status')!='paid':
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row.get('provider_session_id'),payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code='PROVIDER_PAYMENT_MISMATCH')},upsert=True)
            await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required']}},{'$set':{
                'status':'review_required','review_code':'PROVIDER_PAYMENT_MISMATCH','updated_at':now()},'$unset':{'active_invoice_id':''}})
        return
    if row.get('status')=='review_required' and row.get('review_code')!='FINANCE_REVIEW_REQUIRED':return
    if session.get('status')=='expired':
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required']}},{'$set':{
            'status':'expired','updated_at':now()},'$unset':{'active_invoice_id':''}})
        return
    if session.get('payment_status')!='paid':return
    payment_intent=session.get('payment_intent')
    if not isinstance(payment_intent,str) or not (payment_intent.startswith('pi_') if provider_id=='stripe' else valid_revolut_uuid(payment_intent)):
        await _record_unallocated_payment_link_payment(row,session,'PROVIDER_PAYMENT_REFERENCE_MISSING')
        return
    invoice=await db.invoices.find_one({'id':row['invoice_id'],'customer_id':row['customer_id']},{'_id':0})
    if not invoice or invoice.get('status') not in ('issued','partially_paid','overdue'):
        await _record_unallocated_payment_link_payment(row,session,'INVOICE_NO_LONGER_PAYABLE')
        return

    async def commit(tx):
        current=await db.payment_links.find_one({'id':row['id']},{'_id':0},session=tx)
        if not current:return {'status':'missing'}
        if current.get('status') in ('paid','expired','cancelled') or (current.get('status')=='review_required' and current.get('review_code')!='FINANCE_REVIEW_REQUIRED'):
            return {'status':current['status']}
        fresh=await db.invoices.find_one({'id':row['invoice_id'],'customer_id':row['customer_id']},{'_id':0},session=tx)
        if not fresh or fresh.get('status') not in ('issued','partially_paid','overdue'):
            await db.payments.update_one({'payment_link_id':row['id']},{'$setOnInsert':{
                **document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),amount_minor=row['amount_minor'],
                allocated_minor=0,currency=row['currency'],status='confirmed',payment_date=now(),method='online',reference=row['invoice_no'],
                verified_by=row['provider'],verified_at=now(),provider=row['provider'],provider_session_id=row['provider_session_id'],payment_intent=payment_intent,
                payment_link_id=row['id'],review_reason='INVOICE_NO_LONGER_PAYABLE')}},upsert=True,session=tx)
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code='INVOICE_NO_LONGER_PAYABLE',
                amount_minor=row['amount_minor'],currency=row['currency'])},upsert=True,session=tx)
            await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'review_required','payment_status':'paid',
                'review_code':'INVOICE_NO_LONGER_PAYABLE','payment_intent':payment_intent,'verified_at':now(),'updated_at':now()},
                '$unset':{'active_invoice_id':''}},session=tx)
            return {'status':'review_required'}
        outstanding=await _invoice_outstanding(fresh,session=tx)
        review_code='INVOICE_BALANCE_CHANGED' if row['amount_minor']>outstanding else None
        payment=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),
            amount_minor=row['amount_minor'],allocated_minor=0 if review_code else row['amount_minor'],currency=row['currency'],
            status='confirmed',payment_date=now(),method='online',reference=row['invoice_no'],
            invoice_id=None if review_code else row['invoice_id'],verified_by=row['provider'],verified_at=now(),provider=row['provider'],
            provider_session_id=row['provider_session_id'],payment_intent=payment_intent,payment_link_id=row['id'],
            **({'review_reason':review_code} if review_code else {}))
        payment_fields={key:value for key,value in payment.items() if key not in ('id','created_at')}
        payment_update={'$set':payment_fields,'$setOnInsert':{'id':payment['id'],'created_at':payment['created_at']}}
        if current.get('review_code')=='FINANCE_REVIEW_REQUIRED':payment_update['$unset']={'review_reason':''}
        await db.payments.update_one({'payment_link_id':row['id']},payment_update,upsert=True,session=tx)
        if review_code:
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code=review_code,amount_minor=row['amount_minor'],currency=row['currency'])},upsert=True,session=tx)
            await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'review_required','payment_status':'paid',
                'review_code':review_code,'payment_intent':payment_intent,'verified_at':now(),'updated_at':now()},
                '$unset':{'active_invoice_id':''}},session=tx)
            return {'status':'review_required'}
        credits=await db.credit_notes.aggregate([
            {'$match':{'invoice_id':fresh['id'],'customer_id':fresh['customer_id'],'status':'issued'}},
            {'$group':{'_id':None,'total':{'$sum':'$amount_total_minor'}}}],session=tx).to_list(1)
        credit_total=credits[0]['total'] if credits else 0
        prior_paid=fresh.get('paid_minor',0) or 0
        prior_allocations=await db.payment_allocations.aggregate([
            {'$match':{'invoice_id':fresh['id'],'customer_id':fresh['customer_id'],'status':{'$in':['confirmed','posted']},'payment_link_id':{'$ne':row['id']}}},
            {'$group':{'_id':None,'total':{'$sum':'$amount_minor'}}}],session=tx).to_list(1)
        prior_paid=max(prior_paid,prior_allocations[0]['total'] if prior_allocations else 0)
        total=fresh.get('amount_total_minor') or fresh.get('total_minor')
        invoice_paid=prior_paid+row['amount_minor']
        new_status='paid' if invoice_paid>=max(0,total-credit_total) else 'partially_paid'
        invoice_filter,revision=_invoice_payment_revision_filter(fresh)
        updated=await db.invoices.update_one(invoice_filter,
            {'$set':{'paid_minor':invoice_paid,'status':new_status,'updated_at':now(),'revision':revision+1}},session=tx)
        if not updated.modified_count:fail(409,'INVOICE_CHANGED','The invoice changed while recording this payment. The provider event will be retried.')
        allocation=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),payment_id=(await db.payments.find_one({'payment_link_id':row['id']},{'_id':0,'id':1},session=tx))['id'],
            invoice_id=row['invoice_id'],amount_minor=row['amount_minor'],currency=row['currency'],status='confirmed',
            reference=row['provider'].title()+' Checkout '+row['provider_session_id'],source=row['provider']+'_payment_link',payment_link_id=row['id'],
            request_key=row['provider']+'-payment-link:'+row['id'],created_by='system:'+row['provider'])
        await db.payment_allocations.update_one({'request_key':allocation['request_key']},{'$setOnInsert':allocation},upsert=True,session=tx)
        await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'paid','payment_status':'paid','payment_intent':payment_intent,
            'verified_at':now(),'updated_at':now()},'$unset':{'active_invoice_id':''}},session=tx)
        await db.financial_exceptions.update_one({'payment_link_id':row['id'],'status':'review_required'},
            {'$set':{'status':'resolved','resolution_code':'payment_posted','resolved_at':now(),'resolved_by':'system:stripe','updated_at':now()}},session=tx)
        await audit({'id':'system:'+row['provider'],'name':row['provider'].title()+' payment processor'},'payment_link.paid','payment_link',row['id'],
            after={'invoice_id':row['invoice_id'],'amount_minor':row['amount_minor'],'currency':row['currency']},session=tx)
        return {'status':'paid'}
    try:
        await transaction(commit)
    except HTTPException as exc:
        detail=exc.detail if isinstance(exc.detail,dict) else {}
        if detail.get('code') not in ('FINANCE_APPROVAL_REQUIRED','TRANSACTIONS_REQUIRED'):
            raise
        await _record_unallocated_payment_link_payment(row,session,'FINANCE_REVIEW_REQUIRED')

async def _record_payment_link_session_if_present(provider_id,session):
    row=await db.payment_links.find_one({'provider':provider_id,'provider_session_id':session.get('id')},{'_id':0})
    if not row:return False
    await _record_verified_payment_link_session(provider_id,session,row)
    return True

def _validate_shop_provider_session(provider_id,session,order):
    metadata=session.get('metadata')
    session_id=session.get('id')
    valid_id=(provider_id=='stripe' and isinstance(session_id,str)
              and bool(re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',session_id))) or (
              provider_id=='revolut' and valid_revolut_uuid(session_id))
    if (not valid_id or provider_id!=order.get('provider') or session.get('mode')!='payment'
        or (provider_id=='revolut' and session.get('provider_type')!='payment')
        or not isinstance(metadata,Mapping) or metadata.get('rteq_order_id')!=order['id']
        or metadata.get('customer_id')!=order['customer_id']
        or session.get('client_reference_id')!=order['id']
        or session.get('currency')!=order['currency']
        or type(session.get('livemode')) is not bool or session['livemode'] is not order.get('livemode')
        or (order.get('provider_session_id') and order['provider_session_id']!=session_id)):
        fail(409,'PAYMENT_MISMATCH','Payment does not match the order.')
    expected_subtotal=order.get('checkout_subtotal_minor',order['subtotal_minor'])
    if type(session.get('amount_subtotal')) is not int or session['amount_subtotal']!=expected_subtotal:
        fail(409,'PAYMENT_MISMATCH','The verified payment subtotal differs from the approved quote.')
    if session.get('payment_status')=='paid':
        total=session.get('amount_total')
        tax=(session.get('total_details') or {}).get('amount_tax',0)
        if type(total) is not int or type(tax) is not int or tax<0 or total!=expected_subtotal+tax:
            fail(409,'PAYMENT_MISMATCH','The verified payment total requires reconciliation.')


async def _recover_shop_provider_session(provider_id,session,expected_order_id=None):
    """Attach an existing provider session; never create another payment on retry."""
    metadata=session.get('metadata')
    if not isinstance(metadata,Mapping):
        return None
    order_id=metadata.get('rteq_order_id')
    if not isinstance(order_id,str) or not valid_public_session_id(order_id):
        return None
    if expected_order_id is not None and order_id!=expected_order_id:
        fail(409,'PAYMENT_MISMATCH','Payment does not match the requested order.')
    order=await db.checkout_orders.find_one({'id':order_id,'provider':provider_id},{'_id':0})
    if not order:
        return None
    _validate_shop_provider_session(provider_id,session,order)
    if order.get('provider_session_id'):
        return order
    if order.get('payment_status')!='pending' or order.get('status') not in ('initiated','review_required','setup_required'):
        fail(409,'PAYMENT_MISMATCH','This order cannot recover a payment session.')
    values={'provider_session_id':session['id'],'session_id':session['id'],
            'provider_session_recovered_at':now()}
    if session.get('status')=='open' and session.get('payment_status')!='paid':
        url=_verified_checkout_url(session.get('url'),provider_id)
        if url:
            values.update(checkout_url=url,status='initiated')
    result=await db.checkout_orders.update_one(
        {'id':order_id,'provider':provider_id,'payment_status':'pending',
         '$or':[{'provider_session_id':{'$exists':False}},{'provider_session_id':None}]},
        {'$set':values})
    current=await db.checkout_orders.find_one({'id':order_id,'provider':provider_id},{'_id':0})
    if not current or current.get('provider_session_id')!=session['id']:
        fail(409,'PAYMENT_MISMATCH','The order already has a different payment session.')
    return current


async def record_verified_session(provider_id,session):
    if await _record_payment_link_session_if_present(provider_id,session):return
    order=await db.checkout_orders.find_one({'provider':provider_id,'provider_session_id':session['id']},{'_id':0})
    if not order:
        order=await _recover_shop_provider_session(provider_id,session)
    if not order:return
    _validate_shop_provider_session(provider_id,session,order)
    # Complete is not enough: asynchronous or unpaid sessions must not fulfill.
    if provider_id=='revolut' and session.get('provider_state')!='completed' and session.get('status')!='expired':
        return
    if session.get('payment_status')=='paid':
        evidence=provider_tax_evidence(provider_id,session,order)
        update={'payment_status':'paid','status':'paid_awaiting_fulfilment','payment_evidence':evidence,
            'payment_intent':session.get('payment_intent'),'amount_total_minor':session.get('amount_total'),
            'tax_minor':session.get('total_details',{}).get('amount_tax',0),'verified_at':now(),'verified_source':'provider_api'}
        if order.get('shipping_address_countries') and provider_id=='stripe':
            shipping_address=verified_checkout_shipping_address(session,order['shipping_address_countries'])
            update.update({'shipping_address':shipping_address,'shipping_address_verified':shipping_address is not None,
                'shipping_address_source':provider_id+'_checkout','shipping_address_issue':None if shipping_address else 'missing_or_unverified'})
        recorded=await _verified_order_transition(order,update)
        if recorded:
            try:
                from notification_center import notify
                await notify('shop.order_paid',order['id'],customer_id=order.get('customer_id'),
                    summary='Verified paid Shop order awaiting preparation',
                    recipient_roles=['shop_manager','admin','super_admin'],
                    source_event_id='shop-paid:'+order['id'])
            except Exception:
                logging.warning('shop_paid_staff_alert_failed order_id=%s',order['id'])
    elif session.get('status')=='expired':
        recorded=await _verified_order_transition(order,{'status':'expired','payment_status':'expired'})
        if recorded:
            await db.campaign_order_attributions.delete_one({'order_id':order['id']})

async def _refresh_public_payment(collection,row,state_key,allowed_states):
    if not await claim_provider_poll(collection,row,state_key,allowed_states):
        return row
    # The public status route cannot exhaust provider quota by polling many
    # sessions. A saturated provider budget returns the last verified state.
    try:
        await rate_limit('public-payment-provider:'+row['provider'],PROVIDER_STATUS_LIMIT,60)
    except HTTPException as exc:
        if exc.status_code==429:return row
        raise
    try:
        session=await gateway(row['provider']).retrieve(row['provider_session_id'])
        await record_verified_session(row['provider'],session)
    except (stripe.StripeError,PaymentProviderError):
        pass
    refreshed=await collection.find_one({'id':row['id']},{'_id':0})
    if not refreshed:fail(404,'NOT_FOUND','Payment session not found.')
    return refreshed


@router.get('/payments/status/{session_id}',response_model=Result)
async def payment_status(session_id:str,request:Request):
    # Reject abusive/invalid lookups before accessing payment collections.
    peer=status_client_key(request.client.host if request.client else None)
    await rate_limit('public-payment-status:'+peer,PUBLIC_STATUS_IP_LIMIT,60)
    if not valid_public_session_id(session_id):
        fail(404,'NOT_FOUND','Payment session not found.')
    # Opaque session IDs reveal only these three non-personal status fields.
    link=await db.payment_links.find_one({'provider_session_id':session_id},{'_id':0})
    if not link:link=await db.payment_links.find_one({'id':session_id,'provider':'revolut'},{'_id':0})
    if link:
        link=await _refresh_public_payment(db.payment_links,link,'status',('open','creating','setup_required'))
        payment_status=link.get('payment_status') or ('paid' if link.get('status')=='paid' else 'pending')
        return {'session_id':session_id,'status':link.get('status'),'payment_status':payment_status}
    order=await db.checkout_orders.find_one({'provider_session_id':session_id},{'_id':0})
    if not order:
        # Revolut redirects with the local RTEQ order id. Never trust the redirect.
        order=await db.checkout_orders.find_one({'id':session_id,'provider':'revolut'},{'_id':0})
    if not order:fail(404,'NOT_FOUND','Payment session not found.')
    order=await _refresh_public_payment(db.checkout_orders,order,'payment_status',('pending',))
    return {'session_id':session_id,'status':order['status'],'payment_status':order['payment_status']}

@webhook_router.post('/api/revolut/webhook',response_model=Result)
async def revolut_webhook(request:Request):
    payload=await request.body()
    if len(payload)>1000000:fail(413,'TOO_LARGE','Webhook payload too large.')
    event=gateway('revolut').verify_event(payload,
        request.headers.get('revolut-signature',''),
        request.headers.get('revolut-request-timestamp',''))
    event_filter={'provider':'revolut','event_id':event['id']}
    try:
        await db.payment_events.update_one(event_filter,{'$setOnInsert':document(
            provider='revolut',event_id=event['id'],event_type=event['type'],
            event_data={'object_id':event['order_id']},
            status='queued',attempt_count=0,processed=False)},upsert=True)
    except DuplicateKeyError:pass
    return {'received':True}

@webhook_router.post('/api/stripe/webhook',response_model=Result)
async def webhook(request:Request):
    payload=await request.body()
    if len(payload)>1000000:fail(413,'TOO_LARGE','Webhook payload too large.')
    provider=gateway('stripe');evt=provider.verify_event(payload,request.headers.get('stripe-signature',''))
    if not isinstance(evt.get('id'),str) or not evt['id'].startswith('evt_') or len(evt['id'])>128:fail(400,'INVALID_EVENT','Payment event identifier is invalid.')
    event_data=normalize_stripe_event(evt)
    event_filter={'provider':'stripe','event_id':evt['id']}
    try:
        await db.payment_events.update_one(event_filter,{'$setOnInsert':document(
            provider='stripe',event_id=evt['id'],event_type=evt['type'],event_data=event_data,
            status='queued',attempt_count=0,processed=False)},upsert=True)
    except DuplicateKeyError:
        # Concurrent Stripe deliveries can race the unique provider/event index.
        pass
    existing=await db.payment_events.find_one(event_filter,{'_id':0,'processed':1,'status':1,'event_type':1})
    if existing and existing.get('processed'):return {'received':True}
    # Backfill the minimal payload for events recorded by earlier releases.
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True}}, {'$set':{'event_type':evt['type'],'event_data':event_data},'$setOnInsert':{'status':'queued','attempt_count':0,'processed':False}})
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True},'status':{'$exists':False}}, {'$set':{'status':'queued'}})
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True},'attempt_count':{'$exists':False}}, {'$set':{'attempt_count':0}})
    return {'received':True}


CHECKOUT_EVENTS={'checkout.session.completed','checkout.session.async_payment_succeeded','checkout.session.expired'}
MAX_AUTOMATIC_EVENT_ATTEMPTS=8
STALE_PROCESSING_AFTER=timedelta(minutes=5)

def normalize_stripe_event(evt):
    """Keep only the signed provider fields needed to apply an event later."""
    event_type=evt.get('type')
    obj=(evt.get('data') or {}).get('object') or {}
    object_id=obj.get('id')
    if event_type in CHECKOUT_EVENTS:
        if not isinstance(object_id,str) or not object_id.startswith('cs_'):
            fail(400,'INVALID_EVENT','Payment event is missing its checkout session.')
        return {'object_id':object_id}
    if event_type=='charge.refunded':
        payment_intent=obj.get('payment_intent')
        amount=obj.get('amount_refunded')
        if not isinstance(object_id,str) or not object_id.startswith('ch_') or not isinstance(payment_intent,str) or not payment_intent.startswith('pi_') or isinstance(amount,bool) or not isinstance(amount,int) or amount<0:
            fail(400,'INVALID_EVENT','Payment event is missing its refund details.')
        return {'object_id':object_id,'payment_intent':payment_intent,'amount_refunded':amount}
    if event_type=='charge.dispute.created':
        payment_intent=obj.get('payment_intent')
        if not isinstance(object_id,str) or not object_id.startswith('ch_'):
            fail(400,'INVALID_EVENT','Payment event is missing its dispute charge.')
        return {'object_id':object_id,'payment_intent':payment_intent if isinstance(payment_intent,str) and payment_intent.startswith('pi_') else None}
    return {}

async def reconcile_revolut_refund_order(refund_session):
    """A refund is not final until Revolut verifies its separate refund order."""
    if refund_session.get('provider_type')!='refund' or refund_session.get('provider_state')!='completed':
        return False
    original_id=refund_session.get('related_order_id')
    if not valid_revolut_uuid(original_id):
        fail(409,'REFUND_REFERENCE_MISSING','Refund does not identify a verified original payment.')
    source=await gateway('revolut').retrieve(original_id)
    if source.get('provider_type')!='payment' or source.get('provider_state')!='completed':
        fail(409,'REFUND_PAYMENT_UNVERIFIED','The original merchant order is not a completed payment.')
    amount=source.get('refunded_amount')
    if type(amount) is not int or amount<=0 or amount>source.get('amount_total',0):
        fail(409,'REFUND_AMOUNT_UNVERIFIED','The provider refund total is not valid.')
    order=await db.checkout_orders.find_one({'provider':'revolut','provider_session_id':original_id},{'_id':0})
    if order:
        if (source.get('client_reference_id')!=order['id']
                or source.get('metadata',{}).get('customer_id')!=order['customer_id']
                or source.get('currency')!=order['currency']
                or source.get('amount_total')!=order.get('amount_total_minor')
                or bool(source.get('livemode'))!=bool(order.get('livemode'))):
            fail(409,'REFUND_ORDER_MISMATCH','Provider refund does not match the original RTEQ order.')
        full=amount==order['amount_total_minor']
        await db.checkout_orders.update_one({
            'id':order['id'],'provider':'revolut',
            'payment_status':{'$in':['paid','partially_refunded','refunded']},
            '$or':[{'refunded_minor':{'$exists':False}},{'refunded_minor':{'$lt':amount}}],
        },{'$set':{'refunded_minor':amount,'payment_status':'refunded' if full else 'partially_refunded',
                   'updated_at':now(),'refund_verified_source':'revolut_merchant_api'}})
        return True
    link=await db.payment_links.find_one({'provider':'revolut','provider_session_id':original_id},{'_id':0})
    if link:
        if (source.get('client_reference_id')!=link['id']
                or source.get('metadata',{}).get('invoice_id')!=link['invoice_id']
                or source.get('metadata',{}).get('customer_id')!=link['customer_id']
                or source.get('currency')!=link['currency'].lower()
                or source.get('amount_total')!=link['amount_minor']
                or bool(source.get('livemode'))!=bool(link.get('provider_livemode'))):
            fail(409,'REFUND_INVOICE_MISMATCH','The refunded merchant order does not match the issued invoice.')
        # Refunds do not silently void legally issued invoices or destroy
        # already posted allocations. Finance must issue/reconcile a credit note.
        await db.financial_exceptions.update_one({
            'provider':'revolut','provider_ref':original_id,'kind':'invoice_payment_refund'
        },{'$setOnInsert':document(
            provider='revolut',provider_ref=original_id,kind='invoice_payment_refund',
            payment_link_id=link['id'],invoice_id=link['invoice_id'],
            customer_id=link['customer_id'],status='review_required',
            refunded_minor=amount,currency=link['currency'],
            reason_code='CREDIT_NOTE_REVIEW_REQUIRED')},upsert=True)
        await db.payment_links.update_one({'id':link['id']},{'$max':{'refunded_minor':amount}})
        return True
    # A merchant refund may relate to a payment made outside this RTEQ instance.
    # Do not create a customer credit without a matching original RTEQ order.
    return False

async def process_payment_event(event):
    event_type=event.get('event_type')
    data=event.get('event_data') or {}
    if event.get('provider')=='revolut':
        if event_type in {'ORDER_COMPLETED','ORDER_CANCELLED','ORDER_FAILED','ORDER_AUTHORISED','ORDER_PAYMENT_DECLINED','ORDER_PAYMENT_FAILED'}:
            # Provider API state, not webhook or success redirect, is authoritative.
            session=await gateway('revolut').retrieve(data['object_id'])
            if session.get('provider_type')=='refund':
                await reconcile_revolut_refund_order(session)
            else:
                await record_verified_session('revolut',session)
        return
    if event_type in CHECKOUT_EVENTS:
        # Retrieve authoritative provider state; signed event metadata alone cannot credit an order.
        await record_verified_session('stripe',await gateway('stripe').retrieve(data['object_id']))
    elif event_type=='charge.refunded' and data.get('payment_intent'):
        orders=await db.checkout_orders.find({'provider':'stripe','payment_intent':data['payment_intent']},{'_id':0,'id':1,'refunded_minor':1,'amount_total_minor':1}).to_list(100)
        for order in orders:
            refunded=max(order.get('refunded_minor',0),data['amount_refunded'])
            total=order.get('amount_total_minor')
            payment_status='refunded' if isinstance(total,int) and refunded>=total else 'partially_refunded'
            await db.checkout_orders.update_one({'id':order['id']},{'$set':{'refunded_minor':refunded,'payment_status':payment_status,'updated_at':now()}})
    elif event_type=='charge.dispute.created':
        await db.financial_exceptions.update_one({'provider_ref':data['object_id']},{'$setOnInsert':document(
            provider='stripe',provider_ref=data['object_id'],kind='chargeback',status='review_required',payment_intent=data.get('payment_intent'))},upsert=True)


def _event_error_code(exc):
    if isinstance(exc,HTTPException) and isinstance(exc.detail,dict):
        code=exc.detail.get('code')
        if isinstance(code,str) and code.replace('_','').isalnum():return code[:64]
    if isinstance(exc,(stripe.StripeError,PaymentProviderError)):return 'PROVIDER_REQUEST_FAILED'
    return 'PROCESSING_FAILED'

async def claim_payment_event(provider_id,event_id):
    stamp=now()
    stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
    result=await db.payment_events.update_one({
        'provider':provider_id,'event_id':event_id,'processed':{'$ne':True},
        '$or':[
            {'status':{'$in':['queued','failed',None]}},
            {'status':'processing','$or':[{'processing_started_at':{'$lte':stale_before}},{'processing_started_at':{'$exists':False}}]},
        ]},
        {'$set':{'status':'processing','processing_started_at':stamp,'last_attempt_at':stamp},'$unset':{'next_attempt_at':'','manual_retry_required':''},'$inc':{'attempt_count':1}})
    return bool(result.modified_count)

async def run_payment_event(event):
    event_filter={'provider':event['provider'],'event_id':event['event_id']}
    try:
        await process_payment_event(event)
        await db.payment_events.update_one(event_filter,{'$set':{'status':'processed','processed':True,'processed_at':now()},'$unset':{'last_error_code':'','next_attempt_at':'','processing_started_at':'','manual_retry_required':''}})
        return True
    except Exception as exc:
        row=await db.payment_events.find_one(event_filter,{'_id':0,'attempt_count':1}) or {}
        attempts=row.get('attempt_count',1)
        update={'status':'failed','processed':False,'last_error_code':_event_error_code(exc),'failed_at':now()}
        if attempts<MAX_AUTOMATIC_EVENT_ATTEMPTS:
            delay=min(30*(2**max(attempts-1,0)),3600)
            update['next_attempt_at']=(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()
        else:
            update['manual_retry_required']=True
        await db.payment_events.update_one(event_filter,{'$set':update,'$unset':{'processing_started_at':'','next_attempt_at':''} if attempts>=MAX_AUTOMATIC_EVENT_ATTEMPTS else {'processing_started_at':''}})
        logging.warning('payment_event_processing_failed event_id=%s error_code=%s',event['event_id'],update['last_error_code'])
        return False

async def reconcile_pending_shop_orders(limit=3):
    """Bounded worker sweep with a shared database cooldown; no provider create calls."""
    moment=datetime.now(timezone.utc)
    rows=await db.checkout_orders.find({
        'payment_status':'pending','provider':{'$in':['stripe','revolut']},
        'provider_session_id':{'$type':'string','$ne':''},
        'created_at':{'$lte':(moment-timedelta(minutes=2)).isoformat()},
        '$or':[{'status_poll_after':{'$exists':False}},{'status_poll_after':{'$lte':moment}}],
    },{'_id':0}).sort([('status_poll_after',1),('created_at',1)]).limit(limit).to_list(limit)
    async def reconcile(row):
        if not await claim_provider_poll(db.checkout_orders,row,'payment_status',('pending',)):
            return
        try:
            provider=gateway(row['provider'])
            if provider.is_live() is not row.get('livemode'):
                fail(409,'PAYMENT_MODE_MISMATCH','Stored order payment mode differs from configured provider.')
            session=await provider.retrieve(row['provider_session_id'])
            await record_verified_session(row['provider'],session)
        except Exception as exc:
            await db.checkout_orders.update_one({'id':row['id'],'payment_status':'pending'},
                {'$set':{'reconciliation_error_code':_event_error_code(exc),
                         'status_poll_after':datetime.now(timezone.utc)+timedelta(minutes=5)}})
            logging.warning('shop_order_reconciliation_failed order_id=%s',row['id'])
        else:
            await db.checkout_orders.update_one({'id':row['id']},
                {'$set':{'reconciled_at':now()},'$unset':{'reconciliation_error_code':''}})
    await asyncio.gather(*(reconcile(row) for row in rows))


class ShopPaymentRecovery(Input):
    provider_session_id:str=Field(min_length=1,max_length=200)


@router.post('/admin/shop/payment-reconciliation/{order_id}',response_model=Result)
async def recover_shop_order_payment(order_id:str,body:ShopPaymentRecovery,user=Depends(current_user)):
    await require(user,'payments.events.retry')
    await rate_limit('shop-payment-recovery:'+user['id'],10,60)
    order=await db.checkout_orders.find_one({'id':order_id},{'_id':0})
    if not order:
        fail(404,'ORDER_NOT_FOUND','Order not found.')
    provider_id=order.get('provider')
    if not ((provider_id=='stripe' and re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',body.provider_session_id))
            or (provider_id=='revolut' and valid_revolut_uuid(body.provider_session_id))):
        fail(422,'INVALID_PAYMENT_REFERENCE','Enter a valid payment provider reference.')
    if order.get('provider_session_id') and order['provider_session_id']!=body.provider_session_id:
        fail(409,'PAYMENT_MISMATCH','The order already has a different payment session.')
    provider=gateway(provider_id)
    if provider.is_live() is not order.get('livemode'):
        fail(409,'PAYMENT_MODE_MISMATCH','Stored order payment mode differs from configured provider.')
    session=await provider.retrieve(body.provider_session_id)
    if session.get('id')!=body.provider_session_id:
        fail(409,'PAYMENT_MISMATCH','The provider returned a different payment reference.')
    _validate_shop_provider_session(provider_id,session,order)
    recovered=await _recover_shop_provider_session(provider_id,session,order_id)
    if not recovered:
        fail(409,'PAYMENT_MISMATCH','Payment cannot be associated with the order.')
    await record_verified_session(provider_id,session)
    current=await db.checkout_orders.find_one({'id':order_id},{'_id':0,'status':1,'payment_status':1})
    await audit(user,'shop.payment_reconciled','checkout_order',order_id,after={'payment_status':current['payment_status']})
    return {'order_id':order_id,'status':current['status'],'payment_status':current['payment_status']}


async def prepare_pending_shop_finance(limit=3):
    """Retry Finance handoff independently of the already verified payment state."""
    moment=datetime.now(timezone.utc)
    rows=await db.checkout_orders.find({
        'payment_status':'paid','livemode':True,'verified_source':'provider_api',
        'payment_evidence':{'$type':'object'},'finance_handoff.state':{'$ne':'prepared'},
        '$or':[{'finance_retry_after':{'$exists':False}},{'finance_retry_after':{'$lte':moment}}],
    },{'_id':0,'id':1}).sort([('finance_retry_after',1),('verified_at',1)]).limit(limit).to_list(limit)
    for row in rows:
        try:
            await prepare_shop_finance(row['id'])
        except Exception as exc:
            await db.checkout_orders.update_one(
                {'id':row['id'],'payment_status':'paid','finance_handoff.state':{'$ne':'prepared'}},
                {'$set':{'finance_handoff.state':'review_required',
                         'finance_handoff.error_code':_event_error_code(exc),
                         'finance_retry_after':datetime.now(timezone.utc)+timedelta(minutes=10)}})
            logging.warning('shop_finance_preparation_failed order_id=%s',row['id'])


async def payment_event_worker():
    """Process persisted events; the database claim is safe across app replicas."""
    last_promotion_claim_sweep=0.0
    while True:
        try:
            current_time=asyncio.get_running_loop().time()
            if current_time-last_promotion_claim_sweep>=60:
                await reconcile_pending_shop_orders()
                await prepare_pending_shop_finance()
                await release_expired_claims()
                last_promotion_claim_sweep=current_time
            stamp=now()
            stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
            rows=await db.payment_events.find({
                'provider':{'$in':['stripe','revolut']},'processed':{'$ne':True},'attempt_count':{'$lt':MAX_AUTOMATIC_EVENT_ATTEMPTS},
                '$or':[
                    {'status':{'$in':['queued','failed']},'$and':[{'$or':[{'next_attempt_at':{'$lte':stamp}},{'next_attempt_at':{'$exists':False}}]}]},
                    {'status':'processing','$or':[{'processing_started_at':{'$lte':stale_before}},{'processing_started_at':{'$exists':False}}]},
                ]},
                {'_id':0}).sort('created_at',1).limit(1).to_list(1)
            event=rows[0] if rows else None
            if not event:
                await asyncio.sleep(1)
                continue
            if not await claim_payment_event(event['provider'],event['event_id']):
                await asyncio.sleep(0)
                continue
            event['attempt_count']=event.get('attempt_count',0)+1
            await run_payment_event(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('payment_event_worker_failed error_type=%s',type(exc).__name__)
            await asyncio.sleep(2)

@router.get('/admin/payment-events',response_model=list[Result])
async def payment_events(status:Literal['queued','processing','failed','processed']|None=None,limit:int=Query(50,ge=1,le=100),user=Depends(current_user)):
    await require(user,'payments.events.view')
    query={'provider':{'$in':['stripe','revolut']}}
    if status:query['status']=status
    projection={'_id':0,'provider':1,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'created_at':1,'processed_at':1,'failed_at':1,'next_attempt_at':1,'last_error_code':1,'manual_retry_required':1}
    return await db.payment_events.find(query,projection).sort('created_at',-1).limit(limit).to_list(limit)

@router.post('/admin/payment-events/{event_id}/retry',response_model=Result)
async def retry_payment_event(event_id:str,user=Depends(current_user)):
    await require(user,'payments.events.retry')
    await rate_limit('payment-event-retry:'+user['id'],10,60)
    event=await db.payment_events.find_one({'provider':{'$in':['stripe','revolut']},'event_id':event_id},{'_id':0})
    if not event:fail(404,'NOT_FOUND','Payment event not found.')
    if event.get('processed'):fail(409,'ALREADY_PROCESSED','This payment event has already been processed.')
    if not event.get('event_type') or not isinstance(event.get('event_data'),dict):fail(409,'EVENT_PAYLOAD_UNAVAILABLE','The payment provider must redeliver this legacy event before retry.')
    stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
    stale_processing=event.get('status')=='processing' and (not event.get('processing_started_at') or event['processing_started_at']<=stale_before)
    if event.get('status')!='failed' and not stale_processing:fail(409,'EVENT_NOT_RETRYABLE','Only failed or stale payment events can be retried.')
    if not await claim_payment_event(event['provider'],event_id):fail(409,'EVENT_NOT_RETRYABLE','This event is queued or currently processing.')
    try:
        await audit(user,'payment.event_retry_requested','payment_event',event_id,after={'attempt_count':event.get('attempt_count',0)+1})
    except Exception:
        restore={'status':'failed'}
        if event.get('next_attempt_at'):restore['next_attempt_at']=event['next_attempt_at']
        if event.get('manual_retry_required') or event.get('attempt_count',0)+1>=MAX_AUTOMATIC_EVENT_ATTEMPTS:restore['manual_retry_required']=True
        await db.payment_events.update_one({'provider':event['provider'],'event_id':event_id,'status':'processing'}, {'$set':restore,'$unset':{'processing_started_at':''}})
        raise
    event['attempt_count']=event.get('attempt_count',0)+1
    await run_payment_event(event)
    updated=await db.payment_events.find_one({'provider':event['provider'],'event_id':event_id},{'_id':0,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'last_error_code':1,'processed_at':1,'next_attempt_at':1})
    return updated

@router.get('/shop/orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    if not staff(user):
        from shop_policy import order_scope,order_projection
        scope=await order_scope(user,'shop.orders.view')
        rows=await db.checkout_orders.find(scope,{'_id':0}).sort('created_at',-1).limit(200).to_list(200)
        return [order_projection(row,user) for row in rows]
    rows=await scoped_rows(user,'checkout_orders','finance.read')
    if 'shop.pricing.view' not in permissions(user):
        for order in rows:
            for item in order.get('items',[]):
                item.pop('price_rule_id',None);item.pop('price_source',None)
    return rows

@router.get('/admin/payment-providers',response_model=Result)
async def providers(user=Depends(current_user)):
    await require(user,'settings.write');cfg=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    try:tax=await gateway('stripe').tax_status()
    except Exception:tax={'ready':False,'status':'unavailable'}
    cfg=cfg or {'id':'gateways','active_provider':'stripe','enabled':False,'tax_mode':'calc_only','version':0}
    return {**cfg,'providers':[
        {'id':'stripe','name':'Stripe','implemented':True,
         'configured':bool(os.environ.get('STRIPE_SECRET_KEY')),'mode':os.environ.get('STRIPE_MODE'),
         'supports_invoice_links':True,'supports_physical_shipping':True},
        {'id':'revolut','name':'Revolut Business','implemented':True,
         'configured':bool(os.environ.get('REVOLUT_SECRET_KEY') and os.environ.get('REVOLUT_WEBHOOK_SECRET')
                           and os.environ.get('REVOLUT_MODE') in ('sandbox','live')),
         'mode':os.environ.get('REVOLUT_MODE'),'supports_invoice_links':True,
         'supports_physical_shipping':True}
    ],'tax':tax,'mode':os.environ.get('STRIPE_MODE'),
       'claim_url':os.environ.get('STRIPE_ONBOARDING_URL'),'currency':'EUR'}

class ProviderChoice(Input):
    active_provider:str
    enabled:bool
    tax_mode:Literal['calc_only','diy']='calc_only'
    version:int
    confirm_diy:bool=False

@router.put('/admin/payment-providers',response_model=Result)
async def choose_provider(body:ProviderChoice,user=Depends(current_user)):
    await require(user,'settings.write');adapter=gateway(body.active_provider)
    if body.active_provider=='revolut' and body.tax_mode!='diy':
        fail(422,'TAX_MODE_UNSUPPORTED','Revolut requires externally calculated VAT.')
    if body.enabled:adapter.is_live()
    if body.tax_mode=='diy' and not body.confirm_diy:fail(422,'TAX_ACKNOWLEDGEMENT_REQUIRED','Explicitly confirm that you will manage tax outside the payment provider.')
    if body.enabled and body.tax_mode=='calc_only':
        tax=await adapter.tax_status()
        if not tax['ready']:fail(409,'TAX_SETUP_REQUIRED','Add the verified business address in Stripe Tax before enabling checkout.')
    result=await db.payment_settings.update_one({'id':'gateways','version':body.version},{'$set':body.model_dump(exclude={'version','confirm_diy'}),'$inc':{'version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Payment settings changed. Reload first.')
    await audit(user,'payment.provider_changed','settings','gateways',after=body.model_dump(exclude={'confirm_diy'}))
    return await providers(user)
)
    shipping_method_id:str|None=Field(default=None,min_length=1,max_length=128)
    shipping_quote_minor:int|None=Field(default=None,strict=True,ge=0,le=10000000)
    shipping_settings_revision:int|None=Field(default=None,strict=True,ge=1)
    items:list[CartItem]=Field(min_length=1,max_length=30)
    coupon_code:str|None=Field(default=None,min_length=3,max_length=40,pattern=r'^[A-Za-z0-9_-]+$')
    campaign_session_id:UUID|None=None
    campaign_consent:Literal[True]|None=None
    campaign_consent_version:Literal['v2']|None=None

class InvoicePaymentLinkCreate(Input):
    amount_minor:int|None=Field(default=None,ge=1,le=10000000000)
    expires_at:datetime|None=None

def line_taxonomy_snapshot(product):
    category_ids=product.get('category_ids') or []
    return {
        'brand_id':product.get('brand_id'),
        'category_ids':list(dict.fromkeys(value for value in category_ids if isinstance(value,str) and value)),
    }

SHIPPABLE_PRODUCT_TYPES={'physical','accessory'}

def checkout_shipping_countries(settings):
    """Return enabled carrier destinations in Stripe's ISO country-code format."""
    methods=settings.get('shipping_methods',[]) if isinstance(settings,dict) else []
    countries={
        str(country).strip().upper()
        for method in methods if isinstance(method,dict) and method.get('enabled')
        for country in method.get('countries',[])
        if isinstance(country,str) and re.fullmatch(r'[A-Za-z]{2}',country.strip())
    }
    return sorted(countries)

def verified_checkout_shipping_address(session,allowed_countries):
    """Normalize only a provider-collected shipping address; never use billing data."""
    def as_mapping(value):
        if isinstance(value,Mapping):return value
        converter=getattr(value,'to_dict_recursive',None)
        if callable(converter):
            try:value=converter()
            except Exception:return None
        return value if isinstance(value,Mapping) else None

    session=as_mapping(session)
    if session is None:return None
    details=as_mapping(session.get('shipping_details'))
    address=as_mapping(details.get('address')) if details is not None else None
    if address is None:return None
    country=str(address.get('country') or '').strip().upper()
    allowed={str(value).strip().upper() for value in allowed_countries if isinstance(value,str)}
    if not re.fullmatch(r'[A-Z]{2}',country) or country not in allowed:return None

    def clean(value,limit):
        if not isinstance(value,str):return ''
        value=value.strip()
        if any(ord(character)<32 and character not in '\t' for character in value):return ''
        return value[:limit]

    name=clean(details.get('name'),160)
    line1=clean(address.get('line1'),200)
    city=clean(address.get('city'),100)
    postal_code=clean(address.get('postal_code'),32)
    if not all((name,line1,city,postal_code)):return None
    return {
        'name':name,'line1':line1,'line2':clean(address.get('line2'),200),
        'city':city,'region':clean(address.get('state'),100),'postal_code':postal_code,
        'country':country,'country_code':country,
    }

async def quote_items(items,customer_id=None,dealer_org_id=None):
    if len({(x.product_id,x.variant_id) for x in items})!=len(items):fail(422,'DUPLICATE_ITEM','Each product configuration must appear only once.')
    lines=[]
    for item in items:
        row=await db.products.find_one({'id':item.product_id,'publication':{'$type':'object'}},{'_id':0,'id':1,'publication':1,'brand_id':1,'category_ids':1,'product_type':1})
        if not row:fail(409,'PRODUCT_UNAVAILABLE','A product is no longer published.')
        p=row['publication']
        variants=[v for v in p.get('variants',[]) if v.get('status','active')=='active']
        variant=next((v for v in variants if v.get('id')==item.variant_id),None) if item.variant_id else None
        if p.get('purchase_mode')!='purchase':fail(409,'ENQUIRY_ONLY','This product requires an approved quote before purchase.')
        if variants and not item.variant_id:fail(422,'VARIANT_REQUIRED','Choose a product configuration before purchase.')
        if item.variant_id and not variant:fail(409,'VARIANT_UNAVAILABLE','This product configuration is no longer available.')
        if not variant and not variants and p.get('price_minor',0)<=0:fail(409,'ENQUIRY_ONLY','This product requires an approved quote before purchase.')
        pricing=await resolve_price({**p,'id':row['id'],'category_ids':row.get('category_ids',[])},variant,item.quantity,customer_id,dealer_org_id)
        if pricing['unit_price_minor']<=0:fail(409,'PRICE_UNAVAILABLE','This product configuration does not have an approved purchase price.')
        lines.append({'product_id':item.product_id,'title':p['title']['en'],'title_localized':p['title'],'quantity':item.quantity,
            'product_type':row.get('product_type') or p.get('product_type') or 'unclassified',
            'price_minor':pricing['unit_price_minor'],'currency':pricing['currency'],'price_rule_id':pricing['rule_id'],'price_source':pricing['price_source'],
            'featured':bool(p.get('featured')),
            **({'variant_id':variant['id'],'variant_sku':variant.get('sku'),'variant_name':variant.get('name',{}),'variant_attributes':variant.get('attributes',{})} if variant else {}),
            'image':p.get('image'),'sku':p.get('sku'),**line_taxonomy_snapshot({**p,'brand_id':row.get('brand_id',p.get('brand_id')),'category_ids':row.get('category_ids',p.get('category_ids',[]))})})
    return lines

@router.post('/shop/quote',response_model=Result)
async def quote(body:Cart):
    if body.coupon_code:
        fail(401,'CUSTOMER_ACCOUNT_REQUIRED','Sign in to apply a coupon.')
    lines=await quote_items(body.items)
    lines,promotion=await apply_coupon(lines,None)
    return quote_projection(lines,promotion)

def quote_projection(lines,promotion):
    # Pricing rule identifiers are retained only on the eventual order snapshot.
    public_lines=[{key:value for key,value in line.items() if key not in ('price_rule_id','price_source','featured')} for line in lines]
    currency=lines[0]['currency'] if lines else 'EUR'
    if any(line['currency']!=currency for line in lines):fail(409,'MIXED_CURRENCY_CART','A cart must use one currency.')
    subtotal=sum(i['price_minor']*i['quantity'] for i in lines)
    discount=promotion.get('discount_minor',0)
    return {'items':public_lines,'subtotal_minor':subtotal,'discount_minor':discount,
        'payable_subtotal_minor':subtotal-discount,'promotion':promotion.get('promotion'),
        'currency':currency,'tax_calculated_at_checkout':True}

async def checkout_customer_context(user):
    cid=next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(403,'CUSTOMER_ACCOUNT_REQUIRED','Use a customer account to place an order.')
    customer=await customer_record(user,cid,'self.write')
    if customer['status']!='active':fail(403,'CUSTOMER_INACTIVE','Your customer account is inactive.')
    dealer_org_id=None
    if 'dealer' in user.get('roles',[]):
        dealer_org_id=user.get('organization_id')
        if not dealer_org_id or not await db.organizations.find_one({'id':dealer_org_id,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):
            fail(403,'DEALER_NOT_CONFIGURED','The dealer organization must be verified before checkout.')
    elif customer.get('owner_org_id') not in (None,'rteq'):
        dealer=await db.organizations.find_one({'id':customer['owner_org_id'],'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1})
        if not dealer:fail(409,'DEALER_NOT_FOUND','The customer dealer relationship must be reviewed before checkout.')
        dealer_org_id=dealer['id']
    customer_type='dealer' if dealer_org_id else customer.get('customer_type')
    return cid,customer,dealer_org_id,customer_type

@router.get('/payments/checkout-options',response_model=Result)
async def checkout_options():
    """Public display-only information. No credentials, provider mode or secrets."""
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0,'active_provider':1,'enabled':1,'tax_mode':1}) or {}
    provider=settings.get('active_provider','stripe')
    methods=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1}) or {}
    countries=checkout_shipping_countries(methods)
    return {'active_provider':provider if provider in ('stripe','revolut') else 'stripe',
            'provider_name':'Revolut Business' if provider=='revolut' else 'Stripe',
            'enabled':bool(settings.get('enabled')),'requires_shipping_address':provider=='revolut',
            'shipping_countries':countries,
            'tax_is_external':settings.get('tax_mode')=='diy'}

@router.post('/payments/quote',response_model=Result)
async def customer_quote(body:Cart,user=Depends(current_user)):
    await rate_limit('shop-coupon-quote:'+user['id'],20,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    return quote_projection(lines,promotion)

def shipping_rate_options(settings, country, currency, merchandise_minor):
    """Quote only explicit rates; missing prices never imply free delivery."""
    options=[]
    if type(merchandise_minor) is not int or merchandise_minor<0:
        fail(409,'SHIPPING_QUOTE_INVALID','The merchandise total requires review.')
    for method in settings.get('shipping_methods',[]):
        if not isinstance(method,dict) or method.get('enabled') is not True:
            continue
        if country not in (method.get('countries') or []) or method.get('rate_currency')!=currency:
            continue
        rate=method.get('flat_rate_minor')
        threshold=method.get('free_shipping_from_minor')
        if type(rate) is not int or not 0<=rate<=10000000 or not method.get('id'):
            continue
        if threshold is not None and (type(threshold) is not int or threshold<=0):
            continue
        charge=0 if threshold is not None and merchandise_minor>=threshold else rate
        options.append({**{k:method.get(k) for k in ('id','code','name_en','name_el','carrier','service_level')},
            'shipping_minor':charge,'currency':currency,'free_shipping_from_minor':threshold,
            'tax_status':'pending_review'})
    return sorted(options,key=lambda row:(row['shipping_minor'],row['id']))


@router.post('/payments/shipping-quote',response_model=Result)
async def customer_shipping_quote(body:Cart,user=Depends(current_user)):
    await rate_limit('shop-shipping-quote:'+user['id'],20,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    quote=quote_projection(lines,promotion)
    if not any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in lines):
        return {'shipping_required':False,'options':[],'currency':quote['currency'],'tax_status':'pending_review'}
    if not body.shipping_address:
        fail(422,'SHIPPING_ADDRESS_REQUIRED','Enter your delivery destination.')
    settings=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1,'revision':1}) or {}
    options=shipping_rate_options(settings,body.shipping_address.country_code,quote['currency'].upper(),
        quote['payable_subtotal_minor'])
    return {'shipping_required':True,'options':options,'currency':quote['currency'],
        'settings_revision':settings.get('revision'),'tax_status':'pending_review',
        'checkout_shipping_charge_enabled':False}


def _shop_checkout_response(order, session):
    """Only hand off to a known hosted checkout in the order's original mode."""
    if not isinstance(session, Mapping):
        return None
    provider_id=order.get('provider')
    session_id=session.get('session_id')
    valid_id=(provider_id=='stripe' and isinstance(session_id,str)
              and bool(re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',session_id))) or (
              provider_id=='revolut' and valid_revolut_uuid(session_id))
    url=_verified_checkout_url(session.get('checkout_url'),provider_id)
    if not valid_id or not url or type(session.get('livemode')) is not bool or session['livemode'] is not order.get('livemode'):
        return None
    return {'checkout_url':url,'session_id':session_id,'order_id':order['id']}


def _replay_shop_checkout(previous, request_hash):
    if previous.get('request_hash')!=request_hash:
        fail(409,'IDEMPOTENCY_CONFLICT','This checkout identifier belongs to a different cart.')
    if previous.get('payment_status')!='pending':
        fail(409,'CHECKOUT_CLOSED','This order is no longer awaiting payment. Review your order history.')
    if previous.get('status') in ('setup_required','review_required'):
        fail(409,'CHECKOUT_REVIEW_REQUIRED','This checkout requires review. Contact support before trying another payment.')
    if previous.get('status')=='initiated' and previous.get('checkout_url'):
        response=_shop_checkout_response(previous,{'checkout_url':previous.get('checkout_url'),
            'session_id':previous.get('provider_session_id'),'livemode':previous.get('livemode')})
        if response:
            return response
        fail(409,'CHECKOUT_REVIEW_REQUIRED','The saved payment session requires review.')
    fail(409,'CHECKOUT_PENDING','This checkout is being prepared. Retry shortly.')


async def _checkout_stock_transaction(callback):
    # This operation records a reservation, not financial posting. Existing
    # payment-provider and finance approvals remain independently enforced.
    hello=await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg')!='isdbgrid':
        fail(503,'TRANSACTIONS_REQUIRED','Stock and coupon checkout requires a transaction-capable database.')
    async with await client.start_session() as tx:
        return await tx.with_transaction(callback)


async def _create_checkout_order(order,user):
    physical=any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in order['items'])
    if not physical and not order.get('promotion_id'):
        await db.checkout_orders.insert_one(order.copy())
        return
    async def commit(tx):
        await db.checkout_orders.insert_one(order.copy(),session=tx)
        if physical:
            await reserve_checkout_stock(order['id'],user,tx)
        if order.get('promotion_id'):
            await reserve_coupon(order['promotion_id'],order['customer_id'],order['id'],session=tx)
    await _checkout_stock_transaction(commit)


async def _verified_order_transition(order,values):
    """Apply provider-confirmed status, coupon use and stock in one transaction."""
    async def commit(tx):
        result=await db.checkout_orders.update_one(
            {'id':order['id'],'payment_status':'pending'}, {'$set':values},session=tx)
        if not result.modified_count:
            return False
        paid=values['payment_status']=='paid'
        if order.get('stock_reservation'):
            await settle_checkout_stock(order['id'],{'id':'system:payment-provider'},
                'capture' if paid else 'release',tx)
        if order.get('promotion_id'):
            await set_claim_status(order['id'],'redeemed' if paid else 'released',session=tx)
        return True
    if order.get('stock_reservation') or order.get('promotion_id'):
        return await _checkout_stock_transaction(commit)
    result=await db.checkout_orders.update_one(
        {'id':order['id'],'payment_status':'pending'},{'$set':values})
    return bool(result.modified_count)


@router.post('/payments/checkout',response_model=Result)
async def checkout(body:Cart,user=Depends(current_user),idempotency_key:str=Header(...,alias='Idempotency-Key')):
    if len(idempotency_key)<8 or len(idempotency_key)>120:fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid checkout request identifier.')
    await rate_limit('checkout:'+user['id'],10,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    # Campaign attribution is optional analytics metadata and must not change cart idempotency.
    request_fields=body.model_dump(include={'items','coupon_code'})
    if body.shipping_address is not None:
        request_fields['shipping_address']=body.shipping_address.model_dump()
    request_hash=hashlib.sha256(json.dumps(request_fields,sort_keys=True).encode()).hexdigest()
    previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
    if previous:
        return _replay_shop_checkout(previous,request_hash)
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    if not settings or not settings['enabled']:fail(503,'CHECKOUT_NOT_ENABLED','Online checkout awaits payment and tax setup. Please request a quote.')
    provider=gateway(settings['active_provider'])
    is_live=provider.is_live()
    if is_live:
        approvals=await db.launch_approvals.distinct('gate',{'status':'approved','evidence_reference':{'$type':'string','$ne':''}})
        if not {'tax_policy','lawful_catalog','payments'}.issubset(set(approvals)):fail(503,'LIVE_PAYMENTS_GATED','Live payments await the required approvals.')
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    currency=lines[0]['currency'].lower()
    if any(line['currency'].lower()!=currency for line in lines):fail(409,'MIXED_CURRENCY_CART','A cart must use one currency.')
    campaign_session_id=None
    if body.campaign_session_id and body.campaign_consent is True and body.campaign_consent_version=='v2':
        campaign_session_id=str(body.campaign_session_id)
    shipping_countries=[]
    if any(line.get('product_type') in SHIPPABLE_PRODUCT_TYPES for line in lines):
        shop_settings=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'shipping_methods':1}) or {}
        shipping_countries=checkout_shipping_countries(shop_settings)
        if not shipping_countries:
            fail(503,'SHIPPING_NOT_CONFIGURED','Physical product checkout requires an enabled shipping method with supported destinations.')
    subtotal=sum(i['price_minor']*i['quantity'] for i in lines)
    discount=promotion.get('discount_minor',0)
    order=document(customer_id=cid,created_by=user['id'],dealer_org_id=dealer_org_id,items=lines,subtotal_minor=subtotal,
        discount_minor=discount,checkout_subtotal_minor=subtotal-discount,
        promotion_id=(promotion.get('promotion') or {}).get('id'),promotion_code=(promotion.get('promotion') or {}).get('code'),
        promotion_name=(promotion.get('promotion') or {}).get('name'),promotion_snapshot=promotion.get('promotion_snapshot'),currency=currency,
        provider=provider.id,status='initiated',payment_status='pending',idempotency_key=idempotency_key,request_hash=request_hash,tax_mode=settings['tax_mode'],livemode=is_live)
    # Hosted Revolut checkout does not collect a Stripe-compatible shipping
    # address. Collect it *before* redirect; require a warehouse review before
    # fulfilment rather than claiming the provider verified this address.
    revolut_shipping=None
    if provider.id=='revolut' and shipping_countries:
        if not body.shipping_address:
            fail(422,'SHIPPING_ADDRESS_REQUIRED','Enter your delivery address before Revolut checkout.')
        revolut_shipping=body.shipping_address.model_dump()
        if revolut_shipping['country_code'] not in shipping_countries:
            fail(409,'SHIPPING_COUNTRY_UNAVAILABLE','Delivery is not available for this country.')
        revolut_shipping['country']=revolut_shipping['country_code']
    if shipping_countries:order['shipping_address_countries']=shipping_countries
    if revolut_shipping:
        order.update(shipping_address=revolut_shipping,shipping_address_verified=False,
                     shipping_address_source='customer_supplied',
                     shipping_address_issue='warehouse_review_required')
    # Persist identity and immutable quote BEFORE the external provider call; SDK retries use this ID.
    try:
        await _create_checkout_order(order,user)
    except DuplicateKeyError:
        # A concurrent request won the unique customer/idempotency-key index.
        # Never create a second hosted provider session for that request.
        previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
        if previous:
            return _replay_shop_checkout(previous,request_hash)
        raise
    if campaign_session_id:
        try:
            consented_session=await db.campaign_sessions.find_one({
                'id':campaign_session_id,'consent_version':'v2','expires_at':{'$gt':datetime.now(timezone.utc)},
            },{'_id':0,'id':1,'expires_at':1})
            if consented_session:
                attribution=document(session_id=campaign_session_id,order_id=order['id'],expires_at=consented_session['expires_at'])
                await db.campaign_order_attributions.update_one({'order_id':order['id']},{'$setOnInsert':attribution},upsert=True)
                still_consented=await db.campaign_sessions.find_one({
                    'id':campaign_session_id,'consent_version':'v2','expires_at':{'$gt':datetime.now(timezone.utc)},
                },{'_id':0,'id':1})
                if not still_consented:
                    await db.campaign_order_attributions.delete_one({'order_id':order['id'],'session_id':campaign_session_id})
        except Exception:
            logging.warning('campaign_order_attribution_capture_failed')
    try:
        session=await provider.checkout(order,ORIGIN+'/payment/success?session_id={CHECKOUT_SESSION_ID}',ORIGIN+'/cart?cancelled=1',settings['tax_mode'])
    except (stripe.StripeError,PaymentProviderError,HTTPException):
        # The request may have reached the provider even if the response was lost.
        # Never release the reservation or coupon without authoritative evidence.
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},
            {'$set':{'status':'review_required','provider_error_code':'PROVIDER_REQUEST_UNCERTAIN'}})
        fail(503,'CHECKOUT_REVIEW_REQUIRED','Payment setup could not be confirmed. Contact support before trying another payment.')
    response=_shop_checkout_response(order,session)
    if response is None:
        # Provider may have created an order even when its response is invalid.
        # Retain the immutable order and coupon claim for reconciliation.
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},
            {'$set':{'status':'review_required','provider_error_code':'PROVIDER_SESSION_INVALID'}})
        fail(503,'CHECKOUT_REVIEW_REQUIRED','The provider returned an invalid payment session. Contact support before trying another payment.')
    saved=await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending',
        '$or':[{'provider_session_id':{'$exists':False}},{'provider_session_id':None},
               {'provider_session_id':response['session_id']}]},{'$set':{
        'session_id':response['session_id'],'checkout_url':response['checkout_url'],
        'provider_session_id':response['session_id']}})
    if not saved.matched_count:
        fail(409,'CHECKOUT_REVIEW_REQUIRED','The order payment state changed. Check your order history.')
    await audit(user,'checkout.created','checkout_order',order['id'])
    return {**response,'livemode':is_live}

def valid_revolut_uuid(value):
    try:
        from uuid import UUID
        return isinstance(value,str) and str(UUID(value))==value.lower()
    except (TypeError,ValueError,AttributeError):
        return False

def _payment_link_public(row):
    return {key:row.get(key) for key in ('id','invoice_id','invoice_no','customer_id','customer_name','amount_minor',
        'currency','status','expires_at','provider','created_at','created_by','verified_at','review_code') if row.get(key) is not None}

def _verified_checkout_url(value,provider_id='stripe'):
    if not isinstance(value,str) or not value or any(ord(c)<33 or ord(c)==127 for c in value):
        return None
    try:
        parsed=urlsplit(value or '')
        port=parsed.port
    except (TypeError,ValueError):return None
    hosts={'stripe':{'checkout.stripe.com'},'revolut':{'checkout.revolut.com','sandbox-checkout.revolut.com'}}
    if parsed.scheme!='https' or parsed.hostname not in hosts.get(provider_id,set()) or parsed.username or parsed.password or port not in (None,443):
        return None
    return value

def _payment_link_expiry(value):
    current=datetime.now(timezone.utc)
    expiry=value or current+timedelta(hours=24)
    if expiry.tzinfo is None or expiry.utcoffset() is None:
        fail(422,'INVALID_EXPIRY','Payment link expiry must include a timezone.')
    expiry=expiry.astimezone(timezone.utc)
    if expiry<current+timedelta(minutes=30) or expiry>current+timedelta(hours=24):
        fail(422,'INVALID_EXPIRY','Payment link expiry must be between 30 minutes and 24 hours from now.')
    return expiry.isoformat()

async def _invoice_outstanding(invoice,session=None):
    allocations=await db.payment_allocations.aggregate([
        {'$match':{'invoice_id':invoice['id'],'customer_id':invoice['customer_id'],'status':{'$in':['confirmed','posted']}}},
        {'$group':{'_id':None,'total':{'$sum':'$amount_minor'}}}],session=session).to_list(1)
    credits=await db.credit_notes.aggregate([
        {'$match':{'invoice_id':invoice['id'],'customer_id':invoice['customer_id'],'status':'issued'}},
        {'$group':{'_id':None,'total':{'$sum':'$amount_total_minor'}}}],session=session).to_list(1)
    total=invoice.get('amount_total_minor') or invoice.get('total_minor')
    if isinstance(total,bool) or not isinstance(total,int) or total<=0:
        fail(409,'INVOICE_TOTAL_UNAVAILABLE','The invoice total must be verified before requesting payment.')
    paid=max(allocations[0]['total'] if allocations else 0,invoice.get('paid_minor',0) or 0)
    credited=credits[0]['total'] if credits else 0
    return max(0,total-paid-credited)

def _invoice_payment_revision_filter(invoice):
    revision=invoice.get('revision') or 1
    query={'id':invoice['id'],'status':invoice['status']}
    query['$or']=[{'revision':revision},{'revision':{'$exists':False}}] if revision==1 else [{'revision':revision}]
    return query,revision

async def _payment_link_settings():
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    if not settings or not settings.get('enabled'):
        fail(503,'PAYMENT_LINKS_NOT_ENABLED','Payment links await approved payment and tax setup.')
    provider=gateway(settings['active_provider'])
    live=provider.is_live()
    if live:
        approvals=await db.launch_approvals.distinct('gate',{'status':'approved','evidence_reference':{'$type':'string','$ne':''}})
        if not {'wallet_policy','tax_policy','lawful_catalog','payments'}.issubset(set(approvals)):
            fail(503,'LIVE_PAYMENTS_GATED','Live payment links await the required approvals.')
    return settings,provider,live

async def _create_payment_link_session(row,provider,actor):
    try:
        session=await provider.checkout_payment_request(row,
            ORIGIN+'/payment/success?session_id={CHECKOUT_SESSION_ID}',
            ORIGIN+'/workspace/accounting?payment_cancelled=1')
        checkout_url=_verified_checkout_url(session.get('checkout_url'),provider.id)
        session_id=session.get('session_id')
        valid_id=isinstance(session_id,str) and (
            session_id.startswith('cs_') if provider.id=='stripe' else valid_revolut_uuid(session_id))
        if (not valid_id or bool(session.get('livemode'))!=bool(row.get('provider_livemode'))
                or not checkout_url):
            await db.payment_links.update_one({'id':row['id'],'status':'creating'},{'$set':{'status':'review_required','review_code':'PROVIDER_URL_INVALID','updated_at':now()},'$unset':{'active_invoice_id':''}})
            fail(503,'PAYMENT_LINK_UNAVAILABLE','The payment provider returned an invalid hosted checkout URL.')
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['creating','setup_required']}},{'$set':{
            'status':'open','provider_session_id':session['session_id'],'provider_livemode':bool(session['livemode']),
            'provider_expires_at':session['expires_at'],'updated_at':now()},'$unset':{'review_code':''}})
        await audit(actor,'payment_link.created','payment_link',row['id'],after={
            'invoice_id':row['invoice_id'],'amount_minor':row['amount_minor'],'currency':row['currency'],'expires_at':row['expires_at']})
        return {'payment_link':_payment_link_public(await db.payment_links.find_one({'id':row['id']},{'_id':0})),
            'checkout_url':session['checkout_url']}
    except HTTPException:
        raise
    except (stripe.StripeError,PaymentProviderError) as exc:
        await db.payment_links.update_one({'id':row['id'],'status':'creating'},{'$set':{'status':'setup_required','updated_at':now()}})
        logging.warning('payment_link_provider_request_failed link_id=%s provider_exception=%s',row['id'],type(exc).__name__)
        fail(503,'PAYMENT_LINK_SETUP_REQUIRED','The payment provider could not prepare this link. Retry the same request or review provider settings.')

@router.post('/finance/accounting/invoices/{invoice_id}/payment-links',response_model=Result)
async def create_invoice_payment_link(invoice_id:str,body:InvoicePaymentLinkCreate,
        idempotency_key:str|None=Header(default=None,alias='Idempotency-Key'),user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to create a payment link.')
    if not idempotency_key or not 8<=len(idempotency_key)<=120:
        fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
    await rate_limit('invoice-payment-link:'+user['id'],10,300)
    customer_filter=await customer_scope(user,'finance.read')
    customer_ids=await db.customers.distinct('id',customer_filter)
    invoice=await db.invoices.find_one({'id':invoice_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not invoice:fail(404,'INVOICE_NOT_FOUND','Invoice not found.')
    if invoice.get('status') not in ('issued','partially_paid','overdue') or not invoice.get('invoice_no'):
        fail(409,'INVOICE_NOT_PAYABLE','A payment link can only be made for a legally issued invoice.')
    request_key=digest(user['id']+':invoice-payment-link:'+idempotency_key)
    request_hash=hashlib.sha256(json.dumps({'invoice_id':invoice_id,**body.model_dump(mode='json')},sort_keys=True).encode()).hexdigest()
    existing=await db.payment_links.find_one({'request_key':request_key},{'_id':0})
    if existing:
        if existing.get('request_hash')!=request_hash or existing.get('created_by')!=user['id']:
            fail(409,'REQUEST_CONFLICT','This request identifier was used for different payment-link details.')
        if existing.get('status') in ('creating','setup_required'):
            _,provider,_=await _payment_link_settings()
            if provider.id!=existing['provider']:
                fail(409,'PAYMENT_PROVIDER_CHANGED','Retry with the original payment provider.')
            return await _create_payment_link_session(existing,provider,user)
        if existing.get('status')=='open' and existing.get('provider_session_id'):
            provider=gateway(existing['provider'])
            session=await provider.retrieve(existing['provider_session_id'])
            await record_verified_session(existing['provider'],session)
            refreshed=await db.payment_links.find_one({'id':existing['id']},{'_id':0})
            checkout_url=_verified_checkout_url(session.get('url'),provider.id)
            if refreshed.get('status')=='open' and session.get('status')=='open' and checkout_url:
                return {'payment_link':_payment_link_public(refreshed),'checkout_url':checkout_url}
            return {'payment_link':_payment_link_public(refreshed or existing),'checkout_url':None}
        return {'payment_link':_payment_link_public(existing),'checkout_url':None}
    settings,provider,live=await _payment_link_settings()
    total=await _invoice_outstanding(invoice)
    amount=body.amount_minor if body.amount_minor is not None else total
    if total<=0:fail(409,'INVOICE_NO_BALANCE','This invoice has no remaining balance to collect.')
    if amount>total:fail(409,'PAYMENT_EXCEEDS_BALANCE','The requested amount exceeds the invoice balance.')
    currency=str(invoice.get('currency') or 'EUR').upper()
    if not re.fullmatch(r'[A-Z]{3}',currency):fail(409,'INVOICE_CURRENCY_INVALID','The invoice currency is not valid for a payment link.')
    expiry=_payment_link_expiry(body.expires_at)
    row=document(invoice_id=invoice['id'],invoice_no=invoice['invoice_no'],customer_id=invoice['customer_id'],
        customer_name=invoice.get('customer_name',''),amount_minor=amount,currency=currency,
        expires_at=expiry,provider=provider.id,provider_livemode=live,status='creating',created_by=user['id'],
        request_key=request_key,request_hash=request_hash,active_invoice_id=invoice['id'])
    try:
        await db.payment_links.insert_one(row.copy())
    except DuplicateKeyError:
        old=await db.payment_links.find_one({'request_key':request_key},{'_id':0})
        if old:
            if old.get('request_hash')!=request_hash:fail(409,'REQUEST_CONFLICT','This request identifier was used for different payment-link details.')
            if old.get('status') in ('creating','setup_required'):
                return await _create_payment_link_session(old,provider,user)
            return {'payment_link':_payment_link_public(old),'checkout_url':None}
        fail(409,'PAYMENT_LINK_ACTIVE','This invoice already has an active payment link. Expire or cancel it before creating another.')
    return await _create_payment_link_session(row,provider,user)

@router.get('/finance/accounting/invoices/{invoice_id}/payment-links',response_model=list[Result])
async def invoice_payment_links(invoice_id:str,user=Depends(current_user)):
    await require(user,'finance.read')
    scope=await customer_scope(user,'finance.read')
    customer_ids=await db.customers.distinct('id',scope)
    if not await db.invoices.find_one({'id':invoice_id,'customer_id':{'$in':customer_ids}},{'_id':0,'id':1}):
        fail(404,'INVOICE_NOT_FOUND','Invoice not found.')
    rows=await db.payment_links.find({'invoice_id':invoice_id},{'_id':0}).sort('created_at',-1).limit(50).to_list(50)
    return [_payment_link_public(row) for row in rows]

@router.post('/finance/payment-links/{link_id}/retry',response_model=Result)
async def retry_invoice_payment_link(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to retry payment setup.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='setup_required':fail(409,'PAYMENT_LINK_NOT_RETRYABLE','Only a payment link with failed provider setup can be retried.')
    _,provider,live=await _payment_link_settings()
    if provider.id!=row.get('provider') or live!=bool(row.get('provider_livemode')):
        fail(409,'PAYMENT_CONFIGURATION_CHANGED','The payment provider mode changed. Cancel this link before creating another.')
    return await _create_payment_link_session(row,provider,user)

@router.get('/finance/payment-links/{link_id}/url',response_model=Result)
async def invoice_payment_link_url(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to retrieve a payment link.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='open' or not row.get('provider_session_id'):
        fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    provider=gateway(row['provider']);session=await provider.retrieve(row['provider_session_id'])
    await record_verified_session(row['provider'],session)
    row=await db.payment_links.find_one({'id':link_id},{'_id':0})
    if row.get('status')!='open' or session.get('status')!='open':fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    checkout_url=_verified_checkout_url(session.get('url'),row['provider'])
    if not checkout_url:fail(503,'PAYMENT_LINK_UNAVAILABLE','The provider payment link could not be verified.')
    return {'payment_link':_payment_link_public(row),'checkout_url':checkout_url}

@router.post('/finance/payment-links/{link_id}/cancel',response_model=Result)
async def cancel_invoice_payment_link(link_id:str,user=Depends(current_user)):
    await require(user,'finance.write')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to cancel a payment link.')
    scope=await customer_scope(user,'finance.read');customer_ids=await db.customers.distinct('id',scope)
    row=await db.payment_links.find_one({'id':link_id,'customer_id':{'$in':customer_ids}},{'_id':0})
    if not row:fail(404,'PAYMENT_LINK_NOT_FOUND','Payment link not found.')
    if row.get('status')!='open' or not row.get('provider_session_id'):fail(409,'PAYMENT_LINK_NOT_OPEN','This payment link is no longer open.')
    provider=gateway(row['provider'])
    try:session=await provider.expire(row['provider_session_id'])
    except (stripe.StripeError,PaymentProviderError):
        session=await provider.retrieve(row['provider_session_id'])
        if session.get('status')=='complete':
            await record_verified_session(row['provider'],session)
            fail(409,'PAYMENT_LINK_ALREADY_USED','The payment completed before the link could be cancelled.')
        if session.get('status')!='expired':raise
    await record_verified_session(row['provider'],session)
    latest=await db.payment_links.find_one({'id':link_id},{'_id':0})
    if latest and latest.get('status') in ('open','expired'):
        await db.payment_links.update_one({'id':link_id,'status':{'$in':['open','expired']}},{'$set':{
            'status':'cancelled','cancelled_at':now(),'cancelled_by':user['id'],'updated_at':now()},'$unset':{'active_invoice_id':''}})
    await audit(user,'payment_link.cancelled','payment_link',link_id,after={'invoice_id':row['invoice_id']})
    return _payment_link_public(await db.payment_links.find_one({'id':link_id},{'_id':0}))

async def _record_unallocated_payment_link_payment(row,session,reason_code):
    """Retain verified funds for Finance review when the invoice cannot be safely updated."""
    amount=session.get('amount_total')
    currency=str(session.get('currency') or '').upper()
    if isinstance(amount,bool) or not isinstance(amount,int) or amount<=0 or not re.fullmatch(r'[A-Z]{3}',currency):
        await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
            provider=row['provider'],provider_ref=row.get('provider_session_id'),payment_link_id=row['id'],invoice_id=row['invoice_id'],
            kind='invoice_payment_link',status='review_required',reason_code=reason_code,
            expected_amount_minor=row['amount_minor'],expected_currency=row['currency'])},upsert=True)
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required','review_required']}},{'$set':{
            'status':'review_required','payment_status':'paid','review_code':reason_code,'verified_at':now(),'updated_at':now()},
            '$unset':{'active_invoice_id':''}})
        return
    payment_intent=session.get('payment_intent')
    payment=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),
        amount_minor=amount,allocated_minor=0,currency=currency,status='confirmed',
        payment_date=now(),method='online',reference=row['invoice_no'],verified_by=row['provider'],verified_at=now(),
        provider=row['provider'],provider_session_id=row['provider_session_id'],payment_intent=payment_intent,
        payment_link_id=row['id'],review_reason=reason_code)
    await db.payments.update_one({'payment_link_id':row['id']},{'$setOnInsert':payment},upsert=True)
    await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
        provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
        kind='invoice_payment_link',status='review_required',reason_code=reason_code,amount_minor=amount,currency=currency,
        expected_amount_minor=row['amount_minor'],expected_currency=row['currency'])},upsert=True)
    await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required','review_required']}},{'$set':{
        'status':'review_required','payment_status':'paid','review_code':reason_code,'payment_intent':payment_intent,
        'verified_at':now(),'updated_at':now()},'$unset':{'active_invoice_id':''}})

def payment_link_session_matches(row,session):
    metadata=session.get('metadata') or {}
    return (session.get('client_reference_id')==row.get('id')
        and metadata.get('rteq_payment_link_id')==row.get('id')
        and metadata.get('invoice_id')==row.get('invoice_id')
        and metadata.get('customer_id')==row.get('customer_id')
        and session.get('mode')=='payment'
        and str(session.get('currency','')).upper()==row.get('currency')
        and bool(session.get('livemode'))==bool(row.get('provider_livemode'))
        and session.get('amount_subtotal')==row.get('amount_minor')
        and session.get('amount_total')==row.get('amount_minor'))

async def _record_verified_payment_link_session(provider_id,session,row):
    if provider_id!=row.get('provider') or session.get('id')!=row.get('provider_session_id'):
        fail(409,'PAYMENT_MISMATCH','Payment does not match the payment link.')
    if not payment_link_session_matches(row,session):
        await _record_unallocated_payment_link_payment(row,session,'PROVIDER_PAYMENT_MISMATCH') if session.get('payment_status')=='paid' else None
        if session.get('payment_status')!='paid':
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row.get('provider_session_id'),payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code='PROVIDER_PAYMENT_MISMATCH')},upsert=True)
            await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required']}},{'$set':{
                'status':'review_required','review_code':'PROVIDER_PAYMENT_MISMATCH','updated_at':now()},'$unset':{'active_invoice_id':''}})
        return
    if row.get('status')=='review_required' and row.get('review_code')!='FINANCE_REVIEW_REQUIRED':return
    if session.get('status')=='expired':
        await db.payment_links.update_one({'id':row['id'],'status':{'$in':['open','creating','setup_required']}},{'$set':{
            'status':'expired','updated_at':now()},'$unset':{'active_invoice_id':''}})
        return
    if session.get('payment_status')!='paid':return
    payment_intent=session.get('payment_intent')
    if not isinstance(payment_intent,str) or not (payment_intent.startswith('pi_') if provider_id=='stripe' else valid_revolut_uuid(payment_intent)):
        await _record_unallocated_payment_link_payment(row,session,'PROVIDER_PAYMENT_REFERENCE_MISSING')
        return
    invoice=await db.invoices.find_one({'id':row['invoice_id'],'customer_id':row['customer_id']},{'_id':0})
    if not invoice or invoice.get('status') not in ('issued','partially_paid','overdue'):
        await _record_unallocated_payment_link_payment(row,session,'INVOICE_NO_LONGER_PAYABLE')
        return

    async def commit(tx):
        current=await db.payment_links.find_one({'id':row['id']},{'_id':0},session=tx)
        if not current:return {'status':'missing'}
        if current.get('status') in ('paid','expired','cancelled') or (current.get('status')=='review_required' and current.get('review_code')!='FINANCE_REVIEW_REQUIRED'):
            return {'status':current['status']}
        fresh=await db.invoices.find_one({'id':row['invoice_id'],'customer_id':row['customer_id']},{'_id':0},session=tx)
        if not fresh or fresh.get('status') not in ('issued','partially_paid','overdue'):
            await db.payments.update_one({'payment_link_id':row['id']},{'$setOnInsert':{
                **document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),amount_minor=row['amount_minor'],
                allocated_minor=0,currency=row['currency'],status='confirmed',payment_date=now(),method='online',reference=row['invoice_no'],
                verified_by=row['provider'],verified_at=now(),provider=row['provider'],provider_session_id=row['provider_session_id'],payment_intent=payment_intent,
                payment_link_id=row['id'],review_reason='INVOICE_NO_LONGER_PAYABLE')}},upsert=True,session=tx)
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code='INVOICE_NO_LONGER_PAYABLE',
                amount_minor=row['amount_minor'],currency=row['currency'])},upsert=True,session=tx)
            await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'review_required','payment_status':'paid',
                'review_code':'INVOICE_NO_LONGER_PAYABLE','payment_intent':payment_intent,'verified_at':now(),'updated_at':now()},
                '$unset':{'active_invoice_id':''}},session=tx)
            return {'status':'review_required'}
        outstanding=await _invoice_outstanding(fresh,session=tx)
        review_code='INVOICE_BALANCE_CHANGED' if row['amount_minor']>outstanding else None
        payment=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),
            amount_minor=row['amount_minor'],allocated_minor=0 if review_code else row['amount_minor'],currency=row['currency'],
            status='confirmed',payment_date=now(),method='online',reference=row['invoice_no'],
            invoice_id=None if review_code else row['invoice_id'],verified_by=row['provider'],verified_at=now(),provider=row['provider'],
            provider_session_id=row['provider_session_id'],payment_intent=payment_intent,payment_link_id=row['id'],
            **({'review_reason':review_code} if review_code else {}))
        payment_fields={key:value for key,value in payment.items() if key not in ('id','created_at')}
        payment_update={'$set':payment_fields,'$setOnInsert':{'id':payment['id'],'created_at':payment['created_at']}}
        if current.get('review_code')=='FINANCE_REVIEW_REQUIRED':payment_update['$unset']={'review_reason':''}
        await db.payments.update_one({'payment_link_id':row['id']},payment_update,upsert=True,session=tx)
        if review_code:
            await db.financial_exceptions.update_one({'payment_link_id':row['id']},{'$setOnInsert':document(
                provider=row['provider'],provider_ref=row['provider_session_id'],payment_link_id=row['id'],invoice_id=row['invoice_id'],
                kind='invoice_payment_link',status='review_required',reason_code=review_code,amount_minor=row['amount_minor'],currency=row['currency'])},upsert=True,session=tx)
            await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'review_required','payment_status':'paid',
                'review_code':review_code,'payment_intent':payment_intent,'verified_at':now(),'updated_at':now()},
                '$unset':{'active_invoice_id':''}},session=tx)
            return {'status':'review_required'}
        credits=await db.credit_notes.aggregate([
            {'$match':{'invoice_id':fresh['id'],'customer_id':fresh['customer_id'],'status':'issued'}},
            {'$group':{'_id':None,'total':{'$sum':'$amount_total_minor'}}}],session=tx).to_list(1)
        credit_total=credits[0]['total'] if credits else 0
        prior_paid=fresh.get('paid_minor',0) or 0
        prior_allocations=await db.payment_allocations.aggregate([
            {'$match':{'invoice_id':fresh['id'],'customer_id':fresh['customer_id'],'status':{'$in':['confirmed','posted']},'payment_link_id':{'$ne':row['id']}}},
            {'$group':{'_id':None,'total':{'$sum':'$amount_minor'}}}],session=tx).to_list(1)
        prior_paid=max(prior_paid,prior_allocations[0]['total'] if prior_allocations else 0)
        total=fresh.get('amount_total_minor') or fresh.get('total_minor')
        invoice_paid=prior_paid+row['amount_minor']
        new_status='paid' if invoice_paid>=max(0,total-credit_total) else 'partially_paid'
        invoice_filter,revision=_invoice_payment_revision_filter(fresh)
        updated=await db.invoices.update_one(invoice_filter,
            {'$set':{'paid_minor':invoice_paid,'status':new_status,'updated_at':now(),'revision':revision+1}},session=tx)
        if not updated.modified_count:fail(409,'INVOICE_CHANGED','The invoice changed while recording this payment. The provider event will be retried.')
        allocation=document(customer_id=row['customer_id'],customer_name=row.get('customer_name',''),payment_id=(await db.payments.find_one({'payment_link_id':row['id']},{'_id':0,'id':1},session=tx))['id'],
            invoice_id=row['invoice_id'],amount_minor=row['amount_minor'],currency=row['currency'],status='confirmed',
            reference=row['provider'].title()+' Checkout '+row['provider_session_id'],source=row['provider']+'_payment_link',payment_link_id=row['id'],
            request_key=row['provider']+'-payment-link:'+row['id'],created_by='system:'+row['provider'])
        await db.payment_allocations.update_one({'request_key':allocation['request_key']},{'$setOnInsert':allocation},upsert=True,session=tx)
        await db.payment_links.update_one({'id':row['id']},{'$set':{'status':'paid','payment_status':'paid','payment_intent':payment_intent,
            'verified_at':now(),'updated_at':now()},'$unset':{'active_invoice_id':''}},session=tx)
        await db.financial_exceptions.update_one({'payment_link_id':row['id'],'status':'review_required'},
            {'$set':{'status':'resolved','resolution_code':'payment_posted','resolved_at':now(),'resolved_by':'system:stripe','updated_at':now()}},session=tx)
        await audit({'id':'system:'+row['provider'],'name':row['provider'].title()+' payment processor'},'payment_link.paid','payment_link',row['id'],
            after={'invoice_id':row['invoice_id'],'amount_minor':row['amount_minor'],'currency':row['currency']},session=tx)
        return {'status':'paid'}
    try:
        await transaction(commit)
    except HTTPException as exc:
        detail=exc.detail if isinstance(exc.detail,dict) else {}
        if detail.get('code') not in ('FINANCE_APPROVAL_REQUIRED','TRANSACTIONS_REQUIRED'):
            raise
        await _record_unallocated_payment_link_payment(row,session,'FINANCE_REVIEW_REQUIRED')

async def _record_payment_link_session_if_present(provider_id,session):
    row=await db.payment_links.find_one({'provider':provider_id,'provider_session_id':session.get('id')},{'_id':0})
    if not row:return False
    await _record_verified_payment_link_session(provider_id,session,row)
    return True

def _validate_shop_provider_session(provider_id,session,order):
    metadata=session.get('metadata')
    session_id=session.get('id')
    valid_id=(provider_id=='stripe' and isinstance(session_id,str)
              and bool(re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',session_id))) or (
              provider_id=='revolut' and valid_revolut_uuid(session_id))
    if (not valid_id or provider_id!=order.get('provider') or session.get('mode')!='payment'
        or (provider_id=='revolut' and session.get('provider_type')!='payment')
        or not isinstance(metadata,Mapping) or metadata.get('rteq_order_id')!=order['id']
        or metadata.get('customer_id')!=order['customer_id']
        or session.get('client_reference_id')!=order['id']
        or session.get('currency')!=order['currency']
        or type(session.get('livemode')) is not bool or session['livemode'] is not order.get('livemode')
        or (order.get('provider_session_id') and order['provider_session_id']!=session_id)):
        fail(409,'PAYMENT_MISMATCH','Payment does not match the order.')
    expected_subtotal=order.get('checkout_subtotal_minor',order['subtotal_minor'])
    if type(session.get('amount_subtotal')) is not int or session['amount_subtotal']!=expected_subtotal:
        fail(409,'PAYMENT_MISMATCH','The verified payment subtotal differs from the approved quote.')
    if session.get('payment_status')=='paid':
        total=session.get('amount_total')
        tax=(session.get('total_details') or {}).get('amount_tax',0)
        if type(total) is not int or type(tax) is not int or tax<0 or total!=expected_subtotal+tax:
            fail(409,'PAYMENT_MISMATCH','The verified payment total requires reconciliation.')


async def _recover_shop_provider_session(provider_id,session,expected_order_id=None):
    """Attach an existing provider session; never create another payment on retry."""
    metadata=session.get('metadata')
    if not isinstance(metadata,Mapping):
        return None
    order_id=metadata.get('rteq_order_id')
    if not isinstance(order_id,str) or not valid_public_session_id(order_id):
        return None
    if expected_order_id is not None and order_id!=expected_order_id:
        fail(409,'PAYMENT_MISMATCH','Payment does not match the requested order.')
    order=await db.checkout_orders.find_one({'id':order_id,'provider':provider_id},{'_id':0})
    if not order:
        return None
    _validate_shop_provider_session(provider_id,session,order)
    if order.get('provider_session_id'):
        return order
    if order.get('payment_status')!='pending' or order.get('status') not in ('initiated','review_required','setup_required'):
        fail(409,'PAYMENT_MISMATCH','This order cannot recover a payment session.')
    values={'provider_session_id':session['id'],'session_id':session['id'],
            'provider_session_recovered_at':now()}
    if session.get('status')=='open' and session.get('payment_status')!='paid':
        url=_verified_checkout_url(session.get('url'),provider_id)
        if url:
            values.update(checkout_url=url,status='initiated')
    result=await db.checkout_orders.update_one(
        {'id':order_id,'provider':provider_id,'payment_status':'pending',
         '$or':[{'provider_session_id':{'$exists':False}},{'provider_session_id':None}]},
        {'$set':values})
    current=await db.checkout_orders.find_one({'id':order_id,'provider':provider_id},{'_id':0})
    if not current or current.get('provider_session_id')!=session['id']:
        fail(409,'PAYMENT_MISMATCH','The order already has a different payment session.')
    return current


async def record_verified_session(provider_id,session):
    if await _record_payment_link_session_if_present(provider_id,session):return
    order=await db.checkout_orders.find_one({'provider':provider_id,'provider_session_id':session['id']},{'_id':0})
    if not order:
        order=await _recover_shop_provider_session(provider_id,session)
    if not order:return
    _validate_shop_provider_session(provider_id,session,order)
    # Complete is not enough: asynchronous or unpaid sessions must not fulfill.
    if provider_id=='revolut' and session.get('provider_state')!='completed' and session.get('status')!='expired':
        return
    if session.get('payment_status')=='paid':
        evidence=provider_tax_evidence(provider_id,session,order)
        update={'payment_status':'paid','status':'paid_awaiting_fulfilment','payment_evidence':evidence,
            'payment_intent':session.get('payment_intent'),'amount_total_minor':session.get('amount_total'),
            'tax_minor':session.get('total_details',{}).get('amount_tax',0),'verified_at':now(),'verified_source':'provider_api'}
        if order.get('shipping_address_countries') and provider_id=='stripe':
            shipping_address=verified_checkout_shipping_address(session,order['shipping_address_countries'])
            update.update({'shipping_address':shipping_address,'shipping_address_verified':shipping_address is not None,
                'shipping_address_source':provider_id+'_checkout','shipping_address_issue':None if shipping_address else 'missing_or_unverified'})
        recorded=await _verified_order_transition(order,update)
        if recorded:
            try:
                from notification_center import notify
                await notify('shop.order_paid',order['id'],customer_id=order.get('customer_id'),
                    summary='Verified paid Shop order awaiting preparation',
                    recipient_roles=['shop_manager','admin','super_admin'],
                    source_event_id='shop-paid:'+order['id'])
            except Exception:
                logging.warning('shop_paid_staff_alert_failed order_id=%s',order['id'])
    elif session.get('status')=='expired':
        recorded=await _verified_order_transition(order,{'status':'expired','payment_status':'expired'})
        if recorded:
            await db.campaign_order_attributions.delete_one({'order_id':order['id']})

async def _refresh_public_payment(collection,row,state_key,allowed_states):
    if not await claim_provider_poll(collection,row,state_key,allowed_states):
        return row
    # The public status route cannot exhaust provider quota by polling many
    # sessions. A saturated provider budget returns the last verified state.
    try:
        await rate_limit('public-payment-provider:'+row['provider'],PROVIDER_STATUS_LIMIT,60)
    except HTTPException as exc:
        if exc.status_code==429:return row
        raise
    try:
        session=await gateway(row['provider']).retrieve(row['provider_session_id'])
        await record_verified_session(row['provider'],session)
    except (stripe.StripeError,PaymentProviderError):
        pass
    refreshed=await collection.find_one({'id':row['id']},{'_id':0})
    if not refreshed:fail(404,'NOT_FOUND','Payment session not found.')
    return refreshed


@router.get('/payments/status/{session_id}',response_model=Result)
async def payment_status(session_id:str,request:Request):
    # Reject abusive/invalid lookups before accessing payment collections.
    peer=status_client_key(request.client.host if request.client else None)
    await rate_limit('public-payment-status:'+peer,PUBLIC_STATUS_IP_LIMIT,60)
    if not valid_public_session_id(session_id):
        fail(404,'NOT_FOUND','Payment session not found.')
    # Opaque session IDs reveal only these three non-personal status fields.
    link=await db.payment_links.find_one({'provider_session_id':session_id},{'_id':0})
    if not link:link=await db.payment_links.find_one({'id':session_id,'provider':'revolut'},{'_id':0})
    if link:
        link=await _refresh_public_payment(db.payment_links,link,'status',('open','creating','setup_required'))
        payment_status=link.get('payment_status') or ('paid' if link.get('status')=='paid' else 'pending')
        return {'session_id':session_id,'status':link.get('status'),'payment_status':payment_status}
    order=await db.checkout_orders.find_one({'provider_session_id':session_id},{'_id':0})
    if not order:
        # Revolut redirects with the local RTEQ order id. Never trust the redirect.
        order=await db.checkout_orders.find_one({'id':session_id,'provider':'revolut'},{'_id':0})
    if not order:fail(404,'NOT_FOUND','Payment session not found.')
    order=await _refresh_public_payment(db.checkout_orders,order,'payment_status',('pending',))
    return {'session_id':session_id,'status':order['status'],'payment_status':order['payment_status']}

@webhook_router.post('/api/revolut/webhook',response_model=Result)
async def revolut_webhook(request:Request):
    payload=await request.body()
    if len(payload)>1000000:fail(413,'TOO_LARGE','Webhook payload too large.')
    event=gateway('revolut').verify_event(payload,
        request.headers.get('revolut-signature',''),
        request.headers.get('revolut-request-timestamp',''))
    event_filter={'provider':'revolut','event_id':event['id']}
    try:
        await db.payment_events.update_one(event_filter,{'$setOnInsert':document(
            provider='revolut',event_id=event['id'],event_type=event['type'],
            event_data={'object_id':event['order_id']},
            status='queued',attempt_count=0,processed=False)},upsert=True)
    except DuplicateKeyError:pass
    return {'received':True}

@webhook_router.post('/api/stripe/webhook',response_model=Result)
async def webhook(request:Request):
    payload=await request.body()
    if len(payload)>1000000:fail(413,'TOO_LARGE','Webhook payload too large.')
    provider=gateway('stripe');evt=provider.verify_event(payload,request.headers.get('stripe-signature',''))
    if not isinstance(evt.get('id'),str) or not evt['id'].startswith('evt_') or len(evt['id'])>128:fail(400,'INVALID_EVENT','Payment event identifier is invalid.')
    event_data=normalize_stripe_event(evt)
    event_filter={'provider':'stripe','event_id':evt['id']}
    try:
        await db.payment_events.update_one(event_filter,{'$setOnInsert':document(
            provider='stripe',event_id=evt['id'],event_type=evt['type'],event_data=event_data,
            status='queued',attempt_count=0,processed=False)},upsert=True)
    except DuplicateKeyError:
        # Concurrent Stripe deliveries can race the unique provider/event index.
        pass
    existing=await db.payment_events.find_one(event_filter,{'_id':0,'processed':1,'status':1,'event_type':1})
    if existing and existing.get('processed'):return {'received':True}
    # Backfill the minimal payload for events recorded by earlier releases.
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True}}, {'$set':{'event_type':evt['type'],'event_data':event_data},'$setOnInsert':{'status':'queued','attempt_count':0,'processed':False}})
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True},'status':{'$exists':False}}, {'$set':{'status':'queued'}})
    await db.payment_events.update_one({**event_filter,'processed':{'$ne':True},'attempt_count':{'$exists':False}}, {'$set':{'attempt_count':0}})
    return {'received':True}


CHECKOUT_EVENTS={'checkout.session.completed','checkout.session.async_payment_succeeded','checkout.session.expired'}
MAX_AUTOMATIC_EVENT_ATTEMPTS=8
STALE_PROCESSING_AFTER=timedelta(minutes=5)

def normalize_stripe_event(evt):
    """Keep only the signed provider fields needed to apply an event later."""
    event_type=evt.get('type')
    obj=(evt.get('data') or {}).get('object') or {}
    object_id=obj.get('id')
    if event_type in CHECKOUT_EVENTS:
        if not isinstance(object_id,str) or not object_id.startswith('cs_'):
            fail(400,'INVALID_EVENT','Payment event is missing its checkout session.')
        return {'object_id':object_id}
    if event_type=='charge.refunded':
        payment_intent=obj.get('payment_intent')
        amount=obj.get('amount_refunded')
        if not isinstance(object_id,str) or not object_id.startswith('ch_') or not isinstance(payment_intent,str) or not payment_intent.startswith('pi_') or isinstance(amount,bool) or not isinstance(amount,int) or amount<0:
            fail(400,'INVALID_EVENT','Payment event is missing its refund details.')
        return {'object_id':object_id,'payment_intent':payment_intent,'amount_refunded':amount}
    if event_type=='charge.dispute.created':
        payment_intent=obj.get('payment_intent')
        if not isinstance(object_id,str) or not object_id.startswith('ch_'):
            fail(400,'INVALID_EVENT','Payment event is missing its dispute charge.')
        return {'object_id':object_id,'payment_intent':payment_intent if isinstance(payment_intent,str) and payment_intent.startswith('pi_') else None}
    return {}

async def reconcile_revolut_refund_order(refund_session):
    """A refund is not final until Revolut verifies its separate refund order."""
    if refund_session.get('provider_type')!='refund' or refund_session.get('provider_state')!='completed':
        return False
    original_id=refund_session.get('related_order_id')
    if not valid_revolut_uuid(original_id):
        fail(409,'REFUND_REFERENCE_MISSING','Refund does not identify a verified original payment.')
    source=await gateway('revolut').retrieve(original_id)
    if source.get('provider_type')!='payment' or source.get('provider_state')!='completed':
        fail(409,'REFUND_PAYMENT_UNVERIFIED','The original merchant order is not a completed payment.')
    amount=source.get('refunded_amount')
    if type(amount) is not int or amount<=0 or amount>source.get('amount_total',0):
        fail(409,'REFUND_AMOUNT_UNVERIFIED','The provider refund total is not valid.')
    order=await db.checkout_orders.find_one({'provider':'revolut','provider_session_id':original_id},{'_id':0})
    if order:
        if (source.get('client_reference_id')!=order['id']
                or source.get('metadata',{}).get('customer_id')!=order['customer_id']
                or source.get('currency')!=order['currency']
                or source.get('amount_total')!=order.get('amount_total_minor')
                or bool(source.get('livemode'))!=bool(order.get('livemode'))):
            fail(409,'REFUND_ORDER_MISMATCH','Provider refund does not match the original RTEQ order.')
        full=amount==order['amount_total_minor']
        await db.checkout_orders.update_one({
            'id':order['id'],'provider':'revolut',
            'payment_status':{'$in':['paid','partially_refunded','refunded']},
            '$or':[{'refunded_minor':{'$exists':False}},{'refunded_minor':{'$lt':amount}}],
        },{'$set':{'refunded_minor':amount,'payment_status':'refunded' if full else 'partially_refunded',
                   'updated_at':now(),'refund_verified_source':'revolut_merchant_api'}})
        return True
    link=await db.payment_links.find_one({'provider':'revolut','provider_session_id':original_id},{'_id':0})
    if link:
        if (source.get('client_reference_id')!=link['id']
                or source.get('metadata',{}).get('invoice_id')!=link['invoice_id']
                or source.get('metadata',{}).get('customer_id')!=link['customer_id']
                or source.get('currency')!=link['currency'].lower()
                or source.get('amount_total')!=link['amount_minor']
                or bool(source.get('livemode'))!=bool(link.get('provider_livemode'))):
            fail(409,'REFUND_INVOICE_MISMATCH','The refunded merchant order does not match the issued invoice.')
        # Refunds do not silently void legally issued invoices or destroy
        # already posted allocations. Finance must issue/reconcile a credit note.
        await db.financial_exceptions.update_one({
            'provider':'revolut','provider_ref':original_id,'kind':'invoice_payment_refund'
        },{'$setOnInsert':document(
            provider='revolut',provider_ref=original_id,kind='invoice_payment_refund',
            payment_link_id=link['id'],invoice_id=link['invoice_id'],
            customer_id=link['customer_id'],status='review_required',
            refunded_minor=amount,currency=link['currency'],
            reason_code='CREDIT_NOTE_REVIEW_REQUIRED')},upsert=True)
        await db.payment_links.update_one({'id':link['id']},{'$max':{'refunded_minor':amount}})
        return True
    # A merchant refund may relate to a payment made outside this RTEQ instance.
    # Do not create a customer credit without a matching original RTEQ order.
    return False

async def process_payment_event(event):
    event_type=event.get('event_type')
    data=event.get('event_data') or {}
    if event.get('provider')=='revolut':
        if event_type in {'ORDER_COMPLETED','ORDER_CANCELLED','ORDER_FAILED','ORDER_AUTHORISED','ORDER_PAYMENT_DECLINED','ORDER_PAYMENT_FAILED'}:
            # Provider API state, not webhook or success redirect, is authoritative.
            session=await gateway('revolut').retrieve(data['object_id'])
            if session.get('provider_type')=='refund':
                await reconcile_revolut_refund_order(session)
            else:
                await record_verified_session('revolut',session)
        return
    if event_type in CHECKOUT_EVENTS:
        # Retrieve authoritative provider state; signed event metadata alone cannot credit an order.
        await record_verified_session('stripe',await gateway('stripe').retrieve(data['object_id']))
    elif event_type=='charge.refunded' and data.get('payment_intent'):
        orders=await db.checkout_orders.find({'provider':'stripe','payment_intent':data['payment_intent']},{'_id':0,'id':1,'refunded_minor':1,'amount_total_minor':1}).to_list(100)
        for order in orders:
            refunded=max(order.get('refunded_minor',0),data['amount_refunded'])
            total=order.get('amount_total_minor')
            payment_status='refunded' if isinstance(total,int) and refunded>=total else 'partially_refunded'
            await db.checkout_orders.update_one({'id':order['id']},{'$set':{'refunded_minor':refunded,'payment_status':payment_status,'updated_at':now()}})
    elif event_type=='charge.dispute.created':
        await db.financial_exceptions.update_one({'provider_ref':data['object_id']},{'$setOnInsert':document(
            provider='stripe',provider_ref=data['object_id'],kind='chargeback',status='review_required',payment_intent=data.get('payment_intent'))},upsert=True)


def _event_error_code(exc):
    if isinstance(exc,HTTPException) and isinstance(exc.detail,dict):
        code=exc.detail.get('code')
        if isinstance(code,str) and code.replace('_','').isalnum():return code[:64]
    if isinstance(exc,(stripe.StripeError,PaymentProviderError)):return 'PROVIDER_REQUEST_FAILED'
    return 'PROCESSING_FAILED'

async def claim_payment_event(provider_id,event_id):
    stamp=now()
    stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
    result=await db.payment_events.update_one({
        'provider':provider_id,'event_id':event_id,'processed':{'$ne':True},
        '$or':[
            {'status':{'$in':['queued','failed',None]}},
            {'status':'processing','$or':[{'processing_started_at':{'$lte':stale_before}},{'processing_started_at':{'$exists':False}}]},
        ]},
        {'$set':{'status':'processing','processing_started_at':stamp,'last_attempt_at':stamp},'$unset':{'next_attempt_at':'','manual_retry_required':''},'$inc':{'attempt_count':1}})
    return bool(result.modified_count)

async def run_payment_event(event):
    event_filter={'provider':event['provider'],'event_id':event['event_id']}
    try:
        await process_payment_event(event)
        await db.payment_events.update_one(event_filter,{'$set':{'status':'processed','processed':True,'processed_at':now()},'$unset':{'last_error_code':'','next_attempt_at':'','processing_started_at':'','manual_retry_required':''}})
        return True
    except Exception as exc:
        row=await db.payment_events.find_one(event_filter,{'_id':0,'attempt_count':1}) or {}
        attempts=row.get('attempt_count',1)
        update={'status':'failed','processed':False,'last_error_code':_event_error_code(exc),'failed_at':now()}
        if attempts<MAX_AUTOMATIC_EVENT_ATTEMPTS:
            delay=min(30*(2**max(attempts-1,0)),3600)
            update['next_attempt_at']=(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()
        else:
            update['manual_retry_required']=True
        await db.payment_events.update_one(event_filter,{'$set':update,'$unset':{'processing_started_at':'','next_attempt_at':''} if attempts>=MAX_AUTOMATIC_EVENT_ATTEMPTS else {'processing_started_at':''}})
        logging.warning('payment_event_processing_failed event_id=%s error_code=%s',event['event_id'],update['last_error_code'])
        return False

async def reconcile_pending_shop_orders(limit=3):
    """Bounded worker sweep with a shared database cooldown; no provider create calls."""
    moment=datetime.now(timezone.utc)
    rows=await db.checkout_orders.find({
        'payment_status':'pending','provider':{'$in':['stripe','revolut']},
        'provider_session_id':{'$type':'string','$ne':''},
        'created_at':{'$lte':(moment-timedelta(minutes=2)).isoformat()},
        '$or':[{'status_poll_after':{'$exists':False}},{'status_poll_after':{'$lte':moment}}],
    },{'_id':0}).sort([('status_poll_after',1),('created_at',1)]).limit(limit).to_list(limit)
    async def reconcile(row):
        if not await claim_provider_poll(db.checkout_orders,row,'payment_status',('pending',)):
            return
        try:
            provider=gateway(row['provider'])
            if provider.is_live() is not row.get('livemode'):
                fail(409,'PAYMENT_MODE_MISMATCH','Stored order payment mode differs from configured provider.')
            session=await provider.retrieve(row['provider_session_id'])
            await record_verified_session(row['provider'],session)
        except Exception as exc:
            await db.checkout_orders.update_one({'id':row['id'],'payment_status':'pending'},
                {'$set':{'reconciliation_error_code':_event_error_code(exc),
                         'status_poll_after':datetime.now(timezone.utc)+timedelta(minutes=5)}})
            logging.warning('shop_order_reconciliation_failed order_id=%s',row['id'])
        else:
            await db.checkout_orders.update_one({'id':row['id']},
                {'$set':{'reconciled_at':now()},'$unset':{'reconciliation_error_code':''}})
    await asyncio.gather(*(reconcile(row) for row in rows))


class ShopPaymentRecovery(Input):
    provider_session_id:str=Field(min_length=1,max_length=200)


@router.post('/admin/shop/payment-reconciliation/{order_id}',response_model=Result)
async def recover_shop_order_payment(order_id:str,body:ShopPaymentRecovery,user=Depends(current_user)):
    await require(user,'payments.events.retry')
    await rate_limit('shop-payment-recovery:'+user['id'],10,60)
    order=await db.checkout_orders.find_one({'id':order_id},{'_id':0})
    if not order:
        fail(404,'ORDER_NOT_FOUND','Order not found.')
    provider_id=order.get('provider')
    if not ((provider_id=='stripe' and re.fullmatch(r'cs_[A-Za-z0-9_]{1,197}',body.provider_session_id))
            or (provider_id=='revolut' and valid_revolut_uuid(body.provider_session_id))):
        fail(422,'INVALID_PAYMENT_REFERENCE','Enter a valid payment provider reference.')
    if order.get('provider_session_id') and order['provider_session_id']!=body.provider_session_id:
        fail(409,'PAYMENT_MISMATCH','The order already has a different payment session.')
    provider=gateway(provider_id)
    if provider.is_live() is not order.get('livemode'):
        fail(409,'PAYMENT_MODE_MISMATCH','Stored order payment mode differs from configured provider.')
    session=await provider.retrieve(body.provider_session_id)
    if session.get('id')!=body.provider_session_id:
        fail(409,'PAYMENT_MISMATCH','The provider returned a different payment reference.')
    _validate_shop_provider_session(provider_id,session,order)
    recovered=await _recover_shop_provider_session(provider_id,session,order_id)
    if not recovered:
        fail(409,'PAYMENT_MISMATCH','Payment cannot be associated with the order.')
    await record_verified_session(provider_id,session)
    current=await db.checkout_orders.find_one({'id':order_id},{'_id':0,'status':1,'payment_status':1})
    await audit(user,'shop.payment_reconciled','checkout_order',order_id,after={'payment_status':current['payment_status']})
    return {'order_id':order_id,'status':current['status'],'payment_status':current['payment_status']}


async def prepare_pending_shop_finance(limit=3):
    """Retry Finance handoff independently of the already verified payment state."""
    moment=datetime.now(timezone.utc)
    rows=await db.checkout_orders.find({
        'payment_status':'paid','livemode':True,'verified_source':'provider_api',
        'payment_evidence':{'$type':'object'},'finance_handoff.state':{'$ne':'prepared'},
        '$or':[{'finance_retry_after':{'$exists':False}},{'finance_retry_after':{'$lte':moment}}],
    },{'_id':0,'id':1}).sort([('finance_retry_after',1),('verified_at',1)]).limit(limit).to_list(limit)
    for row in rows:
        try:
            await prepare_shop_finance(row['id'])
        except Exception as exc:
            await db.checkout_orders.update_one(
                {'id':row['id'],'payment_status':'paid','finance_handoff.state':{'$ne':'prepared'}},
                {'$set':{'finance_handoff.state':'review_required',
                         'finance_handoff.error_code':_event_error_code(exc),
                         'finance_retry_after':datetime.now(timezone.utc)+timedelta(minutes=10)}})
            logging.warning('shop_finance_preparation_failed order_id=%s',row['id'])


async def payment_event_worker():
    """Process persisted events; the database claim is safe across app replicas."""
    last_promotion_claim_sweep=0.0
    while True:
        try:
            current_time=asyncio.get_running_loop().time()
            if current_time-last_promotion_claim_sweep>=60:
                await reconcile_pending_shop_orders()
                await prepare_pending_shop_finance()
                await release_expired_claims()
                last_promotion_claim_sweep=current_time
            stamp=now()
            stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
            rows=await db.payment_events.find({
                'provider':{'$in':['stripe','revolut']},'processed':{'$ne':True},'attempt_count':{'$lt':MAX_AUTOMATIC_EVENT_ATTEMPTS},
                '$or':[
                    {'status':{'$in':['queued','failed']},'$and':[{'$or':[{'next_attempt_at':{'$lte':stamp}},{'next_attempt_at':{'$exists':False}}]}]},
                    {'status':'processing','$or':[{'processing_started_at':{'$lte':stale_before}},{'processing_started_at':{'$exists':False}}]},
                ]},
                {'_id':0}).sort('created_at',1).limit(1).to_list(1)
            event=rows[0] if rows else None
            if not event:
                await asyncio.sleep(1)
                continue
            if not await claim_payment_event(event['provider'],event['event_id']):
                await asyncio.sleep(0)
                continue
            event['attempt_count']=event.get('attempt_count',0)+1
            await run_payment_event(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('payment_event_worker_failed error_type=%s',type(exc).__name__)
            await asyncio.sleep(2)

@router.get('/admin/payment-events',response_model=list[Result])
async def payment_events(status:Literal['queued','processing','failed','processed']|None=None,limit:int=Query(50,ge=1,le=100),user=Depends(current_user)):
    await require(user,'payments.events.view')
    query={'provider':{'$in':['stripe','revolut']}}
    if status:query['status']=status
    projection={'_id':0,'provider':1,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'created_at':1,'processed_at':1,'failed_at':1,'next_attempt_at':1,'last_error_code':1,'manual_retry_required':1}
    return await db.payment_events.find(query,projection).sort('created_at',-1).limit(limit).to_list(limit)

@router.post('/admin/payment-events/{event_id}/retry',response_model=Result)
async def retry_payment_event(event_id:str,user=Depends(current_user)):
    await require(user,'payments.events.retry')
    await rate_limit('payment-event-retry:'+user['id'],10,60)
    event=await db.payment_events.find_one({'provider':{'$in':['stripe','revolut']},'event_id':event_id},{'_id':0})
    if not event:fail(404,'NOT_FOUND','Payment event not found.')
    if event.get('processed'):fail(409,'ALREADY_PROCESSED','This payment event has already been processed.')
    if not event.get('event_type') or not isinstance(event.get('event_data'),dict):fail(409,'EVENT_PAYLOAD_UNAVAILABLE','The payment provider must redeliver this legacy event before retry.')
    stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
    stale_processing=event.get('status')=='processing' and (not event.get('processing_started_at') or event['processing_started_at']<=stale_before)
    if event.get('status')!='failed' and not stale_processing:fail(409,'EVENT_NOT_RETRYABLE','Only failed or stale payment events can be retried.')
    if not await claim_payment_event(event['provider'],event_id):fail(409,'EVENT_NOT_RETRYABLE','This event is queued or currently processing.')
    try:
        await audit(user,'payment.event_retry_requested','payment_event',event_id,after={'attempt_count':event.get('attempt_count',0)+1})
    except Exception:
        restore={'status':'failed'}
        if event.get('next_attempt_at'):restore['next_attempt_at']=event['next_attempt_at']
        if event.get('manual_retry_required') or event.get('attempt_count',0)+1>=MAX_AUTOMATIC_EVENT_ATTEMPTS:restore['manual_retry_required']=True
        await db.payment_events.update_one({'provider':event['provider'],'event_id':event_id,'status':'processing'}, {'$set':restore,'$unset':{'processing_started_at':''}})
        raise
    event['attempt_count']=event.get('attempt_count',0)+1
    await run_payment_event(event)
    updated=await db.payment_events.find_one({'provider':event['provider'],'event_id':event_id},{'_id':0,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'last_error_code':1,'processed_at':1,'next_attempt_at':1})
    return updated

@router.get('/shop/orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    if not staff(user):
        from shop_policy import order_scope,order_projection
        scope=await order_scope(user,'shop.orders.view')
        rows=await db.checkout_orders.find(scope,{'_id':0}).sort('created_at',-1).limit(200).to_list(200)
        return [order_projection(row,user) for row in rows]
    rows=await scoped_rows(user,'checkout_orders','finance.read')
    if 'shop.pricing.view' not in permissions(user):
        for order in rows:
            for item in order.get('items',[]):
                item.pop('price_rule_id',None);item.pop('price_source',None)
    return rows

@router.get('/admin/payment-providers',response_model=Result)
async def providers(user=Depends(current_user)):
    await require(user,'settings.write');cfg=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    try:tax=await gateway('stripe').tax_status()
    except Exception:tax={'ready':False,'status':'unavailable'}
    cfg=cfg or {'id':'gateways','active_provider':'stripe','enabled':False,'tax_mode':'calc_only','version':0}
    return {**cfg,'providers':[
        {'id':'stripe','name':'Stripe','implemented':True,
         'configured':bool(os.environ.get('STRIPE_SECRET_KEY')),'mode':os.environ.get('STRIPE_MODE'),
         'supports_invoice_links':True,'supports_physical_shipping':True},
        {'id':'revolut','name':'Revolut Business','implemented':True,
         'configured':bool(os.environ.get('REVOLUT_SECRET_KEY') and os.environ.get('REVOLUT_WEBHOOK_SECRET')
                           and os.environ.get('REVOLUT_MODE') in ('sandbox','live')),
         'mode':os.environ.get('REVOLUT_MODE'),'supports_invoice_links':True,
         'supports_physical_shipping':True}
    ],'tax':tax,'mode':os.environ.get('STRIPE_MODE'),
       'claim_url':os.environ.get('STRIPE_ONBOARDING_URL'),'currency':'EUR'}

class ProviderChoice(Input):
    active_provider:str
    enabled:bool
    tax_mode:Literal['calc_only','diy']='calc_only'
    version:int
    confirm_diy:bool=False

@router.put('/admin/payment-providers',response_model=Result)
async def choose_provider(body:ProviderChoice,user=Depends(current_user)):
    await require(user,'settings.write');adapter=gateway(body.active_provider)
    if body.active_provider=='revolut' and body.tax_mode!='diy':
        fail(422,'TAX_MODE_UNSUPPORTED','Revolut requires externally calculated VAT.')
    if body.enabled:adapter.is_live()
    if body.tax_mode=='diy' and not body.confirm_diy:fail(422,'TAX_ACKNOWLEDGEMENT_REQUIRED','Explicitly confirm that you will manage tax outside the payment provider.')
    if body.enabled and body.tax_mode=='calc_only':
        tax=await adapter.tax_status()
        if not tax['ready']:fail(409,'TAX_SETUP_REQUIRED','Add the verified business address in Stripe Tax before enabling checkout.')
    result=await db.payment_settings.update_one({'id':'gateways','version':body.version},{'$set':body.model_dump(exclude={'version','confirm_diy'}),'$inc':{'version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Payment settings changed. Reload first.')
    await audit(user,'payment.provider_changed','settings','gateways',after=body.model_dump(exclude={'confirm_diy'}))
    return await providers(user)
