from typing import Literal
from fastapi import APIRouter,Depends
from core import client
from pydantic import Field
from auth import current_user
from core import db,Input,Result,document,now,fail,audit
from shop_policy import action
from editorial import safe_url
from shop_category_tree import active_categories,nested_categories,category_by_slug,validate_category_reorder

router=APIRouter(prefix='/shop')
TABLES={'categories':'product_categories','collections':'product_collections','brands':'brands','license-definitions':'license_definitions','dealer-tiers':'dealer_price_tiers'}

class Taxonomy(Input):
    title:dict
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    description:dict=Field(default_factory=dict)
    image:str=Field(default='',max_length=1000)
    parent_id:str|None=None
    order:int=Field(default=0,ge=0,le=10000)
    status:Literal['active','archived']='active'
    seo_title:dict=Field(default_factory=dict)
    seo_description:dict=Field(default_factory=dict)
    product_ids:list[str]=Field(default_factory=list,max_length=200)
    mode:Literal['manual','dynamic']='manual'
    rules:dict=Field(default_factory=dict)
    member_org_ids:list[str]=Field(default_factory=list,max_length=200)
    revision:int=Field(default=1,ge=1)

class Definition(Input):
    title:dict
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    entitlement_kind:Literal['updates','support','software','subscription']
    duration_days:int=Field(ge=1,le=3650)
    requires_tool:bool=False
    support_scope:Literal['none','tool','customer','both']='none'
    eligible_product_ids:list[str]=Field(default_factory=list,max_length=100)
    categories:list[Literal['technical','remote','diagnostics','programming','file_services']]=Field(default_factory=list,max_length=5)
    remote_eligible:bool=False
    renewal_behavior:Literal['extend','restart','manual']='manual'
    activation_workflow:Literal['manual','vendor_api']='manual'
    provider_adapter:str=Field(default='',max_length=100)
    status:Literal['active','archived']='active'
    revision:int=Field(default=1,ge=1)

def capability(kind,write=False):
    if kind=='license-definitions':return 'shop.licenses.assign' if write else 'shop.licenses.view'
    if kind=='dealer-tiers':return 'shop.pricing.edit' if write else 'shop.pricing.view'
    return 'shop.products.edit' if write else 'shop.products.view'

@router.get('/public-categories',response_model=list[Result])
async def public_categories():
    return nested_categories(await active_categories())

@router.get('/public-categories/{slug}',response_model=Result)
async def public_category_detail(slug:str):
    visible=await active_categories()
    result=category_by_slug(visible,slug)
    if not result:fail(404,'CATEGORY_NOT_FOUND','Shop category not found.')
    return result

class CategoryOrderItem(Input):
    id:str=Field(min_length=1,max_length=120)
    revision:int=Field(ge=1)

class CategoryReorder(Input):
    parent_id:str|None=None
    items:list[CategoryOrderItem]=Field(min_length=2,max_length=500)

@router.put('/categories/reorder',response_model=Result)
async def reorder_categories(body:CategoryReorder,user=Depends(current_user)):
    """Atomically reorder *siblings*; moving between parents uses the category editor."""
    await action(user,'shop.products.edit')
    if body.parent_id and not await db.product_categories.find_one(
        {'id':body.parent_id,'status':'active'},{'_id':0,'id':1}):
        fail(422,'INVALID_PARENT','Select an active parent category.')
    items=[item.model_dump() for item in body.items]
    async with await client.start_session() as session:
        async def commit(tx):
            siblings=await db.product_categories.find({'parent_id':body.parent_id},
                {'_id':0,'id':1,'revision':1,'order':1},session=tx).limit(501).to_list(501)
            if not validate_category_reorder(siblings,items):
                fail(409,'CATEGORY_ORDER_CONFLICT','Category list changed. Refresh and try again.')
            for index,item in enumerate(items):
                changed=await db.product_categories.update_one(
                    {'id':item['id'],'parent_id':body.parent_id,'revision':item['revision']},
                    {'$set':{'order':index,'updated_at':now(),'updated_by':user['id']},
                     '$inc':{'revision':1}},session=tx)
                if not changed.matched_count:
                    fail(409,'CATEGORY_ORDER_CONFLICT','Category order changed. Refresh and retry.')
            return True
        await session.with_transaction(commit)
    await audit(user,'shop.categories.reordered','product_category',body.parent_id or 'root',
                after={'ordered_ids':[item['id'] for item in items]})
    return {'ok':True,'parent_id':body.parent_id,'ordered_ids':[item['id'] for item in items]}

@router.get('/taxonomy/{kind}',response_model=list[Result])
async def listing(kind:str,user=Depends(current_user)):
    if kind not in TABLES:fail(404,'NOT_FOUND','Directory not found.')
    await action(user,capability(kind))
    return await db[TABLES[kind]].find({},{'_id':0}).sort([('order',1),('title.en',1)]).limit(500).to_list(500)

async def save(kind,body,user,id=None):
    from pydantic import ValidationError
    from cms import validate_localized,validate_text_tree
    if kind not in TABLES:fail(404,'NOT_FOUND','Directory not found.')
    await action(user,capability(kind,True));table=db[TABLES[kind]]
    old=await table.find_one({'id':id},{'_id':0}) if id else None
    if id and not old:fail(404,'NOT_FOUND','Directory record not found.')
    try:p=(Definition if kind=='license-definitions' else Taxonomy).model_validate(body)
    except ValidationError:fail(422,'INVALID_DIRECTORY','Check required fields and allowed directory values.')
    data=p.model_dump(exclude={'revision'});validate_text_tree(data)
    validate_localized(data,('title','description','seo_title','seo_description'),False)
    if not any(data['title'].get(l,'').strip() for l in ('en','el')):fail(422,'TITLE_REQUIRED','Enter a directory name.')
    if 'image' in data:safe_url(data['image'])
    if await table.find_one({'slug':data['slug'],'id':{'$ne':id}},{'_id':0,'id':1}):fail(409,'DUPLICATE_SLUG','This directory slug is already in use.')
    if kind=='categories' and data['parent_id']:
        parent=data['parent_id'];visited={id}
        while parent:
            if parent in visited:fail(422,'CATEGORY_CYCLE','Category parents cannot form a cycle.')
            visited.add(parent);r=await table.find_one({'id':parent,'status':'active'},{'_id':0,'parent_id':1})
            if not r:fail(422,'INVALID_PARENT','Select an active category parent.')
            parent=r.get('parent_id')
    if kind=='categories' and data['status']=='archived' and old:
        if await db.product_categories.find_one({'parent_id':id,'status':'active'},{'_id':0,'id':1}):
            fail(409,'CATEGORY_HAS_CHILDREN','Move or archive active subcategories first.')
    for pid in data.get('product_ids',[])+data.get('eligible_product_ids',[]):
        if not await db.products.find_one({'id':pid},{'_id':0,'id':1}):fail(422,'INVALID_PRODUCT','Select an existing product.')
    if kind=='collections':
        if set(data['rules'])-{'brand_id','category_id','featured','product_type'}:fail(422,'INVALID_RULE','Unknown dynamic collection rule.')
        for key,value in data['rules'].items():
            if key=='featured' and not isinstance(value,bool):fail(422,'INVALID_RULE','Featured must be a boolean.')
            if key!='featured' and not isinstance(value,str):fail(422,'INVALID_RULE','Collection references must be strings.')
        if data['rules'].get('product_type') and data['rules']['product_type'] not in ('physical','software','digital','update_license','support_license','subscription','accessory','bundle','service'):fail(422,'INVALID_RULE','Select a supported product type.')
        for key,col in [('brand_id','brands'),('category_id','product_categories')]:
            if data['rules'].get(key) and not await db[col].find_one({'id':data['rules'][key]},{'_id':0,'id':1}):fail(422,'INVALID_RULE','Collection rule references an unknown directory.')
    if kind=='dealer-tiers':
        for org in data['member_org_ids']:
            if not await db.organizations.find_one({'id':org,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):fail(422,'INVALID_DEALER','Select an existing dealer organization.')
    if kind=='license-definitions':
        if data['entitlement_kind']!='support':
            data['remote_eligible']=False;data['categories']=[];data['support_scope']='none'
        else:
            if data['support_scope']=='none':data['support_scope']='tool' if data['requires_tool'] else 'customer'
            if data['support_scope'] in ('tool','both'):data['requires_tool']=True
            if data['support_scope']=='customer':data['requires_tool']=False
        if data['entitlement_kind']=='updates':data['requires_tool']=True
        if data['activation_workflow']=='vendor_api':fail(409,'VENDOR_ADAPTER_REQUIRED','No verified vendor activation adapter is configured. Use manual fulfilment.')
    if old:
        if kind=='brands':
            if data['status']=='active':await action(user,'shop.products.publish')
            data['publication']={**(old.get('publication') or {}),'kind':'brands',**{k:data[k] for k in ('title','slug','description','image','seo_title','seo_description')},'body':{},'alt':data['title'],'published_at':now()} if data['status']=='active' else None
        result=await table.update_one({'id':id,'revision':p.revision},{'$set':{**data,'updated_at':now()},'$inc':{'revision':1}})
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Directory changed. Reload before saving.')
        if kind=='brands' and old.get('publication') and old['publication']['slug']!=data['slug'] and data['status']=='active':
            for prefix in ('','/el'):await db.redirects.update_one({'old_path':prefix+'/brands/'+old['publication']['slug']},{'$set':{'destination':prefix+'/brands/'+data['slug'],'active':True,'status':301}},upsert=True)
        row=await table.find_one({'id':id},{'_id':0})
    else:
        if kind=='brands' and data['status']=='active':await action(user,'shop.products.publish')
        if kind=='brands':data['publication']={**data,'kind':'brands','body':{},'alt':data['title'],'published_at':now()} if data['status']=='active' else None
        row=document(**data,revision=1,created_by=user['id']);await table.insert_one(row.copy())
    await audit(user,'shop.'+kind+'.saved',kind,row['id'],after={'changed_fields':list(data)})
    return row

@router.post('/taxonomy/{kind}',response_model=Result)
async def create(kind:str,body:dict,user=Depends(current_user)):return await save(kind,body,user)

@router.put('/taxonomy/{kind}/{id}',response_model=Result)
async def update(kind:str,id:str,body:dict,user=Depends(current_user)):return await save(kind,body,user,id)
