from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter,Depends,Query
from pydantic import Field
from auth import current_user
from core import db,Input,Result,document,now,fail,audit,require,staff,permissions,customer_scope
from support import get_ticket

router=APIRouter()

def _user_zone(user):
    try:return ZoneInfo(user.get('timezone') or 'Europe/Nicosia')
    except (ZoneInfoNotFoundError,ValueError):return ZoneInfo('UTC')

def _day_window(user):
    zone=_user_zone(user);today=datetime.now(zone).date()
    start=datetime.combine(today,datetime.min.time(),zone).astimezone(timezone.utc)
    end=datetime.combine(today+timedelta(days=1),datetime.min.time(),zone).astimezone(timezone.utc)
    return start.isoformat(),end.isoformat(),today.isoformat()

async def unread_conversation_summary(user,customer_ids):
    if not customer_ids:return {'count':0,'recent':[]}
    conversation_ids=await db.conversations.distinct('id',{'customer_id':{'$in':customer_ids}})
    if not conversation_ids:return {'count':0,'recent':[]}
    if set(user.get('roles',[]))&{'customer','dealer'}:
        inbound_authors=await db.users.distinct('id',{'status':'active','roles':{'$in':['super_admin','admin','finance','technician','marketing']}})
    else:
        inbound_authors=await db.users.distinct('id',{'status':'active','roles':{'$in':['customer','dealer']}})
    if not inbound_authors:return {'count':0,'recent':[]}
    latest=await db.communications.aggregate([
        {'$match':{'conversation_id':{'$in':conversation_ids},'author_id':{'$in':inbound_authors},'internal':{'$ne':True}}},
        {'$sort':{'created_at':-1}},
        {'$group':{'_id':'$conversation_id','created_at':{'$first':'$created_at'}}},
    ]).to_list(None)
    if not latest:return {'count':0,'recent':[]}
    latest_by_id={row['_id']:row['created_at'] for row in latest}
    markers=await db.conversation_reads.find({'user_id':user['id'],'conversation_id':{'$in':list(latest_by_id)}},{'_id':0,'conversation_id':1,'read_at':1}).to_list(len(latest_by_id))
    read_by_id={row['conversation_id']:row['read_at'] for row in markers}
    unread=[]
    for conversation_id,created_at in latest_by_id.items():
        read_at=read_by_id.get(conversation_id)
        if not read_at or created_at>read_at:unread.append(conversation_id)
    if not unread:return {'count':0,'recent':[]}
    recent=await db.conversations.find({'id':{'$in':unread}},{'_id':0,'id':1,'customer_id':1,'customer_name':1,'subject':1,'created_at':1}).to_list(len(unread))
    for row in recent:row['last_message_at']=latest_by_id[row['id']]
    recent.sort(key=lambda row:row['last_message_at'],reverse=True)
    recent=recent[:5]
    return {'count':len(unread),'recent':recent}

async def dashboard_appointments(user):
    if not staff(user) or 'support.read' not in permissions(user):return {'appointments':[],'appointments_today':0,'appointment_day':None}
    scope=await customer_scope(user,'support.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})
    start,end,day=_day_window(user)
    query={'customer_id':{'$in':customer_ids},'status':'scheduled','starts_at':{'$gte':start,'$lt':end}}
    if 'technician' in user.get('roles',[]) and not set(user.get('roles',[]))&{'admin','super_admin'}:query['assigned_technician_id']=user['id']
    total=await db.appointments.count_documents(query)
    rows=await db.appointments.find(query,{'_id':0,'id':1,'customer_id':1,'ticket_id':1,'assigned_technician_id':1,'assigned_technician_name':1,'starts_at':1,'timezone':1,'duration_minutes':1,'purpose':1,'record_version':1}).sort('starts_at',1).limit(5).to_list(5)
    names={}
    if rows:
        customers=await db.customers.find({'id':{'$in':list({r['customer_id'] for r in rows})}},{'_id':0,'id':1,'business_name':1}).to_list(5)
        names={c['id']:c.get('business_name','') for c in customers}
    for row in rows:row['customer_name']=names.get(row['customer_id'],'')
    return {'appointments':rows,'appointments_today':total,'appointment_day':day}

@router.get('/operations/appointments',response_model=list[Result])
async def list_appointments(status:Literal['scheduled','completed','cancelled','all']='scheduled',limit:int=Query(200,ge=1,le=500),user=Depends(current_user)):
    if not staff(user):fail(403,'FORBIDDEN','Internal appointments are available to staff only.')
    await require(user,'support.read')
    scope=await customer_scope(user,'support.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})
    query={'customer_id':{'$in':customer_ids}}
    if status!='all':query['status']=status
    roles=set(user.get('roles',[]))
    if 'technician' in roles and not roles&{'admin','super_admin'}:query['assigned_technician_id']=user['id']
    direction=1 if status=='scheduled' else -1
    rows=await db.appointments.find(query,{'_id':0,'id':1,'customer_id':1,'customer_name':1,'ticket_id':1,'ticket_no':1,'assigned_technician_id':1,'assigned_technician_name':1,'starts_at':1,'ends_at':1,'timezone':1,'duration_minutes':1,'purpose':1,'status':1,'record_version':1,'created_at':1}).sort('starts_at',direction).limit(limit).to_list(limit)
    if rows:
        customer_names=await db.customers.find({'id':{'$in':list({row['customer_id'] for row in rows})}},{'_id':0,'id':1,'business_name':1}).to_list(len(rows))
        by_id={row['id']:row.get('business_name','') for row in customer_names}
        for row in rows:row['customer_name']=by_id.get(row['customer_id'],'')
    return rows

class Appointment(Input):
    customer_id:str=Field(min_length=1,max_length=120)
    assigned_technician_id:str=Field(min_length=1,max_length=120)
    ticket_id:str|None=None
    starts_at:str=Field(min_length=20,max_length=40)
    timezone:str=Field(min_length=1,max_length=80)
    duration_minutes:int=Field(ge=15,le=480)
    purpose:str=Field(min_length=3,max_length=200)

    def normalized(self):
        try:
            zone=ZoneInfo(self.timezone)
            start=datetime.fromisoformat(self.starts_at.replace('Z','+00:00'))
        except (ValueError,ZoneInfoNotFoundError):fail(422,'INVALID_APPOINTMENT_TIME','Enter a valid date, time and IANA timezone.')
        if not start.tzinfo:fail(422,'TIMEZONE_OFFSET_REQUIRED','Appointment time must include its UTC offset.')
        local=start.astimezone(zone)
        if local.replace(tzinfo=None)!=start.replace(tzinfo=None) or local.utcoffset()!=start.utcoffset():fail(422,'TIMEZONE_OFFSET_MISMATCH','The selected time offset does not match the named timezone.')
        start=start.astimezone(timezone.utc)
        return start.isoformat(),zone.key

@router.get('/operations/appointment-options',response_model=Result)
async def appointment_options(user=Depends(current_user)):
    if not staff(user):fail(403,'FORBIDDEN','Internal appointments are available to staff only.')
    await require(user,'support.write')
    scope=await customer_scope(user,'support.write')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}},{'status':{'$nin':['archived','blocked']}}]})
    customers=await db.customers.find({'id':{'$in':customer_ids}},{'_id':0,'id':1,'business_name':1}).sort('business_name',1).limit(200).to_list(200)
    technician_query={'status':'active','roles':'technician'}
    if 'technician' in user.get('roles',[]) and not set(user.get('roles',[]))&{'admin','super_admin'}:technician_query['id']=user['id']
    technicians=await db.users.find(technician_query,{'_id':0,'id':1,'name':1}).sort('name',1).limit(200).to_list(200)
    return {'customers':customers,'technicians':technicians,'timezone':user.get('timezone') or 'Europe/Nicosia'}

@router.post('/operations/appointments',response_model=Result)
async def create_appointment(body:Appointment,user=Depends(current_user)):
    if not staff(user):fail(403,'FORBIDDEN','Internal appointments are available to staff only.')
    await require(user,'support.write')
    customer_scope_filter=await customer_scope(user,'support.write')
    customer=await db.customers.find_one({'$and':[customer_scope_filter,{'id':body.customer_id,'onboarding_state':{'$ne':'pending'},'status':{'$nin':['archived','blocked']}}]},{'_id':0,'id':1,'business_name':1})
    if not customer:fail(404,'NOT_FOUND','Customer not found.')
    tech=await db.users.find_one({'id':body.assigned_technician_id,'status':'active','roles':'technician'},{'_id':0,'id':1,'name':1})
    if not tech:fail(422,'INVALID_TECHNICIAN','Select an active technician.')
    roles=set(user.get('roles',[]))
    if 'technician' in roles and not roles&{'admin','super_admin'} and tech['id']!=user['id']:fail(403,'FORBIDDEN','Technicians can assign appointments only to themselves.')
    ticket=None
    if body.ticket_id:
        ticket=await get_ticket(user,body.ticket_id)
        if ticket['customer_id']!=body.customer_id:fail(404,'NOT_FOUND','Support ticket not found for this customer.')
    starts_at,tz=body.normalized()
    end_at=(datetime.fromisoformat(starts_at)+timedelta(minutes=body.duration_minutes)).isoformat()
    if datetime.fromisoformat(starts_at)<=datetime.now(timezone.utc):fail(422,'APPOINTMENT_MUST_BE_FUTURE','Schedule the appointment for a future time.')
    overlap=await db.appointments.find_one({'status':'scheduled','starts_at':{'$lt':end_at},'ends_at':{'$gt':starts_at},'$or':[{'assigned_technician_id':tech['id']},{'customer_id':customer['id']}]},{'_id':0,'id':1})
    if overlap:fail(409,'APPOINTMENT_CONFLICT','The technician or customer already has an appointment during this time.')
    row=document(customer_id=customer['id'],customer_name=customer.get('business_name',''),ticket_id=ticket['id'] if ticket else None,
        assigned_technician_id=tech['id'],assigned_technician_name=tech['name'],starts_at=starts_at,ends_at=end_at,timezone=tz,
        duration_minutes=body.duration_minutes,purpose=body.purpose,status='scheduled',created_by=user['id'],record_version=1)
    await db.appointments.insert_one(row.copy())
    await audit(user,'operations.appointment_created','appointment',row['id'],after={'customer_id':row['customer_id'],'assigned_technician_id':row['assigned_technician_id'],'starts_at':row['starts_at']})
    return row

class AppointmentStatus(Input):
    status:Literal['completed','cancelled']
    record_version:int=Field(ge=1)

@router.patch('/operations/appointments/{appointment_id}',response_model=Result)
async def change_appointment(appointment_id:str,body:AppointmentStatus,user=Depends(current_user)):
    if not staff(user):fail(403,'FORBIDDEN','Internal appointments are available to staff only.')
    await require(user,'support.write')
    row=await db.appointments.find_one({'id':appointment_id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Appointment not found.')
    scope=await customer_scope(user,'support.write')
    if not await db.customers.find_one({'$and':[scope,{'id':row['customer_id'],'onboarding_state':{'$ne':'pending'}}]},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Appointment not found.')
    roles=set(user.get('roles',[]))
    if 'technician' in roles and not roles&{'admin','super_admin'} and row.get('assigned_technician_id')!=user['id']:fail(404,'NOT_FOUND','Appointment not found.')
    if row.get('status')!='scheduled':fail(409,'INVALID_STATE','Only scheduled appointments can be completed or cancelled.')
    result=await db.appointments.update_one({'id':appointment_id,'status':'scheduled','record_version':body.record_version},{'$set':{'status':body.status,'updated_at':now(),'updated_by':user['id']},'$inc':{'record_version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Appointment changed. Reload before updating it.')
    await audit(user,'operations.appointment_'+body.status,'appointment',appointment_id,before={'status':'scheduled'},after={'status':body.status})
    return await db.appointments.find_one({'id':appointment_id},{'_id':0})
