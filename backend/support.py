from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field,field_validator
from core import db,Input,Result,document,now,fail,audit,event,require,customer_record,scoped_rows,staff,permissions,rate_limit
from auth import current_user
from crm import entitlement
from pymongo.errors import DuplicateKeyError
from core import digest
from tuning_skills import normalize_technician_skills,technician_is_qualified
from support_routing import ticket_is_claimable

router=APIRouter()

_STAFF_TICKET_FIELDS={'required_technician_skills','technician_skills_configured','assignment_reason'}

def ticket_view(row,user):
    row.pop('_skill_claimable',None)
    if not staff(user):
        for field in _STAFF_TICKET_FIELDS:row.pop(field,None)
    return row

class Ticket(Input):
    customer_id:str|None=None
    subject:str=Field(min_length=3,max_length=200)
    description:str=Field(min_length=5,max_length=5000)
    category:Literal['technical','sales']='technical'
    priority:Literal['normal','high','urgent']='normal'
    tool_id:str|None=None
    vehicle_id:str|None=None

class Message(Input):
    body:str=Field(min_length=1,max_length=5000)
    internal:bool=False

class TicketChange(Input):
    status:Literal['open','working','waiting','resolved','closed']
    priority:Literal['normal','high','urgent']='normal'

async def get_ticket(user,ticket_id):
    rows=await scoped_rows(user,'tickets','support.read',{'id':ticket_id},1)
    if not rows and 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}):
        candidate=await db.tickets.find_one({'id':ticket_id,'assigned_user_id':None,'status':{'$in':['open','working','waiting']}},{'_id':0})
        profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
        if candidate and ticket_is_claimable(candidate,profile):
            candidate['_skill_claimable']=True
            return candidate
    if not rows:fail(404,'NOT_FOUND','Request not found.')
    return rows[0]

@router.get('/support/tickets',response_model=list[Result])
async def tickets(user=Depends(current_user)):
    rows=await scoped_rows(user,'tickets','support.read')
    for row in rows:
        c=await customer_record(user,row['customer_id'],'support.read')
        row['customer_name']=c['business_name']
        ticket_view(row,user)
    if 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}):
        profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
        candidates=await db.tickets.find({'assigned_user_id':None,'status':{'$in':['open','working','waiting']},
            'technician_skills_configured':True},{'_id':0}).sort('created_at',-1).limit(200).to_list(200)
        for candidate in candidates:
            if not ticket_is_claimable(candidate,profile):continue
            for field in ('customer_id','created_by','ai_request_key','ai_run_id','source'):
                candidate.pop(field,None)
            candidate['customer_name']='Unassigned support request'
            candidate['_skill_claimable']=True
            rows.append(ticket_view(candidate,user))
    return rows

@router.get('/support/technicians',response_model=Result)
async def support_technicians(user=Depends(current_user)):
    await require(user,'support.assign')
    rows=await db.users.find({'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'job_title':1,'technician_skills':1,'technician_skills_revision':1}).sort('name',1).limit(200).to_list(200)
    ids=[row['id'] for row in rows]
    workload={}
    if ids:
        counts=await db.tickets.aggregate([
            {'$match':{'assigned_user_id':{'$in':ids},'status':{'$nin':['resolved','closed']}}},
            {'$group':{'_id':'$assigned_user_id','count':{'$sum':1}}}
        ]).to_list(200)
        workload={row['_id']:row['count'] for row in counts}
    for row in rows:
        try:row['technician_skills']=normalize_technician_skills(row.get('technician_skills',[]))
        except (TypeError,ValueError):row['technician_skills']=[]
        row['workload_count']=workload.get(row['id'],0)
    return {'technicians':rows,'skill_options':sorted({skill for row in rows for skill in row['technician_skills']})}

@router.post('/support/tickets',response_model=Result)
async def create_ticket(body:Ticket,user=Depends(current_user)):
    return await open_ticket(body,user)

async def open_ticket(body:Ticket,user,idempotency_key=None,source='portal',ai_run_id=None):
    await rate_limit('ticket:'+user['id'],15,300)
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    customer=await customer_record(user,cid,'support.write')
    if staff(user):await require(user,'support.write')
    if body.tool_id and not await db.customer_tools.find_one({'id':body.tool_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Tool not found.')
    if body.vehicle_id and not await db.vehicles.find_one({'id':body.vehicle_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Vehicle not found.')
    if customer.get('support_enabled') is False:fail(403,'SUPPORT_DISABLED','Support access is disabled for this customer.')
    if body.category=='technical' and not await entitlement(cid,body.tool_id):
        fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required. Contact RTEQ for activation or renewal.')
    if customer['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is not active.')
    data=body.model_dump(exclude={'customer_id'})
    row=document(**data,customer_id=cid,status='open',assigned_user_id=None,created_by=user['id'])
    if idempotency_key:
        key=digest(user['id']+':'+cid+':'+idempotency_key)
        existing=await db.tickets.find_one({'ai_request_key':key,'customer_id':cid},{'_id':0})
        if existing:return existing
        row.update(ai_request_key=key,source=source,ai_run_id=ai_run_id)
    row['ticket_no']='RT-'+row['id'][:8].upper()
    try:await db.tickets.insert_one(row.copy())
    except DuplicateKeyError:
        existing=await db.tickets.find_one({'ai_request_key':row.get('ai_request_key'),'customer_id':cid},{'_id':0})
        if existing:return existing
        raise
    await audit(user,'support.ticket_created','ticket',row['id'],after={'customer_id':cid})
    await event('support.ticket.created',cid,row['id'])
    return row

@router.get('/support/tickets/{ticket_id}',response_model=Result)
async def ticket_detail(ticket_id:str,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
    claimable=ticket.pop('_skill_claimable',False)
    query={'ticket_id':ticket_id}
    if not staff(user) or claimable:query['internal']=False
    messages=await db.ticket_messages.find(query,{'_id':0}).sort('created_at',1).to_list(300)
    customer_name='Unassigned support request' if claimable else (await customer_record(user,ticket['customer_id'],'support.read'))['business_name']
    eligible=await entitlement(ticket['customer_id'],ticket.get('tool_id'))
    if claimable:
        for field in ('customer_id','created_by','ai_request_key','ai_run_id','source'):ticket.pop(field,None)
    return {**ticket_view(ticket,user),'customer_name':customer_name,'messages':messages,'eligible':eligible}

@router.post('/support/tickets/{ticket_id}/messages',response_model=Result)
async def ticket_message(ticket_id:str,body:Message,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('_skill_claimable'):fail(409,'TICKET_NOT_ASSIGNED','Claim this request before replying.')
    await customer_record(user,ticket['customer_id'],'support.write')
    if staff(user):await require(user,'support.write')
    elif body.internal:fail(403,'FORBIDDEN','Only staff can create internal notes.')
    if ticket['status']=='closed':fail(409,'TICKET_CLOSED','This request is closed.')
    # Conservative boundary until DEC-16 is approved: no new paid-support work after expiry.
    if ticket['category']=='technical' and not await entitlement(ticket['customer_id'],ticket.get('tool_id')) and not body.internal:
        fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required.')
    await rate_limit('message:'+user['id'],40,60)
    row=document(**body.model_dump(),ticket_id=ticket_id,customer_id=ticket['customer_id'],author_id=user['id'],author_name=user['name'])
    await db.ticket_messages.insert_one(row.copy());await audit(user,'support.message_sent','ticket',ticket_id)
    return row

@router.patch('/support/tickets/{ticket_id}',response_model=Result)
async def change_ticket(ticket_id:str,body:TicketChange,user=Depends(current_user)):
    await require(user,'support.write');old=await get_ticket(user,ticket_id)
    if 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}) and old.get('assigned_user_id')!=user['id']:
        fail(403,'TICKET_NOT_ASSIGNED','Claim this request before changing it.')
    await db.tickets.update_one({'id':ticket_id},{'$set':{**body.model_dump(),'updated_at':now()},'$inc':{'record_version':1}})
    await audit(user,'support.status_changed','ticket',ticket_id,before={'status':old['status']},after={'status':body.status})
    await event('support.ticket.updated',old['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

@router.post('/support/tickets/{ticket_id}/claim',response_model=Result)
async def claim(ticket_id:str,user=Depends(current_user)):
    await require(user,'support.write')
    if 'technician' not in user.get('roles',[]):fail(403,'TECHNICIAN_REQUIRED','Only an active technician can claim this request.')
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('assigned_user_id') not in (None,user['id']):fail(409,'ALREADY_ASSIGNED','This request is assigned to another technician.')
    required=ticket.get('required_technician_skills') or []
    profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
    if not required:fail(409,'TECHNICIAN_SKILLS_UNCONFIGURED','A manager must configure required skills and assign this request.')
    if not technician_is_qualified(required,profile.get('technician_skills',[]),configured=True):
        fail(403,'TECHNICIAN_SKILL_MISMATCH','Your technician profile does not match the required skills.')
    claim_filter={'id':ticket_id,'assigned_user_id':ticket.get('assigned_user_id')}
    claim_filter['record_version']=ticket['record_version'] if 'record_version' in ticket else {'$exists':False}
    result=await db.tickets.update_one(claim_filter,
        {'$set':{'assigned_user_id':user['id'],'status':'working','updated_at':now()},'$inc':{'record_version':1}})
    if result.modified_count!=1:
        fail(409,'TICKET_CHANGED','This request changed before it could be claimed. Reload the queue and try again.')
    await audit(user,'support.assigned','ticket',ticket_id)
    updated=await get_ticket(user,ticket_id)
    await event('support.ticket.assigned',updated['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

class Assignment(Input):
    assigned_user_id:str|None=None
    required_technician_skills:list[str]|None=Field(default=None,max_length=30)
    reason:str=Field(min_length=3,max_length=1000)

    @field_validator('required_technician_skills')
    @classmethod
    def normalized_skills(cls,value):
        if value is None:return value
        try:return normalize_technician_skills(value)
        except ValueError as exc:raise ValueError(str(exc)) from exc

@router.post('/support/tickets/{ticket_id}/assign',response_model=Result)
async def assign_ticket(ticket_id:str,body:Assignment,user=Depends(current_user)):
    await require(user,'support.assign');await require(user,'support.write')
    ticket=await get_ticket(user,ticket_id)
    assigned_user_id=body.assigned_user_id if 'assigned_user_id' in body.model_fields_set else ticket.get('assigned_user_id')
    required=body.required_technician_skills if body.required_technician_skills is not None else ticket.get('required_technician_skills',[])
    target=None
    if assigned_user_id:
        target=await db.users.find_one({'id':assigned_user_id,'status':'active','roles':'technician'},
            {'_id':0,'id':1,'technician_skills':1})
        if not target:fail(422,'INVALID_TECHNICIAN','Select an active technician.')
        if required and not technician_is_qualified(required,target.get('technician_skills',[]),configured=True):
            fail(422,'TECHNICIAN_SKILL_MISMATCH','The selected technician does not have all required skills.')
        if not required and not body.reason.strip():fail(422,'ASSIGNMENT_REASON_REQUIRED','Explain the manual assignment when no skills are configured.')
    changes={'assigned_user_id':assigned_user_id,'required_technician_skills':required,
        'technician_skills_configured':bool(required),'assignment_reason':body.reason.strip(),'updated_at':now()}
    assignment_filter={'id':ticket_id}
    assignment_filter['record_version']=ticket['record_version'] if 'record_version' in ticket else {'$exists':False}
    result=await db.tickets.update_one(assignment_filter,
        {'$set':changes,'$inc':{'record_version':1}})
    if result.modified_count!=1:fail(409,'RECORD_CHANGED','This request changed. Reload it and try again.')
    await audit(user,'support.assigned','ticket',ticket_id,
        before={'assigned_user_id':ticket.get('assigned_user_id'),'required_technician_skills':ticket.get('required_technician_skills',[])},
        after={'customer_id':ticket['customer_id'],'assigned_user_id':assigned_user_id,
            'required_technician_skills':required,'reason':body.reason.strip()})
    await event('support.ticket.assigned',ticket['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

@router.post('/support/tickets/{ticket_id}/remote',response_model=Result)
async def remote(ticket_id:str,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
    if not await entitlement(ticket['customer_id']):fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required.')
    fail(503,'REMOTE_NOT_CONFIGURED','TeamViewer account, device compatibility and consent enforcement must be verified before remote access.')

class Conversation(Input):
    customer_id:str|None=None
    subject:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=1,max_length=5000)
    ticket_id:str|None=None

@router.get('/conversations',response_model=list[Result])
async def conversations(user=Depends(current_user)):
    return await scoped_rows(user,'conversations','message.read')

@router.post('/conversations',response_model=Result)
async def create_conversation(body:Conversation,user=Depends(current_user)):
    if staff(user):await require(user,'message.write')
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'message.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is inactive.')
    if body.ticket_id:
        ticket=await get_ticket(user,body.ticket_id)
        if ticket['customer_id']!=cid:fail(404,'NOT_FOUND','Ticket not found for this customer.')
    row=document(customer_id=cid,customer_name=c['business_name'],subject=body.subject,status='open',channel='portal',created_by=user['id'])
    row['ticket_id']=body.ticket_id
    await db.conversations.insert_one(row.copy())
    await db.communications.insert_one(document(conversation_id=row['id'],customer_id=cid,body=body.body,author_name=user['name'],author_id=user['id'],channel='portal',internal=False))
    await audit(user,'message.conversation_created','conversation',row['id']);return row

@router.get('/conversations/{conversation_id}',response_model=Result)
async def conversation_detail(conversation_id:str,user=Depends(current_user)):
    rows=await scoped_rows(user,'conversations','message.read',{'id':conversation_id},1)
    if not rows:fail(404,'NOT_FOUND','Conversation not found.')
    return {**rows[0],'messages':await db.communications.find({'conversation_id':conversation_id,'internal':False},{'_id':0}).sort('created_at',1).to_list(300)}

@router.post('/conversations/{conversation_id}/read',response_model=Result)
async def mark_conversation_read(conversation_id:str,user=Depends(current_user)):
    await conversation_detail(conversation_id,user)
    marker=document(conversation_id=conversation_id,user_id=user['id'],read_at=now())
    await db.conversation_reads.update_one({'conversation_id':conversation_id,'user_id':user['id']},
        {'$set':{'read_at':marker['read_at']},'$setOnInsert':{'id':marker['id'],'created_at':marker['created_at']}},upsert=True)
    return {'ok':True,'read_at':marker['read_at']}

@router.post('/conversations/{conversation_id}/messages',response_model=Result)
async def conversation_message(conversation_id:str,body:Message,user=Depends(current_user)):
    if staff(user):await require(user,'message.write')
    conversation=await conversation_detail(conversation_id,user)
    await customer_record(user,conversation['customer_id'],'message.write')
    if body.internal:fail(422,'INVALID_CHANNEL','Use the ticket workspace for internal notes.')
    row=document(conversation_id=conversation_id,customer_id=conversation['customer_id'],body=body.body,author_name=user['name'],author_id=user['id'],channel='portal',internal=False)
    await db.communications.insert_one(row.copy());await audit(user,'message.sent','conversation',conversation_id)
    return row
