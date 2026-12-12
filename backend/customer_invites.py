"""Staff-issued email and one-time manual invitations to existing customer records.

A verified mailbox link is a one-time authorization to CREATE or LINK a
customer-only login. No customer records, balances or entitlements are created.
Only the dedicated Super Admin handoff can reveal a new manual link.
"""
import asyncio
import logging
import secrets
from datetime import datetime,timedelta,timezone
from typing import Literal

from argon2.exceptions import VerificationError,VerifyMismatchError
from fastapi import APIRouter,Depends,Request,Response
from pydantic import EmailStr,Field,TypeAdapter,ValidationError
from pymongo.errors import DuplicateKeyError

from auth import current_user,hasher,password_policy,crypto
from core import db,client,Input,Result,document,now,fail,require,audit,rate_limit,staff
from customer360_policy import authorize
from profile import StepUp,step_up,version_condition
from email_delivery import account_action_link,public_app_url
from email_tokens import new_email_action_token,email_action_token_digest

router=APIRouter()
INVITE_TTL_HOURS=48


class IssueCustomerInvite(Input):
    contact_id:str=Field(min_length=1,max_length=120)
    registration_request_id:str|None=Field(default=None,min_length=1,max_length=120)


class ManualInvitation(StepUp):
    contact_id:str=Field(min_length=1,max_length=120)


def can_issue_link(user):
    return 'super_admin' in user.get('roles',[]) and bool(user.get('mfa_enabled'))


class AcceptCustomerInvite(Input):
    token:str=Field(min_length=32,max_length=256)
    email:EmailStr
    name:str=Field(default='',max_length=120)
    password:str=Field(min_length=1,max_length=256)
    confirm_password:str=''
    existing_account:bool=False
    language:Literal['en','el']='en'


def invite_public(row):
    public={**row,'status':'expired'} if row.get('status')=='pending' and row.get('expires_at','')<=now() else row
    return {key:public.get(key) for key in
            ('id','customer_id','contact_id','email','status','delivery_status','created_at','expires_at','sent_at','accepted_at','revoked_at')}


def invite_valid(invite,contact,customer):
    return (bool(invite) and invite.get('status')=='pending'
            and invite.get('expires_at','')>now()
            and bool(contact) and contact.get('customer_id')==invite.get('customer_id')
            and contact.get('email','').casefold()==invite.get('email','').casefold()
            and not contact.get('portal_user_id')
            and 'customer.read' in (contact.get('portal_permissions') or [])
            and bool(customer) and customer.get('status')=='active'
            and customer.get('onboarding_state')!='pending'
            and customer.get('portal_enabled') is not False
            and customer.get('customer_type') in ('individual','business'))


async def invitation_email_context(job,token):
    """Worker rechecks the recipient and the current invitation before SMTP."""
    invite=await db.customer_portal_invites.find_one({'id':job.get('invite_id'),
        'token_hash':email_action_token_digest(token),'status':'pending',
        'expires_at':{'$gt':now()},'delivery_status':'queued'},{'_id':0})
    if not invite:return None
    contact=await db.customer_contacts.find_one({'id':invite['contact_id'],'customer_id':invite['customer_id']},{'_id':0})
    customer=await db.customers.find_one({'id':invite['customer_id']},{'_id':0})
    if not invite_valid(invite,contact,customer):return None
    return {'email':invite['email'],'name':contact['name'],'language':contact.get('language','en')}


async def mark_invitation_sent(invite_id):
    await db.customer_portal_invites.update_one({'id':invite_id,'status':'pending','delivery_status':'queued'},
        {'$set':{'delivery_status':'sent','sent_at':now()}})


async def mark_invitation_delivery_failed(invite_id):
    await db.customer_portal_invites.update_one(
        {'id':invite_id,'status':'pending','delivery_status':'queued'},
        {'$set':{'delivery_status':'failed','updated_at':now()}})


async def mark_invitation_expired(invite_id):
    await db.customer_portal_invites.update_one(
        {'id':invite_id,'status':'pending','expires_at':{'$lte':now()}},
        {'$set':{'status':'expired','updated_at':now()},'$unset':{'token_hash':''}})


async def expire_old_invitations():
    """Expire sent-but-unused links too: their email outbox jobs already exited."""
    current=now()
    return await db.customer_portal_invites.update_many(
        {'status':'pending','expires_at':{'$lte':current}},
        {'$set':{'status':'expired','updated_at':current},
         '$unset':{'token_hash':''}})



@router.get('/customers/{cid}/360/invitations',response_model=Result)
async def list_customer_invitations(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write')
    rows=await db.customer_portal_invites.find({'customer_id':cid},{'_id':0,'token_hash':0}).sort('created_at',-1).limit(60).to_list(60)
    from auth import _managed_mail_ready
    return {'invitations':[invite_public(row) for row in rows],
            'delivery_available':await _managed_mail_ready(),
            'manual_available':can_issue_link(user) and bool(user.get('_session',{}).get('mfa_verified')) and public_app_url().startswith('https://')}


@router.post('/customers/{cid}/360/invitations',response_model=Result)
async def issue_customer_invitation(cid:str,body:IssueCustomerInvite,
                                     request:Request,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write')
    return await _issue(cid,body,user,manual=False)


@router.post('/customers/{cid}/360/invitations/link',response_model=Result)
async def manual_customer_invitation(cid:str,body:ManualInvitation,response:Response,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write')
    if not can_issue_link(user) or not user.get('_session',{}).get('mfa_verified'):
        fail(403,'LINK_RESTRICTED','Manual invitations require a Super Admin with MFA.')
    if not public_app_url().startswith('https://'):
        fail(503,'INVITATION_URL_REQUIRED','Configure the public HTTPS website before creating a link.')
    await step_up(user,body)
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    return await _issue(cid,IssueCustomerInvite(contact_id=body.contact_id),user,manual=True)


async def _issue(cid,body,user,*,manual):
    await rate_limit('customer-invite-staff:'+user['id'],20,3600)
    await rate_limit('customer-invite-contact:'+cid+':'+body.contact_id,4,3600)
    from auth import _managed_mail_ready
    if not manual and not await _managed_mail_ready():
        fail(503,'INVITATION_MAIL_UNAVAILABLE','Configure and test managed SMTP before sending customer invitations.')
    customer=await db.customers.find_one({'id':cid},{'_id':0})
    contact=await db.customer_contacts.find_one({'id':body.contact_id,'customer_id':cid},{'_id':0})
    if not customer or not contact:fail(404,'NOT_FOUND','Contact not found for this customer.')
    if contact.get('portal_user_id'):fail(409,'ALREADY_LINKED','This contact already has a portal account.')
    if 'customer.read' not in (contact.get('portal_permissions') or []):
        fail(409,'CONTACT_ACCESS_REQUIRED','Give this contact Customer read access before inviting them.')
    if customer.get('status')!='active' or customer.get('onboarding_state')=='pending' or customer.get('portal_enabled') is False:
        fail(409,'CUSTOMER_ACCESS_DISABLED','Enable and approve customer portal access before inviting contacts.')
    if customer.get('customer_type') not in ('individual','business'):
        fail(409,'CUSTOMER_TYPE_REQUIRED','Classify this customer before inviting a portal member.')
    email=str(contact.get('email') or '').strip().lower()
    try:
        email=str(TypeAdapter(EmailStr).validate_python(email)).lower()
    except ValidationError:
        fail(422,'EMAIL_REQUIRED','Add a valid email address to this contact.')
    if email==str(__import__('os').environ.get('OWNER_EMAIL') or '').lower():
        fail(409,'STAFF_ACCOUNT_RESTRICTED','Administrative identities cannot be invited as customer members.')
    existing=await db.users.find_one({'email':email},{'_id':0,'roles':1,'account_type':1})
    if existing and (set(existing.get('roles') or [])!={'customer'} or existing.get('account_type') not in (None,customer['customer_type'])):
        fail(409,'ACCOUNT_REVIEW_REQUIRED','This email belongs to a different account type; ask an administrator to review it.')
    if body.registration_request_id:
        from registration_review import require_review
        await require_review(user)
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=1 if manual else INVITE_TTL_HOURS)).isoformat()
    invite=document(customer_id=cid,contact_id=contact['id'],email=email,
                    status='pending',delivery_status='manual' if manual else 'queued',token_hash=email_action_token_digest(token),
                    expires_at=expires,issued_by=user['id'])
    link=account_action_link('/customer-invitation',token) if manual else None
    outbox=None if manual else document(kind='customer_invite',invite_id=invite['id'],
                    token_ciphertext=crypto.encrypt(token.encode()).decode(),
                    token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now())
    hello=await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg')!='isdbgrid':
        fail(503,'TRANSACTIONS_REQUIRED','Customer invitations require a transaction-capable database.')
    async def commit(session):
        if manual:
            fresh=await db.users.find_one({**version_condition(user),'status':'active'},
                {'_id':0,'roles':1,'mfa_enabled':1},session=session)
            if not fresh or not can_issue_link(fresh):
                fail(403,'LINK_RESTRICTED','Sign in again before creating a link.')
        # Recheck the contact within the same atomic operation, including the
        # exact intended recipient, so a concurrently edited address is rejected.
        current_contact=await db.customer_contacts.find_one(
            {'id':contact['id'],'customer_id':cid,'email':contact['email'],
             '$or':[{'portal_user_id':None},{'portal_user_id':{'$exists':False}}]},
            {'_id':0,'id':1,'portal_permissions':1},session=session)
        active_customer=await db.customers.find_one(
            {'id':cid,'status':'active','portal_enabled':{'$ne':False},
             'onboarding_state':{'$ne':'pending'},'customer_type':customer['customer_type']},{'_id':0,'id':1},session=session)
        if not current_contact or not active_customer:
            fail(409,'INVITATION_CHANGED','Customer or contact details changed. Refresh and try again.')
        if 'customer.read' not in (current_contact.get('portal_permissions') or []):
            fail(409,'CONTACT_ACCESS_REQUIRED','Give this contact Customer read access before inviting them.')
        old_pending=await db.customer_portal_invites.find(
            {'customer_id':cid,'contact_id':contact['id'],'status':'pending'},
            {'_id':0,'id':1,'registration_request_id':1},session=session).to_list(10)
        await db.customer_portal_invites.update_many(
            {'customer_id':cid,'contact_id':contact['id'],'status':'pending'},
            {'$set':{'status':'revoked','revoked_at':now()},
             '$unset':{'token_hash':''}},session=session)
        if old_pending:
            # Reviewed invitations cannot be silently replaced by an unrelated direct invitation.
            if any(row.get('registration_request_id') for row in old_pending):
                fail(409,'REGISTRATION_INVITE_PENDING','Revoke the reviewed invitation before issuing a replacement.')
            await db.account_email_outbox.update_many(
                {'kind':'customer_invite','invite_id':{'$in':[row['id'] for row in old_pending]},
                 'state':{'$in':['pending','retry','waiting']}},
                {'$set':{'state':'cancelled','updated_at':now()},
                 '$unset':{'token_ciphertext':''}},session=session)
        if body.registration_request_id:
            # Bind the approved intake to the actual verified contact address;
            # never trust a client-supplied match or grant portal access here.
            review=await db.customer_registration_requests.update_one(
                {'id':body.registration_request_id,'status':'pending','email':email,
                 'account_type':customer['customer_type'],
                 'purge_at':{'$gt':datetime.now(timezone.utc)}},
                {'$set':{'status':'invited','customer_id':cid,'contact_id':contact['id'],
                         'invite_id':invite['id'],'reviewed_by':user['id'],'updated_at':now()}},
                session=session)
            if not review.modified_count:
                fail(409,'REGISTRATION_CHANGED','Request is not pending or does not match the contact email and account type.')
            invite['registration_request_id']=body.registration_request_id
            await audit(user,'customer.registration_approved','registration_request',
                        body.registration_request_id,after={'customer_id':cid,'invite_id':invite['id']},session=session)
        await db.customer_portal_invites.insert_one(invite.copy(),session=session)
        if outbox:
            await db.account_email_outbox.insert_one(outbox.copy(),session=session)
        await audit(user,'customer.portal_invitation_issued','customer',cid,
                    after={'contact_id':contact['id'],'invite_id':invite['id'],'delivery':'manual' if manual else 'email'},session=session)
    try:
        async with await client.start_session() as session:
            await session.with_transaction(commit)
    except DuplicateKeyError:
        fail(409,'INVITATION_CONFLICT','Another invitation is being prepared. Refresh the customer profile.')
    return {'ok':True,'invitation':invite_public(invite),'delivery_queued':not manual,
            **({'invitation_url':link} if manual else {})}

@router.post('/customers/{cid}/360/invitations/{invite_id}/revoke',response_model=Result)
async def revoke_customer_invitation(cid:str,invite_id:str,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write')
    async def commit(session):
        previous=await db.customer_portal_invites.find_one(
            {'id':invite_id,'customer_id':cid,'status':'pending'},{'_id':0,'registration_request_id':1},session=session)
        changed=await db.customer_portal_invites.update_one(
            {'id':invite_id,'customer_id':cid,'status':'pending'},
            {'$set':{'status':'revoked','revoked_at':now()},'$unset':{'token_hash':''}},
            session=session)
        if not changed.modified_count:
            fail(409,'INVITATION_NOT_PENDING','This invitation is no longer pending.')
        await db.account_email_outbox.update_many(
            {'kind':'customer_invite','invite_id':invite_id,
             'state':{'$in':['pending','retry','waiting']}},
            {'$set':{'state':'cancelled','updated_at':now()},
             '$unset':{'token_ciphertext':''}},session=session)
        if previous and previous.get('registration_request_id'):
            await db.customer_registration_requests.update_one(
                {'id':previous['registration_request_id'],'invite_id':invite_id,'status':'invited'},
                {'$set':{'status':'pending','updated_at':now()},'$unset':{'invite_id':'','customer_id':'','contact_id':''}},session=session)
        await audit(user,'customer.portal_invitation_revoked','customer',cid,
                    after={'invite_id':invite_id},session=session)
    async with await client.start_session() as session:
        await session.with_transaction(commit)
    return {'ok':True}


@router.post('/auth/customer-invitations/accept',response_model=Result)
async def accept_customer_invitation(body:AcceptCustomerInvite,request:Request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('customer-invite-accept-ip:'+ip,12,600)
    await rate_limit('customer-invite-accept-token:'+email_action_token_digest(body.token),5,600)
    token_hash=email_action_token_digest(body.token)
    if not body.existing_account:
        if body.password!=body.confirm_password:fail(422,'PASSWORD_MISMATCH','The passwords do not match.')
        password_policy(body.password)
    if not body.existing_account and len(body.name.strip())<2:
        fail(422,'NAME_REQUIRED','Enter your name to activate the account.')
    # Password hashing and database capability checks precede the transaction.
    new_hash=hasher.hash(body.password) if not body.existing_account else None
    hello=await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg')!='isdbgrid':
        fail(503,'TRANSACTIONS_REQUIRED','Account linking requires a transaction-capable database.')
    async def commit(session):
        invite=await db.customer_portal_invites.find_one(
            {'token_hash':token_hash,'status':'pending','delivery_status':{'$in':['sent','manual']},
             'email':str(body.email).lower(),'expires_at':{'$gt':now()}},{'_id':0},session=session)
        if not invite:fail(400,'INVITATION_INVALID','This invitation is invalid, expired, or already used.')
        contact=await db.customer_contacts.find_one(
            {'id':invite['contact_id'],'customer_id':invite['customer_id']},{'_id':0},session=session)
        customer=await db.customers.find_one({'id':invite['customer_id']},{'_id':0},session=session)
        if not invite_valid(invite,contact,customer):
            fail(409,'INVITATION_CHANGED','The contact or customer changed. Ask staff to send a new invitation.')
        existing=await db.users.find_one({'email':invite['email']},{'_id':0},session=session)
        if existing:
            if (not body.existing_account or existing.get('status')!='active'
                or set(existing.get('roles') or [])!={'customer'}
                or not existing.get('email_verified')
                or existing.get('mfa_enabled')
                or existing.get('account_type') not in (None,customer['customer_type'])):
                fail(409,'ACCOUNT_REVIEW_REQUIRED','This address already has an account. Sign in or contact RTEQ support.')
            try:correct=hasher.verify(existing['password_hash'],body.password)
            except (VerifyMismatchError,VerificationError):correct=False
            if not correct:fail(401,'INVALID_CREDENTIALS','Account credentials are incorrect.')
            user_id=existing['id']
        else:
            if body.existing_account:fail(401,'INVALID_CREDENTIALS','Account credentials are incorrect.')
            fresh=document(name=body.name.strip(),email=invite['email'],password_hash=new_hash,
                roles=['customer'],grants=[],denials=[],status='active',
                language=body.language,customer_ids=[customer['id']],
                organization_id=customer['id'],mfa_enabled=False,
                account_type=customer['customer_type'],
                business_approval_state=customer.get('business_approval_state','not_required'),
                email_verified=invite['delivery_status']=='sent',
                email_verification_status='verified' if invite['delivery_status']=='sent' else 'unverified')
            if fresh['email_verified']:fresh['email_verified_at']=now()
            user_id=fresh['id']
        claimed=await db.customer_portal_invites.update_one(
            {'id':invite['id'],'token_hash':token_hash,'status':'pending',
             'delivery_status':invite['delivery_status'],'expires_at':{'$gt':now()}},
            {'$set':{'status':'accepted','accepted_at':now(),'accepted_user_id':user_id},
             '$unset':{'token_hash':''}},session=session)
        if not claimed.modified_count:fail(409,'INVITATION_USED','This invitation was already used.')
        linked=await db.customer_contacts.update_one(
            {'id':contact['id'],'customer_id':customer['id'],'email':contact['email'],
             '$or':[{'portal_user_id':None},{'portal_user_id':{'$exists':False}}]},
            {'$set':{'portal_user_id':user_id,'portal_enabled':True,'portal_access':'enabled',
                     'updated_at':now()},
             '$inc':{'record_version':1}},session=session)
        if not linked.modified_count:fail(409,'INVITATION_CHANGED','The contact was linked by someone else.')
        if invite.get('registration_request_id'):
            changed=await db.customer_registration_requests.update_one(
                {'id':invite['registration_request_id'],'status':'invited','invite_id':invite['id']},
                {'$set':{'status':'activated','updated_at':now()}},session=session)
            if not changed.modified_count:
                fail(409,'REGISTRATION_CHANGED','The registration approval is no longer valid.')
        if existing:
            updated=await db.users.update_one({'id':user_id,'email':invite['email'],'status':'active'},
                {'$addToSet':{'customer_ids':customer['id']},
                 '$inc':{'security_version':1,'record_version':1}},session=session)
            if not updated.matched_count:
                fail(409,'ACCOUNT_CHANGED','Your account changed during activation. Sign in and request a new invitation.')
        else:
            await db.users.insert_one(fresh.copy(),session=session)
        # Auditing the customer membership change is part of the same commit.
        # A database failure must not grant portal access without a trace.
        await audit({'id':user_id,'name':existing.get('name','Customer portal member') if existing else fresh['name']},
            'customer.portal_invitation_accepted','customer',customer['id'],
            after={'invite_id':invite['id'],'contact_id':contact['id'],'user_id':user_id},session=session)
        return {'id':user_id,'customer_id':customer['id'],'invite_id':invite['id']}
    try:
        async with await client.start_session() as session:
            result=await session.with_transaction(commit)
    except DuplicateKeyError:
        fail(409,'ACCOUNT_CONFLICT','This account was updated during invitation acceptance. Sign in or contact RTEQ support.')
    return {'ok':True,'next':'/login'}
