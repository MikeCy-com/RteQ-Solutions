"""Public event registrations and pre-customer CRM, separate from customer accounts."""
import re
from typing import Literal
from fastapi import APIRouter, Depends, Request, Query
from pydantic import EmailStr, Field, model_validator
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db, Input, Result, document, now, fail, require, rate_limit, audit, staff

router=APIRouter()

def normalize_phone(value):
    return re.sub(r'\D', '', value or '')

async def intake_contact(*, name, email='', phone='', business_name='', source, source_id, marketing_consent=False):
    """Idempotent, source-linked lead upsert. Marketing consent is opt-in only."""
    email=str(email or '').strip().lower()
    phone=normalize_phone(phone)
    if not email and len(phone)<7:
        fail(422,'CONTACT_REQUIRED','An email or valid phone number is required.')
    source_key=source+':'+source_id
    existing_source=await db.crm_activities.find_one({'source_key':source_key},{'_id':0})
    if existing_source:
        return await db.crm_leads.find_one({'id':existing_source['lead_id']},{'_id':0})
    identifiers={'$or':[]}
    if email:identifiers['$or'].append({'email_normalized':email})
    if len(phone)>=7:identifiers['$or'].append({'phone_normalized':phone})
    lead=await db.crm_leads.find_one(identifiers,{'_id':0}) if identifiers['$or'] else None
    if not lead:
        lead=document(name=name,email=email,phone=phone,email_normalized=email,phone_normalized=phone,
            business_name=business_name,stage='new',customer_id=None,marketing_consent=bool(marketing_consent),
            sources=[source],last_activity_at=now())
        try:await db.crm_leads.insert_one(lead.copy())
        except DuplicateKeyError:
            lead=await db.crm_leads.find_one(identifiers,{'_id':0})
            if not lead:raise
    else:
        updates={'last_activity_at':now(),'updated_at':now()}
        if business_name and not lead.get('business_name'):updates['business_name']=business_name
        if marketing_consent:updates['marketing_consent']=True
        await db.crm_leads.update_one({'id':lead['id']},{'$set':updates,'$addToSet':{'sources':source}})
    activity=document(lead_id=lead['id'],source=source,source_id=source_id,source_key=source_key,
        kind='inbound',created_by=None)
    try:await db.crm_activities.insert_one(activity.copy())
    except DuplicateKeyError:pass
    return await db.crm_leads.find_one({'id':lead['id']},{'_id':0})

class EventSlot(Input):
    id:str=Field(pattern=r'^[a-z0-9-]{1,60}$')
    location:str=Field(min_length=2,max_length=180)
    starts_at:str=Field(min_length=20,max_length=40)
    capacity:int|None=Field(default=None,ge=1,le=100000)

class EventRegistrationSettings(Input):
    enabled:bool=True
    slots:list[EventSlot]=Field(default_factory=list,max_length=100)
    @model_validator(mode='after')
    def check_slots(self):
        if len({s.id for s in self.slots})!=len(self.slots):raise ValueError('Slot IDs must be unique.')
        from datetime import datetime
        for slot in self.slots:
            try:
                date=datetime.fromisoformat(slot.starts_at.replace('Z','+00:00'))
                if date.tzinfo is None or date.utcoffset() is None:raise ValueError()
            except ValueError:raise ValueError('Slot dates require an ISO timestamp with UTC offset.')
        return self

class Registration(Input):
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    phone:str=Field(min_length=7,max_length=40)
    business_name:str=Field(default='',max_length=180)
    slot_id:str=Field(min_length=1,max_length=60)
    privacy_accepted:bool=False
    marketing_consent:bool=False
    @model_validator(mode='after')
    def validate_contact(self):
        if len(normalize_phone(self.phone))<7:raise ValueError('Enter a valid phone.')
        if not self.privacy_accepted:raise ValueError('Privacy acknowledgement is required.')
        return self

async def published_event(slug):
    event=await db.events.find_one({'slug':slug,'status':'published'},{'_id':0})
    if not event:
        event=await db.events.find_one({'publication.slug':slug,'publication':{'$ne':None}},{'_id':0})
    if not event:fail(404,'NOT_FOUND','Event not found.')
    return event

@router.get('/public/events/{slug}/registration',response_model=Result)
async def registration_details(slug:str):
    event=await published_event(slug)
    cfg=await db.event_registration_settings.find_one({'event_id':event['id']},{'_id':0})
    publication=event.get('publication') or event
    if publication.get('event_status')!='scheduled' or cfg and not cfg.get('enabled',True):
        fail(409,'REGISTRATION_CLOSED','Registration is not open.')
    slots=(cfg or {}).get('slots') or [{'id':'default','location':publication.get('venue',{}),
        'starts_at':publication.get('event_starts_at',''),'capacity':None}]
    return {'event_id':event['id'],'title':publication.get('title',{}),'slug':slug,'slots':slots,'registration_url':'/events/'+slug+'/register'}

@router.get('/crm/event-settings/{event_id}',response_model=Result)
async def get_registration_settings(event_id:str,user=Depends(current_user)):
    await require(user,'cms.write')
    event=await db.events.find_one({'id':event_id},{'_id':0,'id':1,'slug':1,'publication.slug':1})
    if not event:fail(404,'NOT_FOUND','Event not found.')
    row=await db.event_registration_settings.find_one({'event_id':event_id},{'_id':0})
    slug=(event.get('publication') or {}).get('slug') or event.get('slug','')
    return {'event_id':event_id,'enabled':(row or {}).get('enabled',True),'slots':(row or {}).get('slots',[]),
        'registration_url':'/events/'+slug+'/register'}

@router.put('/crm/event-settings/{event_id}',response_model=Result)
async def set_registration_settings(event_id:str,body:EventRegistrationSettings,user=Depends(current_user)):
    await require(user,'cms.write')
    event=await db.events.find_one({'id':event_id},{'_id':0,'id':1,'slug':1,'publication.slug':1})
    if not event:fail(404,'NOT_FOUND','Event not found.')
    old=await db.event_registration_settings.find_one({'event_id':event_id},{'_id':0})
    if old:
        active=await db.event_registrations.distinct('slot_id',{'event_id':event_id,'status':'registered'})
        if not set(active).issubset({s.id for s in body.slots} if body.slots else {'default'}):
            fail(409,'SLOT_HAS_REGISTRATIONS','Cannot remove a session that has registrations.')
    await db.event_registration_settings.update_one({'event_id':event_id},
        {'$set':{'enabled':body.enabled,'slots':[s.model_dump() for s in body.slots],'updated_at':now()}},upsert=True)
    for slot in body.slots:
        if slot.capacity is not None:
            await db.event_slot_counts.update_one({'event_id':event_id,'slot_id':slot.id},
                {'$setOnInsert':{'event_id':event_id,'slot_id':slot.id,'count':0}},upsert=True)
    await audit(user,'crm.event_settings_updated','event',event_id)
    return {'event_id':event_id,'registration_url':'/events/'+((event.get('publication') or {}).get('slug') or event.get('slug',''))+'/register',**body.model_dump()}

@router.post('/public/events/{slug}/registration',response_model=Result)
async def register(slug:str,body:Registration,request:Request):
    await rate_limit('event-registration:'+(request.client.host if request.client else 'unknown'),10,3600)
    details=await registration_details(slug)
    slot=next((x for x in details['slots'] if x['id']==body.slot_id),None)
    if not slot:fail(422,'INVALID_SLOT','Choose one of the available sessions.')
    email=str(body.email).lower()
    prior=await db.event_registrations.find_one({'event_id':details['event_id'],'email_normalized':email,'status':'registered'},{'_id':0})
    if prior:fail(409,'ALREADY_REGISTERED','This email is already registered for this event.')
    # Each event/slot is capped atomically; counters are never held for unlimited slots.
    cap=slot.get('capacity')
    reserved=False
    if cap is not None:
        from pymongo import ReturnDocument
        result=await db.event_slot_counts.find_one_and_update(
            {'event_id':details['event_id'],'slot_id':body.slot_id,'count':{'$lt':cap}},
            {'$inc':{'count':1}},return_document=ReturnDocument.AFTER)
        if not result:fail(409,'EVENT_FULL','This session is full.')
        reserved=True
    row=document(event_id=details['event_id'],event_slug=slug,slot_id=body.slot_id,
        slot_location=slot['location'],slot_starts_at=slot['starts_at'],name=body.name,
        email=email,email_normalized=email,phone=body.phone,business_name=body.business_name,
        privacy_accepted=True,marketing_consent=body.marketing_consent,status='registered')
    try:
        await db.event_registrations.insert_one(row.copy())
    except Exception:
        if reserved:await db.event_slot_counts.update_one({'event_id':details['event_id'],'slot_id':body.slot_id},{'$inc':{'count':-1}})
        raise
    try:
        lead=await intake_contact(name=body.name,email=email,phone=body.phone,business_name=body.business_name,
            source='event_registration',source_id=row['id'],marketing_consent=body.marketing_consent)
        await db.event_registrations.update_one({'id':row['id']},{'$set':{'lead_id':lead['id']}})
    except Exception:
        # Registration is durable; reconciliation can attach orphaned CRM links later.
        raise
    await audit(None,'event.registration_created','event_registration',row['id'])
    return {'ok':True,'registration_id':row['id'],'event_id':row['event_id'],'slot_id':row['slot_id']}

@router.get('/crm/leads',response_model=list[Result])
async def leads(limit:int=Query(100,ge=1,le=200),user=Depends(current_user)):
    await require(user,'crm.read')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    return await db.crm_leads.find({},{'_id':0}).sort('last_activity_at',-1).limit(limit).to_list(limit)

@router.get('/crm/leads/{lead_id}',response_model=Result)
async def lead_detail(lead_id:str,user=Depends(current_user)):
    await require(user,'crm.read')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    lead=await db.crm_leads.find_one({'id':lead_id},{'_id':0})
    if not lead:fail(404,'NOT_FOUND','Lead not found.')
    history=await db.crm_activities.find({'lead_id':lead_id},{'_id':0}).sort('created_at',-1).limit(500).to_list(500)
    return {**lead,'activities':history}

class LeadUpdate(Input):
    stage:Literal['new','contacted','qualified','opportunity','lost']
    notes:str=Field(default='',max_length=2000)

@router.patch('/crm/leads/{lead_id}',response_model=Result)
async def update_lead(lead_id:str,body:LeadUpdate,user=Depends(current_user)):
    await require(user,'crm.write')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    result=await db.crm_leads.update_one({'id':lead_id},{'$set':{'stage':body.stage,'updated_at':now()}})
    if not result.matched_count:fail(404,'NOT_FOUND','Lead not found.')
    activity=document(lead_id=lead_id,source='staff',source_id=user['id'],source_key='staff:'+lead_id+':'+str(now()),
        kind='stage_updated',stage=body.stage,notes=body.notes,created_by=user['id'])
    await db.crm_activities.insert_one(activity)
    await audit(user,'crm.lead_updated','crm_lead',lead_id,after={'stage':body.stage})
    return await db.crm_leads.find_one({'id':lead_id},{'_id':0})

class ConvertLead(Input):
    customer_id:str=Field(min_length=1,max_length=120)

@router.post('/crm/leads/{lead_id}/link-customer',response_model=Result)
async def link_customer(lead_id:str,body:ConvertLead,user=Depends(current_user)):
    """Link a lead to an existing vetted customer; do not bypass customer onboarding."""
    await require(user,'customer.write')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    customer=await db.customers.find_one({'id':body.customer_id,'onboarding_state':'ready'},{'_id':0,'id':1})
    if not customer:fail(404,'CUSTOMER_NOT_FOUND','Create or choose a verified customer first.')
    outcome=await db.crm_leads.update_one({'id':lead_id,'customer_id':None},
        {'$set':{'customer_id':body.customer_id,'stage':'qualified','converted_at':now(),'updated_at':now()}})
    if not outcome.modified_count:fail(409,'LEAD_NOT_AVAILABLE','Lead not found or already linked.')
    await db.crm_activities.insert_one(document(lead_id=lead_id,source='staff',source_id=user['id'],
        source_key='conversion:'+lead_id,kind='linked_customer',customer_id=body.customer_id,created_by=user['id']))
    await audit(user,'crm.lead_linked_customer','crm_lead',lead_id,after={'customer_id':body.customer_id})
    return await lead_detail(lead_id,user)

@router.post('/crm/leads/{lead_id}/convert',response_model=Result)
async def convert_lead(lead_id:str,user=Depends(current_user)):
    """Create a customer through the existing audited onboarding workflow."""
    await require(user,'customer.write')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    lead=await db.crm_leads.find_one({'id':lead_id},{'_id':0})
    if not lead:fail(404,'NOT_FOUND','Lead not found.')
    if lead.get('customer_id'):
        return await lead_detail(lead_id,user)
    email=lead.get('email_normalized') or ''
    query={'onboarding_state':'ready','$or':[]}
    if email:query['$or'].append({'email':email})
    if lead.get('phone_normalized'):query['$or'].append({'phone_normalized':lead['phone_normalized']})
    existing=await db.customers.find_one(query,{'_id':0,'id':1}) if query['$or'] else None
    if existing:fail(409,'CUSTOMER_EXISTS','A matching customer exists. Link this lead to the customer instead.')
    from crm import Customer,create_customer
    name=lead.get('name') or 'Contact'
    business=lead.get('business_name') or name
    customer=await create_customer(Customer(name=name,business_name=business,
        email=email,phone=lead.get('phone') or '',customer_type='business' if lead.get('business_name') else 'individual'),
        user=user,idempotency_key='crm-lead-'+lead_id)
    return await link_customer(lead_id,ConvertLead(customer_id=customer['id']),user)

class PublicAppointmentRequest(Input):
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    phone:str=Field(min_length=7,max_length=40)
    business_name:str=Field(default='',max_length=180)
    requested_at:str=Field(min_length=20,max_length=40)
    location:str=Field(min_length=2,max_length=180)
    purpose:str=Field(min_length=5,max_length=2000)
    privacy_accepted:bool=False
    marketing_consent:bool=False
    @model_validator(mode='after')
    def validate_request(self):
        from datetime import datetime
        if not self.privacy_accepted:raise ValueError('Privacy acknowledgement is required.')
        if len(normalize_phone(self.phone))<7:raise ValueError('Enter a valid phone.')
        try:
            start=datetime.fromisoformat(self.requested_at.replace('Z','+00:00'))
            if start.tzinfo is None or start.utcoffset() is None:raise ValueError()
        except ValueError:raise ValueError('Use a date and time with timezone.')
        return self

@router.post('/public/appointment-requests',response_model=Result)
async def request_appointment(body:PublicAppointmentRequest,request:Request):
    """Request only: staff confirms time separately; no automatic booking is implied."""
    await rate_limit('public-appointment:'+(request.client.host if request.client else 'unknown'),5,3600)
    row=document(**body.model_dump(),status='new',customer_id=None)
    await db.public_appointment_requests.insert_one(row.copy())
    lead=await intake_contact(name=body.name,email=str(body.email),phone=body.phone,
        business_name=body.business_name,source='appointment_request',source_id=row['id'],
        marketing_consent=body.marketing_consent)
    await db.public_appointment_requests.update_one({'id':row['id']},{'$set':{'lead_id':lead['id']}})
    await audit(None,'appointment.public_request_received','public_appointment_request',row['id'])
    return {'ok':True,'request_id':row['id'],'status':'pending_confirmation'}

@router.get('/crm/appointment-requests',response_model=list[Result])
async def list_public_appointment_requests(limit:int=Query(100,ge=1,le=200),user=Depends(current_user)):
    await require(user,'crm.read')
    if not staff(user):fail(403,'FORBIDDEN','CRM is staff only.')
    return await db.public_appointment_requests.find({},{'_id':0}).sort('created_at',-1).limit(limit).to_list(limit)
