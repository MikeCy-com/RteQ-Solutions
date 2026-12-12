from datetime import datetime,timezone
from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field,model_validator
from auth import current_user
from core import db,Input,Result,document,now,fail,audit,permissions,staff,customer_record
from shop_policy import action

router=APIRouter(prefix='/shop')


def dealer_pricing_target_query():
    return {'type': {'$in': ['dealer', 'reseller']}}


@router.get('/pricing/dealers', response_model=list[Result])
async def pricing_dealer_targets(user=Depends(current_user)):
    await action(user, 'shop.pricing.view')
    if not staff(user) and 'dealer' in user.get('roles', []):
        organization_id = user.get('organization_id')
        if not organization_id:
            return []
        organization = await db.organizations.find_one(
            {'id': organization_id, 'type': {'$in': ['dealer', 'reseller']}},
            {'_id': 0, 'id': 1, 'name': 1, 'type': 1})
        return [organization] if organization else []
    if not staff(user):
        fail(403, 'STAFF_REQUIRED', 'Dealer pricing targets are available to staff accounts only.')
    return await db.organizations.find(dealer_pricing_target_query(),
        {'_id': 0, 'id': 1, 'name': 1, 'type': 1}).sort([('name', 1), ('id', 1)]).limit(500).to_list(500)


class Rule(Input):
    name:str=Field(min_length=3,max_length=160)
    scope:Literal['customer','dealer','tier','quantity','promotion']
    target_id:str|None=None
    product_id:str|None=None
    category_id:str|None=None
    minimum_quantity:int=Field(default=1,ge=1,le=10000)
    unit_price_minor:int=Field(ge=0,le=100000000)
    currency:str=Field(default='EUR',pattern=r'^[A-Z]{3}$')
    starts_at:str
    ends_at:str
    status:Literal['draft','active','archived']='draft'
    revision:int=Field(default=1,ge=1)
    @model_validator(mode='after')
    def dates(self):
        for key in ('starts_at','ends_at'):
            value=datetime.fromisoformat(getattr(self,key).replace('Z','+00:00'))
            setattr(self,key,(value.replace(tzinfo=timezone.utc) if not value.tzinfo else value.astimezone(timezone.utc)).isoformat())
        if self.ends_at<=self.starts_at:raise ValueError('End must follow start.')
        return self

@router.get('/pricing/rules',response_model=list[Result])
async def rules(user=Depends(current_user)):
    await action(user,'shop.pricing.view')
    if not staff(user):fail(403,'STAFF_REQUIRED','Negotiated rule administration is restricted to staff.')
    return await db.price_rules.find({},{'_id':0}).sort('created_at',-1).limit(500).to_list(500)

async def save_rule(body,user,id=None):
    await action(user,'shop.pricing.edit');data=body.model_dump(exclude={'revision'})
    old=await db.price_rules.find_one({'id':id},{'_id':0}) if id else None
    if id and not old:fail(404,'NOT_FOUND','Price rule not found.')
    if data['status']=='active':await action(user,'shop.pricing.override')
    targets={'customer':'customers','dealer':'organizations','tier':'dealer_price_tiers'}
    if data['scope']=='dealer' and not await db.organizations.find_one(
            {'id':data['target_id'],**dealer_pricing_target_query()},{'_id':0,'id':1}):
        fail(422,'INVALID_DEALER','Choose a dealer or reseller organization.')
    if data['scope'] in targets:
        if not data['target_id'] or not await db[targets[data['scope']]].find_one({'id':data['target_id']},{'_id':0,'id':1}):fail(422,'INVALID_PRICE_TARGET','Choose an existing pricing target.')
    elif data['target_id']:fail(422,'INVALID_PRICE_TARGET','Quantity and promotion rules cannot contain an account target.')
    for key,col in [('product_id','products'),('category_id','product_categories')]:
        if data[key] and not await db[col].find_one({'id':data[key]},{'_id':0,'id':1}):fail(422,'INVALID_PRICE_TARGET','Choose an existing product/category.')
    config=await db.shop_settings.find_one({'id':'shop'},{'_id':0})
    if data['currency']!=config['currency']:fail(422,'UNSUPPORTED_CURRENCY','Only the configured Shop currency is enabled.')
    if old:
        r=await db.price_rules.update_one({'id':id,'revision':body.revision},{'$set':{**data,'updated_at':now(),'approved_by':user['id'] if data['status']=='active' else None},'$inc':{'revision':1}})
        if not r.modified_count:fail(409,'VERSION_CONFLICT','Price rule changed. Reload before saving.')
        row=await db.price_rules.find_one({'id':id},{'_id':0})
    else:
        row=document(**data,revision=1,created_by=user['id'],approved_by=user['id'] if data['status']=='active' else None);await db.price_rules.insert_one(row.copy())
    await audit(user,'shop.price_rule_saved','price_rule',row['id'],before=old,after=data);return row

@router.post('/pricing/rules',response_model=Result)
async def create(body:Rule,user=Depends(current_user)):return await save_rule(body,user)
@router.put('/pricing/rules/{id}',response_model=Result)
async def update(id:str,body:Rule,user=Depends(current_user)):return await save_rule(body,user,id)

class PricePreview(Input):
    product_id:str
    variant_id:str|None=None
    quantity:int=Field(default=1,ge=1,le=10000)
    customer_id:str|None=None
    dealer_org_id:str|None=None


def partner_contract_is_current(row, current_time=None):
    if not row or row.get('status') != 'active':
        return False
    current_time = current_time or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    else:
        current_time = current_time.astimezone(timezone.utc)
    try:
        starts_at = datetime.fromisoformat(row['contract_starts_at'].replace('Z', '+00:00')) if row.get('contract_starts_at') else None
        ends_at = datetime.fromisoformat(row['contract_ends_at'].replace('Z', '+00:00')) if row.get('contract_ends_at') else None
    except (AttributeError, TypeError, ValueError):
        return False
    if starts_at and (starts_at.tzinfo is None or current_time < starts_at.astimezone(timezone.utc)):
        return False
    if ends_at and (ends_at.tzinfo is None or current_time >= ends_at.astimezone(timezone.utc)):
        return False
    return True

async def resolve_price(product,variant,quantity,customer_id,dealer_org_id, *, session=None):
    kw={'session':session} if session is not None else {}
    cfg=await db.shop_settings.find_one({'id':'shop'},{'_id':0},**kw)
    retail=(variant or product).get('price_minor',0);currency=product.get('currency',cfg['currency'])
    matches=[]
    pricing_dealer_org_id=dealer_org_id
    tiers=[]
    partner_profiles=getattr(db,'partner_profiles',None)
    if dealer_org_id and partner_profiles is not None:
        profile=await partner_profiles.find_one({'organization_id':dealer_org_id},{'_id':0,'status':1,'price_list_id':1,'contract_starts_at':1,'contract_ends_at':1},**kw)
        if profile and not partner_contract_is_current(profile):
            pricing_dealer_org_id=None
        if pricing_dealer_org_id:
            tiers=await db.dealer_price_tiers.distinct('id',{'member_org_ids':pricing_dealer_org_id,'status':'active'},**kw)
        if profile and pricing_dealer_org_id and profile.get('price_list_id'):
            assigned_tier=await db.dealer_price_tiers.find_one({'id':profile['price_list_id'],'status':'active'},{'_id':0,'id':1},**kw)
            if assigned_tier and assigned_tier['id'] not in tiers:tiers.append(assigned_tier['id'])
    elif dealer_org_id:
        tiers=await db.dealer_price_tiers.distinct('id',{'member_org_ids':dealer_org_id,'status':'active'},**kw)
    async for rule in db.price_rules.find({'status':'active','approved_by':{'$type':'string'},'starts_at':{'$lte':now()},'ends_at':{'$gt':now()},'minimum_quantity':{'$lte':quantity},'currency':currency},{'_id':0},**kw):
        if rule.get('product_id') and rule['product_id']!=product['id']:continue
        if rule.get('category_id') and rule['category_id'] not in product.get('category_ids',[]):continue
        if rule['scope']=='customer' and (not customer_id or rule['target_id']!=customer_id):continue
        if rule['scope']=='dealer' and (not pricing_dealer_org_id or rule['target_id']!=pricing_dealer_org_id):continue
        if rule['scope']=='tier' and rule['target_id'] not in tiers:continue
        matches.append(rule)
    matches.sort(key=lambda r:(cfg['price_precedence'].index(r['scope']),-bool(r.get('product_id')),-bool(r.get('category_id')),-r['minimum_quantity'],r['id']))
    chosen=matches[0] if matches else None
    unit=chosen['unit_price_minor'] if chosen else retail
    return {'product_id':product['id'],'variant_id':(variant or {}).get('id'),'quantity':quantity,'unit_price_minor':unit,'subtotal_minor':unit*quantity,'currency':currency,'rule_id':chosen['id'] if chosen else None,'price_source':chosen['scope'] if chosen else 'retail','tax_status':'not_calculated','checkout_enabled':False}

@router.post('/pricing/preview',response_model=Result)
async def preview(body:PricePreview,user=Depends(current_user)):
    await action(user,'shop.pricing.view')
    if body.customer_id:await customer_record(user,body.customer_id,'finance.read')
    if not staff(user) and body.dealer_org_id!=('dealer' in user['roles'] and user.get('organization_id') or None):fail(403,'DEALER_SCOPE','Only your own dealer pricing is available.')
    if body.dealer_org_id and not await db.organizations.find_one({'id':body.dealer_org_id,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):fail(422,'INVALID_DEALER','Dealer organization not found.')
    product=await db.products.find_one({'id':body.product_id},{'_id':0})
    if not product:fail(404,'NOT_FOUND','Product not found.')
    if not staff(user):
        if not product.get('publication'):fail(404,'NOT_FOUND','Product not found.')
        product={**product['publication'],'id':product['id'],'category_ids':product.get('category_ids',[])}
    variant=next((v for v in product.get('variants',[]) if v['id']==body.variant_id and v.get('status')=='active'),None)
    if body.variant_id and not variant:fail(404,'NOT_FOUND','Variant not found.')
    return await resolve_price(product,variant,body.quantity,body.customer_id,body.dealer_org_id)
