import re
from typing import Literal
from fastapi import APIRouter, Depends, Request
from pydantic import Field, EmailStr
from auth import current_user
from core import db, Input, Result, document, now, fail, audit, require, rate_limit

router = APIRouter()

class SiteUpdate(Input):
    version: int
    brand: dict
    content: dict
    labels: dict
    public_nav: list[dict]
    admin_nav: list[dict]
    portal_nav: list[dict]
    categories: list[dict]
    public_services: list[dict]

def validate_text_tree(value, depth=0):
    if depth > 8:
        fail(422, 'INVALID_CONTENT','Content structure is too deep.')
    if isinstance(value, str) and (len(value)>10000 or '<script' in value.lower() or 'javascript:' in value.lower()):
        fail(422,'INVALID_CONTENT','Invalid content value.')
    if isinstance(value,dict):
        for k,v in value.items():
            if k.startswith('$') or '.' in k and depth < 2:
                fail(422,'INVALID_CONTENT','Invalid content key.')
            validate_text_tree(v,depth+1)
    if isinstance(value,list):
        if len(value)>500:
            fail(422,'INVALID_CONTENT','Too many content entries.')
        for item in value: validate_text_tree(item,depth+1)

@router.get('/public/config', response_model=Result)
async def config():
    return await db.settings.find_one({'id':'site'},{'_id':0})

def validate_localized(data, fields, published=False):
    for field in fields:
        value=data.get(field,{})
        if not isinstance(value,dict) or set(value)-{'en','el'} or any(not isinstance(v,str) for v in value.values()):
            fail(422,'INVALID_TRANSLATION','Use text values for English and Greek.')
        if published and field in ('title','body','name','description') and any(not value.get(lang,'').strip() for lang in ('en','el')):
            fail(422,'TRANSLATIONS_REQUIRED','Complete the English and Greek content before publication.')

@router.put('/cms/config', response_model=Result)
async def update_config(body: SiteUpdate, user=Depends(current_user)):
    fail(410,'EDITORIAL_WORKFLOW_REQUIRED','Use the Website CMS draft and review workflow.')
    await require(user,'cms.write')
    data=body.model_dump(); validate_text_tree(data)
    old=await db.settings.find_one({'id':'site'},{'_id':0})
    if not re.fullmatch(r'#[a-fA-F0-9]{6}',data['brand'].get('accent','')):
        fail(422,'INVALID_COLOR','Choose a six-digit hexadecimal color.')
    for key in ('logo','hero_image'):
        value=data['brand'].get(key,'')
        if not (value.startswith('/brand/') or value.startswith('https://') or value.startswith('/api/v1/media/')):
            fail(422,'INVALID_IMAGE','Use an HTTPS image URL or an uploaded brand image.')
    # Menu visibility is editorial; paths and authorization capabilities are immutable here.
    for group in ('public_nav','admin_nav','portal_nav'):
        originals={x['id']:x for x in old[group]}
        if set(x.get('id') for x in data[group]) != set(originals) or len(data[group]) != len(originals):
            fail(422,'INVALID_NAVIGATION','Keep the existing navigation destinations.')
        for item in data[group]:
            original=originals[item['id']]
            if item.get('path')!=original['path'] or item.get('permission')!=original.get('permission'):
                fail(422,'INVALID_NAVIGATION','Navigation cannot change access rules or protected destinations.')
    result=await db.settings.update_one({'id':'site','version':body.version}, {'$set':{**data,'version':body.version+1,'updated_at':now()}})
    if not result.modified_count: fail(409,'VERSION_CONFLICT','Content changed. Refresh before saving.')
    await audit(user,'cms.settings_updated','settings','site',before={'version':old['version']},after={'version':body.version+1})
    return await config()

class PageInput(Input):
    title: dict
    slug: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{0,100}$')
    body: dict
    status: Literal['draft','published','archived']='draft'
    image: str=''
    seo_title: dict={}
    seo_description: dict={}

@router.get('/public/pages', response_model=list[Result])
async def published_pages():
    from editorial import public_list
    return await public_list('pages',limit=100)

@router.get('/public/pages/{slug}', response_model=Result)
async def published_page(slug: str):
    from editorial import public_detail
    return await public_detail('pages',slug)

@router.get('/cms/pages', response_model=list[Result])
async def pages(user=Depends(current_user)):
    await require(user,'cms.write')
    return await db.cms_pages.find({},{'_id':0}).sort('updated_at',-1).to_list(200)

@router.post('/cms/pages', response_model=Result)
async def create_page(body:PageInput,user=Depends(current_user)):
    fail(410,'EDITORIAL_WORKFLOW_REQUIRED','Use the reviewed content editor.')
    await require(user,'cms.write'); data=body.model_dump(); validate_text_tree(data)
    validate_localized(data,('title','body','seo_title','seo_description'),body.status=='published')
    row=document(**data,created_by=user['id'])
    await db.cms_pages.insert_one(row.copy()); await audit(user,'cms.page_created','cms_page',row['id'])
    return row

@router.put('/cms/pages/{page_id}', response_model=Result)
async def edit_page(page_id:str,body:PageInput,user=Depends(current_user)):
    fail(410,'EDITORIAL_WORKFLOW_REQUIRED','Use the reviewed content editor.')
    await require(user,'cms.write'); data=body.model_dump(); validate_text_tree(data)
    validate_localized(data,('title','body','seo_title','seo_description'),body.status=='published')
    old=await db.cms_pages.find_one({'id':page_id},{'_id':0})
    if not old: fail(404,'NOT_FOUND','Page not found.')
    if old['slug']!=body.slug:
        await db.redirects.update_one({'old_path':'/pages/'+old['slug']},{'$set':{'destination':'/pages/'+body.slug,'status':301}},upsert=True)
    await db.cms_pages.update_one({'id':page_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    await audit(user,'cms.page_updated','cms_page',page_id,after={'status':body.status})
    return await db.cms_pages.find_one({'id':page_id},{'_id':0})

class Contact(Input):
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    subject:str=Field(min_length=2,max_length=200)
    message:str=Field(min_length=5,max_length=5000)
    language:Literal['en','el']='en'

@router.post('/public/contact',response_model=Result)
async def contact(body:Contact,request:Request):
    await rate_limit('contact:'+request.client.host,5,300)
    row=document(**body.model_dump(),status='new',channel='website',customer_id=None)
    await db.contact_enquiries.insert_one(row.copy())
    from event_registration import ingest_external_contact
    await ingest_external_contact(source='website_enquiry',source_id=row['id'],name=body.name,email=body.email,summary='Website enquiry: '+body.subject)
    await audit(None,'website.enquiry_received','enquiry',row['id'])
    return {'ok':True,'id':row['id']}

class Product(Input):
    name:dict
    description:dict
    sku:str=Field(min_length=2,max_length=80)
    brand:str=Field(min_length=1,max_length=80)
    price_minor:int=Field(ge=0,le=100000000)
    image:str=''
    status:Literal['draft','published','archived']='draft'

@router.get('/public/products',response_model=list[Result])
async def public_products():
    from editorial import public_list
    return await public_list('products',limit=100)

@router.get('/cms/products',response_model=list[Result])
async def products(user=Depends(current_user)):
    from shop_catalog import selectors
    return await selectors(user)

@router.post('/cms/products',response_model=Result)
async def product_create(body:Product,user=Depends(current_user)):
    fail(410,'EDITORIAL_WORKFLOW_REQUIRED','Use the reviewed product editor.')
    await require(user,'cms.write'); validate_text_tree(body.model_dump())
    validate_localized(body.model_dump(),('name','description'),body.status=='published')
    row=document(**body.model_dump()); await db.products.insert_one(row.copy())
    await audit(user,'catalog.product_created','product',row['id']); return row

@router.put('/cms/products/{item_id}',response_model=Result)
async def product_update(item_id:str,body:Product,user=Depends(current_user)):
    fail(410,'EDITORIAL_WORKFLOW_REQUIRED','Use the reviewed product editor.')
    await require(user,'cms.write'); validate_text_tree(body.model_dump())
    validate_localized(body.model_dump(),('name','description'),body.status=='published')
    result=await db.products.update_one({'id':item_id},{'$set':{**body.model_dump(),'updated_at':now()}})
    if not result.matched_count: fail(404,'NOT_FOUND','Product not found.')
    await audit(user,'catalog.product_updated','product',item_id)
    return await db.products.find_one({'id':item_id},{'_id':0})