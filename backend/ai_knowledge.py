import json
from typing import Literal
from fastapi import APIRouter,Depends,Query
from pydantic import Field
from rank_bm25 import BM25Okapi
from core import db,Input,Result,document,now,fail,require,audit,permissions,customer_record
from auth import current_user
from ai_data import value_hash
from ai_text import redact,terms
from ai_events import emit

router=APIRouter(prefix='/ai/knowledge')

def approval_hash(row):
    return value_hash({k:row.get(k) for k in ('title','content','category','tags','language','visibility','customer_id')})

def scope_filter(user,cid=None):
    scopes=[{'visibility':'customer'}]
    if 'ai.knowledge.internal' in permissions(user):scopes.append({'visibility':'internal'})
    if cid:scopes.append({'visibility':'customer_specific','customer_id':cid})
    return {'$or':scopes}

async def authorize_scope(user,cid,visibility):
    if visibility=='internal':await require(user,'ai.knowledge.internal')
    if visibility=='customer_specific':
        if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer for customer-specific knowledge.')
        await customer_record(user,cid,'customer.read')

class Article(Input):
    title:str=Field(min_length=3,max_length=200)
    category:str=Field(min_length=2,max_length=100)
    content:str=Field(min_length=10,max_length=20000)
    tags:list[str]=Field(default_factory=list,max_length=20)
    language:Literal['en','el']='en'
    visibility:Literal['customer','internal','customer_specific']='customer'
    customer_id:str|None=None
    revision:int=Field(default=1,ge=1)

@router.get('',response_model=list[Result])
async def list_articles(customer_id:str|None=None,user=Depends(current_user)):
    await require(user,'knowledge.write')
    if customer_id:await customer_record(user,customer_id,'customer.read')
    rows=await db.knowledge_articles.find(scope_filter(user,customer_id),{'_id':0}).sort('updated_at',-1).to_list(200)
    return [{**r,'ai_ready':bool(r.get('status')=='published' and r.get('ai_approval') and r['ai_approval'].get('content_hash')==approval_hash(r))} for r in rows]

@router.post('',response_model=Result)
async def create_article(body:Article,user=Depends(current_user)):
    await require(user,'knowledge.write');await authorize_scope(user,body.customer_id,body.visibility)
    data=body.model_dump(exclude={'revision'})
    if data['visibility']!='customer_specific':data['customer_id']=None
    row=document(**data,body=body.content,status='draft',revision=1,created_by=user['id'],ai_approval=None)
    await db.knowledge_articles.insert_one(row.copy());await audit(user,'ai.knowledge_draft_created','knowledge_article',row['id']);return row

@router.put('/{id}',response_model=Result)
async def edit_article(id:str,body:Article,user=Depends(current_user)):
    await require(user,'knowledge.write')
    old=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,old.get('customer_id'),old.get('visibility','customer'))
    await authorize_scope(user,body.customer_id,body.visibility)
    values=body.model_dump(exclude={'revision'})
    if values['visibility']!='customer_specific':values['customer_id']=None
    r=await db.knowledge_articles.update_one({'id':id,'revision':body.revision},{'$set':{**values,'body':body.content,'status':'draft','ai_approval':None,'updated_at':now()},'$inc':{'revision':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Article changed. Reload the current version.')
    await emit('knowledge.updated',old.get('customer_id'),id);await audit(user,'ai.knowledge_draft_updated','knowledge_article',id)
    return await db.knowledge_articles.find_one({'id':id},{'_id':0})

class Approval(Input):
    revision:int
    reviewed_and_redacted:bool
    reason:str=Field(min_length=5,max_length=500)
    action:Literal['approve','withdraw']='approve'

async def index_article(row):
    # Retrieval rechecks source approval/hash, so interrupted re-indexing fails closed.
    await db.ai_knowledge_chunks.delete_many({'article_id':row['id']})
    if not row.get('ai_approval') or row['ai_approval'].get('content_hash')!=approval_hash(row):return
    content=redact(row['content']);chunks=[]
    for i,start in enumerate(range(0,len(content),1000)):
        text=content[max(0,start-100):start+1100]
        chunks.append(document(article_id=row['id'],content_hash=approval_hash(row),visibility=row['visibility'],customer_id=row.get('customer_id'),
            title=row['title'],text=text,category=row['category'],language=row['language'],terms=list(set(terms(row['title']+' '+row['category']+' '+' '.join(row['tags'])+' '+text))),chunk_number=i))
    if chunks:await db.ai_knowledge_chunks.insert_many([x.copy() for x in chunks])

@router.post('/{id}/approval',response_model=Result)
async def approve_article(id:str,body:Approval,user=Depends(current_user)):
    await require(user,'ai.knowledge.approve')
    row=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,row.get('customer_id'),row.get('visibility','customer'))
    if body.action=='approve' and not body.reviewed_and_redacted:fail(422,'REVIEW_REQUIRED','Confirm technical review and removal of customer secrets before AI approval.')
    if not row.get('content'):fail(422,'CONTENT_REQUIRED','Complete the article content before approval.')
    if body.action=='approve' and redact(row['content'])!=row['content']:fail(422,'SENSITIVE_CONTENT_DETECTED','Remove credential-like or sensitive identifiers before approving this article for AI.')
    approved={'state':'approved','content_hash':approval_hash(row),'approved_by':user['id'],'approved_at':now(),'reason':body.reason} if body.action=='approve' else None
    r=await db.knowledge_articles.update_one({'id':id,'revision':body.revision},{'$set':{'ai_approval':approved,'approved_by':user['id'] if approved else None,'status':'published' if approved else 'draft','updated_at':now()},'$inc':{'revision':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Article changed. Review the current version before approval.')
    updated=await db.knowledge_articles.find_one({'id':id},{'_id':0})
    await emit('knowledge.approved' if approved else 'knowledge.withdrawn',row.get('customer_id'),id)
    await audit(user,'ai.knowledge_'+body.action,'knowledge_article',id,after={'revision':body.revision})
    return updated

async def retrieve(user,question,cid=None,limit=4):
    await require(user,'ai.use')
    if cid:await customer_record(user,cid,'customer.read')
    query_terms=list(set(terms(question,True)))
    if not query_terms:return []
    # Scope is in the DATABASE predicate before ranking, pagination or model input.
    rows=await db.ai_knowledge_chunks.find({'$and':[scope_filter(user,cid),{'terms':{'$in':query_terms}}]},{'_id':0}).limit(60).to_list(60)
    if not rows:return []
    scores=BM25Okapi([terms(r['title']+' '+r['text']) for r in rows]).get_scores(query_terms)
    ranked=sorted(zip(rows,scores),key=lambda pair:float(pair[1])+len(set(query_terms)&set(pair[0]['terms'])),reverse=True)
    result=[];seen=set()
    for chunk,score in ranked:
        if chunk['article_id'] in seen:continue
        article=await db.knowledge_articles.find_one({'$and':[{'id':chunk['article_id'],'status':'published','ai_approval.state':'approved'},scope_filter(user,cid)]},{'_id':0})
        if not article or approval_hash(article)!=chunk['content_hash'] or article.get('ai_approval',{}).get('content_hash')!=chunk['content_hash']:continue
        result.append({'id':'kb:'+article['id'],'kind':'knowledge','title':redact(article['title']),'text':chunk['text'],'content_hash':chunk['content_hash'],
            'article_id':article['id'],'language':article['language'],'category':article['category'],'score':round(float(score),3)})
        seen.add(article['id'])
        if len(result)>=limit:break
    return result

@router.get('/search/approved',response_model=list[Result])
async def search(q:str=Query(min_length=2,max_length=500),customer_id:str|None=None,user=Depends(current_user)):
    return await retrieve(user,q,customer_id)