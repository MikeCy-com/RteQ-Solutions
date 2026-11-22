"""Event-scoped, editable operational email automations.

Only actual published registrations can enter this queue. Marketing and SMS are
intentionally NOT dispatched without verified consent and a reviewed provider.
Sending is separately gated by EVENT_AUTOMATION_EMAIL_ENABLED.
"""
import asyncio
import html
import logging
import os
import re
import secrets
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field
from pymongo import ReturnDocument
from core import db, Input, Result, document, now, fail, require, audit
from auth import current_user
from email_delivery import smtp_configured, send_account_email

router = APIRouter()
VARIABLES = ('name', 'event', 'location', 'date', 'time', 'business')
TOKEN = re.compile(r'{{([a-z_]+)}}')
DEFAULT_STEPS = [
    {'id':'confirmation','kind':'operational','channel':'email','enabled':True,'offset_hours':0,
     'subject':{'en':'Registration received: {{event}}','el':'Λάβαμε την εγγραφή σας: {{event}}'},
     'body':{'en':'Hello {{name}},\n\nWe received your registration for {{event}}.\nLocation: {{location}}\nDate: {{date}} at {{time}}.\n\nWe look forward to meeting you.\nRTEQ Team',
             'el':'Γεια σας {{name}},\n\nΛάβαμε την εγγραφή σας για {{event}}.\nΤοποθεσία: {{location}}\nΗμερομηνία: {{date}}, ώρα {{time}}.\n\nΘα χαρούμε να σας δούμε.\nΟμάδα RTEQ'}},
    {'id':'reminder_24h','kind':'operational','channel':'email','enabled':True,'offset_hours':24,
     'subject':{'en':'Reminder: {{event}} is coming up','el':'Υπενθύμιση: {{event}}'},
     'body':{'en':'Hello {{name}},\n\nYour event is approaching.\n{{event}}\n{{location}} — {{date}} at {{time}}.\n\nSee you there!\nRTEQ Team',
             'el':'Γεια σας {{name}},\n\nΗ εκδήλωση πλησιάζει.\n{{event}}\n{{location}} — {{date}}, ώρα {{time}}.\n\nΤα λέμε εκεί!\nΟμάδα RTEQ'}},
    {'id':'pre_event_tips','kind':'marketing','channel':'email','enabled':False,'offset_hours':48,
     'subject':{'en':'Get ready for {{event}}','el':'Ετοιμαστείτε για {{event}}'},
     'body':{'en':'Hello {{name}},\n\nExplore the RTEQ solutions you would like to discuss at {{event}}.',
             'el':'Γεια σας {{name}},\n\nΑνακαλύψτε λύσεις RTEQ που θα θέλατε να συζητήσουμε στην εκδήλωση {{event}}.'}},
]
def defaults(event_id):
    return {'event_id':event_id,'revision':1,'steps':DEFAULT_STEPS,'created_at':now(),'updated_at':now()}

def validate_template(value):
    if not isinstance(value,str) or not 2<=len(value)<=5000:fail(422,'TEMPLATE_INVALID','Enter message text (2-5000 characters).')
    unknown=set(TOKEN.findall(value))-set(VARIABLES)
    if unknown or '{{' in TOKEN.sub('',value) or '}}' in TOKEN.sub('',value):
        fail(422,'TEMPLATE_VARIABLE','Use only the documented registration variables.')

class Step(Input):
    id:str=Field(pattern=r'^[a-z0-9_]{2,40}$')
    kind:Literal['operational','marketing']='operational'
    channel:Literal['email','sms']='email'
    enabled:bool=False
    offset_hours:int=Field(ge=0,le=720)
    subject:dict[str,str]
    body:dict[str,str]
class Settings(Input):
    revision:int=Field(ge=1)
    steps:list[Step]=Field(min_length=1,max_length=10)

def check_steps(steps):
    ids=set()
    for step in steps:
        if step.id in ids:fail(422,'STEP_DUPLICATE','Automation step IDs must be unique.')
        ids.add(step.id)
        if step.kind=='operational' and step.channel!='email' and step.enabled:
            fail(409,'SMS_NOT_CONFIGURED','SMS delivery is not enabled.')
        if step.kind=='marketing' and step.enabled:
            fail(409,'MARKETING_APPROVAL_REQUIRED','Marketing sends require verified opt-in, unsubscribe and approved campaign delivery.')
        for key in ('en','el'):
            subject=step.subject.get(key,'')
            validate_template(subject)
            if '\r' in subject or '\n' in subject or len(subject)>200:
                fail(422,'SUBJECT_INVALID','Subjects must be one line (max 200 characters).')
            validate_template(step.body.get(key,''))
    return [s.model_dump() for s in steps]

async def get_config(event_id):
    row=await db.events.find_one({'id':event_id},{'_id':0,'id':1})
    if not row:fail(404,'EVENT_NOT_FOUND','Event not found.')
    await db.event_automation_configs.update_one({'event_id':event_id},{'$setOnInsert':defaults(event_id)},upsert=True)
    return await db.event_automation_configs.find_one({'event_id':event_id},{'_id':0})

@router.get('/marketing/event-automations',response_model=list[Result])
async def list_automations(user=Depends(current_user)):
    await require(user,'marketing.write')
    events=await db.events.find({},{'_id':0,'id':1,'title':1,'slug':1,'workflow':1}).sort('updated_at',-1).limit(200).to_list(200)
    configs=await db.event_automation_configs.find({},{'_id':0,'event_id':1,'revision':1,'steps':1}).to_list(200)
    by_id={row['event_id']:row for row in configs}
    return [{**event,'automation':by_id.get(event['id'],{'revision':1,'steps':DEFAULT_STEPS})} for event in events]

@router.get('/marketing/event-automations/{event_id}/deliveries',response_model=Result)
async def event_automation_delivery_summary(event_id:str,user=Depends(current_user)):
    await require(user,'marketing.write')
    await get_config(event_id)
    rows=await db.event_automation_jobs.find({'event_id':event_id},
        {'_id':0,'step_id':1,'status':1,'due_at':1,'updated_at':1}
        ).sort('created_at',-1).limit(300).to_list(300)
    counts={}
    for item in rows:counts[item['status']]=counts.get(item['status'],0)+1
    return {'total':await db.event_automation_jobs.count_documents({'event_id':event_id}),
            'recent':rows[:30], 'recent_status_counts':counts,
            'email_send_enabled':await event_email_enabled(),
            'sms_send_enabled':False,'marketing_send_enabled':False}

@router.get('/marketing/event-automations/{event_id}',response_model=Result)
async def get_event_automation(event_id:str,user=Depends(current_user)):
    await require(user,'marketing.write')
    return await get_config(event_id)

@router.put('/marketing/event-automations/{event_id}',response_model=Result)
async def update_event_automation(event_id:str,body:Settings,user=Depends(current_user)):
    await require(user,'marketing.write')
    await get_config(event_id)
    steps=check_steps(body.steps)
    result=await db.event_automation_configs.update_one({'event_id':event_id,'revision':body.revision},
        {'$set':{'steps':steps,'updated_at':now()},'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Automation changed; reload before saving.')
    await audit(user,'marketing.event_automation_updated','event_automation',event_id,after={'steps':[x['id'] for x in steps]})
    return await db.event_automation_configs.find_one({'event_id':event_id},{'_id':0})

def render(template,values):
    return TOKEN.sub(lambda m:values[m.group(1)],template)

def schedule_time(starts,offset):
    try:dt=datetime.fromisoformat(starts.replace('Z','+00:00'))
    except (ValueError,AttributeError):return None
    return dt.astimezone(timezone.utc)-timedelta(hours=offset) if dt.tzinfo else None

async def schedule_registration(record):
    """Idempotent, deterministic queue jobs tied to a real DB registration."""
    # Revised schedules must use the accepted-revision worker, never this path.
    if record.get("contact_required") or record.get("schedule_acceptance_status") in ("pending", "declined", "accepted"):
        return False
    event=await db.events.find_one({'id':record['event_id'],'publication':{'$type':'object'}},{'_id':0,'publication':1})
    if not event:return
    config=await get_config(record['event_id'])
    session=record['session_snapshot']
    start=session.get('starts_at','')
    utcnow=datetime.now(timezone.utc)
    for step in config['steps']:
        if not step['enabled'] or step['kind']!='operational' or step['channel']!='email':continue
        due=utcnow if step['offset_hours']==0 else schedule_time(start,step['offset_hours'])
        if due is None or (step['offset_hours']>0 and due<=utcnow):continue
        key=f"event:{record['id']}:{step['id']}"
        job=document(delivery_key=key,event_id=record['event_id'],registration_id=record['id'],
          step_id=step['id'],status='pending',due_at=due.isoformat(),
          attempts=0,created_at=now())
        await db.event_automation_jobs.update_one({'delivery_key':key},{'$setOnInsert':job},upsert=True)

async def schedule_accepted_revision(record):
    """Queue a newly accepted event revision once, using distinct delivery keys.

    Jobs from the original schedule are never reopened. A changed or withdrawn
    publication leaves this registration pending staff review instead.
    """
    if (record.get('status') != 'registered'
            or record.get('schedule_acceptance_status') != 'accepted'
            or record.get('contact_required')):
        return False
    from event_registration import event_sessions
    from event_rescheduling import session_identity
    event = await db.events.find_one(
        {'id': record['event_id'], 'publication': {'$type': 'object'}},
        {'_id': 0, 'publication': 1})
    if not event or event['publication'].get('event_status') != 'scheduled':
        return False
    current = next((item for item in event_sessions(event['publication'])
                    if item.get('id') == record.get('session_id')), None)
    snapshot = record.get('session_snapshot')
    if not current or session_identity(current) != session_identity(snapshot):
        return False
    starts = schedule_time(current.get('starts_at', ''), 0)
    current_time = datetime.now(timezone.utc)
    if starts is None or starts <= current_time:
        return False
    revision_id = record.get('schedule_response_id')
    if not revision_id:
        return False
    # Preserve the actual acceptance time so downtime cannot send an arbitrarily
    # late 'immediate' confirmation when the worker returns days later.
    try:
        accepted_at = datetime.fromisoformat(
            record['schedule_responded_at'].replace('Z', '+00:00'))
        if accepted_at.tzinfo is None:
            return False
        accepted_at = accepted_at.astimezone(timezone.utc)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False
    config = await get_config(record['event_id'])
    for step in config['steps']:
        if not step['enabled'] or step['kind'] != 'operational' or step['channel'] != 'email':
            continue
        due = accepted_at if step['offset_hours'] == 0 else schedule_time(
            current['starts_at'], step['offset_hours'])
        if due is None or (step['offset_hours'] > 0 and due <= current_time):
            continue
        key = f"event:{record['id']}:accepted:{revision_id}:{step['id']}"
        job = document(delivery_key=key, event_id=record['event_id'],
            registration_id=record['id'], step_id=step['id'],
            schedule_response_id=revision_id, status='pending', due_at=due.isoformat(),
            attempts=0, created_at=now())
        await db.event_automation_jobs.update_one(
            {'delivery_key': key}, {'$setOnInsert': job}, upsert=True)
    return True


async def reconcile_accepted_schedule_notifications():
    """Recover pending notification work after process restarts without resending."""
    cursor = db.event_registrations.find(
        {'status': 'registered', 'schedule_acceptance_status': 'accepted',
         'schedule_notification_pending': True}, {'_id': 0}).limit(25)
    async for record in cursor:
        if await schedule_accepted_revision(record):
            await db.event_registrations.update_one(
                {'id': record['id'], 'status': 'registered',
                 'contact_signature': record['contact_signature'],
                 'schedule_response_id': record['schedule_response_id'],
                 'schedule_acceptance_status': 'accepted',
                 'schedule_notification_pending': True},
                {'$set': {'schedule_notification_pending': False,
                          'schedule_notifications_scheduled_at': now()}})


def registration_values(contact,event,session,language,registration=None):
    locale='el' if language=='el' else 'en'
    localized=lambda obj:(obj or {}).get(locale) or (obj or {}).get('en') or (obj or {}).get('el') or ''
    dt=datetime.fromisoformat(session['starts_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Nicosia'))
    return {'name':(registration or {}).get('full_name') or contact.get('full_name') or '',
      'event':localized(event['title']),'location':localized(session['location']),
      'date':dt.strftime('%d/%m/%Y'),'time':dt.strftime('%H:%M'),
      'business':(registration or {}).get('business_name') or contact.get('business_name') or ''}

def accepted_schedule_confirmation(values, language):
    """Non-promotional receipt for a customer-approved revised event session."""
    if language == 'el':
        return (
            'Επιβεβαίωση νέου προγράμματος: ' + values['event'],
            f"Γεια σας {values['name']},\n\n"
            f"Επιβεβαιώσατε το νέο πρόγραμμα για την εκδήλωση {values['event']}.\n"
            f"Τοποθεσία: {values['location']}\n"
            f"Ημερομηνία: {values['date']}, ώρα {values['time']}.\n\n"
            "Ομάδα RTEQ",
        )
    return (
        'Updated event schedule confirmed: ' + values['event'],
        f"Hello {values['name']},\n\n"
        f"You accepted the updated schedule for {values['event']}.\n"
        f"Location: {values['location']}\n"
        f"Date: {values['date']} at {values['time']}.\n\n"
        "RTEQ Team",
    )


def delivery_allowed(job,registration,config,contact):
    if registration.get('status')!='registered':return False
    if registration.get('contact_required'):return False
    # A staff contact acknowledgement is not customer agreement to a revised session.
    if registration.get('schedule_acceptance_status') in ('pending', 'declined'):return False
    # Block every pre-change job after explicit acceptance of a revision.
    if registration.get('schedule_acceptance_status') == 'accepted':
        if (not registration.get('schedule_response_id')
                or job.get('schedule_response_id') != registration['schedule_response_id']):return False
    elif job.get('schedule_response_id'):return False
    if registration.get('event_id')!=job['event_id']:return False
    if registration.get('contact_id')!=contact.get('id'):return False
    if str(registration.get('email_key') or '').strip().lower()!=str(contact.get('email') or '').strip().lower():return False
    step=next((s for s in config['steps'] if s['id']==job['step_id']),None)
    return bool(step and step['enabled'] and step['kind']=='operational' and step['channel']=='email' and contact.get('email') and registration.get('privacy_accepted_at'))

async def deliver(job):
    registration=await db.event_registrations.find_one({'id':job['registration_id']},{'_id':0})
    if not registration:return 'cancelled'
    contact=await db.crm_contacts.find_one({'id':registration.get('contact_id')},{'_id':0})
    if not contact:return 'cancelled'
    config=await get_config(job['event_id'])
    if not delivery_allowed(job,registration,config,contact):return 'cancelled'
    event=await db.events.find_one({'id':job['event_id'],'publication':{'$type':'object'}},{'_id':0,'publication':1})
    if not event or event['publication'].get('event_status')!='scheduled':return 'cancelled'
    step=next(s for s in config['steps'] if s['id']==job['step_id'])
    # Do not blast old receipts/reminders after a mail outage or late activation.
    try:due=datetime.fromisoformat(job['due_at'].replace('Z','+00:00'))
    except (ValueError,AttributeError,KeyError):return 'needs_review'
    grace=timedelta(hours=6 if step['offset_hours']==0 else 1)
    if datetime.now(timezone.utc)>due+grace:
        return 'needs_review' if job.get('schedule_response_id') else 'expired'
    session=registration['session_snapshot']
    from event_registration import event_sessions
    current_session=next((item for item in event_sessions(event['publication']) if item['id']==registration['session_id']),None)
    if not current_session or current_session.get('starts_at')!=session.get('starts_at') or current_session.get('location')!=session.get('location'):
        # Changed venue/time must be reviewed and registrant notified manually first.
        return 'needs_review'
    starts=schedule_time(session.get('starts_at',''),0)
    if starts is None or starts<=datetime.now(timezone.utc):return 'cancelled'
    lang='el' if registration.get('language')=='el' else 'en'
    values=registration_values(contact,event['publication'],session,lang,registration)
    if job.get('schedule_response_id') and job['step_id'] == 'confirmation' and step['offset_hours'] == 0:
        subject, body = accepted_schedule_confirmation(values, lang)
    else:
        subject = render(step['subject'][lang], values)
        body = render(step['body'][lang], values)
    subject = subject.replace('\r', ' ').replace('\n', ' ')[:200]
    await send_account_email(contact['email'],subject,body,'<div style="white-space:pre-line">'+html.escape(body)+'</div>')
    return 'sent'

def stale_send_cutoff(reference=None):
    """Leases are not retried: ambiguous acceptance requires review."""
    point=reference or datetime.now(timezone.utc)
    return (point-timedelta(minutes=5)).isoformat()

async def quarantine_stale_sends():
    """Recover interrupted workers without ever re-sending an ambiguous email."""
    instant=now()
    result=await db.event_automation_jobs.update_many(
        {'status':'sending','updated_at':{'$lte':stale_send_cutoff()}},
        {'$set':{'status':'needs_review','updated_at':instant,
                 'review_reason':'worker_interrupted_delivery_unknown'},
         '$unset':{'lease_token':''}})
    if result.modified_count:
        logging.warning('event_automation_ambiguous_jobs_quarantined count=%d',result.modified_count)
    return result.modified_count

async def run_event_automation_worker():
    """One leased job at a time; disabled unless explicitly enabled in private environment."""
    while True:
        try:
            await quarantine_stale_sends()
            from event_schedule_acceptance import quarantine_interrupted_schedule_offers
            await quarantine_interrupted_schedule_offers()
            from delivery_settings import event_email_enabled
            if not await event_email_enabled():
                await asyncio.sleep(10);continue
            # Accepted revisions are durable even if the API process crashed
            # immediately after recording the customer's response.
            await reconcile_accepted_schedule_notifications()
            lease=secrets.token_urlsafe(18);instant=now()
            job=await db.event_automation_jobs.find_one_and_update(
                {'status':'pending','due_at':{'$lte':instant}},
                {'$set':{'status':'sending','lease_token':lease,'updated_at':instant},'$inc':{'attempts':1}},
                sort=[('due_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0})
            if not job:await asyncio.sleep(5);continue
            try:
                outcome=await deliver(job)
            except Exception as exc:
                logging.warning('event_automation_delivery_failed type=%s',type(exc).__name__)
                # A provider timeout can happen after acceptance: require manual review, do not blindly resend.
                outcome='needs_review'
            await db.event_automation_jobs.update_one({'id':job['id'],'lease_token':lease},
                {'$set':{'status':outcome,'updated_at':now()},'$unset':{'lease_token':''}})
        except asyncio.CancelledError:raise
        except Exception as exc:
            logging.warning('event_automation_worker_failed type=%s',type(exc).__name__)
            await asyncio.sleep(10)
