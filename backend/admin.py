import os,io,csv
from datetime import datetime,timezone,timedelta
from fastapi import APIRouter,Depends,Response
from pydantic import Field
from typing import Literal
from core import db,client,Input,Result,document,now,fail,audit,require,customer_scope,permissions,staff,customer_record
from auth import current_user,safe_user

router=APIRouter()

async def _operation_customer_ids(scope):
    return await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})

@router.get('/capabilities',response_model=Result)
async def capabilities(user=Depends(current_user)):
    hello=await client.admin.command('hello')
    return {'transactions':bool(hello.get('setName') or hello.get('msg')=='isdbgrid'),'remote':False,'card_payments':False,
        'email':False,'ai':bool((await db.ai_settings.find_one({'id':'gateway'},{'_id':0,'enabled':1}) or {}).get('enabled')),'scanner':bool(os.environ.get('MALWARE_SCANNER')),'private_storage':True,'release_approved':False}

@router.get('/operations',response_model=Result)
async def operations(user=Depends(current_user)):
    if staff(user):await require(user,'customer.read')
    scope=await customer_scope(user);ids=await _operation_customer_ids(scope);current_time=now()
    roles=set(user.get('roles',[]));perms=permissions(user);denied=set(user.get('denials',[]))
    ticket_query={'customer_id':{'$in':[]},'status':{'$nin':['resolved','closed']}}
    recent_tickets=[];ticket_count=0
    if 'support.read' not in denied and (not staff(user) or 'support.read' in perms):
        ticket_scope=await customer_scope(user,'support.read')
        ticket_ids=await _operation_customer_ids(ticket_scope)
        ticket_query['customer_id']={'$in':ticket_ids}
        if 'technician' in roles and not roles&{'admin','super_admin'}:ticket_query['assigned_user_id']=user['id']
        ticket_count=await db.tickets.count_documents(ticket_query)
        recent_tickets=await db.tickets.find(ticket_query,{'_id':0}).sort('created_at',-1).limit(5).to_list(5)
    order_query={'customer_id':{'$in':[]},'status':{'$in':['submitted','working','partially_fulfilled']}}
    recent_orders=[];order_count=0
    if 'file.read' not in denied and (not staff(user) or 'file.read' in perms):
        file_scope=await customer_scope(user,'file.read')
        file_ids=await _operation_customer_ids(file_scope)
        order_query['customer_id']={'$in':file_ids}
        if 'technician' in roles and not roles&{'admin','super_admin'}:order_query['assigned_user_id']=user['id']
        order_count=await db.file_orders.count_documents(order_query)
        recent_orders=await db.file_orders.find(order_query,{'_id':0}).sort('created_at',-1).limit(5).to_list(5)
    message_count=0
    if 'message.read' not in denied and ('message.read' in perms or roles&{'customer','dealer'}):
        message_scope=await customer_scope(user,'message.read')
        message_ids=await _operation_customer_ids(message_scope)
        message_count=await db.conversations.count_documents({'customer_id':{'$in':message_ids}})
    wallet=None
    if 'customer' in roles and user.get('customer_ids'):
        wallet_scope=await customer_scope(user)
        wallet_ids=await _operation_customer_ids(wallet_scope)
        wallet=await db.wallets.find_one({'customer_id':{'$in':wallet_ids}},{'_id':0})
    activity=[]
    if 'audit.read' in perms:activity=await db.audit_events.find({},{'_id':0}).sort('created_at',-1).limit(8).to_list(8)
    license_ids=[]
    if 'licenses.read' not in denied and ('licenses.read' in perms or roles&{'customer','dealer'}):
        license_scope=await customer_scope(user,'licenses.read')
        license_ids=await _operation_customer_ids(license_scope)
    expiring=[]
    if license_ids:
        visible_license_customers=set(ids).intersection(license_ids)
        customer_names={}
        if visible_license_customers:
            customer_rows=await db.customers.find({'id':{'$in':list(visible_license_customers)}},{'_id':0,'id':1,'business_name':1}).to_list(len(visible_license_customers))
            customer_names={row['id']:row.get('business_name','') for row in customer_rows}
        soon=(datetime.now(timezone.utc)+timedelta(days=30)).isoformat()
        for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}}),('subscriptions',{'migrated_to':{'$exists':False}})):
            query={'customer_id':{'$in':license_ids},'status':'active','starts_at':{'$lte':current_time},'ends_at':{'$gt':current_time,'$lte':soon},**extra}
            rows=await db[collection].find(query,{'_id':0,'id':1,'customer_id':1,'name':1,'type':1,'ends_at':1}).sort('ends_at',1).limit(5).to_list(5)
            for row in rows:expiring.append({'id':row['id'],'customer_id':row['customer_id'],'customer_name':customer_names.get(row['customer_id']),'customer_visible':row['customer_id'] in visible_license_customers,'name':row.get('name') or row.get('type') or 'License','ends_at':row['ends_at']})
        expiring.sort(key=lambda row:row['ends_at'])
        expiring=expiring[:5]
    entitlement_count=0
    if license_ids:
        active_license_query={'customer_id':{'$in':license_ids},'status':'active','starts_at':{'$lte':current_time},'ends_at':{'$gt':current_time}}
        entitlement_count=await db.update_licenses.count_documents(active_license_query)
        entitlement_count+=await db.entitlements.count_documents({**active_license_query,'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}})
        entitlement_count+=await db.subscriptions.count_documents({**active_license_query,'migrated_to':{'$exists':False}})
    active_customers=await db.customers.count_documents({'$and':[scope,{'status':'active','onboarding_state':{'$ne':'pending'}}]})
    return {'customers':active_customers,'tickets':ticket_count,'file_orders':order_count,'messages':message_count,
        'recent_tickets':recent_tickets,'recent_orders':recent_orders,'activity':activity,'expiring_licenses':expiring,
        'wallet':wallet or {'available':0,'reserved':0},'entitlements':entitlement_count}

@router.get('/admin/audit',response_model=list[Result])
async def audit_events(user=Depends(current_user)):
    await require(user,'audit.read')
    return await db.audit_events.find({},{'_id':0}).sort('created_at',-1).limit(200).to_list(200)

@router.get('/admin/users',response_model=list[Result])
async def users(user=Depends(current_user)):
    await require(user,'users.write')
    rows=await db.users.find({},{'_id':0,'password_hash':0,'mfa_secret':0}).to_list(200)
    return [safe_user(u) for u in rows]

class AccessChange(Input):
    status:Literal['active','disabled']

@router.patch('/admin/users/{user_id}',response_model=Result)
async def user_status(user_id:str,body:AccessChange,user=Depends(current_user)):
    await require(user,'users.write')
    if user_id==user['id']:fail(403,'SELF_DISABLE','You cannot disable your own account.')
    target=await db.users.find_one({'id':user_id},{'_id':0})
    if not target:fail(404,'NOT_FOUND','User not found.')
    if target.get('bootstrap_owner'):fail(403,'OWNER_PROTECTED','The owner account is protected.')
    await db.users.update_one({'id':user_id},{'$set':{'status':body.status}})
    await db.sessions.update_many({'user_id':user_id},{'$set':{'revoked':True}})
    await audit(user,'admin.user_status_changed','user',user_id,after={'status':body.status})
    return {'ok':True}

@router.get('/admin/enquiries',response_model=list[Result])
async def enquiries(user=Depends(current_user)):
    await require(user,'message.read')
    return await db.contact_enquiries.find({},{'_id':0}).sort('created_at',-1).to_list(200)

@router.get('/reports',response_model=Result)
async def reports(user=Depends(current_user)):
    await require(user,'report.read');scope=await customer_scope(user,'report.read');ids=await db.customers.distinct('id',scope)
    result={}
    for name in ('tickets','file_orders','invoices'):
        result[name]=await db[name].aggregate([{'$match':{'customer_id':{'$in':ids}}},{'$group':{'_id':'$status','count':{'$sum':1}}},{'$project':{'_id':0,'status':'$_id','count':1}}]).to_list(30)
    result['customers']=len(ids)
    result['generated_at']=now()
    return result

@router.get('/reports/customers.csv')
async def export_customers(user=Depends(current_user)):
    await require(user,'report.read');scope=await customer_scope(user,'report.read')
    rows=await db.customers.find(scope,{'_id':0,'business_name':1,'email':1,'country_code':1,'status':1}).to_list(10000)
    output=io.StringIO();w=csv.writer(output);w.writerow(['Business','Email','Country','Status'])
    for row in rows:
        values=[str(row.get(k,'')) for k in ('business_name','email','country_code','status')]
        w.writerow(["'"+v if v.startswith(('=','+','-','@')) else v for v in values])
    await audit(user,'report.exported','customers',after={'count':len(rows)})
    return Response('\ufeff'+output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=rteq-customers.csv','Cache-Control':'no-store'})

class Draft(Input):
    title:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=3,max_length=20000)
    language:Literal['en','el']='en'
    status:Literal['draft','published']='draft'

@router.get('/knowledge',response_model=list[Result])
async def knowledge(customer_id:str|None=None,user=Depends(current_user)):
    from ai_knowledge import list_readable
    return await list_readable(user,customer_id)

@router.post('/knowledge',response_model=Result)
async def create_article(body:Draft,user=Depends(current_user)):
    fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the single Knowledge Base editor and approval workflow.')
    await require(user,'knowledge.write')
    if body.status=='published' and not set(user['roles'])&{'admin','super_admin'}:fail(403,'APPROVAL_REQUIRED','Administrator approval is required for publication.')
    row=document(**body.model_dump(),content=body.body,category='general',tags=[],revision=1,ai_approval=None,created_by=user['id'],visibility='customer',approved_by=user['id'] if body.status=='published' else None)
    await db.knowledge_articles.insert_one(row.copy());await audit(user,'knowledge.article_created','knowledge_article',row['id'],after={'status':body.status});return row

@router.put('/knowledge/{article_id}',response_model=Result)
async def edit_article(article_id:str,body:Draft,user=Depends(current_user)):
    fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the single Knowledge Base editor and approval workflow.')
    await require(user,'knowledge.write')
    from ai_knowledge import authorize_scope
    old=await db.knowledge_articles.find_one({'id':article_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,old.get('customer_id'),old.get('visibility','customer'))
    if body.status=='published' and not set(user['roles'])&{'admin','super_admin'}:fail(403,'APPROVAL_REQUIRED','Administrator approval is required.')
    result=await db.knowledge_articles.update_one({'id':article_id},{'$set':{**body.model_dump(),'content':body.body,'ai_approval':None,'updated_at':now(),'approved_by':user['id'] if body.status=='published' else None},'$inc':{'revision':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Article not found.')
    await audit(user,'knowledge.article_updated','knowledge_article',article_id,after={'status':body.status})
    from ai_events import emit
    await emit('knowledge.updated',old.get('customer_id'),article_id)
    return await db.knowledge_articles.find_one({'id':article_id},{'_id':0})

@router.get('/marketing',response_model=Result)
async def marketing(user=Depends(current_user)):
    await require(user,'marketing.write')
    eligible=await db.customers.count_documents({'marketing_consent':True,'status':'active','owner_org_id':'rteq'})
    return {'eligible':eligible,'excluded':await db.customers.count_documents({})-eligible,'campaigns':await db.campaigns.find({},{'_id':0}).to_list(200)}

@router.post('/marketing/campaigns',response_model=Result)
async def campaign(body:Draft,user=Depends(current_user)):
    await require(user,'marketing.write')
    if body.status!='draft':fail(409,'EMAIL_NOT_CONFIGURED','A verified email account is required for sending.')
    row=document(**body.model_dump(),created_by=user['id'],sender_org_id='rteq')
    await db.campaigns.insert_one(row.copy());await audit(user,'marketing.draft_created','campaign',row['id']);return row
