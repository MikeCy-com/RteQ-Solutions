"""Private, expiring cart lines and exact catalogue relationships. No prices or contact data saved."""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Response
from pydantic import Field, model_validator
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import Input, Result, customer_record, db, digest, fail, rate_limit, staff, uid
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
    return {'tag':row['tag'],'items':visible,'checked_out':checked_out,'removed':len(items)-len(visible),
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
            'items':items,'tag':tag,'updated':stamp.isoformat(),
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
