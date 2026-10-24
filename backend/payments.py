import os,asyncio,hashlib,json,logging,re
from collections.abc import Mapping
from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Depends,Header,Request,Query,HTTPException
from pydantic import Field
from uuid import UUID
import stripe
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,Input,Result,document,now,fail,require,audit,customer_record,scoped_rows,ORIGIN,transaction,rate_limit,permissions,staff
from payment_gateway import gateway,GATEWAYS
from shop_pricing import resolve_price
from shop_promotions import apply_coupon, reserve_coupon, set_claim_status, release_expired_claims

router=APIRouter();webhook_router=APIRouter()
class CartItem(Input):
    product_id:str
    variant_id:str|None=None
    quantity:int=Field(ge=1,le=20)
class Cart(Input):
    items:list[CartItem]=Field(min_length=1,max_length=30)
    coupon_code:str|None=Field(default=None,min_length=3,max_length=40,pattern=r'^[A-Za-z0-9_-]+$')
    campaign_session_id:UUID|None=None
    campaign_consent:Literal[True]|None=None
    campaign_consent_version:Literal['v2']|None=None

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

@router.post('/payments/quote',response_model=Result)
async def customer_quote(body:Cart,user=Depends(current_user)):
    await rate_limit('shop-coupon-quote:'+user['id'],20,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    lines=await quote_items(body.items,cid,dealer_org_id)
    lines,promotion=await apply_coupon(lines,body.coupon_code,cid,customer_type,dealer_org_id)
    return quote_projection(lines,promotion)

@router.post('/payments/checkout',response_model=Result)
async def checkout(body:Cart,user=Depends(current_user),idempotency_key:str=Header(...,alias='Idempotency-Key')):
    if len(idempotency_key)<8 or len(idempotency_key)>120:fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid checkout request identifier.')
    await rate_limit('checkout:'+user['id'],10,300)
    cid,customer,dealer_org_id,customer_type=await checkout_customer_context(user)
    # Campaign attribution is optional analytics metadata and must not change cart idempotency.
    request_hash=hashlib.sha256(json.dumps(body.model_dump(include={'items','coupon_code'}),sort_keys=True).encode()).hexdigest()
    previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
    if previous:
        if previous['request_hash']!=request_hash:fail(409,'IDEMPOTENCY_CONFLICT','This checkout identifier belongs to a different cart.')
        if previous.get('checkout_url'):return {'checkout_url':previous['checkout_url'],'session_id':previous['provider_session_id'],'order_id':previous['id']}
        fail(409,'CHECKOUT_PENDING','This checkout is being prepared. Retry shortly.')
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
    if shipping_countries:order['shipping_address_countries']=shipping_countries
    # Persist identity and immutable quote BEFORE the external provider call; SDK retries use this ID.
    await db.checkout_orders.insert_one(order.copy())
    if order.get('promotion_id'):
        try:
            await reserve_coupon(order['promotion_id'], cid, order['id'])
        except Exception:
            await db.checkout_orders.delete_one({'id':order['id'],'status':'initiated','payment_status':'pending'})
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
    except stripe.StripeError as exc:
        if campaign_session_id:
            await db.campaign_order_attributions.delete_one({'order_id':order['id']})
        await db.checkout_orders.update_one({'id':order['id']},{'$set':{'status':'setup_required','provider_error_code':getattr(exc,'code',None)}})
        await set_claim_status(order['id'],'released')
        fail(503,'PAYMENT_SETUP_REQUIRED','Payment provider setup is incomplete. Check the tax settings and account configuration.')
    await db.checkout_orders.update_one({'id':order['id']},{'$set':{**session,'provider_session_id':session['session_id']}})
    await audit(user,'checkout.created','checkout_order',order['id'])
    return {**session,'order_id':order['id']}

async def record_verified_session(provider_id,session):
    order=await db.checkout_orders.find_one({'provider':provider_id,'provider_session_id':session['id']},{'_id':0})
    if not order:return
    if session.get('client_reference_id')!=order['id'] or session.get('metadata',{}).get('customer_id')!=order['customer_id'] or session.get('currency')!=order['currency'] or bool(session.get('livemode'))!=order['livemode']:
        fail(409,'PAYMENT_MISMATCH','Payment does not match the order.')
    expected_subtotal=order.get('checkout_subtotal_minor',order['subtotal_minor'])
    if session.get('amount_subtotal')!=expected_subtotal:fail(409,'PAYMENT_MISMATCH','The verified payment subtotal differs from the approved quote.')
    # Complete is not enough: asynchronous or unpaid sessions must not fulfill.
    if session.get('payment_status')=='paid':
        update={'payment_status':'paid','status':'paid_awaiting_fulfilment','payment_intent':session.get('payment_intent'),'amount_total_minor':session.get('amount_total'),
            'tax_minor':session.get('total_details',{}).get('amount_tax',0),'verified_at':now(),'verified_source':'provider_api'}
        if order.get('shipping_address_countries'):
            shipping_address=verified_checkout_shipping_address(session,order['shipping_address_countries'])
            update.update({'shipping_address':shipping_address,'shipping_address_verified':shipping_address is not None,
                'shipping_address_source':'stripe_checkout','shipping_address_issue':None if shipping_address else 'missing_or_unverified'})
        await set_claim_status(order['id'],'redeemed')
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},{'$set':update})
    elif session.get('status')=='expired':
        result=await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},{'$set':{'status':'expired','payment_status':'expired'}})
        if result.modified_count:
            await db.campaign_order_attributions.delete_one({'order_id':order['id']})
            await set_claim_status(order['id'],'released')

@router.get('/payments/status/{session_id}',response_model=Result)
async def payment_status(session_id:str):
    # Opaque session IDs reveal only these three non-personal status fields.
    order=await db.checkout_orders.find_one({'provider_session_id':session_id},{'_id':0})
    if not order:fail(404,'NOT_FOUND','Payment session not found.')
    if order['payment_status']=='pending':
        try:await record_verified_session(order['provider'],await gateway(order['provider']).retrieve(session_id))
        except stripe.StripeError:pass
        order=await db.checkout_orders.find_one({'id':order['id']},{'_id':0})
    return {'session_id':session_id,'status':order['status'],'payment_status':order['payment_status']}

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

async def process_payment_event(event):
    event_type=event.get('event_type')
    data=event.get('event_data') or {}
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
    if isinstance(exc,stripe.StripeError):return 'PROVIDER_REQUEST_FAILED'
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

async def payment_event_worker():
    """Process persisted events; the database claim is safe across app replicas."""
    last_promotion_claim_sweep=0.0
    while True:
        try:
            current_time=asyncio.get_running_loop().time()
            if current_time-last_promotion_claim_sweep>=60:
                await release_expired_claims()
                last_promotion_claim_sweep=current_time
            stamp=now()
            stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
            rows=await db.payment_events.find({
                'provider':'stripe','processed':{'$ne':True},'attempt_count':{'$lt':MAX_AUTOMATIC_EVENT_ATTEMPTS},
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
    query={'provider':'stripe'}
    if status:query['status']=status
    projection={'_id':0,'provider':1,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'created_at':1,'processed_at':1,'failed_at':1,'next_attempt_at':1,'last_error_code':1,'manual_retry_required':1}
    return await db.payment_events.find(query,projection).sort('created_at',-1).limit(limit).to_list(limit)

@router.post('/admin/payment-events/{event_id}/retry',response_model=Result)
async def retry_payment_event(event_id:str,user=Depends(current_user)):
    await require(user,'payments.events.retry')
    await rate_limit('payment-event-retry:'+user['id'],10,60)
    event=await db.payment_events.find_one({'provider':'stripe','event_id':event_id},{'_id':0})
    if not event:fail(404,'NOT_FOUND','Payment event not found.')
    if event.get('processed'):fail(409,'ALREADY_PROCESSED','This payment event has already been processed.')
    if not event.get('event_type') or not isinstance(event.get('event_data'),dict):fail(409,'EVENT_PAYLOAD_UNAVAILABLE','Stripe must redeliver this legacy event before it can be retried.')
    stale_before=(datetime.now(timezone.utc)-STALE_PROCESSING_AFTER).isoformat()
    stale_processing=event.get('status')=='processing' and (not event.get('processing_started_at') or event['processing_started_at']<=stale_before)
    if event.get('status')!='failed' and not stale_processing:fail(409,'EVENT_NOT_RETRYABLE','Only failed or stale payment events can be retried.')
    if not await claim_payment_event('stripe',event_id):fail(409,'EVENT_NOT_RETRYABLE','This event is queued or currently processing.')
    try:
        await audit(user,'payment.event_retry_requested','payment_event',event_id,after={'attempt_count':event.get('attempt_count',0)+1})
    except Exception:
        restore={'status':'failed'}
        if event.get('next_attempt_at'):restore['next_attempt_at']=event['next_attempt_at']
        if event.get('manual_retry_required') or event.get('attempt_count',0)+1>=MAX_AUTOMATIC_EVENT_ATTEMPTS:restore['manual_retry_required']=True
        await db.payment_events.update_one({'provider':'stripe','event_id':event_id,'status':'processing'}, {'$set':restore,'$unset':{'processing_started_at':''}})
        raise
    event['attempt_count']=event.get('attempt_count',0)+1
    await run_payment_event(event)
    updated=await db.payment_events.find_one({'provider':'stripe','event_id':event_id},{'_id':0,'event_id':1,'event_type':1,'status':1,'attempt_count':1,'last_error_code':1,'processed_at':1,'next_attempt_at':1})
    return updated

@router.get('/shop/orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    rows=await scoped_rows(user,'checkout_orders','finance.read')
    if not staff(user) or 'shop.pricing.view' not in permissions(user):
        for order in rows:
            for item in order.get('items',[]):
                item.pop('price_rule_id',None);item.pop('price_source',None)
    return rows

@router.get('/admin/payment-providers',response_model=Result)
async def providers(user=Depends(current_user)):
    await require(user,'settings.write');cfg=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    try:tax=await gateway('stripe').tax_status()
    except Exception:tax={'ready':False,'status':'unavailable'}
    return {**cfg,'providers':[{'id':x,'name':x.title(),'implemented':True,'configured':bool(os.environ.get('STRIPE_SECRET_KEY'))} for x in GATEWAYS],
        'tax':tax,'mode':os.environ.get('STRIPE_MODE'),'claim_url':os.environ.get('STRIPE_ONBOARDING_URL'),'currency':'EUR'}

class ProviderChoice(Input):
    active_provider:str
    enabled:bool
    tax_mode:Literal['calc_only','diy']='calc_only'
    version:int
    confirm_diy:bool=False

@router.put('/admin/payment-providers',response_model=Result)
async def choose_provider(body:ProviderChoice,user=Depends(current_user)):
    await require(user,'settings.write');adapter=gateway(body.active_provider)
    if body.tax_mode=='diy' and not body.confirm_diy:fail(422,'TAX_ACKNOWLEDGEMENT_REQUIRED','Explicitly confirm that you will manage tax outside the payment provider.')
    if body.enabled and body.tax_mode=='calc_only':
        tax=await adapter.tax_status()
        if not tax['ready']:fail(409,'TAX_SETUP_REQUIRED','Add the verified business address in Stripe Tax before enabling checkout.')
    result=await db.payment_settings.update_one({'id':'gateways','version':body.version},{'$set':body.model_dump(exclude={'version','confirm_diy'}),'$inc':{'version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Payment settings changed. Reload first.')
    await audit(user,'payment.provider_changed','settings','gateways',after=body.model_dump(exclude={'confirm_diy'}))
    return await providers(user)
