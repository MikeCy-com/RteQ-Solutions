"""Single-use invitation onboarding for EXISTING CRM customers.

No customer or wallet is created: an authenticated identity is attached to the
imported customer ID. Never return invitation bearer tokens in list endpoints.
"""
from datetime import datetime, timezone, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import EmailStr, Field
from pymongo.errors import DuplicateKeyError

from auth import current_user, hasher, password_policy, crypto
from core import db, client, Input, Result, document, now, fail, audit, require, rate_limit
from email_tokens import new_email_action_token, email_action_token_digest
from email_delivery import smtp_configured, account_action_link

router=APIRouter()
DEFAULTS={'enabled':True,'expiry_hours':72,'max_bulk':25}
BASIC_PORTAL_PERMISSIONS=['customer.read','tools.read','licenses.read','support.read','file.read','message.read']

class InvitationSettings(Input):
    enabled:bool=True
    expiry_hours:int=Field(default=72,ge=24,le=168)
    max_bulk:int=Field(default=25,ge=1,le=25)

class NewInvitation(Input):
    contact_id:str|None=None
    language:Literal['en','el']='en'
    show_one_time_link:bool=False
    delivery:Literal['email','manual']='email'

class BulkInvitations(Input):
    customer_ids:list[str]=Field(min_length=1,max_length=25)
    language:Literal['en','el']='en'

class InvitationToken(Input):
    token:str=Field(min_length=32,max_length=128)

class AcceptInvitation(InvitationToken):
    name:str=Field(min_length=2,max_length=120)
    password:str=Field(min_length=12,max_length=256)
    confirm_password:str=Field(min_length=12,max_length=256)

async def require_invite_admin(user):
    await require(user,'customer.settings.write')
    if not set(user.get('roles',[]))&{'super_admin','admin'}:
        fail(403,'INVITE_ADMIN_ONLY','An RTEQ administrator must manage customer invitations.')

async def invitation_settings():
    row=await db.customer_invitation_settings.find_one({'id':'global'},{'_id':0})
    return {**DEFAULTS,**{key:row[key] for key in DEFAULTS if row and key in row}}

@router.get('/admin/customer-invitations/settings',response_model=Result)
async def get_settings(user=Depends(current_user)):
    await require_invite_admin(user)
    return {**await invitation_settings(),'smtp_ready':smtp_configured()}

@router.put('/admin/customer-invitations/settings',response_model=Result)
async def put_settings(body:InvitationSettings,user=Depends(current_user)):
    await require_invite_admin(user)
    if 'super_admin' not in user.get('roles',[]):
        fail(403,'OWNER_REQUIRED','Only the Super Admin may change invitation policy.')
    await db.customer_invitation_settings.update_one({'id':'global'},
        {'$set':{**body.model_dump(),'updated_at':now(),'updated_by':user['id']}},upsert=True)
    await audit(user,'customer.invitation_policy_changed','settings','global',
                after={'enabled':body.enabled,'expiry_hours':body.expiry_hours,'max_bulk':body.max_bulk})
    return {**body.model_dump(),'smtp_ready':smtp_configured()}

async def eligible_recipient(cid,contact_id=None):
    customer=await db.customers.find_one({'id':cid},{'_id':0,
        'id':1,'business_name':1,'name':1,'email':1,'status':1,'customer_type':1,'portal_enabled':1,
        'business_approval_state':1,'source':1})
    if not customer:fail(404,'NOT_FOUND','Customer does not exist.')
    if customer.get('status')!='active' or (customer.get('portal_enabled') is False and customer.get('source')!='legacy_import'):
        fail(409,'CUSTOMER_NOT_ELIGIBLE','Activate the CRM customer and allow portal access before inviting.')
    if contact_id:
        contact=await db.customer_contacts.find_one({'id':contact_id,'customer_id':cid},{'_id':0,
            'id':1,'email':1,'name':1,'portal_user_id':1})
        if not contact:fail(404,'CONTACT_NOT_FOUND','Select a contact belonging to this customer.')
    else:
        email=(customer.get('email') or '').strip().lower()
        contact=await db.customer_contacts.find_one({'customer_id':cid,'email':email},{'_id':0,
            'id':1,'email':1,'name':1,'portal_user_id':1}) if email else None
    address=(contact or {}).get('email') if contact_id else customer.get('email')
    address=(address or '').strip().lower()
    if not address or '@' not in address or len(address)>254:
        fail(422,'EMAIL_REQUIRED','Add a valid CRM email or select a contact with an email address.')
    # This is never an implicit account-merge based on an email match.
    if await db.users.find_one({'email':address},{'_id':0,'id':1}):
        fail(409,'ACCOUNT_ALREADY_EXISTS','This email already has an account. Verify ownership and link it through a separate authorized workflow.')
    if contact and contact.get('portal_user_id'):
        fail(409,'CONTACT_ALREADY_LINKED','This contact already has a portal login.')
    return customer,contact,address

async def issue(cid,actor,language='en',contact_id=None,show_link=False,delivery='email'):
    await require_invite_admin(actor)
    config=await invitation_settings()
    if not config['enabled']:fail(409,'INVITATIONS_PAUSED','Customer invitations are disabled in settings.')
    if delivery not in ('email','manual'):fail(422,'INVALID_DELIVERY','Choose email or manual delivery.')
    if delivery=='email' and not smtp_configured():fail(409,'EMAIL_NOT_CONFIGURED','Configure SMTP and the public HTTPS URL before emailing invitations.')
    if delivery=='manual' and 'super_admin' not in actor.get('roles',[]):
        fail(403,'LINK_RESTRICTED','Only Super Admin may generate a manual invitation link.')
    if show_link and 'super_admin' not in actor.get('roles',[]):
        fail(403,'LINK_RESTRICTED','Only the Super Admin may reveal a one-time invitation link.')
    customer,contact,address=await eligible_recipient(cid,contact_id)
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=config['expiry_hours'])).isoformat()
    await db.customer_portal_invitations.update_many(
        {'customer_id':cid,'email':address,'status':'pending'},
        {'$set':{'status':'revoked','revoked_at':now(),'revoked_by':actor['id']}})
    row=document(customer_id=cid,contact_id=(contact or {}).get('id'),email=address,
        name=(contact or {}).get('name') or customer.get('name') or customer.get('business_name') or address,
        language=language,status='pending',token_hash=email_action_token_digest(token),
        expires_at=expires,issued_by=actor['id'],delivery='queued' if delivery=='email' else 'manual',accepted_user_id=None)
    await db.customer_portal_invitations.insert_one(row.copy())
    if delivery=='email':
        from auth import queue_portal_invitation_email
        try:await queue_portal_invitation_email(row,token)
        except Exception:
            await db.customer_portal_invitations.update_one({'id':row['id'],'status':'pending'},
                {'$set':{'status':'revoked','revoked_at':now()}})
            raise
    await audit(actor,'customer.portal_invitation_issued','customer',cid,
                after={'invitation_id':row['id'],'recipient':address,'contact_id':row.get('contact_id')})
    result={'id':row['id'],'customer_id':cid,'email':address,'status':'pending',
            'expires_at':expires,'delivery':'queued' if delivery=='email' else 'manual'}
    if show_link or delivery=='manual':
        result['one_time_link']=account_action_link('/accept-invitation',token)
        await audit(actor,'customer.portal_invitation_link_revealed','customer',cid,
                    after={'invitation_id':row['id']})
    return result

@router.get('/customers/{cid}/portal-invitations',response_model=list[Result])
async def list_invitations(cid:str,user=Depends(current_user)):
    await require_invite_admin(user)
    if not await db.customers.find_one({'id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Customer not found.')
    return await db.customer_portal_invitations.find({'customer_id':cid},
        {'_id':0,'id':1,'email':1,'name':1,'status':1,'expires_at':1,'created_at':1,
         'accepted_at':1,'delivery':1,'contact_id':1}).sort('created_at',-1).limit(30).to_list(30)

@router.post('/customers/{cid}/portal-invitations',response_model=Result)
async def create_invitation(cid:str,body:NewInvitation,request:Request,user=Depends(current_user)):
    await rate_limit('portal-invite:'+user['id'],30,3600)
    return await issue(cid,user,body.language,body.contact_id,body.show_one_time_link,body.delivery)

@router.post('/admin/customer-invitations/bulk',response_model=Result)
async def bulk_invitations(body:BulkInvitations,user=Depends(current_user)):
    await require_invite_admin(user)
    await rate_limit('portal-invite-bulk:'+user['id'],20,3600)
    policy=await invitation_settings()
    if len(body.customer_ids)>policy['max_bulk'] or len(body.customer_ids)!=len(set(body.customer_ids)):
        fail(422,'BULK_LIMIT','Select unique customers within the configured batch limit.')
    # Each row independently authorized/recorded; never claim that all were delivered.
    results=[]
    for cid in body.customer_ids:
        try:
            invitation=await issue(cid,user,body.language)
            results.append({'customer_id':cid,'status':'queued','invitation_id':invitation['id']})
        except Exception as exc:
            from fastapi import HTTPException
            reason=exc.detail.get('code','NOT_ELIGIBLE') if isinstance(exc,HTTPException) and isinstance(exc.detail,dict) else 'NOT_ELIGIBLE'
            results.append({'customer_id':cid,'status':'skipped','reason':reason})
    return {'results':results,'queued_count':sum(x['status']=='queued' for x in results)}

class RevokeInvitation(Input):
    reason:str=Field(min_length=5,max_length=500)

@router.post('/customers/{cid}/portal-invitations/{invitation_id}/revoke',response_model=Result)
async def revoke_invitation(cid:str,invitation_id:str,body:RevokeInvitation,user=Depends(current_user)):
    await require_invite_admin(user)
    changed=await db.customer_portal_invitations.update_one({'id':invitation_id,'customer_id':cid,'status':'pending'},
        {'$set':{'status':'revoked','revoked_at':now(),'revoked_by':user['id'],'revocation_reason':body.reason},
         '$unset':{'token_hash':''}})
    if not changed.modified_count:fail(409,'INVITATION_NOT_PENDING','Only pending invitations can be revoked.')
    await audit(user,'customer.portal_invitation_revoked','customer',cid,
                after={'invitation_id':invitation_id,'reason':body.reason})
    return {'ok':True,'status':'revoked'}

@router.post('/auth/invitations/preview',response_model=Result)
async def preview_invitation(body:InvitationToken,request:Request):
    await rate_limit('invitation-preview:'+request.client.host,25,300)
    row=await db.customer_portal_invitations.find_one({
        'token_hash':email_action_token_digest(body.token),'status':'pending',
        'expires_at':{'$gt':now()}},{'_id':0,'customer_id':1,'email':1,'language':1,'expires_at':1})
    if not row:fail(400,'INVITATION_INVALID','Invitation is expired or no longer valid. Ask RTEQ for a new link.')
    customer=await db.customers.find_one({'id':row['customer_id'],'status':'active',
        },{'_id':0,'business_name':1,'name':1,'customer_type':1,'portal_enabled':1,'source':1})
    if not customer or (customer.get('portal_enabled') is False and customer.get('source')!='legacy_import'):
        fail(400,'INVITATION_INVALID','Invitation is expired or no longer valid.')
    address=row['email'];parts=address.split('@',1)
    return {'customer_name':customer.get('business_name') or customer.get('name',''),
            'masked_email':parts[0][:2]+'***@'+parts[1],
            'language':row.get('language','en'),'expires_at':row['expires_at']}

@router.post('/auth/invitations/accept',response_model=Result)
async def accept_invitation(body:AcceptInvitation,request:Request):
    await rate_limit('invitation-claim:'+request.client.host,12,300)
    if body.password!=body.confirm_password:fail(422,'PASSWORD_MISMATCH','Passwords must match.')
    password_policy(body.password)
    token_hash=email_action_token_digest(body.token)
    from auth import queue_verification_email
    async with await client.start_session() as session:
        async def claim(tx):
            row=await db.customer_portal_invitations.find_one({
                'token_hash':token_hash,'status':'pending','expires_at':{'$gt':now()}},
                {'_id':0},session=tx)
            if not row:fail(400,'INVITATION_INVALID','Invitation has expired or has already been used.')
            customer=await db.customers.find_one({'id':row['customer_id'],'status':'active'},
                {'_id':0},session=tx)
            if not customer or (customer.get('portal_enabled') is False and customer.get('source')!='legacy_import'):
                fail(409,'CUSTOMER_NOT_ELIGIBLE','Customer portal access is unavailable.')
            if await db.users.find_one({'email':row['email']},{'_id':0,'id':1},session=tx):
                fail(409,'ACCOUNT_ALREADY_EXISTS','This email is already registered. Contact RTEQ to link an existing account.')
            contact=None
            if row.get('contact_id'):
                contact=await db.customer_contacts.find_one({'id':row['contact_id'],
                    'customer_id':row['customer_id'],'email':row['email']},{'_id':0},session=tx)
                if not contact or contact.get('portal_user_id'):
                    fail(409,'CONTACT_CHANGED','The invited contact has changed. Ask for a new invitation.')
            else:
                contact=await db.customer_contacts.find_one({'customer_id':row['customer_id'],
                    'email':row['email']},{'_id':0},session=tx)
                if contact and contact.get('portal_user_id'):
                    fail(409,'CONTACT_CHANGED','Contact already has a portal login.')
            is_business=customer.get('customer_type')=='business'
            user=document(name=body.name.strip(),email=row['email'],password_hash=hasher.hash(body.password),
                roles=['customer'],grants=[],denials=[],status='active',language=row.get('language','en'),
                customer_ids=[row['customer_id']],organization_id=row['customer_id'],mfa_enabled=False,
                account_type='business' if is_business else 'individual',
                business_approval_state=customer.get('business_approval_state','pending' if is_business else 'not_required'),
                email_verified=True,email_verification_status='verified',email_verified_at=now(),
                source='crm_invitation')
            try:await db.users.insert_one(user.copy(),session=tx)
            except DuplicateKeyError:fail(409,'ACCOUNT_ALREADY_EXISTS','An account now uses this email.')
            if contact:
                update=await db.customer_contacts.update_one({'id':contact['id'],'customer_id':row['customer_id'],
                    'portal_user_id':{'$in':[None,'']}},{'$set':{
                    'portal_user_id':user['id'],'portal_enabled':True,'portal_access':'enabled',
                    'portal_permissions':contact.get('portal_permissions') or BASIC_PORTAL_PERMISSIONS,
                    'updated_at':now()}},session=tx)
                if not update.modified_count:fail(409,'CONTACT_CHANGED','Contact changed during setup.')
            else:
                contact=document(customer_id=row['customer_id'],name=body.name.strip(),email=row['email'],
                    language=row.get('language','en'),portal_user_id=user['id'],portal_enabled=True,
                    portal_access='enabled',portal_permissions=BASIC_PORTAL_PERMISSIONS,
                    primary=not bool(customer.get('primary_contact_id')),transactional_email=True)
                await db.customer_contacts.insert_one(contact.copy(),session=tx)
                if contact['primary']:
                    await db.customers.update_one({'id':row['customer_id'],'primary_contact_id':{'$exists':False}},
                        {'$set':{'primary_contact_id':contact['id']}},session=tx)
            if customer.get('portal_enabled') is False and customer.get('source')=='legacy_import':
                enabled=await db.customers.update_one({'id':row['customer_id'],'source':'legacy_import',
                    'status':'active','portal_enabled':False},
                    {'$set':{'portal_enabled':True,'portal_activated_at':now(),
                             'portal_activated_by_invitation_id':row['id']},
                     '$inc':{'record_version':1}},session=tx)
                if not enabled.modified_count:
                    fail(409,'CUSTOMER_CHANGED','Customer status changed. Ask RTEQ for a new invitation.')
            modified=await db.customer_portal_invitations.update_one({'id':row['id'],
                'status':'pending','token_hash':token_hash,'expires_at':{'$gt':now()}},
                {'$set':{'status':'accepted','accepted_at':now(),'accepted_user_id':user['id']},
                 '$unset':{'token_hash':''}},session=tx)
            if not modified.modified_count:fail(409,'INVITATION_INVALID','Invitation was already accepted.')
            await db.audit_events.insert_one(document(actor_user_id=user['id'],actor_name=user['name'],
                action='customer.portal_invitation_accepted',entity_type='customer',entity_id=row['customer_id'],
                after={'user_id':user['id'],'invitation_id':row['id'],'contact_id':contact['id'] if contact else None}),
                session=tx)
            return {'ok':True,'customer_id':row['customer_id'],'sign_in_path':'/login'}
        return await session.with_transaction(claim)
