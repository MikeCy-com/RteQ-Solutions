"""One-time, recipient-verified marketing opt-in; promotional sending remains disabled."""
import logging
import hashlib
from datetime import datetime,timezone,timedelta
from fastapi import APIRouter,Depends,Request
from pydantic import Field
from core import db,Input,Result,document,now,rate_limit,fail,audit
from auth import crypto
from email_tokens import new_email_action_token,email_action_token_digest

router=APIRouter()
EXPIRY_HOURS=48

class ConsentToken(Input):
    token:str=Field(min_length=32,max_length=200)

async def queue_marketing_confirmation(contact_id,event_id,email):
    """Only an explicitly opted-in *real registration* may call this helper."""
    normalized=str(email or '').strip().lower()
    contact=await db.crm_contacts.find_one(
        {'id':contact_id,'email_key':normalized,'marketing_opt_in_pending':True,
         'marketing_consent':{'$ne':True},'marketing_unsubscribed_at':None},
        {'_id':0,'id':1,'email_key':1})
    if not contact:return False
    # Never issue a consent email for a synthetic CRM lead or an unrelated event.
    registration=await db.event_registrations.find_one(
        {'event_id':event_id,'contact_id':contact_id,'email_key':normalized,
         'marketing_opt_in':True,'status':'registered'},{'_id':0,'id':1})
    if not registration:return False
    await rate_limit('marketing-optin-email:'+hashlib.sha256(normalized.encode()).hexdigest(),2,86400)
    # Do not reissue an already live token for the same contact.
    existing=await db.crm_contacts.find_one(
        {'id':contact_id,'marketing_optin.expires_at':{'$gt':now()}},
        {'_id':0,'id':1})
    if existing:return False
    token=new_email_action_token()
    digest=email_action_token_digest(token)
    expires=(datetime.now(timezone.utc)+timedelta(hours=EXPIRY_HOURS)).isoformat()
    issued=await db.crm_contacts.update_one(
        {'id':contact_id,'email_key':normalized,'marketing_opt_in_pending':True,
         'marketing_consent':{'$ne':True},'marketing_unsubscribed_at':None,
         '$or':[{'marketing_optin':{'$exists':False}},
                {'marketing_optin.expires_at':{'$lte':now()}}]},
        {'$set':{'marketing_optin':{'token_hash':digest,'expires_at':expires,
                                    'event_id':event_id,'email_key':normalized,'created_at':now()}}})
    if not issued.modified_count:return False
    outbox=document(kind='marketing_opt_in',contact_id=contact_id,event_id=event_id,
        recipient_email_key=normalized,token_ciphertext=crypto.encrypt(token.encode()).decode(),
        token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now(),
        delivery_key='marketing-optin:'+contact_id+':'+digest[:24])
    try:
        await db.account_email_outbox.insert_one(outbox.copy())
    except Exception:
        await db.crm_contacts.update_one({'id':contact_id,'marketing_optin.token_hash':digest},
            {'$unset':{'marketing_optin':''}})
        logging.warning('marketing_optin_enqueue_failed')
        return False
    return True

async def pending_confirmation_context(job,token):
    """Worker must revalidate the recipient and one-time digest at send time."""
    contact=await db.crm_contacts.find_one({
        'id':job.get('contact_id'),'email_key':job.get('recipient_email_key'),
        'marketing_opt_in_pending':True,'marketing_consent':{'$ne':True},
        'marketing_unsubscribed_at':None,
        'marketing_optin.token_hash':email_action_token_digest(token),
        'marketing_optin.expires_at':{'$gt':now()}},
        {'_id':0,'id':1,'full_name':1,'email':1})
    if not contact or str(contact.get('email','')).strip().lower()!=job.get('recipient_email_key'):
        return None
    # Do not insert any fake customer or event data.
    registration=await db.event_registrations.find_one({
        'event_id':job.get('event_id'),'contact_id':contact['id'],
        'email_key':job.get('recipient_email_key'),'marketing_opt_in':True,
        'status':{'$in':['registered','attended']}},
        {'_id':0,'id':1,'language':1})
    if not registration:return None
    return {'email':contact['email'],'name':contact.get('full_name') or '',
            'language':registration.get('language','en')}

@router.post('/public/marketing/confirm',response_model=Result)
async def confirm_marketing_optin(body:ConsentToken,request:Request):
    await rate_limit('marketing-confirm-ip:'+(request.client.host if request.client else 'unknown'),15,300)
    digest=email_action_token_digest(body.token)
    row=await db.crm_contacts.find_one({
        'marketing_optin.token_hash':digest,'marketing_optin.expires_at':{'$gt':now()},
        'marketing_opt_in_pending':True,'marketing_consent':{'$ne':True},
        'marketing_unsubscribed_at':None},{'_id':0,'id':1,'email_key':1,'marketing_optin':1})
    if not row:fail(400,'OPTIN_LINK_INVALID','This opt-in confirmation link is invalid or expired.')
    # Consent must remain bound to the exact address and a real opted-in
    # event registration, even if CRM contact details were edited later.
    token_email=(row.get('marketing_optin') or {}).get('email_key')
    event_id=(row.get('marketing_optin') or {}).get('event_id')
    if not token_email or row.get('email_key')!=token_email or not event_id:
        fail(400,'OPTIN_LINK_INVALID','This opt-in confirmation link is invalid or expired.')
    registration=await db.event_registrations.find_one({
        'event_id':event_id,'contact_id':row['id'],'email_key':token_email,
        'marketing_opt_in':True,'status':{'$in':['registered','attended']}},
        {'_id':0,'id':1})
    if not registration:fail(400,'OPTIN_LINK_INVALID','This opt-in confirmation link is invalid or expired.')
    stamp=now()
    result=await db.crm_contacts.update_one(
        {'id':row['id'],'email_key':token_email,'marketing_optin.email_key':token_email,
         'marketing_optin.token_hash':digest,'marketing_optin.event_id':event_id,
         'marketing_optin.expires_at':{'$gt':stamp},
         'marketing_opt_in_pending':True,'marketing_unsubscribed_at':None},
        {'$set':{'marketing_consent':True,'marketing_consent_at':stamp,
                 'marketing_opt_in_pending':False,
                 'marketing_consent_source':'event:'+row['marketing_optin']['event_id'],
                 'marketing_unsubscribe_token_hash':digest,
                 'marketing_unsubscribe_ciphertext':crypto.encrypt(body.token.encode()).decode(),
                 'updated_at':stamp},'$unset':{'marketing_optin':''}})
    if not result.modified_count:
        fail(409,'OPTIN_ALREADY_PROCESSED','This link was already used.')
    await db.crm_activities.insert_one(document(
        contact_id=row['id'],kind='marketing_double_optin_confirmed',source='public',
        summary='Marketing email ownership and opt-in confirmed',
        details={'event_id':row['marketing_optin']['event_id']}))
    return {'confirmed':True,'marketing_delivery_enabled':False}

@router.post('/public/marketing/unsubscribe',response_model=Result)
async def unsubscribe_marketing(body:ConsentToken,request:Request):
    await rate_limit('marketing-unsubscribe-ip:'+(request.client.host if request.client else 'unknown'),30,300)
    digest=email_action_token_digest(body.token)
    stamp=now()
    changed=await db.crm_contacts.find_one_and_update(
        {'marketing_unsubscribe_token_hash':digest},
        {'$set':{'marketing_consent':False,'marketing_opt_in_pending':False,
                 'marketing_unsubscribed_at':stamp,'updated_at':stamp},
         '$unset':{'marketing_optin':'','marketing_unsubscribe_ciphertext':'',
                   'marketing_unsubscribe_token_hash':''}},
        projection={'_id':0,'id':1},return_document=False)
    if not changed:
        # A recipient can withdraw a pending request without confirming first.
        changed=await db.crm_contacts.find_one_and_update(
            {'marketing_optin.token_hash':digest},
            {'$set':{'marketing_consent':False,'marketing_opt_in_pending':False,
                     'marketing_unsubscribed_at':stamp,'updated_at':stamp},
             '$unset':{'marketing_optin':''}},
            projection={'_id':0,'id':1},return_document=False)
    if changed:
        await db.crm_activities.insert_one(document(
            contact_id=changed['id'],kind='marketing_unsubscribed',source='public',
            summary='Marketing consent withdrawn by recipient'))
    # Same response for invalid, old or already-used links.
    return {'unsubscribed':True}
