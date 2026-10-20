from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field
from core import db,Input,Result,document,now,fail,audit,event,require,customer_record,scoped_rows,staff,permissions,rate_limit
from auth import current_user
from crm import entitlement
from pymongo.errors import DuplicateKeyError
from core import digest

router=APIRouter()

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
    if not rows:fail(404,'NOT_FOUND','Request not found.')
    return rows[0]

@router.get('/support/tickets',response_model=list[Result])
async def tickets(user=Depends(current_user)):
    rows=await scoped_rows(user,'tickets','support.read')
    for row in rows:
        c=await customer_record(user,row['customer_id'],'support.read')
        row['customer_name']=c['business_name']
    return rows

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
    query={'ticket_id':ticket_id}
    if not staff(user):query['internal']=False
    messages=await db.ticket_messages.find(query,{'_id':0}).sort('created_at',1).to_list(300)
    customer=await customer_record(user,ticket['customer_id'],'support.read')
    return {**ticket,'customer_name':customer['business_name'],'messages':messages,'eligible':await entitlement(ticket['customer_id'],ticket.get('tool_id'))}

@router.post('/support/tickets/{ticket_id}/messages',response_model=Result)
async def ticket_message(ticket_id:str,body:Message,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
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
    await db.tickets.update_one({'id':ticket_id},{'$set':{**body.model_dump(),'updated_at':now()},'$inc':{'record_version':1}})
    await audit(user,'support.status_changed','ticket',ticket_id,before={'status':old['status']},after={'status':body.status})
    await event('support.ticket.updated',old['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

@router.post('/support/tickets/{ticket_id}/claim',response_model=Result)
async def claim(ticket_id:str,user=Depends(current_user)):
    await require(user,'support.write');await get_ticket(user,ticket_id)
    await db.tickets.update_one({'id':ticket_id},{'$set':{'assigned_user_id':user['id'],'status':'working','updated_at':now()}})
    await audit(user,'support.assigned','ticket',ticket_id)
    updated=await get_ticket(user,ticket_id)
    await event('support.ticket.assigned',updated['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

class Assignment(Input):
    assigned_user_id:str|None=None

@router.post('/support/tickets/{ticket_id}/assign',response_model=Result)
async def assign_ticket(ticket_id:str,body:Assignment,user=Depends(current_user)):
    await require(user,'customer.write');await require(user,'support.write')
    ticket=await get_ticket(user,ticket_id)
    if body.assigned_user_id and not await db.users.find_one({'id':body.assigned_user_id,'status':'active','roles':{'$in':['technician','admin','super_admin']}},{'_id':0,'id':1}):fail(422,'INVALID_TECHNICIAN','Select an active technician.')
    await db.tickets.update_one({'id':ticket_id},{'$set':{'assigned_user_id':body.assigned_user_id,'updated_at':now()},'$inc':{'record_version':1}})
    await audit(user,'support.assigned','ticket',ticket_id,after={'customer_id':ticket['customer_id'],'assigned_user_id':body.assigned_user_id})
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
