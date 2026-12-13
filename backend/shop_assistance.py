"""Private, expiring cart lines and exact catalogue relationships. No prices or contact data saved."""
import os,hmac
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Response, Request, BackgroundTasks
from pydantic import Field, model_validator
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import Input, Result, customer_record, db, digest, fail, rate_limit, staff, uid, document, customer_scope, now
from feature_storage import ensure_available

router=APIRouter(prefix='/shop')


class SavedLine(Input):
    product_id:str=Field(min_length=1,max_length=100)
    variant_id:str|None=Field(default=None,min_length=1,max_length=100)
    quantity:int=Field(ge=1,le=20,strict=True)


class CartEdit(Input):
    owner:str=Field(min_length=1,max_length=100)
    tag:str=Field(default='',max_length=64)
    items:list[SavedLine]=Field(max_length=30)

    @model_validator(mode='after')
    def distinct(self):
        if len({(i.product_id,i.variant_id) for i in self.items})!=len(self.items):
            raise ValueError('Combine repeated cart items.')
        return self


def key_for(user):
    if staff(user) or not set(user.get('roles',[])).intersection({'customer','dealer'}):
        fail(403,'CUSTOMER_REQUIRED','Use a shopping account.')
    ensure_available('shop_saved_carts')
    return digest('shop-cart:'+user['id'])


async def published_lines(items):
    if not items:
        return []
    products=await db.products.find({'id':{'$in':[i['product_id'] for i in items]},
        'publication.purchase_mode':'purchase','publication.product_type':{'$ne':'bundle'}},
        {'_id':0,'id':1,'publication.channels':1,'publication.variants.id':1,'publication.variants.status':1}).to_list(30)
    allowed={}
    for product in products:
        pub=product['publication']
        if 'website' not in pub.get('channels',['website']):
            continue
        variants={v['id'] for v in pub.get('variants',[]) if v.get('status','active')=='active'}
        allowed[product['id']]=variants or {None}
    return [i for i in items if i.get('variant_id') in allowed.get(i['product_id'],set())]


@router.get('/saved-cart',response_model=Result)
async def read_cart(response:Response,user=Depends(current_user)):
    response.headers['Cache-Control']='private, no-store'
    stamp=datetime.now(timezone.utc)
    row=await db.shop_saved_carts.find_one({'_id':key_for(user),'expires_at':{'$gt':stamp}})
    if not row:
        return {'tag':'','items':[],'idle':False,'removed':0}
    items=row['items']
    checked_out=False
    if items:
        orders=await db.checkout_orders.find({'created_by':user['id'],'created_at':{'$gte':row['updated']},
            'payment_status':{'$in':['pending','paid']}},{'_id':0,'items':1}).sort('created_at',-1).limit(20).to_list(20)
        signature=lambda lines: {(i['product_id'],i.get('variant_id'),i['quantity']) for i in lines if i.get('product_id')}
        if any(signature(order.get('items',[]))==signature(items) for order in orders):
            checked_out=True
            items=[]
    visible=await published_lines(items)
    catalogue=await db.products.find({'id':{'$in':[line['product_id'] for line in visible]}},
        {'_id':0,'id':1,'publication.title':1,'publication.sku':1,
         'publication.variants.id':1,'publication.variants.name':1}).to_list(30) if visible else []
    display={product['id']:product.get('publication',{}) for product in catalogue}
    enriched=[]
    for line in visible:
        product=display.get(line['product_id'],{})
        variant=next((v for v in product.get('variants',[]) if v.get('id')==line.get('variant_id')),None)
        enriched.append({**line,'title':product.get('title',{}),'sku':product.get('sku',''),
                         'variant_name':(variant or {}).get('name',{})})
    return {'tag':row['tag'],'items':enriched,'checked_out':checked_out,'removed':len(items)-len(visible),
            'idle':bool(visible) and row['updated']<=(stamp-timedelta(minutes=30)).isoformat()}


@router.put('/saved-cart',response_model=Result)
async def save_cart(body:CartEdit,user=Depends(current_user)):
    key=key_for(user)
    if body.owner!=user['id']:
        fail(409,'CART_ACCOUNT_CHANGED','Your shopping account changed. Reload the page.')
    await rate_limit('cart:'+user['id'],90,60)
    items=[i.model_dump(exclude_none=True) for i in body.items]
    if items!=await published_lines(items):
        fail(409,'CART_CHANGED','Some products are unavailable. Review your cart.')
    stamp=datetime.now(timezone.utc)
    selector={'_id':key}
    if body.tag:
        selector['tag']=body.tag
    else:
        selector['expires_at']={'$lte':stamp}
    tag=uid()
    try:
        result=await db.shop_saved_carts.update_one(selector,{'$set':{
            'items':items,'tag':tag,'owner_user_id':user['id'],'updated':stamp.isoformat(),
            'expires_at':stamp+timedelta(days=30 if items else 1)}},upsert=not body.tag)
        if result.matched_count or result.upserted_id is not None:
            return {'tag':tag}
    except DuplicateKeyError:
        pass
    fail(409,'CART_CHANGED','Cart changed on another device. Reload before saving.')


async def suggestions(product_ids):
    if not product_ids:
        return []
    query={'publication.channels':'website','publication.product_type':{'$in':['accessory','bundle','support_license','subscription','update_license']},
           'publication.eligible_tool_ids':{'$in':product_ids},'id':{'$nin':product_ids}}
    rows=await db.products.find(query,{'_id':0,'id':1,'publication.title':1,'publication.image':1,
        'publication.slug':1,'publication.product_type':1,'publication.eligible_tool_ids':1,
        'publication.bundle_components.product_id':1}).sort('id',1).limit(60).to_list(60)
    parts=list({c['product_id'] for row in rows for c in row['publication'].get('bundle_components',[]) if c.get('product_id')})
    live=set(await db.products.distinct('id',{'id':{'$in':parts},'publication.channels':'website'})) if parts else set()
    result=[]
    for row in rows:
        pub=row['publication']
        if not pub.get('slug') or not pub.get('title'):
            continue
        if pub['product_type']=='bundle':
            components=pub.get('bundle_components',[])
            if not components or any(c.get('product_id') not in live for c in components):
                continue
        result.append({'id':row['id'],**{k:pub.get(k) for k in ('title','image','slug','product_type')},
                       'matches':sorted(set(product_ids).intersection(pub['eligible_tool_ids']))})
    return result


@router.get('/compatible/{product_id}',response_model=list[Result])
async def compatible(product_id:str):
    if not await db.products.find_one({'id':product_id,'publication.channels':'website'},{'_id':1}):
        return []
    return [{k:v for k,v in row.items() if k!='matches'} for row in (await suggestions([product_id]))[:8]]


@router.get('/device-matches/{cid}',response_model=list[Result])
async def device_matches(cid:str,response:Response,user=Depends(current_user)):
    response.headers['Cache-Control']='private, no-store'
    if staff(user) or cid not in user.get('customer_ids',[]):
        fail(403,'CUSTOMER_REQUIRED','Only a linked shopping account can view these suggestions.')
    await customer_record(user,cid,'tools.read')
    if await db.ai_settings.find_one({'id':'gateway','device_recommendations':False},{'_id':1}):
        return []
    tools=await db.customer_tools.find({'customer_id':cid,'status':'active','product_id':{'$type':'string','$ne':''}},
        {'_id':0,'product_id':1,'name':1}).sort('id',1).limit(200).to_list(200)
    names={t['product_id']:t.get('name','') for t in tools}
    result=await suggestions(list(names))
    for row in result:
        row['tools']=sorted({names[key] for key in row.pop('matches') if names.get(key)})
    return result[:12]


async def generate_abandoned_cart_notices(run_id):
    """Notify eligible account holders once per unchanged saved-cart revision."""
    try:
        from notification_policy import notification_preferences
        from customer360_notifications import queue_customer_notice_email
        from mobile_push import queue_notice_push
        stamp=datetime.now(timezone.utc)
        cutoff=(stamp-timedelta(hours=1)).isoformat()
        query={'owner_user_id':{'$type':'string'},'tag':{'$type':'string','$ne':''},
               'items.0':{'$exists':True},'updated':{'$lte':cutoff},
               'expires_at':{'$gt':stamp}}
        async for cart in db.shop_saved_carts.find(query,{'_id':0}):
            owner_id=cart.get('owner_user_id')
            fresh=await db.shop_saved_carts.find_one({'owner_user_id':owner_id,'tag':cart['tag'],'updated':cart['updated'],'expires_at':{'$gt':stamp}}, {'_id':0,'items':1,'tag':1,'updated':1,'owner_user_id':1})
            if not fresh:
                continue
            visible_items=await published_lines(fresh.get('items',[]))
            if not visible_items:
                continue
            owner=await db.users.find_one({'id':owner_id,'status':'active'},
                {'_id':0,'id':1,'roles':1,'customer_ids':1,'notification_preferences':1,
                 'grants':1,'denials':1,'_role_capability_overrides':1})
            if not owner or not owner.get('roles') or not set(owner['roles']).issubset({'customer','dealer'}):
                continue
            # A matching checkout created since the cart revision suppresses recovery.
            orders=await db.checkout_orders.find({'created_by':owner_id,'created_at':{'$gte':cart['updated']},
                'payment_status':{'$in':['pending','paid']}},{'_id':0,'items':1}).sort('created_at',-1).limit(20).to_list(20)
            signature=lambda lines:{(line.get('product_id'),line.get('variant_id'),line.get('quantity')) for line in lines if line.get('product_id')}
            cart_signature=signature(cart.get('items',[]))
            visible_signature=signature(visible_items)
            if not visible_signature or any(signature(order.get('items',[])) in (cart_signature,visible_signature) for order in orders):
                continue
            scope=await customer_scope(owner,'message.read')
            customer_ids=list(dict.fromkeys(owner.get('customer_ids') or []))
            if not customer_ids:
                continue
            customers=await db.customers.find({'$and':[scope,{'id':{'$in':customer_ids},
                'status':'active','portal_enabled':{'$ne':False},'onboarding_state':{'$ne':'pending'}}]},
                {'_id':0,'id':1,'business_name':1,'notification_in_app':1,'notification_email':1}).sort('id',1).limit(20).to_list(20)
            for customer in customers:
                prefs=notification_preferences(owner)
                in_app=prefs['in_app'] and customer.get('notification_in_app',True)
                email=prefs['email'] and customer.get('notification_email',True)
                if not in_app and not email:
                    continue
                key=f"abandoned-cart:{owner_id}:{customer['id']}:{cart['tag']}"
                notice=document(customer_id=customer['id'],recipient_user_id=owner_id,kind='abandoned_cart',
                    title='Your RTEQ Shop cart is waiting',
                    cart_item_count=len(visible_items),cart_url='/portal/shop/cart',
                    channel='in_app' if in_app else 'email',status='available',
                    dedupe_key=key,read_by=[])
                await db.notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True)
                saved=await db.notifications.find_one({'dedupe_key':key},{'_id':0})
                if email:
                    await queue_customer_notice_email(saved,customer)
                if in_app:
                    await queue_notice_push(saved,customer['id'])
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'completed','completed_at':now()}})
    except Exception:
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'failed',
            'error':'Abandoned cart notification generation failed; inspect application logs.','updated_at':now()}})


@router.post('/cron/abandoned-carts',response_model=Result)
async def abandoned_cart_cron(request:Request,background:BackgroundTasks):
    expected=os.environ.get('WEBHOOK_CRON_SECRET','')
    authorization=request.headers.get('authorization','')
    if not expected or not authorization.startswith('Bearer ') or not hmac.compare_digest(authorization[7:],expected):
        fail(401,'AUTH_REQUIRED','Invalid scheduled request.')
    try:
        body=await request.json()
    except Exception:
        fail(400,'INVALID_BODY','Invalid request body.')
    if not isinstance(body,dict) or body.get('event')!='schedule.triggered' or not isinstance(body.get('run_id'),str) or not body['run_id'] or body.get('data') is not None:
        fail(400,'INVALID_BODY','Invalid schedule envelope.')
    run_id=request.headers.get('x-webhook-id') or body['run_id']
    if len(run_id)>200:
        fail(400,'INVALID_BODY','Invalid run identifier.')
    try:
        await db.cron_runs.insert_one(document(id=run_id,kind='abandoned_cart_notifications',state='queued'))
    except DuplicateKeyError:
        return {'accepted':True,'duplicate':True}
    background.add_task(generate_abandoned_cart_notices,run_id)
    return {'accepted':True}
