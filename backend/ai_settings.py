import os,re
from fastapi import APIRouter,Depends
from pydantic import Field
from typing import Literal
from cryptography.fernet import InvalidToken
from core import db,Input,Result,document,now,fail,require,audit,rate_limit,permissions
from knowledge_review import queue_condition
from customer_assistance import GUIDES
from auth import current_user,crypto
from profile import StepUp,step_up,version_condition
from ai_providers import validate_destination,validate_credentials,ProviderFailure

router=APIRouter(prefix='/ai/settings')
PROFILES={
 'openai':{'name':'OpenAI','protocol':'openai','model':'gpt-6-astra','env':'AI_OPENAI_BASE_URL'},
 'anthropic':{'name':'Anthropic Claude','protocol':'anthropic','model':'claude-sonnet-4-6','env':'AI_ANTHROPIC_BASE_URL'},
 'gemini':{'name':'Google Gemini','protocol':'gemini','model':'gemini-2.5-flash','env':'AI_GEMINI_BASE_URL'},
 'compatible':{'name':'OpenAI-compatible','protocol':'compatible','model':'','env':None},
 'emergent':{'name':'Emergent (optional compatible endpoint)','protocol':'compatible','model':'','env':None},
}

async def initialize_settings():
    await db.ai_settings.update_one({'id':'gateway'},{'$setOnInsert':{'id':'gateway','active_provider':'openai','enabled':False,'knowledge_only_enabled':True,'revision':1,'daily_limit':int(os.environ['RTEQ_AI_DAILY_REQUESTS']),'max_output_tokens':int(os.environ['RTEQ_AI_MAX_OUTPUT_TOKENS']),'timeout_seconds':int(os.environ['RTEQ_AI_TIMEOUT_SECONDS'])}},upsert=True)
    for id,p in PROFILES.items():
        await db.ai_provider_configs.update_one({'id':id},{'$setOnInsert':{'id':id,'name':p['name'],'protocol':p['protocol'],'model':p['model'],'base_url':os.environ[p['env']] if p['env'] else '',
            'encrypted_key':None,'validated':False,'validated_at':None,'revision':1,'structured_output':True,'usage_stream':True}},upsert=True)
    # Upgrade only the untouched, keyless scaffold default after checking current
    # official OpenAI model documentation. Never replace an administrator's choice.
    await db.ai_provider_configs.update_one({'id':'openai','model':'gpt-4.1','revision':1,'encrypted_key':None,'validated':False},{'$set':{'model':'gpt-6-astra'}})

def safe_config(row):return {k:row.get(k) for k in ('id','name','protocol','model','base_url','validated','validated_at','revision','structured_output','usage_stream')}|{'key_configured':bool(row.get('encrypted_key'))}

async def admin(user):
    await require(user,'ai.manage');await require(user,'settings.write')
    if not user['_session'].get('mfa_verified'):fail(403,'MFA_REQUIRED','Provider settings require a verified staff MFA session.')

async def still_authorized(user):
    fresh=await db.users.find_one({**version_condition(user),'status':'active'},{'_id':0})
    if not fresh:fail(401,'SESSION_REVOKED','Account security changed. Sign in again.')
    await require(fresh,'ai.manage');await require(fresh,'settings.write')

@router.get('',response_model=Result)
async def settings(user=Depends(current_user)):
    await admin(user)
    config=await db.ai_settings.find_one({'id':'gateway'},{'_id':0})
    providers=await db.ai_provider_configs.find({},{'_id':0}).to_list(20)
    public_articles=await db.knowledge_articles.count_documents({
        'ai_approval.state':'approved','website_visible':True,
        'approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None})
    signals=config.pop('public_signals',[])
    stats={key:sum(1 for item in signals if item.get('channel')==key) for key in ('chat','message','support')}
    return {**config,'can_manage_learning':'super_admin' in user.get('roles',[]),'learning_counts':stats,'approved_public_articles':public_articles,'providers':[safe_config(p) for p in providers],'protocols':['openai','anthropic','gemini','compatible']}

class ProviderEdit(StepUp):
    model:str=Field(min_length=1,max_length=160)
    base_url:str=Field(default='',max_length=500)
    api_key:str|None=Field(default=None,min_length=10,max_length=1000)
    clear_key:bool=False
    revision:int=Field(ge=1)
    structured_output:bool=True
    usage_stream:bool=True

@router.put('/providers/{id}',response_model=Result)
async def save_provider(id:str,body:ProviderEdit,user=Depends(current_user)):
    await admin(user)
    old=await db.ai_provider_configs.find_one({'id':id},{'_id':0})
    if not old:fail(404,'PROVIDER_NOT_FOUND','Provider not found.')
    if not re.fullmatch(r'[A-Za-z0-9_./:-]{1,160}',body.model) or '://' in body.model:fail(422,'INVALID_MODEL','Enter a model identifier, not a URL.')
    if body.api_key and any(c.isspace() for c in body.api_key):fail(422,'INVALID_API_KEY','API keys cannot contain whitespace or header delimiters.')
    if body.clear_key and body.api_key:
        fail(422,'CONFLICTING_KEY_ACTION','Choose either replace or remove key.')
    base=os.environ[PROFILES[id]['env']] if id in PROFILES and PROFILES[id]['env'] else body.base_url.rstrip('/')
    if body.api_key and body.api_key in base:fail(422,'UNSAFE_PROVIDER_URL','Provider credentials must not be embedded in an API URL.')
    try:await validate_destination(base)
    except ProviderFailure as e:fail(422,e.code,'Use a public HTTPS API endpoint without query strings, credentials or private-network addresses.')
    if base!=old['base_url'] and old.get('encrypted_key') and not body.api_key and not body.clear_key:
        fail(422,'NEW_ENDPOINT_NEEDS_KEY','Supply a new key when changing endpoints; existing secrets are never forwarded to a new destination.')
    await step_up(user,body)
    await still_authorized(user)
    key=None if body.clear_key else crypto.encrypt(body.api_key.encode()).decode() if body.api_key else old.get('encrypted_key')
    r=await db.ai_provider_configs.update_one({'id':id,'revision':body.revision},{'$set':{'model':body.model,'base_url':base,'encrypted_key':key,'validated':False,'validated_at':None,'structured_output':body.structured_output,'usage_stream':body.usage_stream,'updated_at':now()},'$inc':{'revision':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Provider settings changed. Reload before saving.')
    await db.ai_settings.update_one({'id':'gateway','active_provider':id},{'$set':{'enabled':False},'$inc':{'revision':1}})
    await audit(user,'ai.provider_configuration_changed','ai_provider',id,after={'key_configured':bool(key),'validated':False})
    return await settings(user)

@router.post('/providers/{id}/validate',response_model=Result)
async def validate_provider(id:str,user=Depends(current_user)):
    await admin(user);await rate_limit('ai-provider-test:'+user['id'],5,300)
    p=await db.ai_provider_configs.find_one({'id':id},{'_id':0})
    if not p or not p.get('encrypted_key'):fail(409,'PROVIDER_KEY_REQUIRED','Save this provider’s own API key first.')
    try:await validate_credentials(p,crypto.decrypt(p['encrypted_key'].encode()).decode())
    except (ProviderFailure,ValueError,InvalidToken) as e:
        failed=await db.ai_provider_configs.update_one({'id':id,'revision':p['revision']},
            {'$set':{'validated':False,'validated_at':None},'$inc':{'revision':1}})
        if not failed.matched_count:
            fail(409,'VERSION_CONFLICT','Provider changed during validation. Reload settings.')
        await db.ai_settings.update_one({'id':'gateway','active_provider':id},{'$set':{'enabled':False},'$inc':{'revision':1}})
        await audit(user,'ai.provider_validation_failed','ai_provider',id,after={'code':getattr(e,'code','VALIDATION_FAILED')})
        fail(502,getattr(e,'code','VALIDATION_FAILED'),'Provider validation failed. Check the key, model and endpoint. Generation remains disabled.')
    r=await db.ai_provider_configs.update_one({'id':id,'revision':p['revision']},{'$set':{'validated':True,'validated_at':now()},'$inc':{'revision':1}})
    if not r.matched_count:fail(409,'VERSION_CONFLICT','Provider changed during validation. Test the current configuration again.')
    await audit(user,'ai.provider_validated','ai_provider',id)
    return await settings(user)

class GatewayEdit(StepUp):
    active_provider:str
    enabled:bool
    knowledge_only_enabled:bool=True
    website_faq_enabled:bool=False
    learn_from_staff:bool=False
    fresh_chat_sources_only:bool=False
    use_approved_resolutions:bool=False
    ticket_classification:bool=True
    multilingual_guides:bool=True
    device_recommendations:bool=True
    reset_learning:bool=False
    revision:int
    daily_limit:int=Field(ge=1,le=500)
    max_output_tokens:int=Field(ge=300,le=4000)
    timeout_seconds:int=Field(ge=15,le=120)

@router.put('',response_model=Result)
async def set_gateway(body:GatewayEdit,user=Depends(current_user)):
    await admin(user)
    if {'learn_from_staff','reset_learning','website_faq_enabled','fresh_chat_sources_only','use_approved_resolutions','ticket_classification','multilingual_guides','device_recommendations'} & body.model_fields_set and 'super_admin' not in user.get('roles',[]):
        fail(403,'SUPER_ADMIN_REQUIRED','Only a Super Admin can change learning controls.')
    p=await db.ai_provider_configs.find_one({'id':body.active_provider},{'_id':0})
    if not p:fail(422,'PROVIDER_NOT_FOUND','Choose a configured provider profile.')
    if body.enabled and (not p.get('encrypted_key') or not p.get('validated')):fail(409,'PROVIDER_NOT_VALIDATED','Configure and validate the selected provider before enabling generation.')
    await step_up(user,body)
    await still_authorized(user)
    values=body.model_dump(exclude={'current_password','current_code','revision'},exclude_unset=True)
    reset=values.pop('reset_learning',False)
    change={'$set':{**values,'updated_at':now()},'$inc':{'revision':1}}
    if reset:change['$unset']={'public_signals':''}
    r=await db.ai_settings.update_one({'id':'gateway','revision':body.revision},change)
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Gateway settings changed. Reload before saving.')
    await audit(user,'ai.gateway_settings_changed','ai_settings','gateway',after={**values,'reset_learning':reset})
    return await settings(user)

async def active_provider():
    g=await db.ai_settings.find_one({'id':'gateway'},{'_id':0})
    if not g or not g.get('enabled'):fail(503,'AI_DISABLED','AI generation is disabled. An administrator must configure, validate and enable a provider.')
    p=await db.ai_provider_configs.find_one({'id':g['active_provider']},{'_id':0})
    if not p or not p.get('validated') or not p.get('encrypted_key'):fail(503,'AI_PROVIDER_NOT_READY','The selected AI provider is not ready.')
    try:key=crypto.decrypt(p['encrypted_key'].encode()).decode()
    except InvalidToken:fail(503,'AI_PROVIDER_NOT_READY','The stored provider key cannot be read. Replace it and validate again.')
    return g,p,key

@router.get('/insights',response_model=Result)
async def insights(user=Depends(current_user)):
    """Only coarse operational totals. Never return visitor text, identifiers or prompts."""
    from datetime import datetime, timedelta, timezone
    import asyncio
    await admin(user)
    if 'super_admin' not in user.get('roles', []):
        fail(403,'SUPER_ADMIN_REQUIRED','Super Admin access required.')
    stamp=datetime.now(timezone.utc)
    since=(stamp-timedelta(days=30)).isoformat()
    waiting_query={'status':'waiting_agent','assigned_user_id':None}
    languages=['en','el',*GUIDES]
    runs, replies, waiting, overdue, assigned, usage = await asyncio.gather(
        db.ai_runs.aggregate([
            {'$match':{'created_at':{'$gte':since}}},
            {'$group':{'_id':None,'runs':{'$sum':1},
                'failed':{'$sum':{'$cond':[{'$eq':['$status','failed']},1,0]}},
                'metered':{'$sum':{'$cond':[{'$isNumber':'$usage.total_tokens'},1,0]}},
                'tokens':{'$sum':'$usage.total_tokens'}}}
        ]).to_list(1),
        db.website_chat_messages.aggregate([
            {'$match':{'created_at':{'$gte':since},'role':'assistant','mode':{'$in':['knowledge','guided','handoff']}}},
            {'$group':{'_id':{'mode':'$mode','reason':'$escalation','topic':'$topic'},'n':{'$sum':1}}}
        ]).to_list(200),
        db.website_chats.count_documents(waiting_query),
        db.website_chats.count_documents({**waiting_query,'queued_at':{'$lte':(stamp-timedelta(minutes=15)).isoformat()}}),
        db.website_chats.count_documents({'status':'human','assigned_user_id':{'$ne':None}}),
        db.website_chat_messages.aggregate([
            {'$match':{'created_at':{'$gte':since},'role':'assistant','mode':{'$in':['knowledge','guided','handoff']}}},
            {'$project':{'mode':1,'code':{'$cond':[{'$in':['$guide_language',list(GUIDES)]},'$guide_language','$language']}}},
            {'$match':{'code':{'$in':languages}}},
            {'$group':{'_id':'$code','answers':{'$sum':1},
                       'handoffs':{'$sum':{'$cond':[{'$eq':['$mode','handoff']},1,0]}}}}
        ]).to_list(len(languages)))
    review={}
    if 'knowledge.write' in permissions(user):
        from ai_knowledge import scope_filter
        keys=['pending','changes','resolutions','due']
        counts=await asyncio.gather(*(db.knowledge_articles.count_documents(
            {'$and':[scope_filter(user),queue_condition(key)]}) for key in keys))
        review=dict(zip(keys,counts))
    report={k:(runs[0].get(k,0) if runs else 0) for k in ('runs','failed','tokens','metered')}
    report.update(knowledge=0,guided=0,handoff=0,requested=0,specialist=0,unanswered=0,
                  awaiting_agent=waiting,waiting_15m=overdue,assigned=assigned,as_of=stamp.isoformat(),
                  review_due=review.get('due',0),review=review,topics={},since=since,
                  languages={item['_id']:{'answers':item['answers'],'handoffs':item['handoffs']}
                             for item in usage if item['_id'] in languages})
    for row in replies:
        bucket=row['_id']
        mode=bucket['mode']
        report[mode]+=row['n']
        reason=bucket.get('reason')
        if mode!='handoff' or reason not in ('requested','specialist','unanswered'):
            continue
        report[reason]+=row['n']
        if reason=='unanswered':
            topic=bucket.get('topic')
            if topic not in ('product','hours','location','key_quote','general'):
                topic='general'
            report['topics'][topic]=report['topics'].get(topic,0)+row['n']
    return report
