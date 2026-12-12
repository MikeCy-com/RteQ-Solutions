"""Unified knowledge service. Website visibility never gates permission-filtered AI retrieval."""
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter,Depends,Query
from pydantic import Field,field_validator,BaseModel
from pymongo.errors import DuplicateKeyError
from rank_bm25 import BM25Okapi
from core import db,Input,Result,document,now,fail,require,audit,permissions,customer_record
from auth import current_user
from ai_text import redact,terms
from ai_events import emit
from knowledge_store import content_hash,approved_view,snapshot,normalized_article,validate_website

router=APIRouter(prefix='/ai/knowledge')
approval_hash=content_hash

def scope_filter(user,cid=None,approved=False):
    prefix='approved_snapshot.' if approved else ''
    scopes=[{prefix+'visibility':'customer'}]
    if 'ai.knowledge.internal' in permissions(user):scopes.append({prefix+'visibility':'internal'})
    if cid:scopes.append({prefix+'visibility':'customer_specific',prefix+'customer_id':cid})
    return {'$or':scopes}

async def authorize_scope(user,cid,visibility):
    if visibility=='internal':await require(user,'ai.knowledge.internal')
    if visibility=='customer_specific':
        if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer for customer-specific knowledge.')
        await customer_record(user,cid,'customer.read')

class Translation(Input):
    title:str=Field(default='',max_length=200)
    content:str=Field(default='',max_length=20000)
    description:str=Field(default='',max_length=1000)
    alt:str=Field(default='',max_length=300)
    seo_title:str=Field(default='',max_length=200)
    seo_description:str=Field(default='',max_length=500)

class Article(Input):
    title:str=Field(min_length=3,max_length=200)
    category:str=Field(min_length=2,max_length=100)
    content:str=Field(min_length=10,max_length=20000)
    tags:list[str]=Field(default_factory=list,max_length=20)
    language:Literal['en','el']='en'
    visibility:Literal['customer','internal','customer_specific']='customer'
    customer_id:str|None=None
    revision:int=Field(default=1,ge=1)
    translations:dict[str,Translation]=Field(default_factory=dict)
    slug:str=Field(default='',max_length=100,pattern=r'^(?:[a-z0-9][a-z0-9-]*)?$')
    description:str=Field(default='',max_length=1000)
    image:str=Field(default='',max_length=1000)
    alt:str=Field(default='',max_length=300)
    seo_title:str=Field(default='',max_length=200)
    seo_description:str=Field(default='',max_length=500)
    noindex:bool=False
    source_url:str=Field(default='',max_length=1000)
    order:int=Field(default=0,ge=0,le=10000)
    @field_validator('translations')
    @classmethod
    def languages(cls,v):
        if set(v)-{'en','el'}:raise ValueError('Only English and Greek translations are supported.')
        return v
    @field_validator('image','source_url')
    @classmethod
    def urls(cls,v):
        if not v:return v
        p=urlsplit(v)
        if '\\' in v or p.username or p.password or redact(v)!=v:raise ValueError('Do not put credentials in content URLs.')
        if v.startswith('/') and not v.startswith('//'):return v
        if p.scheme=='https' and p.hostname:return v
        raise ValueError('Use a site-relative image path or an HTTPS URL.')

def manager_view(row):
    live=approved_view(row)
    return {**row,'ai_ready':bool(live),'website_visible':bool(live and row.get('website_visible') and live['visibility']=='customer'),
        'public_eligible':bool(live and live['visibility']=='customer' and not live.get('customer_id')),
        'has_draft_changes':bool(live and row.get('status')!='published'),'approved_title':live['title'] if live else None}

@router.get('',response_model=list[Result])
async def list_articles(customer_id:str|None=None,user=Depends(current_user),review_due:bool=False):
    await require(user,'knowledge.write')
    if customer_id:await customer_record(user,customer_id,'customer.read')
    query=scope_filter(user,customer_id)
    if review_due:
        from datetime import datetime, timezone, timedelta
        cutoff=(datetime.now(timezone.utc)-timedelta(days=180)).isoformat()
        query={'$and':[query,{'ai_approval.state':'approved','website_visible':True,
            'approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None,
            '$or':[{'ai_approval.approved_at':{'$lt':cutoff}},{'ai_approval.approved_at':None}]}]}
    rows=await db.knowledge_articles.find(query,{'_id':0}).sort('updated_at',-1).to_list(200)
    return [manager_view(r) for r in rows]

async def list_readable(user,customer_id=None):
    await require(user,'ai.use')
    cid=customer_id or next(iter(user.get('customer_ids',[])),None)
    if cid:await customer_record(user,cid,'customer.read')
    rows=await db.knowledge_articles.find({'$and':[{'ai_approval.state':'approved'},scope_filter(user,cid,approved=True)]},{'_id':0}).sort('updated_at',-1).to_list(200)
    return [{**a,'body':a['content'],'status':'published','ai_ready':True,'revision':r.get('revision',1)} for r in rows if (a:=approved_view(r))]

@router.post('',response_model=Result)
async def create_article(body:Article,user=Depends(current_user)):
    await require(user,'knowledge.write');await authorize_scope(user,body.customer_id,body.visibility)
    row=document();data=normalized_article(body.model_dump(exclude={'revision'}),row['id'])
    row.update(**data,body=body.content,status='draft',revision=1,created_by=user['id'],ai_approval=None,approved_snapshot=None,website_visible=False,knowledge_schema_version=2)
    await db.knowledge_articles.insert_one(row.copy());await audit(user,'knowledge.draft_created','knowledge_article',row['id']);return manager_view(row)

@router.put('/{id}',response_model=Result)
async def edit_article(id:str,body:Article,user=Depends(current_user)):
    await require(user,'knowledge.write')
    old=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,old.get('customer_id'),old.get('visibility','customer'))
    await authorize_scope(user,body.customer_id,body.visibility)
    values=normalized_article(body.model_dump(exclude={'revision'}),id)
    update={**values,'body':body.content,'status':'draft','updated_at':now()}
    if old.get('resolution_origin'):update['resolution_editor']=user['id']
    live=approved_view(old)
    # Narrowing/changing scope takes effect immediately, never after a later review.
    if live and (live['visibility']!=values['visibility'] or live.get('customer_id')!=values.get('customer_id')):
        update.update(ai_approval=None,approved_snapshot=None,website_visible=False)
    r=await db.knowledge_articles.update_one({'id':id,'revision':body.revision},{'$set':update,'$inc':{'revision':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Article changed. Reload the current version.')
    await db.knowledge_revisions.insert_one(document(article_id=id,snapshot=old,actor_id=user['id'],action='draft_edit'))
    await emit('knowledge.updated',old.get('customer_id'),id);await audit(user,'knowledge.draft_updated','knowledge_article',id)
    return manager_view(await db.knowledge_articles.find_one({'id':id},{'_id':0}))

class Approval(Input):
    revision:int
    reviewed_and_redacted:bool
    reason:str=Field(min_length=5,max_length=500)
    action:Literal['approve','withdraw']='approve'

async def index_article(row):
    await db.ai_knowledge_chunks.delete_many({'article_id':row['id']})
    live=approved_view(row)
    if not live:return
    translations=live.get('translations') or {live['language']:{'title':live['title'],'content':live['content']}}
    chunks=[]
    for language,text in translations.items():
        if not text.get('content'):continue
        content=redact(text['content']);title=redact(text.get('title') or live['title'])
        for i,start in enumerate(range(0,len(content),1000)):
            part=content[max(0,start-100):start+1100]
            chunks.append(document(article_id=row['id'],content_hash=content_hash(live),visibility=live['visibility'],customer_id=live.get('customer_id'),
                title=title,text=part,category=live['category'],language=language,terms=list(set(terms(title+' '+live['category']+' '+' '.join(live['tags'])+' '+part))),chunk_number=i))
    if chunks:await db.ai_knowledge_chunks.insert_many([x.copy() for x in chunks])

@router.post('/{id}/approval',response_model=Result)
async def approve_article(id:str,body:Approval,user=Depends(current_user)):
    await require(user,'ai.knowledge.approve')
    row=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,row.get('customer_id'),row.get('visibility','customer'))
    oldlive=approved_view(row)
    update={'updated_at':now()}
    if body.action=='approve':
        if not body.reviewed_and_redacted:fail(422,'REVIEW_REQUIRED','Confirm accuracy, access scope and removal of sensitive data before approval.')
        texts=[row.get('title',''),row.get('content','')]+[v for tr in (row.get('translations') or {}).values() for k,v in tr.items() if k in ('title','content','description')]
        if any(redact(text)!=text for text in texts):fail(422,'SENSITIVE_CONTENT_DETECTED','Remove credential-like or sensitive identifiers before approving this article.')
        if row.get('resolution_origin'):
            from assistant_policy import restricted_guidance
            if user['id'] in (row.get('created_by'),row.get('resolution_editor')):
                fail(403,'SECOND_REVIEWER','A different reviewer must approve this resolution.')
            texts.extend(row.get(k,'') for k in ('category','description','alt','seo_title','seo_description','slug','source_url','image'))
            texts.extend(row.get('tags') or [])
            texts.extend(v for tr in (row.get('translations') or {}).values() for v in tr.values() if isinstance(v,str))
            if any(restricted_guidance(text) or redact(text)!=text for text in texts if text):
                fail(422,'SPECIALIST_REQUIRED','Remove private identifiers, external links and technical procedures before approval.')
        approved=snapshot(row)
        if row.get('website_visible'):validate_website(approved)
        update.update(approved_snapshot=approved,ai_approval={'state':'approved','content_hash':content_hash(approved),'approved_by':user['id'],'approved_at':now(),'reason':body.reason},approved_by=user['id'],status='published')
    else:update.update(ai_approval=None,approved_snapshot=None,status='draft',website_visible=False)
    try:r=await db.knowledge_articles.update_one({'id':id,'revision':body.revision},{'$set':update,'$inc':{'revision':1}})
    except DuplicateKeyError:fail(409,'SLUG_UNAVAILABLE','Choose a different website URL for this article.')
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Article changed. Review the current version before approval.')
    updated=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if oldlive and row.get('website_visible') and body.action=='approve' and oldlive.get('slug')!=row.get('slug'):
        for prefix in ('','/el'):
            await db.redirects.update_one({'old_path':prefix+'/knowledge/'+oldlive['slug']},{'$set':{'destination':prefix+'/knowledge/'+row['slug'],'status':301,'active':True,'created_source':'knowledge_slug_change','updated_at':now()}},upsert=True)
    await db.knowledge_revisions.insert_one(document(article_id=id,snapshot=row,actor_id=user['id'],action=body.action))
    await emit('knowledge.approved' if body.action=='approve' else 'knowledge.withdrawn',row.get('customer_id'),id)
    await audit(user,'knowledge.'+body.action,'knowledge_article',id,after={'revision':body.revision,'reason':body.reason})
    return manager_view(updated)

class WebsiteVisibility(Input):
    visible:bool
    revision:int
    reason:str=Field(min_length=5,max_length=500)

@router.put('/{id}/website',response_model=Result)
async def website_visibility(id:str,body:WebsiteVisibility,user=Depends(current_user)):
    await require(user,'knowledge.write');await require(user,'cms.publish')
    row=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,row.get('customer_id'),row.get('visibility','customer'))
    live=approved_view(row)
    if body.visible:
        if not live:fail(409,'KNOWLEDGE_APPROVAL_REQUIRED','Approve an article version before showing it on the website.')
        validate_website(live)
    try:r=await db.knowledge_articles.update_one({'id':id,'revision':body.revision},{'$set':{'website_visible':body.visible,'updated_at':now()},'$inc':{'revision':1}})
    except DuplicateKeyError:fail(409,'SLUG_UNAVAILABLE','Another public article uses this URL. Edit and approve a different slug first.')
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Article changed. Reload before changing website visibility.')
    await audit(user,'knowledge.website_visibility_changed','knowledge_article',id,after={'visible':body.visible,'reason':body.reason})
    await emit('knowledge.website_visibility_changed',row.get('customer_id'),id)
    return manager_view(await db.knowledge_articles.find_one({'id':id},{'_id':0}))

async def resolutions_enabled():
    return bool(await db.ai_settings.find_one({'id':'gateway','use_approved_resolutions':True},{'_id':1}))


async def retrieve(user,question,cid=None,limit=4):
    await require(user,'ai.use')
    if cid:await customer_record(user,cid,'customer.read')
    query_terms=list(set(terms(question,True)))
    if not query_terms:return []
    rows=await db.ai_knowledge_chunks.find({'$and':[scope_filter(user,cid),{'terms':{'$in':query_terms}}]},{'_id':0}).limit(60).to_list(60)
    if not rows:return []
    scores=BM25Okapi([terms(r['title']+' '+r['text']) for r in rows]).get_scores(query_terms)
    ranked=sorted(zip(rows,scores),key=lambda pair:float(pair[1])+len(set(query_terms)&set(pair[0]['terms'])),reverse=True)
    result=[];seen=set();allow_resolutions=None
    for chunk,score in ranked:
        if chunk['article_id'] in seen:continue
        row=await db.knowledge_articles.find_one({'$and':[{'id':chunk['article_id'],'ai_approval.state':'approved'},scope_filter(user,cid,approved=True)]},{'_id':0})
        article=approved_view(row)
        if not article or content_hash(article)!=chunk['content_hash']:continue
        if row.get('resolution_origin'):
            if allow_resolutions is None:
                allow_resolutions=await resolutions_enabled()
            if not allow_resolutions:continue
        result.append({'id':'kb:'+article['id'],'kind':'knowledge','title':chunk['title'],'text':chunk['text'],'content_hash':chunk['content_hash'],
            'article_id':article['id'],'language':chunk['language'],'category':article['category'],'score':round(float(score),3)})
        seen.add(article['id'])
        if len(result)>=limit:break
    return result

async def retrieve_public(question,limit=4):
    """Retrieve only approved, shared customer knowledge for anonymous visitors."""
    query_terms=list(set(terms(question,True)))
    if not query_terms:return []
    eligible=await db.knowledge_articles.find({'ai_approval.state':'approved','website_visible':True,
        'approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None},{'_id':0,'id':1}).limit(500).to_list(500)
    article_ids=[article['id'] for article in eligible]
    if not article_ids:return []
    public_scope={'visibility':'customer','customer_id':None}
    rows=await db.ai_knowledge_chunks.find({'$and':[public_scope,{'article_id':{'$in':article_ids}},{'terms':{'$in':query_terms}}]},{'_id':0}).limit(60).to_list(60)
    if not rows:return []
    scores=BM25Okapi([terms(r['title']+' '+r['text']) for r in rows]).get_scores(query_terms)
    ranked=sorted(zip(rows,scores),key=lambda pair:float(pair[1])+len(set(query_terms)&set(pair[0]['terms'])),reverse=True)
    result=[];seen=set()
    for chunk,score in ranked:
        if (chunk['article_id'],chunk['language']) in seen:continue
        row=await db.knowledge_articles.find_one({'$and':[{'id':chunk['article_id'],'ai_approval.state':'approved','website_visible':True},
            {'approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None}]},{'_id':0})
        article=approved_view(row)
        if not article or article.get('visibility')!='customer' or article.get('customer_id') or content_hash(article)!=chunk['content_hash']:continue
        result.append({'id':'kb:'+article['id'],'kind':'knowledge','title':chunk['title'],'text':chunk['text'],'content_hash':chunk['content_hash'],
            'article_id':article['id'],'resolution_origin':bool(row.get('resolution_origin')),'approved_at':article.get('approved_at'),'path':'/knowledge/'+article['slug'] if article.get('slug') else '/knowledge','language':chunk['language'],'category':article['category'],'score':round(float(score),3)})
        seen.add((article['id'],chunk['language']))
        if len(result)>=limit:break
    return result

@router.get('/search/approved',response_model=list[Result])
async def search(q:str=Query(min_length=2,max_length=500),customer_id:str|None=None,user=Depends(current_user)):
    return await retrieve(user,q,customer_id)
