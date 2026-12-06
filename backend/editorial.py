"""Drafts are never public. Publication is an explicit, audited, revision-checked action."""
import re, copy, asyncio
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, Query, UploadFile, File, Response, Request
from pydantic import Field, EmailStr
from auth import current_user
from core import db, Input, Result, document, now, fail, require, audit, permissions, rate_limit
from cms import validate_text_tree, validate_localized
from site_theme import validate_theme

router=APIRouter()
COLLECTIONS={'pages':'cms_pages','products':'products','articles':'articles','training':'training','events':'events','brands':'brands','categories':'content_categories','blog_posts':'blog_posts','blog_categories':'blog_categories'}
PREFIX={'pages':'/pages/','products':'/products/','articles':'/knowledge/','training':'/training/','events':'/events/','brands':'/brands/','categories':'/knowledge/category/','blog_posts':'/blog/','blog_categories':'/blog/category/'}
EDITABLE=('title','slug','description','body','sections','image','alt','seo_title','seo_description','noindex','category','category_id','source_url','price_minor','sku','brand','purchase_mode','order','tags','event_starts_at','event_ends_at','venue','event_organizer','registration_url','event_status','event_sessions','event_gallery')
PAGE_SECTION_KINDS={'text','image','feature_grid','call_to_action','faq'}
PAGE_SECTION_KEYS={'id','kind','title','body','image','alt','button','link','features','items','design'}
PAGE_SECTION_FIELDS={
    'text':{'id','kind','title','body','design'},
    'image':{'id','kind','title','body','image','alt','design'},
    'feature_grid':{'id','kind','title','features','design'},
    'call_to_action':{'id','kind','title','body','button','link','design'},
    'faq':{'id','kind','title','items','design'},
}

class Entry(Input):
    title:dict=Field(default_factory=dict)
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,99}$')
    description:dict=Field(default_factory=dict)
    body:dict=Field(default_factory=dict)
    sections:list[dict]=Field(default_factory=list,max_length=20)
    image:str=''
    alt:dict=Field(default_factory=dict)
    seo_title:dict=Field(default_factory=dict)
    seo_description:dict=Field(default_factory=dict)
    noindex:bool=False
    category:str=Field(default='',max_length=100)
    category_id:str|None=Field(default=None,max_length=100)
    source_url:str=Field(default='',max_length=1000)
    price_minor:int=Field(default=0,ge=0,le=100000000)
    sku:str=Field(default='',max_length=100)
    brand:str=Field(default='',max_length=100)
    purchase_mode:Literal['enquiry','purchase']='enquiry'
    order:int=Field(default=0,ge=0,le=10000)
    tags:list[str]=Field(default_factory=list,max_length=20)
    event_starts_at:str=Field(default='',max_length=40)
    event_ends_at:str=Field(default='',max_length=40)
    venue:dict=Field(default_factory=dict)
    event_organizer:dict=Field(default_factory=dict)
    registration_url:str=Field(default='',max_length=1000)
    event_status:Literal['scheduled','postponed','cancelled','completed']='scheduled'
    event_sessions:list[dict]=Field(default_factory=list,max_length=200)
    event_gallery:list[str]=Field(default_factory=list,max_length=12)
    revision:int=Field(default=1,ge=1)

def collection(kind):
    if kind not in COLLECTIONS:fail(404,'NOT_FOUND','Content type not found.')
    return db[COLLECTIONS[kind]]

def safe_url(value,internal_only=False):
    if not isinstance(value,str):fail(422,'INVALID_URL','URL values must be text.')
    if not value:return
    if '\\' in value or any(ord(c)<32 for c in value):fail(422,'INVALID_URL','Invalid URL.')
    if value.startswith('/') and not value.startswith('//'):return
    if not internal_only and urlsplit(value).scheme=='https' and urlsplit(value).netloc:return
    fail(422,'INVALID_URL','Use a site-relative path or an HTTPS URL.')

def validate_entry(data,publishing=False):
    validate_text_tree(data)
    validate_localized(data,('title','description','body','alt','seo_title','seo_description','venue','event_organizer'),False)
    for key in ('image','source_url'):safe_url(data.get(key,''))
    safe_url(data.get('registration_url',''))
    if publishing:
        if any(not data.get('title',{}).get(l,'').strip() for l in ('en','el')):fail(422,'TRANSLATIONS_REQUIRED','English and Greek titles are required.')
        if any(not (data.get('description',{}).get(l) or data.get('body',{}).get(l)) for l in ('en','el')):fail(422,'TRANSLATIONS_REQUIRED','English and Greek content is required.')
        if data.get('image') and any(not data.get('alt',{}).get(l) for l in ('en','el')):fail(422,'ALT_REQUIRED','English and Greek image descriptions are required.')
        if data.get('kind')=='products' and data.get('purchase_mode')=='purchase' and data.get('price_minor',0)<=0:fail(422,'PRICE_REQUIRED','A positive approved price is required for purchasing.')
    if data.get('kind')=='events':
        gallery=data.get('event_gallery') or []
        if len(gallery)!=len(set(gallery)):
            fail(422,'EVENT_GALLERY_INVALID','Do not duplicate event gallery images.')
        for image in gallery:safe_url(image)
        seen=set()
        occupied=set()
        venue_windows={}
        for session in data.get('event_sessions',[]):
            if not isinstance(session,dict) or set(session)-{'id','starts_at','ends_at','location','capacity'}:
                fail(422,'EVENT_SESSION_INVALID','Use supported event session fields.')
            sid=session.get('id')
            if not isinstance(sid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',sid) or sid in seen:
                fail(422,'EVENT_SESSION_INVALID','Session identifiers must be unique.')
            seen.add(sid)
            if not isinstance(session.get('capacity',0),int) or not 0<=session.get('capacity',0)<=100000:
                fail(422,'EVENT_SESSION_INVALID','Capacity must be zero (unlimited) or a positive number.')
            for field in ('starts_at','ends_at'):
                val=session.get(field,'')
                try:
                    moment=datetime.fromisoformat(val.replace('Z','+00:00')) if val else None
                    if field=='starts_at' and not moment:raise ValueError()
                    if moment and (moment.tzinfo is None or moment.utcoffset() is None):raise ValueError()
                except (TypeError,AttributeError,ValueError):
                    fail(422,'EVENT_SESSION_INVALID','Session times must contain a timezone.')
            start=datetime.fromisoformat(session['starts_at'].replace('Z','+00:00'))
            end_value=session.get('ends_at')
            if end_value:
                end=datetime.fromisoformat(end_value.replace('Z','+00:00'))
                if end<=start:
                    fail(422,'EVENT_SESSION_INVALID','An appointment must end after its start.')
            location=session.get('location')
            if not isinstance(location,dict):fail(422,'EVENT_SESSION_INVALID','Session location must be bilingual.')
            validate_localized({'venue':location},('venue',),publishing)
            if publishing and any(not location.get(lang,'').strip() for lang in ('en','el')):
                fail(422,'EVENT_SESSION_INVALID','Provide both location translations.')
            location_identity=(location.get('en','') or location.get('el','')).strip().casefold()
            appointment_key=(location_identity,start.astimezone(timezone.utc))
            if appointment_key in occupied:
                fail(422,'EVENT_SESSION_INVALID','A location cannot offer duplicate appointment start times.')
            occupied.add(appointment_key)
            if end_value:
                start_utc=start.astimezone(timezone.utc)
                end_utc=end.astimezone(timezone.utc)
                windows=venue_windows.setdefault(location_identity,[])
                if any(start_utc<previous_end and end_utc>previous_start for previous_start,previous_end in windows):
                    fail(422,'EVENT_SESSION_INVALID','Appointments at one venue cannot overlap.')
                windows.append((start_utc,end_utc))
    validate_page_sections(data.get('sections',[]),publishing)
    if data.get('kind')=='events' and publishing:
        start=data.get('event_starts_at','')
        end=data.get('event_ends_at','')
        try:
            starts=datetime.fromisoformat(start.replace('Z','+00:00'))
            if starts.tzinfo is None or starts.utcoffset() is None:raise ValueError()
        except (AttributeError,TypeError,ValueError):
            fail(422,'EVENT_START_REQUIRED','Set the event start date and time with a timezone before publishing.')
        if end:
            try:
                ends=datetime.fromisoformat(end.replace('Z','+00:00'))
                if ends.tzinfo is None or ends.utcoffset() is None or ends<=starts:raise ValueError()
            except (AttributeError,TypeError,ValueError):
                fail(422,'EVENT_END_INVALID','The event end must include a timezone and be after the start.')
        validate_localized({'venue':data.get('venue',{})},('venue',),True)
        if any(not data.get('venue',{}).get(lang,'').strip() for lang in ('en','el')):
            fail(422,'EVENT_VENUE_REQUIRED','Add the event venue in English and Greek before publishing.')


def _require_section_translation(section,key,publishing=False):
    value=section.get(key,{})
    if not isinstance(value,dict) or set(value)-{'en','el'} or any(not isinstance(v,str) for v in value.values()):
        fail(422,'INVALID_TRANSLATION','Use English and Greek text for each page section.')
    if publishing and any(not value.get(lang,'').strip() for lang in ('en','el')):
        fail(422,'PAGE_SECTION_TRANSLATIONS_REQUIRED','Complete each required English and Greek page section field before publication.')
    return value


PAGE_SECTION_DESIGN_CHOICES={
    'background':{'paper','white','ink','accent'},
    'alignment':{'left','center'},
    'padding':{'compact','normal','spacious'},
    'heading_size':{'small','normal','large'},
    'body_size':{'small','normal','large'},
}

def validate_page_section_design(value):
    if not isinstance(value,dict) or set(value)-set(PAGE_SECTION_DESIGN_CHOICES)-{'columns'}:
        fail(422,'INVALID_BLOCK_DESIGN','Use supported visual block settings only.')
    for key,choices in PAGE_SECTION_DESIGN_CHOICES.items():
        if key in value and (not isinstance(value[key],str) or value[key] not in choices):
            fail(422,'INVALID_BLOCK_DESIGN','Unsupported visual block design preset.')
    if 'columns' in value and (type(value['columns']) is not int or not 1<=value['columns']<=4):
        fail(422,'INVALID_BLOCK_COLUMNS','Choose one to four card columns.')


def validate_page_sections(sections,publishing=False):
    if not isinstance(sections,list) or len(sections)>20:
        fail(422,'INVALID_PAGE_SECTIONS','A page can contain at most 20 structured sections.')
    seen=set()
    for section in sections:
        if not isinstance(section,dict) or set(section)-PAGE_SECTION_KEYS:
            fail(422,'INVALID_PAGE_SECTION','Each page section must use a supported block layout.')
        validate_text_tree(section)
        section_id=section.get('id')
        kind=section.get('kind')
        if not isinstance(section_id,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}',section_id) or section_id in seen:
            fail(422,'INVALID_PAGE_SECTION','Give each page section a unique identifier.')
        if not isinstance(kind,str) or kind not in PAGE_SECTION_KINDS:
            fail(422,'INVALID_PAGE_SECTION','Choose a supported page section layout.')
        if set(section)-PAGE_SECTION_FIELDS[kind]:
            fail(422,'INVALID_PAGE_SECTION','This field is not supported by the selected page section layout.')
        seen.add(section_id)
        if 'design' in section:validate_page_section_design(section['design'])
        _require_section_translation(section,'title',publishing)
        _require_section_translation(section,'body',False)
        if publishing and not any(section['title'].get(lang,'').strip() for lang in ('en','el')):
            fail(422,'PAGE_SECTION_TRANSLATIONS_REQUIRED','Add a section title in English or Greek before publication.')
        if publishing and kind in ('text','image','call_to_action') and not all(section.get('body',{}).get(lang,'').strip() for lang in ('en','el')):
            fail(422,'PAGE_SECTION_TRANSLATIONS_REQUIRED','Complete section text in English and Greek before publication.')
        image=section.get('image','')
        if not isinstance(image,str):
            fail(422,'INVALID_PAGE_SECTION','Section images must be URLs.')
        safe_url(image)
        if image or kind=='image':
            alt=_require_section_translation(section,'alt',publishing)
            if publishing and (not image or any(not alt.get(lang,'').strip() for lang in ('en','el'))):
                fail(422,'ALT_REQUIRED','Published page images require an image and English and Greek alt text.')
        else:
            _require_section_translation(section,'alt',False)
        button=_require_section_translation(section,'button',False)
        link=section.get('link','')
        if not isinstance(link,str):
            fail(422,'INVALID_PAGE_SECTION','Section links must be text URLs.')
        if link:safe_url(link)
        if kind=='call_to_action' and publishing:
            if any(not button.get(lang,'').strip() for lang in ('en','el')) or not link:
                fail(422,'PAGE_SECTION_TRANSLATIONS_REQUIRED','A published call to action needs bilingual button text and a destination.')
        features=section.get('features',[])
        if kind=='feature_grid':
            if not isinstance(features,list) or not 1<=len(features)<=8:
                fail(422,'INVALID_PAGE_SECTION','A feature grid must contain between one and eight cards.')
            for feature in features:
                if not isinstance(feature,dict) or set(feature)-{'title','description'}:
                    fail(422,'INVALID_PAGE_SECTION','Feature cards must contain a title and description.')
                validate_text_tree(feature)
                _require_section_translation(feature,'title',publishing)
                _require_section_translation(feature,'description',publishing)
        elif features:
            fail(422,'INVALID_PAGE_SECTION','Feature cards can only be used in a feature grid.')
        items=section.get('items',[])
        if kind=='faq':
            if not isinstance(items,list) or not 1<=len(items)<=12:
                fail(422,'INVALID_PAGE_SECTION','An FAQ section must contain between one and twelve questions.')
            for item in items:
                if not isinstance(item,dict) or set(item)-{'question','answer'}:
                    fail(422,'INVALID_PAGE_SECTION','FAQ items must contain a question and answer.')
                validate_text_tree(item)
                _require_section_translation(item,'question',publishing)
                _require_section_translation(item,'answer',publishing)
        elif items:
            fail(422,'INVALID_PAGE_SECTION','FAQ items can only be used in an FAQ section.')

async def validate_blog_category(data,publishing=False):
    category_id=data.get('category_id')
    if not category_id:return
    category=await db.blog_categories.find_one({'id':category_id},{'_id':0,'id':1,'publication':1})
    if not category:fail(422,'BLOG_CATEGORY_NOT_FOUND','Select an existing blog category.')
    if publishing and not category.get('publication'):
        fail(409,'BLOG_CATEGORY_UNPUBLISHED','Publish the selected blog category before publishing this post.')

def public_entry(row):
    if row['publication'].get('kind')=='products':
        from shop_policy import product_projection
        return product_projection(row,public=True)
    item={'id':row['id'],**{k:v for k,v in row['publication'].items() if k in (*EDITABLE,'kind','published_at')},'path':PREFIX[row['publication']['kind']]+row['publication']['slug']}
    if row['publication']['kind']=='events':item['registration_url']='/events/'+row['publication']['slug']+'/register'
    return item

async def public_product_entries(rows):
    from shop_inventory import stock_key, _stock_status
    keys=set()
    for row in rows:
        publication=row.get('publication') or {}
        if publication.get('stock_tracking'):keys.add(stock_key(row['id']))
        for variant in publication.get('variants',[]):
            if variant.get('status','active')=='active' and variant.get('stock_tracking'):
                keys.add(stock_key(row['id'],variant.get('id')))
    accounts=await db.inventory_accounts.find({'stock_key':{'$in':list(keys)},'location_id':'main'},{'_id':0,'stock_key':1,'on_hand':1,'reserved':1}).to_list(len(keys)) if keys else []
    indexed={item['stock_key']:item for item in accounts}
    output=[]
    for row in rows:
        publication=row.get('publication') or {};item=public_entry(row)
        base_tracked=bool(publication.get('stock_tracking'))
        if base_tracked:
            account=indexed.get(stock_key(row['id']),{});available=int(account.get('on_hand',0))-int(account.get('reserved',0))
            item['availability']={'tracked':True,'status':_stock_status(available,int(publication.get('low_stock_threshold',0)))}
        else:item['availability']={'tracked':False,'status':'not_tracked'}
        variants={v.get('id'):v for v in publication.get('variants',[]) if v.get('status','active')=='active'}
        for published_variant in item.get('variants',[]):
            source=variants.get(published_variant.get('id'),{});tracked=bool(source.get('stock_tracking'))
            if tracked:
                account=indexed.get(stock_key(row['id'],published_variant.get('id')),{})
                available=int(account.get('on_hand',0))-int(account.get('reserved',0))
                published_variant['availability']={'tracked':True,'status':_stock_status(available,int(source.get('low_stock_threshold',0)))}
            else:published_variant['availability']={'tracked':False,'status':'not_tracked'}
        if not base_tracked:
            variant_statuses=[v['availability']['status'] for v in item.get('variants',[]) if v.get('availability',{}).get('tracked')]
            if variant_statuses:
                status='in_stock' if 'in_stock' in variant_statuses else 'low_stock' if 'low_stock' in variant_statuses else 'out_of_stock'
                item['availability']={'tracked':True,'status':status}
        output.append(item)
    return output

@router.get('/public/content/{kind}',response_model=list[Result])
async def public_list(kind:str,q:str='',category:str='',brand:str='',category_id:str='',limit:int=Query(100,ge=1,le=200)):
    if kind=='products':
        cfg=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'storefront_enabled':1})
        if cfg and not cfg['storefront_enabled']:return []
    if kind=='articles':
        from knowledge_store import public_articles
        return await public_articles(q,category,limit)
    query={'publication':{'$type':'object'}}
    if category:query['publication.category']=category
    if kind=='products' and category_id:
        from shop_category_tree import descendants_of
        descendant_ids=await descendants_of(category_id)
        if not descendant_ids:return []
        query['publication.category_ids']={'$in':descendant_ids}
    elif category_id:
        query['publication.category_id']=category_id
    if brand:query['publication.brand']={'$regex':'^'+re.escape(brand)+'$','$options':'i'}
    if q:
        match={'$regex':re.escape(q[:100]),'$options':'i'}
        query['$or']=[{f'publication.{field}.{lang}':match} for field in ('title','description','body') for lang in ('en','el')]
    rows=await collection(kind).find(query,{'_id':0,'id':1,'publication':1}).sort('publication.order',1).limit(limit).to_list(limit)
    return await public_product_entries(rows) if kind=='products' else [public_entry(r) for r in rows]

@router.get('/public/content/{kind}/{slug}',response_model=Result)
async def public_detail(kind:str,slug:str):
    if kind=='products':
        cfg=await db.shop_settings.find_one({'id':'shop'},{'_id':0,'storefront_enabled':1})
        if cfg and not cfg['storefront_enabled']:fail(404,'NOT_FOUND','Product not found.')
    if kind=='articles':
        from knowledge_store import public_article
        result=await public_article(slug)
        if not result:fail(404,'NOT_FOUND','Content not found.')
        return result
    row=await collection(kind).find_one({'publication.slug':slug},{'_id':0,'id':1,'publication':1})
    if not row:fail(404,'NOT_FOUND','Content not found.')
    return (await public_product_entries([row]))[0] if kind=='products' else public_entry(row)

@router.get('/cms/entries/{kind}',response_model=list[Result])
async def entries(kind:str,user=Depends(current_user)):
    await require(user,'cms.write')
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Manage catalogue records in Shop; CMS manages presentation only.')
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Manage articles in the single Knowledge Base.')
    return await collection(kind).find({},{'_id':0}).sort('updated_at',-1).to_list(300)

@router.post('/cms/entries/{kind}',response_model=Result)
async def create(kind:str,body:Entry,user=Depends(current_user)):
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Create catalogue records in the Shop module.')
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the Knowledge Base editor and approval workflow.')
    await require(user,'cms.write');data=body.model_dump(exclude={'revision'});data['kind']=kind;validate_entry(data)
    if kind=='events':data['registration_url']='/events/'+data['slug']+'/register'
    if kind=='blog_posts':data['category']='';await validate_blog_category(data)
    row=document(**data,workflow='draft',publication=None,revision=1,created_by=user['id'])
    # Sparse SKU index in old products cannot accept multiple empty values.
    if kind=='products' and not row['sku']:row['sku']='RTEQ-'+row['id'][:8].upper()
    await collection(kind).insert_one(row.copy())
    if kind=='events':
        from event_automations import get_config
        await get_config(row['id'])
    await audit(user,'cms.draft_created',kind,row['id']);return row

@router.put('/cms/entries/{kind}/{entry_id}',response_model=Result)
async def save(kind:str,entry_id:str,body:Entry,user=Depends(current_user)):
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Edit catalogue records in the Shop module.')
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the Knowledge Base editor and approval workflow.')
    await require(user,'cms.write');data=body.model_dump(exclude={'revision'});data['kind']=kind;validate_entry(data)
    if kind=='events':data['registration_url']='/events/'+data['slug']+'/register'
    if kind=='blog_posts':data['category']='';await validate_blog_category(data)
    old=await collection(kind).find_one({'id':entry_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Content not found.')
    if kind=='products' and not data['sku']:data['sku']=old.get('sku') or 'RTEQ-'+entry_id[:8].upper()
    result=await collection(kind).update_one({'id':entry_id,'revision':body.revision},{'$set':{**data,'workflow':'draft','updated_at':now(),'updated_by':user['id']},'$inc':{'revision':1}})
    if not result.matched_count:fail(409,'VERSION_CONFLICT','Another editor changed this draft. Reload before saving.')
    await db.cms_revisions.insert_one(document(entity_kind=kind,entity_id=entry_id,snapshot=old,actor_id=user['id']))
    await audit(user,'cms.draft_saved',kind,entry_id)
    return await collection(kind).find_one({'id':entry_id},{'_id':0})

class Review(Input):
    action:Literal['submit','publish','request_changes','withdraw','archive']
    revision:int
    reason:str=Field(min_length=3,max_length=2000)

@router.post('/cms/entries/{kind}/{entry_id}/review',response_model=Result)
async def review(kind:str,entry_id:str,body:Review,user=Depends(current_user)):
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Publish catalogue records through Shop permissions.')
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the Knowledge Base approval workflow.')
    await require(user,'cms.write')
    old=await collection(kind).find_one({'id':entry_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Content not found.')
    if body.revision!=old['revision']:fail(409,'VERSION_CONFLICT','The draft has changed.')
    update={'updated_at':now(),'review_note':body.reason}
    if body.action=='submit':
        validate_entry(old,True)
        if kind=='blog_posts':await validate_blog_category(old)
        update['workflow']='in_review'
    else:
        await require(user,'cms.publish')
        if body.action=='publish':
            if old['workflow']!='in_review':fail(409,'REVIEW_REQUIRED','Submit the draft for review before publishing.')
            validate_entry(old,True)
            if kind=='events' and old.get('event_status','scheduled')=='scheduled':
                from event_rescheduling import ensure_published_capacity
                await ensure_published_capacity(entry_id,old.get('event_sessions',[]))
            if kind=='blog_posts':await validate_blog_category(old,True)
            snapshot={k:old.get(k) for k in EDITABLE};snapshot.update(kind=kind,published_at=now())
            update.update(publication=snapshot,workflow='published',reviewed_by=user['id'],published_at=now())
        elif body.action=='request_changes':update['workflow']='changes_requested'
        else:update.update(workflow='archived' if body.action=='archive' else 'draft',publication=None)
    if kind=='events' and old.get('publication') and body.action in ('publish','withdraw','archive'):
        # Persist retry state *in the same write* as the publication change.
        # Staff follow-up is never silently lost if reconciliation later fails.
        update['reconciliation_pending']={
            'revision':body.revision+1,'old_status':old['publication'].get('event_status','scheduled'),
            'action':body.action,'created_at':now()}
    result=await collection(kind).update_one({'id':entry_id,'revision':body.revision},{'$set':update,'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','The draft has changed.')
    # Slug redirects refer only to actual formerly published URLs, not draft slugs.
    oldpub=old.get('publication')
    if body.action=='publish' and oldpub and oldpub['slug']!=old['slug']:
        for prefix in ('','/el'):
            path=prefix+PREFIX[kind]+oldpub['slug'];destination=prefix+PREFIX[kind]+old['slug']
            await db.redirects.update_one({'old_path':path},{'$set':{'destination':destination,'status':301,'active':True,'created_source':'slug_change','updated_at':now()}},upsert=True)
    await db.cms_revisions.insert_one(document(entity_kind=kind,entity_id=entry_id,snapshot=old,actor_id=user['id']))
    await audit(user,'cms.'+body.action,kind,entry_id,after={'revision':body.revision,'reason':body.reason})
    if kind=='events' and oldpub and body.action in ('publish','withdraw','archive'):
        from event_rescheduling import reconcile_pending_event
        # Try immediately; on failure the revision-bound pending marker is
        # retained for the recovery worker rather than logging and losing work.
        try:
            await reconcile_pending_event(entry_id)
        except Exception as exc:
            import logging
            logging.error('event_schedule_reconciliation_deferred event_id=%s error_type=%s',entry_id,type(exc).__name__)
    return await collection(kind).find_one({'id':entry_id},{'_id':0})

@router.get('/cms/entries/{kind}/{entry_id}/history',response_model=list[Result])
async def history(kind:str,entry_id:str,user=Depends(current_user)):
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Catalogue history is managed in Shop.')
    await require(user,'cms.write');collection(kind)
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Article history belongs to the Knowledge Base.')
    return await db.cms_revisions.find({'entity_kind':kind,'entity_id':entry_id},{'_id':0}).sort('created_at',-1).limit(30).to_list(30)

class Restore(Input):
    revision_id:str
    current_revision:int

@router.post('/cms/entries/{kind}/{entry_id}/restore',response_model=Result)
async def restore(kind:str,entry_id:str,body:Restore,user=Depends(current_user)):
    if kind in ('products','brands'):fail(410,'SHOP_AUTHORITY_REQUIRED','Catalogue revisions are managed in Shop.')
    if kind=='articles':fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the Knowledge Base editor.')
    await require(user,'cms.write');old=await db.cms_revisions.find_one({'id':body.revision_id,'entity_kind':kind,'entity_id':entry_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Revision not found.')
    payload={k:old['snapshot'].get(k) for k in EDITABLE};payload['revision']=body.current_revision
    return await save(kind,entry_id,Entry(**payload),user)

@router.get('/cms/site',response_model=Result)
async def site_draft(user=Depends(current_user)):
    await require(user,'cms.write')
    draft=await db.site_drafts.find_one({'id':'site'},{'_id':0})
    if draft:return draft
    current=await db.settings.find_one({'id':'site'},{'_id':0})
    return {'id':'site','revision':current['version'],'workflow':'published','data':current}

class SiteDraft(Input):
    revision:int
    data:dict

SERVICE_CATEGORY_IDS_RESERVED={'ecu-file-service','remote-technician-support','tools-software'}
SERVICE_CATEGORY_ICONS={'car','ship','truck','wrench'}
KNOWN_SERVICE_CATEGORY_IDS={'cars','marine','motorcycles','trucks','agricultural'}

def validate_service_categories(categories,publishing=False):
    if not isinstance(categories,list) or len(categories)>50:
        fail(422,'INVALID_SERVICE_CATEGORIES','Add no more than 50 service categories.')
    seen=set()
    for category in categories:
        if not isinstance(category,dict) or set(category)-{'id','name','title','summary','details','image','icon','enabled'}:
            fail(422,'INVALID_SERVICE_CATEGORY','Each service category must use supported fields.')
        category_id=category.get('id','')
        if not isinstance(category_id,str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}',category_id) or category_id in seen or category_id in SERVICE_CATEGORY_IDS_RESERVED:
            fail(422,'INVALID_SERVICE_CATEGORY_ID','Use a unique category ID made of lowercase letters, numbers and hyphens.')
        seen.add(category_id)
        if 'enabled' in category and not isinstance(category['enabled'],bool):
            fail(422,'INVALID_SERVICE_CATEGORY','Category visibility must be true or false.')
        name_field='name' if 'name' in category else 'title'
        validate_localized(category,(name_field,'summary'),False)
        image=category.get('image','')
        if not isinstance(image,str):fail(422,'INVALID_IMAGE','Use a site image path or HTTPS image URL.')
        safe_url(image)
        icon=category.get('icon','')
        if icon and (not isinstance(icon,str) or icon not in SERVICE_CATEGORY_ICONS):fail(422,'INVALID_SERVICE_CATEGORY_ICON','Choose a supported category icon.')
        details=category.get('details',[])
        if not isinstance(details,list) or len(details)>12:fail(422,'INVALID_SERVICE_CATEGORY_DETAILS','Each category can contain up to 12 support points.')
        for detail in details:validate_localized({'detail':detail},('detail',),False)
        if publishing and category.get('enabled',True):
            name=category.get(name_field,{})
            if any(not name.get(language,'').strip() for language in ('en','el')):
                fail(422,'SERVICE_CATEGORY_TRANSLATIONS_REQUIRED','Visible service categories need English and Greek names.')
            if category_id not in KNOWN_SERVICE_CATEGORY_IDS:
                summary=category.get('summary',{})
                if any(not summary.get(language,'').strip() for language in ('en','el')) or not details:
                    fail(422,'SERVICE_CATEGORY_CONTENT_REQUIRED','New visible categories need English and Greek summaries and at least one support point.')
                for detail in details:
                    if any(not detail.get(language,'').strip() for language in ('en','el')):
                        fail(422,'SERVICE_CATEGORY_TRANSLATIONS_REQUIRED','Complete every support point in English and Greek before publishing.')
            elif category.get('summary') and any(not category['summary'].get(language,'').strip() for language in ('en','el')):
                fail(422,'SERVICE_CATEGORY_TRANSLATIONS_REQUIRED','Complete the category summary in English and Greek before publishing.')
            for detail in details:
                if any(not detail.get(language,'').strip() for language in ('en','el')):
                    fail(422,'SERVICE_CATEGORY_TRANSLATIONS_REQUIRED','Complete every support point in English and Greek before publishing.')

def validate_site(data,publishing=False):
    allowed={'id','version','brand','content','labels','public_nav','admin_nav','portal_nav','categories','public_services','composition','updated_at'}
    if set(data)-allowed:fail(422,'INVALID_FIELDS','Unsupported site settings.')
    validate_text_tree(data)
    def validate_links(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key=='path':safe_url(item,True)
                elif key=='link':safe_url(item)
                elif key in ('image','logo','hero_image','og_image','url'):safe_url(item)
                else:validate_links(item)
        elif isinstance(value,list):
            for item in value:validate_links(item)
    validate_links(data.get('composition',{}))
    validate_theme(data.get('composition',{}).get('theme'))
    layout=data.get('composition',{}).get('services_layout')
    if layout is not None and (not isinstance(layout,list) or len(layout)!=2 or any(not isinstance(item,str) for item in layout) or set(layout)!={'capabilities','categories'}):
        fail(422,'INVALID_SERVICES_LAYOUT','The Services page requires exactly two unique section identifiers.')
    if not re.fullmatch(r'#[a-fA-F0-9]{6}',data.get('brand',{}).get('accent','')):fail(422,'INVALID_COLOR','Invalid accent color.')
    for key in ('logo','hero_image'):safe_url(data['brand'].get(key,''))
    nav=data.get('public_nav',[])
    if len({n.get('id') for n in nav})!=len(nav):fail(422,'INVALID_NAVIGATION','Menu IDs must be unique.')
    for item in nav:
        safe_url(item.get('path',''),True)
        if not item.get('path') or item.get('permission'):fail(422,'INVALID_NAVIGATION','Public navigation cannot assign permissions.')
    validate_service_categories(data.get('categories',[]),publishing)
    sections=data.get('composition',{}).get('sections',[])
    if len({s.get('id') for s in sections})!=len(sections):fail(422,'INVALID_SECTION','Section IDs must be unique.')
    for s in sections:
        if s.get('kind') not in ('hero','featured','solutions','ecosystem','training','insights','brands','text'):fail(422,'INVALID_SECTION','Unsupported section type.')
        safe_url(s.get('image',''));safe_url(s.get('link',''),True)
    for social in data.get('composition',{}).get('footer',{}).get('socials',[]):safe_url(social.get('url',''))
    static_pages=data.get('composition',{}).get('static_pages',{})
    if not isinstance(static_pages,dict) or len(static_pages)>100:
        fail(422,'INVALID_STATIC_PAGES','Website pages must be a page map with at most 100 entries.')
    for page in static_pages.values():
        if not isinstance(page,dict):fail(422,'INVALID_STATIC_PAGE','Each website page must be an object.')
        validate_localized(page,('title','description'),False)
        validate_localized(page,('hero_image_alt',),False)
        if 'hero_image' in page:safe_url(page.get('hero_image',''))
        validate_page_sections(page.get('sections',[]),False)
        methods=page.get('contact_methods',[])
        if not isinstance(methods,list) or len(methods)>50:
            fail(422,'INVALID_CONTACT_METHODS','A page can contain at most 50 contact methods.')
        for method in methods:
            if not isinstance(method,dict) or method.get('kind') not in ('phone','email','address','link','other'):
                fail(422,'INVALID_CONTACT_METHOD','Choose a supported contact method type.')
            validate_localized(method,('label','value','details'),False)
            safe_url(method.get('url',''))
    module_pages=data.get('composition',{}).get('module_pages',{})
    if not isinstance(module_pages,dict) or set(module_pages)-{'events','training','partner_centres'}:
        fail(422,'INVALID_MODULE_PAGES','Standalone module pages must use the events, training or partner centres key.')
    for page in module_pages.values():
        if not isinstance(page,dict) or set(page)-{'title','description','hero_image','hero_image_alt','sections'}:
            fail(422,'INVALID_MODULE_PAGE','Each standalone module page must contain only title, description and sections.')
        validate_localized(page,('title','description'),False)
        validate_localized(page,('hero_image_alt',),False)
        if 'hero_image' in page:safe_url(page.get('hero_image',''))
        validate_page_sections(page.get('sections',[]),False)

@router.put('/cms/site',response_model=Result)
async def save_site(body:SiteDraft,user=Depends(current_user)):
    await require(user,'cms.write');validate_site(body.data)
    live=await db.settings.find_one({'id':'site'},{'_id':0})
    for nav in ('admin_nav','portal_nav'):
        original={n['id']:n for n in live[nav]}
        if set(n['id'] for n in body.data[nav])!=set(original):fail(422,'INVALID_NAVIGATION','Protected navigation destinations must be retained.')
        for n in body.data[nav]:
            if n.get('path')!=original[n['id']]['path'] or n.get('permission')!=original[n['id']].get('permission'):fail(422,'INVALID_NAVIGATION','Editorial settings cannot change protected paths or permissions.')
    existing=await db.site_drafts.find_one({'id':'site'},{'_id':0})
    if (existing and existing['revision']!=body.revision) or (not existing and live['version']!=body.revision):fail(409,'VERSION_CONFLICT','Site settings changed. Reload before saving.')
    record={'id':'site','revision':body.revision+1,'workflow':'draft','data':body.data,'updated_at':now(),'updated_by':user['id']}
    if existing:
        result=await db.site_drafts.replace_one({'id':'site','revision':body.revision},record)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Site settings changed.')
    else:await db.site_drafts.insert_one(record.copy())
    await audit(user,'cms.site_draft_saved','site','site');return record

@router.post('/cms/site/review',response_model=Result)
async def review_site(body:Review,user=Depends(current_user)):
    await require(user,'cms.write');draft=await db.site_drafts.find_one({'id':'site','revision':body.revision},{'_id':0})
    if not draft:fail(409,'VERSION_CONFLICT','Save or reload the site draft first.')
    if body.action=='submit':
        await db.site_drafts.update_one({'id':'site','revision':body.revision},{'$set':{'workflow':'in_review'}})
    elif body.action=='publish':
        await require(user,'cms.publish')
        if draft['workflow']!='in_review':fail(409,'REVIEW_REQUIRED','Submit the site draft for review first.')
        validate_site(draft['data'],publishing=True)
        live=await db.settings.find_one({'id':'site'},{'_id':0})
        await db.site_history.insert_one(document(snapshot=live,reviewed_by=user['id'],reason=body.reason))
        data={**draft['data'],'id':'site','version':max(live['version']+1,draft['revision']+1),'updated_at':now()}
        result=await db.settings.replace_one({'id':'site','version':live['version']},data)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Another publication changed the site.')
        await db.site_drafts.delete_one({'id':'site','revision':body.revision})
    elif body.action=='request_changes':
        await require(user,'cms.publish');await db.site_drafts.update_one({'id':'site','revision':body.revision},{'$set':{'workflow':'changes_requested','review_note':body.reason}})
    else:fail(422,'INVALID_ACTION','This action is unavailable for the site.')
    await audit(user,'cms.site_'+body.action,'site','site',after={'reason':body.reason})
    return await site_draft(user)

@router.get('/cms/media/storage-status',response_model=Result)
async def media_storage_status(user=Depends(current_user)):
    await require(user,'cms.write')
    from media_storage import storage_readiness
    from storage import scanner_configured
    result=await asyncio.to_thread(storage_readiness)
    return {**result,'attachment_scanner_ready':await asyncio.to_thread(scanner_configured)}

@router.get('/cms/media',response_model=list[Result])
async def media_list(user=Depends(current_user)):
    await require(user,'cms.write');return await db.media_assets.find({'archived':False},{'_id':0,'storage_path':0}).sort('created_at',-1).to_list(300)

@router.post('/cms/media',response_model=Result)
async def upload_media(file:UploadFile=File(...),user=Depends(current_user)):
    await require(user,'cms.write');await rate_limit('cms-upload:'+user['id'],15,300)
    from media_image import sanitize_public_image,InvalidMediaImage,MAX_UPLOAD_BYTES
    raw=await file.read(MAX_UPLOAD_BYTES+1)
    try:
        clean,width,height=await asyncio.to_thread(sanitize_public_image,raw)
    except InvalidMediaImage:
        fail(422,'INVALID_IMAGE','Upload a static JPEG, PNG or WebP under 10 MB and 30 megapixels.')
    from media_storage import put_media_object, MediaStorageUnavailable
    row=document(name=(file.filename or 'image')[:180],alt={'en':'','el':''},size=len(clean),width=width,height=height,archived=False,created_by=user['id'])
    try:
        stored=await asyncio.to_thread(put_media_object,'cms',row['id'],clean)
    except MediaStorageUnavailable:
        fail(503,'STORAGE_UNAVAILABLE','Media storage is temporarily unavailable. Contact your administrator.')
    row['storage_path']=stored['path'];row['sha256']=stored['sha256'];row['url']='/api/v1/media/'+row['id']
    await db.media_assets.insert_one(row.copy());await audit(user,'cms.media_uploaded','media',row['id'])
    return {k:v for k,v in row.items() if k!='storage_path'}

@router.get('/media/{media_id}')
async def media_get(media_id:str,request:Request):
    from media_storage import get_media_object
    import hashlib
    row=await db.media_assets.find_one({'id':media_id,'archived':False},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Image not found.')
    try:data=await asyncio.to_thread(get_media_object,row['storage_path'])
    except Exception:fail(503,'STORAGE_UNAVAILABLE','Image unavailable.')
    # Old assets have no SHA field, so verify their actual bytes on read as
    # well. Never send a 304 for missing/corrupted storage content.
    digest=hashlib.sha256(data).hexdigest()
    if (row.get('sha256') and row['sha256']!=digest) or (
        row.get('size') is not None and len(data)!=row['size']):
        fail(503,'INTEGRITY_FAILED','Image integrity check failed.')
    etag='"'+digest+'"'
    headers={'Cache-Control':'public, max-age=3600','ETag':etag,'X-Content-Type-Options':'nosniff'}
    tokens=[value.strip() for value in request.headers.get('if-none-match','').split(',')]
    if etag in tokens:
        return Response(status_code=304,headers=headers)
    return Response(data,media_type='image/webp',headers=headers)

class MediaEdit(Input):
    name:str=Field(min_length=1,max_length=180)
    alt:dict
    archived:bool=False

@router.put('/cms/media/{media_id}',response_model=Result)
async def media_edit(media_id:str,body:MediaEdit,user=Depends(current_user)):
    await require(user,'cms.write');validate_localized(body.model_dump(),('alt',))
    r=await db.media_assets.update_one({'id':media_id},{'$set':body.model_dump()})
    if not r.matched_count:fail(404,'NOT_FOUND','Image not found.')
    await audit(user,'cms.media_updated','media',media_id);return {'ok':True}

class Newsletter(Input):
    email:EmailStr
    consent:bool
    language:Literal['en','el']='en'

@router.post('/public/newsletter',response_model=Result)
async def newsletter(body:Newsletter):
    if not body.consent:fail(422,'CONSENT_REQUIRED','Explicit marketing consent is required.')
    await rate_limit('newsletter:'+body.email.lower(),3,300)
    await db.newsletter_subscriptions.update_one({'email':body.email.lower()},{'$set':{'consent':True,'language':body.language,'source':'public_footer','purpose':'marketing','sender_org_id':'rteq','updated_at':now()},'$setOnInsert':{'id':document()['id'],'created_at':now()}},upsert=True)
    return {'ok':True,'delivery_enabled':False}
