"""Duplicate-safe CRM registration matching and verified first-time portal invitations.

An email or VIES/VAT match is evidence for review, not authorization to access
another customer's orders, wallet or tools. No duplicate CRM profile is created.
"""
import logging,re
from datetime import datetime,timedelta,timezone
from typing import Literal
from fastapi import APIRouter,Depends,Query,Request
from pydantic import Field,EmailStr
from pymongo.errors import DuplicateKeyError
from core import db,document,now,digest,Input,Result,fail,require,audit,staff,rate_limit
from auth import current_user
from email_tokens import new_email_action_token,email_action_token_digest

router=APIRouter()

def normalize_signup_email(value):
    return str(value or '').strip().casefold()

async def find_crm_matches(email,vat_number=''):
    """Return bounded internal candidates, never expose customer identities publicly."""
    email=normalize_signup_email(email)
    email_query={'$regex':'^'+re.escape(email)+'
    if vat_number:conditions.append({'vat_number':vat_number})
    if not conditions:return []
    customer_rows=await db.customers.find({'$or':conditions,
        'onboarding_state':{'$ne':'pending'},
        'registration_review_state':{'$nin':['pending','rejected','linked']}},
        {'_id':0,'id':1,'email':1,'vat_number':1}).limit(25).to_list(25)
    contact_rows=(await db.customer_contacts.find({'email':email_query},
        {'_id':0,'customer_id':1}).limit(25).to_list(25)) if email else []
    candidates={}
    for row in customer_rows:
        cid=row.get('id')
        if not cid:continue
        candidates[cid]={'customer_id':cid,
                         'email_match':normalize_signup_email(row.get('email'))==email,
                         'vat_match':bool(vat_number and row.get('vat_number')==vat_number)}
    for row in contact_rows:
        cid=row.get('customer_id')
        if cid:
            if cid not in candidates:
                candidates[cid]={'customer_id':cid,'email_match':False,'vat_match':False}
            candidates[cid]['email_match']=True
    return list(candidates.values())[:30]

async def _reviewer(user):
    if not staff(user) or not set(user.get('roles',[]))&{'admin','super_admin'}:
        fail(403,'ADMIN_REQUIRED','Registration matching is restricted to RTEQ administrators.')
    for permission in ('customer.read','customer.write','customer.settings.write'):
        await require(user,permission)

async def queue_match_verification(request):
    """One-use 48-hour email proof, queued in the managed SMTP outbox."""
    from auth import crypto
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
    changed=await db.registration_match_requests.update_one(
        {'id':request['id'],'state':'pending','email_verified':False},
        {'$set':{'email_verification':{
            'token_hash':email_action_token_digest(token),'expires_at':expires,
            'created_at':now()},'updated_at':now()}})
    if not changed.modified_count:return False
    await db.account_email_outbox.insert_one(document(
        kind='match_verify',match_request_id=request['id'],
        token_ciphertext=crypto.encrypt(token.encode()).decode(),
        token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now()))
    return True

async def receive_existing_match(name,email,account_type,candidates,vat_number='',language='en'):
    """Idempotently lodge an administrator decision; never link by lookup alone."""
    email=normalize_signup_email(email)
    key=digest('crm-registration-match:'+email+':'+vat_number)
    case=document(request_key=key,source='website',state='pending',name=name,
        email=email,account_type=account_type,vat_number=vat_number,
        candidate_customer_ids=sorted({c['customer_id'] for c in candidates}),
        matched_by_email=any(c['email_match'] for c in candidates),
        matched_by_vat=any(c['vat_match'] for c in candidates),
        language=language,email_verified=False,record_version=1)
    created=False
    try:
        await db.registration_match_requests.insert_one(case.copy())
        created=True
    except DuplicateKeyError:
        pass
    row=case if created else await db.registration_match_requests.find_one(
        {'request_key':key},{'_id':0})
    if not row:return {'registration_status':'existing_profile_review'}
    if created:
        try:await queue_match_verification(row)
        except Exception as exc:
            logging.warning('crm_match_verification_queue_failed error_type=%s',
                            type(exc).__name__)
        try:
            from notification_center import notify
            await notify('customer.registration_match',row['id'],
                summary='Existing customer match requires identity review',
                recipient_roles=['admin','super_admin'],
                source_event_id='registration-match:'+row['id'])
        except Exception as exc:
            logging.warning('crm_match_staff_alert_failed error_type=%s',type(exc).__name__)
    return {'registration_status':'existing_profile_review'}

class MatchProof(Input):
    token:str=Field(min_length=32,max_length=100)

class MatchResend(Input):
    email:EmailStr

@router.post('/auth/registration-match/resend-verification',response_model=Result)
async def resend_match_verification(body:MatchResend,request:Request):
    ip=request.client.host if request.client else 'unknown'
    email=normalize_signup_email(body.email)
    await rate_limit('crm-match-resend-ip:'+ip,10,300)
    await rate_limit('crm-match-resend-mail:'+email,3,3600)
    pending=await db.registration_match_requests.find_one({
        'email':email,'state':'pending','email_verified':False},
        {'_id':0,'id':1},sort=[('created_at',-1)])
    if pending:
        try:await queue_match_verification(pending)
        except Exception as exc:
            logging.warning('crm_match_resend_failed error_type=%s',type(exc).__name__)
    # Never confirm to an unauthenticated caller whether the email matched.
    return {'ok':True}

@router.post('/auth/registration-match/verify-email',response_model=Result)
async def verify_match_email(body:MatchProof,request:Request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('crm-match-verify-ip:'+ip,20,300)
    key=email_action_token_digest(body.token)
    case=await db.registration_match_requests.find_one({
        'email_verification.token_hash':key,
        'email_verification.expires_at':{'$gt':now()},
        'state':'pending','email_verified':False},
        {'_id':0,'id':1})
    if not case:fail(400,'MATCH_EMAIL_INVALID','This verification link is invalid or expired.')
    changed=await db.registration_match_requests.update_one({
        'id':case['id'],'email_verification.token_hash':key,'state':'pending',
        'email_verified':False},
        {'$set':{'email_verified':True,'email_verified_at':now(),'updated_at':now()},
         '$unset':{'email_verification':''},'$inc':{'record_version':1}})
    if changed.modified_count!=1:fail(400,'MATCH_EMAIL_INVALID','This verification link has already been used.')
    try:
        from notification_center import notify
        await notify('customer.registration_match_verified',case['id'],
            summary='Existing customer request: email verified, identity review required',
            recipient_roles=['admin','super_admin'],
            source_event_id='registration-match-verified:'+case['id'])
    except Exception as exc:
        logging.warning('crm_match_verification_alert_failed error_type=%s',type(exc).__name__)
    return {'ok':True}

@router.get('/admin/registration-matches',response_model=Result)
async def list_matches(state:Literal['pending','approved','rejected']='pending',
                       limit:int=Query(50,ge=1,le=100),user=Depends(current_user)):
    await _reviewer(user)
    query={'state':state}
    rows=await db.registration_match_requests.find(query,{
        '_id':0,'id':1,'name':1,'email':1,'created_at':1,
        'email_verified':1,'account_type':1,'matched_by_email':1,'matched_by_vat':1,
        'record_version':1,'state':1}).sort('created_at',-1).limit(limit).to_list(limit)
    return {'items':rows,'total':await db.registration_match_requests.count_documents(query)}

@router.get('/admin/registration-matches/{request_id}',response_model=Result)
async def match_detail(request_id:str,user=Depends(current_user)):
    await _reviewer(user)
    row=await db.registration_match_requests.find_one({'id':request_id},{'_id':0})
    if not row:fail(404,'MATCH_NOT_FOUND','Registration match request not found.')
    ids=row.get('candidate_customer_ids') or []
    matches=await db.customers.find({'id':{'$in':ids}},{
        '_id':0,'id':1,'business_name':1,'email':1,'vat_number':1,
        'customer_type':1,'business_approval_state':1,'status':1
    }).limit(30).to_list(30)
    row.pop('email_verification',None)
    return {'request':row,'candidates':matches}

class MatchDecision(Input):
    action:Literal['approve','reject']
    target_customer_id:str|None=None
    confirm_identity_verified:bool=False
    reason:str=Field(min_length=10,max_length=1000)
    record_version:int=Field(ge=1)

@router.post('/admin/registration-matches/{request_id}/decision',response_model=Result)
async def decide_match(request_id:str,body:MatchDecision,user=Depends(current_user)):
    await _reviewer(user)
    case=await db.registration_match_requests.find_one({'id':request_id,'state':'pending'},
        {'_id':0})
    if not case:fail(409,'MATCH_ALREADY_REVIEWED','This request is no longer pending.')
    if case.get('record_version',1)!=body.record_version:
        fail(409,'VERSION_CONFLICT','The request changed. Refresh before deciding.')
    if body.action=='reject':
        changed=await db.registration_match_requests.update_one(
            {'id':request_id,'state':'pending','record_version':body.record_version},
            {'$set':{'state':'rejected','reviewed_by':user['id'],
                     'review_reason':body.reason,'reviewed_at':now(),'updated_at':now()},
             '$inc':{'record_version':1}})
        if changed.modified_count!=1:fail(409,'VERSION_CONFLICT','The request changed.')
        await audit(user,'registration_match.rejected','registration_match',request_id,
            after={'reason':body.reason})
        return {'id':request_id,'state':'rejected'}
    if not case.get('email_verified') or not body.confirm_identity_verified:
        fail(409,'IDENTITY_VERIFICATION_REQUIRED',
             'Verify the new email and confirm the applicant is authorized by the existing customer.')
    target_id=body.target_customer_id
    if not target_id or target_id not in case.get('candidate_customer_ids',[]):
        fail(422,'INVALID_MATCH_TARGET','Select a matched customer record.')
    target=await db.customers.find_one({'id':target_id,'status':'active',
        'onboarding_state':{'$ne':'pending'},
        'registration_review_state':{'$nin':['pending','rejected','linked']}},
        {'_id':0,'id':1,'customer_type':1,'business_approval_state':1,'name':1})
    if not target:fail(409,'TARGET_UNAVAILABLE','The matching customer is unavailable.')
    if await db.users.find_one({'email':case['email']},{'_id':0,'id':1}):
        fail(409,'ACCOUNT_ALREADY_EXISTS','Use the existing account sign-in/recovery workflow.')
    # Never create a password on behalf of the applicant.
    # Reserve an inactive passwordless portal user and a one-use email token.
    from auth import crypto
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
    new_user=document(name=case['name'],email=case['email'],
        roles=['customer'],grants=[],denials=[],status='pending_activation',
        language=case.get('language','en'),customer_ids=[target_id],
        organization_id=target_id,account_type=target.get('customer_type','individual'),
        business_approval_state=target.get('business_approval_state','not_required'),
        registration_source='crm_match',registration_review_state='approved',
        email_verified=True,email_verification_status='verified',email_verified_at=now(),
        account_setup_pending=True,security_version=1,
        first_login={'token_hash':email_action_token_digest(token),
                     'expires_at':expires,'created_at':now()})
    # A single Mongo transaction atomically links the new login to the already
    # existing profile and marks the request processed. No CRM/wallet mutation.
    from core import client
    hello=await client.admin.command('hello')
    if not (hello.get('setName') or hello.get('msg')=='isdbgrid'):
        fail(503,'TRANSACTIONS_REQUIRED','First-time account linking requires transaction-capable MongoDB.')
    async def commit(tx):
        existing=await db.users.find_one({'email':case['email']},
                                         {'_id':0,'id':1},session=tx)
        if existing:fail(409,'ACCOUNT_ALREADY_EXISTS','An account already exists.')
        result=await db.registration_match_requests.update_one(
            {'id':request_id,'state':'pending','record_version':body.record_version,
             'email_verified':True},
            {'$set':{'state':'approved','linked_customer_id':target_id,
                     'linked_user_id':new_user['id'],'reviewed_by':user['id'],
                     'review_reason':body.reason,'reviewed_at':now(),'updated_at':now()},
             '$inc':{'record_version':1}},session=tx)
        if result.modified_count!=1:fail(409,'VERSION_CONFLICT','Request was changed.')
        await db.users.insert_one(new_user.copy(),session=tx)
        await db.account_email_outbox.insert_one(document(
            kind='invite',user_id=new_user['id'],
            token_ciphertext=crypto.encrypt(token.encode()).decode(),
            token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now()),
            session=tx)
        return {'id':request_id,'state':'approved','customer_id':target_id,
                'invitation_queued':True}
    async with await client.start_session() as session:
        saved=await session.with_transaction(commit)
    await audit(user,'registration_match.approved','registration_match',request_id,
                after={'customer_id':target_id,'reason':body.reason})
    return saved
,'$options':'i'} if email else None
    conditions=([{'email':email_query}] if email_query else [])
    if vat_number:conditions.append({'vat_number':vat_number})
    if not conditions:return []
    customer_rows=await db.customers.find({'$or':conditions,
        'onboarding_state':{'$ne':'pending'},
        'registration_review_state':{'$nin':['pending','rejected','linked']}},
        {'_id':0,'id':1,'email':1,'vat_number':1}).limit(25).to_list(25)
    contact_rows=(await db.customer_contacts.find({'email':email},
        {'_id':0,'customer_id':1}).limit(25).to_list(25)) if email else []
    candidates={}
    for row in customer_rows:
        cid=row.get('id')
        if not cid:continue
        candidates[cid]={'customer_id':cid,
                         'email_match':normalize_signup_email(row.get('email'))==email,
                         'vat_match':bool(vat_number and row.get('vat_number')==vat_number)}
    for row in contact_rows:
        cid=row.get('customer_id')
        if cid:
            if cid not in candidates:
                candidates[cid]={'customer_id':cid,'email_match':False,'vat_match':False}
            candidates[cid]['email_match']=True
    return list(candidates.values())[:30]

async def _reviewer(user):
    if not staff(user) or not set(user.get('roles',[]))&{'admin','super_admin'}:
        fail(403,'ADMIN_REQUIRED','Registration matching is restricted to RTEQ administrators.')
    for permission in ('customer.read','customer.write','customer.settings.write'):
        await require(user,permission)

async def queue_match_verification(request):
    """One-use 48-hour email proof, queued in the managed SMTP outbox."""
    from auth import crypto
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
    changed=await db.registration_match_requests.update_one(
        {'id':request['id'],'state':'pending','email_verified':False},
        {'$set':{'email_verification':{
            'token_hash':email_action_token_digest(token),'expires_at':expires,
            'created_at':now()},'updated_at':now()}})
    if not changed.modified_count:return False
    await db.account_email_outbox.insert_one(document(
        kind='match_verify',match_request_id=request['id'],
        token_ciphertext=crypto.encrypt(token.encode()).decode(),
        token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now()))
    return True

async def receive_existing_match(name,email,account_type,candidates,vat_number='',language='en'):
    """Idempotently lodge an administrator decision; never link by lookup alone."""
    email=normalize_signup_email(email)
    key=digest('crm-registration-match:'+email+':'+vat_number)
    case=document(request_key=key,source='website',state='pending',name=name,
        email=email,account_type=account_type,vat_number=vat_number,
        candidate_customer_ids=sorted({c['customer_id'] for c in candidates}),
        matched_by_email=any(c['email_match'] for c in candidates),
        matched_by_vat=any(c['vat_match'] for c in candidates),
        language=language,email_verified=False,record_version=1)
    created=False
    try:
        await db.registration_match_requests.insert_one(case.copy())
        created=True
    except DuplicateKeyError:
        pass
    row=case if created else await db.registration_match_requests.find_one(
        {'request_key':key},{'_id':0})
    if not row:return {'registration_status':'existing_profile_review'}
    if created:
        try:await queue_match_verification(row)
        except Exception as exc:
            logging.warning('crm_match_verification_queue_failed error_type=%s',
                            type(exc).__name__)
        try:
            from notification_center import notify
            await notify('customer.registration_match',row['id'],
                summary='Existing customer match requires identity review',
                recipient_roles=['admin','super_admin'],
                source_event_id='registration-match:'+row['id'])
        except Exception as exc:
            logging.warning('crm_match_staff_alert_failed error_type=%s',type(exc).__name__)
    return {'registration_status':'existing_profile_review'}

class MatchProof(Input):
    token:str=Field(min_length=32,max_length=100)

class MatchResend(Input):
    email:EmailStr

@router.post('/auth/registration-match/resend-verification',response_model=Result)
async def resend_match_verification(body:MatchResend,request:Request):
    ip=request.client.host if request.client else 'unknown'
    email=normalize_signup_email(body.email)
    await rate_limit('crm-match-resend-ip:'+ip,10,300)
    await rate_limit('crm-match-resend-mail:'+email,3,3600)
    pending=await db.registration_match_requests.find_one({
        'email':email,'state':'pending','email_verified':False},
        {'_id':0,'id':1},sort=[('created_at',-1)])
    if pending:
        try:await queue_match_verification(pending)
        except Exception as exc:
            logging.warning('crm_match_resend_failed error_type=%s',type(exc).__name__)
    # Never confirm to an unauthenticated caller whether the email matched.
    return {'ok':True}

@router.post('/auth/registration-match/verify-email',response_model=Result)
async def verify_match_email(body:MatchProof,request:Request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('crm-match-verify-ip:'+ip,20,300)
    key=email_action_token_digest(body.token)
    case=await db.registration_match_requests.find_one({
        'email_verification.token_hash':key,
        'email_verification.expires_at':{'$gt':now()},
        'state':'pending','email_verified':False},
        {'_id':0,'id':1})
    if not case:fail(400,'MATCH_EMAIL_INVALID','This verification link is invalid or expired.')
    changed=await db.registration_match_requests.update_one({
        'id':case['id'],'email_verification.token_hash':key,'state':'pending',
        'email_verified':False},
        {'$set':{'email_verified':True,'email_verified_at':now(),'updated_at':now()},
         '$unset':{'email_verification':''},'$inc':{'record_version':1}})
    if changed.modified_count!=1:fail(400,'MATCH_EMAIL_INVALID','This verification link has already been used.')
    try:
        from notification_center import notify
        await notify('customer.registration_match_verified',case['id'],
            summary='Existing customer request: email verified, identity review required',
            recipient_roles=['admin','super_admin'],
            source_event_id='registration-match-verified:'+case['id'])
    except Exception as exc:
        logging.warning('crm_match_verification_alert_failed error_type=%s',type(exc).__name__)
    return {'ok':True}

@router.get('/admin/registration-matches',response_model=Result)
async def list_matches(state:Literal['pending','approved','rejected']='pending',
                       limit:int=Query(50,ge=1,le=100),user=Depends(current_user)):
    await _reviewer(user)
    query={'state':state}
    rows=await db.registration_match_requests.find(query,{
        '_id':0,'id':1,'name':1,'email':1,'created_at':1,
        'email_verified':1,'account_type':1,'matched_by_email':1,'matched_by_vat':1,
        'record_version':1,'state':1}).sort('created_at',-1).limit(limit).to_list(limit)
    return {'items':rows,'total':await db.registration_match_requests.count_documents(query)}

@router.get('/admin/registration-matches/{request_id}',response_model=Result)
async def match_detail(request_id:str,user=Depends(current_user)):
    await _reviewer(user)
    row=await db.registration_match_requests.find_one({'id':request_id},{'_id':0})
    if not row:fail(404,'MATCH_NOT_FOUND','Registration match request not found.')
    ids=row.get('candidate_customer_ids') or []
    matches=await db.customers.find({'id':{'$in':ids}},{
        '_id':0,'id':1,'business_name':1,'email':1,'vat_number':1,
        'customer_type':1,'business_approval_state':1,'status':1
    }).limit(30).to_list(30)
    row.pop('email_verification',None)
    return {'request':row,'candidates':matches}

class MatchDecision(Input):
    action:Literal['approve','reject']
    target_customer_id:str|None=None
    confirm_identity_verified:bool=False
    reason:str=Field(min_length=10,max_length=1000)
    record_version:int=Field(ge=1)

@router.post('/admin/registration-matches/{request_id}/decision',response_model=Result)
async def decide_match(request_id:str,body:MatchDecision,user=Depends(current_user)):
    await _reviewer(user)
    case=await db.registration_match_requests.find_one({'id':request_id,'state':'pending'},
        {'_id':0})
    if not case:fail(409,'MATCH_ALREADY_REVIEWED','This request is no longer pending.')
    if case.get('record_version',1)!=body.record_version:
        fail(409,'VERSION_CONFLICT','The request changed. Refresh before deciding.')
    if body.action=='reject':
        changed=await db.registration_match_requests.update_one(
            {'id':request_id,'state':'pending','record_version':body.record_version},
            {'$set':{'state':'rejected','reviewed_by':user['id'],
                     'review_reason':body.reason,'reviewed_at':now(),'updated_at':now()},
             '$inc':{'record_version':1}})
        if changed.modified_count!=1:fail(409,'VERSION_CONFLICT','The request changed.')
        await audit(user,'registration_match.rejected','registration_match',request_id,
            after={'reason':body.reason})
        return {'id':request_id,'state':'rejected'}
    if not case.get('email_verified') or not body.confirm_identity_verified:
        fail(409,'IDENTITY_VERIFICATION_REQUIRED',
             'Verify the new email and confirm the applicant is authorized by the existing customer.')
    target_id=body.target_customer_id
    if not target_id or target_id not in case.get('candidate_customer_ids',[]):
        fail(422,'INVALID_MATCH_TARGET','Select a matched customer record.')
    target=await db.customers.find_one({'id':target_id,'status':'active',
        'onboarding_state':{'$ne':'pending'},
        'registration_review_state':{'$nin':['pending','rejected','linked']}},
        {'_id':0,'id':1,'customer_type':1,'business_approval_state':1,'name':1})
    if not target:fail(409,'TARGET_UNAVAILABLE','The matching customer is unavailable.')
    if await db.users.find_one({'email':case['email']},{'_id':0,'id':1}):
        fail(409,'ACCOUNT_ALREADY_EXISTS','Use the existing account sign-in/recovery workflow.')
    # Never create a password on behalf of the applicant.
    # Reserve an inactive passwordless portal user and a one-use email token.
    from auth import crypto
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
    new_user=document(name=case['name'],email=case['email'],
        roles=['customer'],grants=[],denials=[],status='pending_activation',
        language=case.get('language','en'),customer_ids=[target_id],
        organization_id=target_id,account_type=target.get('customer_type','individual'),
        business_approval_state=target.get('business_approval_state','not_required'),
        registration_source='crm_match',registration_review_state='approved',
        email_verified=True,email_verification_status='verified',email_verified_at=now(),
        account_setup_pending=True,security_version=1,
        first_login={'token_hash':email_action_token_digest(token),
                     'expires_at':expires,'created_at':now()})
    # A single Mongo transaction atomically links the new login to the already
    # existing profile and marks the request processed. No CRM/wallet mutation.
    from core import client
    hello=await client.admin.command('hello')
    if not (hello.get('setName') or hello.get('msg')=='isdbgrid'):
        fail(503,'TRANSACTIONS_REQUIRED','First-time account linking requires transaction-capable MongoDB.')
    async def commit(tx):
        existing=await db.users.find_one({'email':case['email']},
                                         {'_id':0,'id':1},session=tx)
        if existing:fail(409,'ACCOUNT_ALREADY_EXISTS','An account already exists.')
        result=await db.registration_match_requests.update_one(
            {'id':request_id,'state':'pending','record_version':body.record_version,
             'email_verified':True},
            {'$set':{'state':'approved','linked_customer_id':target_id,
                     'linked_user_id':new_user['id'],'reviewed_by':user['id'],
                     'review_reason':body.reason,'reviewed_at':now(),'updated_at':now()},
             '$inc':{'record_version':1}},session=tx)
        if result.modified_count!=1:fail(409,'VERSION_CONFLICT','Request was changed.')
        await db.users.insert_one(new_user.copy(),session=tx)
        await db.account_email_outbox.insert_one(document(
            kind='invite',user_id=new_user['id'],
            token_ciphertext=crypto.encrypt(token.encode()).decode(),
            token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now()),
            session=tx)
        return {'id':request_id,'state':'approved','customer_id':target_id,
                'invitation_queued':True}
    async with await client.start_session() as session:
        saved=await session.with_transaction(commit)
    await audit(user,'registration_match.approved','registration_match',request_id,
                after={'customer_id':target_id,'reason':body.reason})
    return saved
