import os,asyncio,hashlib,json
from typing import Literal
from fastapi import APIRouter,Depends,Header,Request
from pydantic import Field
import stripe
from auth import current_user
from core import db,Input,Result,document,now,fail,require,audit,customer_record,scoped_rows,ORIGIN,transaction,rate_limit
from payment_gateway import gateway,GATEWAYS

router=APIRouter();webhook_router=APIRouter()
class CartItem(Input):
    product_id:str
    quantity:int=Field(ge=1,le=20)
class Cart(Input):
    items:list[CartItem]=Field(min_length=1,max_length=30)

async def quote_items(items):
    if len({x.product_id for x in items})!=len(items):fail(422,'DUPLICATE_ITEM','Each product must appear only once.')
    lines=[]
    for item in items:
        row=await db.products.find_one({'id':item.product_id,'publication':{'$type':'object'}},{'_id':0,'id':1,'publication':1})
        if not row:fail(409,'PRODUCT_UNAVAILABLE','A product is no longer published.')
        p=row['publication']
        if p.get('purchase_mode')!='purchase' or p.get('price_minor',0)<=0:fail(409,'ENQUIRY_ONLY','This product requires an approved quote before purchase.')
        lines.append({'product_id':item.product_id,'title':p['title']['en'],'title_localized':p['title'],'quantity':item.quantity,'price_minor':p['price_minor'],'image':p.get('image'),'sku':p.get('sku')})
    return lines

@router.post('/shop/quote',response_model=Result)
async def quote(body:Cart):
    lines=await quote_items(body.items)
    return {'items':lines,'subtotal_minor':sum(i['price_minor']*i['quantity'] for i in lines),'currency':'EUR','tax_calculated_at_checkout':True}

@router.post('/payments/checkout',response_model=Result)
async def checkout(body:Cart,user=Depends(current_user),idempotency_key:str=Header(...,alias='Idempotency-Key')):
    if len(idempotency_key)<8 or len(idempotency_key)>120:fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid checkout request identifier.')
    await rate_limit('checkout:'+user['id'],10,300)
    cid=next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(403,'CUSTOMER_ACCOUNT_REQUIRED','Use a customer account to place an order.')
    customer=await customer_record(user,cid,'self.write')
    if customer['status']!='active':fail(403,'CUSTOMER_INACTIVE','Your customer account is inactive.')
    request_hash=hashlib.sha256(json.dumps(body.model_dump(),sort_keys=True).encode()).hexdigest()
    previous=await db.checkout_orders.find_one({'customer_id':cid,'idempotency_key':idempotency_key},{'_id':0})
    if previous:
        if previous['request_hash']!=request_hash:fail(409,'IDEMPOTENCY_CONFLICT','This checkout identifier belongs to a different cart.')
        if previous.get('checkout_url'):return {'checkout_url':previous['checkout_url'],'session_id':previous['provider_session_id'],'order_id':previous['id']}
        fail(409,'CHECKOUT_PENDING','This checkout is being prepared. Retry shortly.')
    settings=await db.payment_settings.find_one({'id':'gateways'},{'_id':0})
    if not settings or not settings['enabled']:fail(503,'CHECKOUT_NOT_ENABLED','Online checkout awaits payment and tax setup. Please request a quote.')
    provider=gateway(settings['active_provider']);lines=await quote_items(body.items)
    is_live=provider.is_live()
    if is_live:
        approvals=await db.launch_approvals.distinct('gate',{'status':'approved','evidence_reference':{'$type':'string','$ne':''}})
        if not {'tax_policy','lawful_catalog','payments'}.issubset(set(approvals)):fail(503,'LIVE_PAYMENTS_GATED','Live payments await the required approvals.')
    dealer_org_id=None
    if 'dealer' in user.get('roles',[]):
        dealer_org_id=user.get('organization_id')
        if not dealer_org_id or not await db.organizations.find_one({'id':dealer_org_id,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):
            fail(403,'DEALER_NOT_CONFIGURED','The dealer organization must be verified before checkout.')
    elif customer.get('owner_org_id') not in (None,'rteq'):
        dealer=await db.organizations.find_one({'id':customer['owner_org_id'],'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1})
        if not dealer:fail(409,'DEALER_NOT_FOUND','The customer dealer relationship must be reviewed before checkout.')
        dealer_org_id=dealer['id']
    order=document(customer_id=cid,created_by=user['id'],dealer_org_id=dealer_org_id,items=lines,subtotal_minor=sum(i['price_minor']*i['quantity'] for i in lines),currency='eur',
        provider=provider.id,status='initiated',payment_status='pending',idempotency_key=idempotency_key,request_hash=request_hash,tax_mode=settings['tax_mode'],livemode=is_live)
    # Persist identity and immutable quote BEFORE the external provider call; SDK retries use this ID.
    await db.checkout_orders.insert_one(order.copy())
    try:
        session=await provider.checkout(order,ORIGIN+'/payment/success?session_id={CHECKOUT_SESSION_ID}',ORIGIN+'/cart?cancelled=1',settings['tax_mode'])
    except stripe.StripeError as exc:
        await db.checkout_orders.update_one({'id':order['id']},{'$set':{'status':'setup_required','provider_error_code':getattr(exc,'code',None)}})
        fail(503,'PAYMENT_SETUP_REQUIRED','Payment provider setup is incomplete. Check the tax settings and account configuration.')
    await db.checkout_orders.update_one({'id':order['id']},{'$set':{**session,'provider_session_id':session['session_id']}})
    await audit(user,'checkout.created','checkout_order',order['id'])
    return {**session,'order_id':order['id']}

async def record_verified_session(provider_id,session):
    order=await db.checkout_orders.find_one({'provider':provider_id,'provider_session_id':session['id']},{'_id':0})
    if not order:return
    if session.get('client_reference_id')!=order['id'] or session.get('metadata',{}).get('customer_id')!=order['customer_id'] or session.get('currency')!=order['currency'] or bool(session.get('livemode'))!=order['livemode']:
        fail(409,'PAYMENT_MISMATCH','Payment does not match the order.')
    if session.get('amount_subtotal')!=order['subtotal_minor']:fail(409,'PAYMENT_MISMATCH','The verified payment subtotal differs from the approved quote.')
    # Complete is not enough: asynchronous or unpaid sessions must not fulfill.
    if session.get('payment_status')=='paid':
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},{'$set':{
            'payment_status':'paid','status':'paid_awaiting_fulfilment','payment_intent':session.get('payment_intent'),'amount_total_minor':session.get('amount_total'),
            'tax_minor':session.get('total_details',{}).get('amount_tax',0),'verified_at':now(),'verified_source':'provider_api'}})
    elif session.get('status')=='expired':
        await db.checkout_orders.update_one({'id':order['id'],'payment_status':'pending'},{'$set':{'status':'expired','payment_status':'expired'}})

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
    existing=await db.payment_events.find_one({'provider':'stripe','event_id':evt['id']},{'_id':0})
    if existing and existing.get('processed'):return {'received':True}
    await db.payment_events.update_one({'provider':'stripe','event_id':evt['id']},{'$setOnInsert':document(provider='stripe',event_id=evt['id'],event_type=evt['type'],processed=False)},upsert=True)
    if evt['type'] in ('checkout.session.completed','checkout.session.async_payment_succeeded','checkout.session.expired'):
        # Retrieve authoritative provider state; signature alone does not allow arbitrary credit metadata.
        await record_verified_session('stripe',await provider.retrieve(evt['data']['object']['id']))
    if evt['type']=='charge.refunded':
        obj=evt['data']['object']
        pi=obj.get('payment_intent')
        if isinstance(pi,str) and pi.startswith('pi_'):
            await db.checkout_orders.update_many({'provider':'stripe','payment_intent':pi},{'$set':{'refunded_minor':obj.get('amount_refunded',0),'payment_status':'refunded' if obj.get('refunded') else 'partially_refunded','updated_at':now()}})
    if evt['type']=='charge.dispute.created':
        obj=evt['data']['object'];await db.financial_exceptions.update_one({'provider_ref':obj['id']},{'$setOnInsert':document(provider='stripe',provider_ref=obj['id'],kind='chargeback',status='review_required',payment_intent=obj.get('payment_intent'))},upsert=True)
    await db.payment_events.update_one({'provider':'stripe','event_id':evt['id']},{'$set':{'processed':True,'processed_at':now()}})
    return {'received':True}

@router.get('/shop/orders',response_model=list[Result])
async def orders(user=Depends(current_user)):return await scoped_rows(user,'checkout_orders','finance.read')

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
