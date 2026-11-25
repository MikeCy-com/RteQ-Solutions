import os
import secrets
import hmac
import asyncio
import logging
import re
from datetime import datetime, timezone, timedelta
from typing import Literal
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from cryptography.fernet import Fernet
from pymongo.errors import DuplicateKeyError
from pymongo import ReturnDocument
from fastapi import APIRouter, Depends, Request, Response, HTTPException
from pydantic import EmailStr, Field
from core import db, Input, Result, document, digest, now, fail, audit, permissions, rate_limit, require, transaction, customer_scope, ORIGIN, ALLOWED_ORIGINS, PERMISSIONS, ROLE_CAPABILITY_LOCKED, CUSTOM_ROLE_SCOPE_PROFILES
from mfa_recovery import generate_recovery_codes, recovery_code_hash
from email_delivery import EmailDeliveryError, account_action_link, account_email_content, public_app_url, send_account_email, smtp_configured
from email_tokens import email_action_token_digest, new_email_action_token
from email_retry import retry_delay_seconds, retries_exhausted
from notification_policy import notification_email_eligible

router = APIRouter(prefix='/auth')
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
crypto = Fernet(os.environ['ENCRYPTION_KEY'].encode())
COOKIE = '__Host-rteq-session'
TRUSTED_DEVICE_COOKIE = '__Host-rteq-device'
MOBILE_ACCESS_MINUTES = 30
MOBILE_IDLE_MINUTES = 15

def trusted_device_allowed(user):
    roles=set(user.get('roles',[]))
    configured={role.strip() for role in os.environ.get('TRUSTED_DEVICE_ROLES','customer,dealer').split(',') if role.strip()}
    # Staff always complete TOTP at sign-in. The environment policy can opt portal roles in or out.
    return bool(roles) and roles.issubset({'customer','dealer'}) and roles.issubset(configured)

def clear_trusted_device_cookie(response):
    response.delete_cookie(TRUSTED_DEVICE_COOKIE,path='/',secure=True,httponly=True,samesite='lax')

async def trusted_device_for_login(request,user):
    if not user.get('mfa_enabled') or not trusted_device_allowed(user):return None
    token=request.cookies.get(TRUSTED_DEVICE_COOKIE)
    if not token:return None
    row=await db.trusted_devices.find_one({
        'user_id':user['id'],'token_hash':digest(token),'revoked':False,
        'expires_at':{'$gt':now()},'security_version':user.get('security_version',0),
        'client_type':{'$ne':'mobile'},
    },{'_id':0,'id':1,'user_id':1,'token_hash':1,'expires_at':1})
    if row:
        await db.trusted_devices.update_one({'id':row['id'],'revoked':False},{'$set':{'last_used_at':now()}})
    return row

async def trusted_mobile_device_for_login(user,token):
    if not token or not user.get('mfa_enabled') or not trusted_device_allowed(user):return None
    row=await db.trusted_devices.find_one({
        'user_id':user['id'],'token_hash':digest(token),'revoked':False,
        'expires_at':{'$gt':now()},'security_version':user.get('security_version',0),
        'client_type':'mobile',
    },{'_id':0,'id':1,'user_id':1,'token_hash':1,'expires_at':1})
    if row:
        await db.trusted_devices.update_one({'id':row['id'],'revoked':False},{'$set':{'last_used_at':now()}})
    return row

def safe_user(user):
    public={k:user.get(k) for k in ('id','name','email','phone','job_title','bio','country_code','city','address','postal_code','timezone','roles','status','language','customer_ids','organization_id','mfa_enabled')}
    public.update(account_type=user.get('account_type'),business_approval_state=user.get('business_approval_state'),registration_review_state=user.get('registration_review_state','approved'),permissions=sorted(permissions(user)),email_verified=bool(user.get('email_verified')),
        avatar_url='/api/v1/auth/profile/avatar?v='+user['avatar_version'] if user.get('avatar_version') else None)
    return public

async def attach_role_capability_overrides(user, database=None):
    role_db=database or db
    assigned=list(user.get('roles',[]))
    roles=[role for role in assigned if role in PERMISSIONS and role not in ROLE_CAPABILITY_LOCKED]
    custom_roles=[role for role in assigned if role not in PERMISSIONS]
    scope_profiles=[]
    if not roles and not custom_roles:
        user['_role_capability_overrides']={}
        user['_role_scope_profiles']=[]
        return user
    overrides={}
    if roles:
        rows=await role_db.role_capability_policies.find({'role':{'$in':roles}},{'_id':0,'role':1,'permissions':1}).to_list(len(roles))
        for row in rows:
            values=row.get('permissions')
            if (row.get('role') not in PERMISSIONS or not isinstance(values,list)
                    or any(not isinstance(value,str) for value in values)
                    or not set(values).issubset(PERMISSIONS[row['role']])):
                fail(503,'ROLE_POLICY_UNAVAILABLE','Your account permissions could not be verified. Please try again.')
            overrides[row['role']]=set(values)
    if custom_roles:
        records=await role_db.roles.find({'key':{'$in':custom_roles},'role_type':'custom','status':'active'},
            {'_id':0,'key':1,'permissions':1,'scope_profile':1}).to_list(len(custom_roles))
        if {row.get('key') for row in records}!=set(custom_roles):
            fail(403,'ROLE_UNAVAILABLE','A role assigned to your account is no longer available.')
        catalog=set().union(*(set(values) for values in PERMISSIONS.values()))
        profiles={row.get('scope_profile') for row in records}
        if any(profile not in CUSTOM_ROLE_SCOPE_PROFILES for profile in profiles):
            fail(503,'ROLE_POLICY_UNAVAILABLE','Your account permissions could not be verified. Please try again.')
        profile_rows=await role_db.role_capability_policies.find({'role':{'$in':sorted(profiles)}},
            {'_id':0,'role':1,'permissions':1}).to_list(len(profiles))
        profile_permissions={row['role']:row.get('permissions') for row in profile_rows}
        for profile in profiles:
            selected=profile_permissions.get(profile,sorted(PERMISSIONS[profile]))
            if (not isinstance(selected,list) or any(not isinstance(value,str) for value in selected)
                    or not set(selected).issubset(PERMISSIONS[profile])):
                fail(503,'ROLE_POLICY_UNAVAILABLE','Your account permissions could not be verified. Please try again.')
            profile_permissions[profile]=set(selected)
        for row in records:
            values=row.get('permissions')
            profile=row.get('scope_profile')
            if (not isinstance(values,list) or any(not isinstance(value,str) for value in values)
                    or not set(values).issubset(catalog) or profile not in CUSTOM_ROLE_SCOPE_PROFILES
                    or not set(values).issubset(profile_permissions[profile])):
                fail(503,'ROLE_POLICY_UNAVAILABLE','Your account permissions could not be verified. Please try again.')
            overrides[row['key']]=set(values)
            scope_profiles.append(profile)
    user['_role_capability_overrides']=overrides
    user['_role_scope_profiles']=sorted(set(scope_profiles))
    return user

def enforce_registration_approval(user,request_path):
    """A pending website signup may inspect only its own auth state or sign out.

    Approval is enforced server-side, not only by hiding portal navigation.
    Older users without a registration review state remain unchanged.
    """
    if user.get('registration_source')!='website' or user.get('registration_review_state') not in ('pending','rejected'):
        return
    allowed=('/auth/me','/auth/mobile/me','/auth/session',
             '/auth/logout','/auth/mobile/logout',
             '/auth/sessions','/auth/mobile/sessions')
    if request_path.endswith(allowed):return
    fail(403,'REGISTRATION_REVIEW_PENDING',
         'Your registration requires administrator approval before using RTEQ services.')

async def current_user(request: Request):
    authorization=request.headers.get('authorization')
    is_mobile=authorization is not None
    if is_mobile:
        scheme,separator,token=authorization.partition(' ')
        if scheme.lower()!='bearer' or not separator or not token or token.strip()!=token or ' ' in token:
            fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    else:
        token=request.cookies.get(COOKIE)
    session = await db.sessions.find_one({'token_hash': digest(token or ''), 'expires_at': {'$gt': now()}, 'revoked': False}, {'_id': 0})
    if not session:
        fail(401, 'AUTH_REQUIRED', 'Please sign in to continue.')
    if is_mobile and session.get('client_type')!='mobile':
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    if not is_mobile and session.get('client_type')=='mobile':
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    user = await db.users.find_one({'id': session['user_id'], 'status': 'active'}, {'_id': 0})
    if not user:
        fail(401, 'SESSION_REVOKED', 'Your session has been revoked.')
    if session.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Account security changed. Please sign in again.')
    if is_mobile and (not user.get('roles') or not set(user['roles']).issubset({'customer','dealer'})):
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    await attach_role_capability_overrides(user)
    enforce_registration_approval(user,request.url.path)
    privileged = any(r not in ('customer','dealer') for r in user['roles'])
    if not privileged and user.get('customer_ids'):
        disabled=await db.customer_contacts.distinct('customer_id',{'portal_user_id':user['id'],'portal_enabled':False})
        accessible=await db.customers.find_one({'id':{'$in':[cid for cid in user['customer_ids'] if cid not in disabled]},'portal_enabled':{'$ne':False}}, {'_id':0,'id':1})
        if not accessible:fail(403,'PORTAL_DISABLED','Portal access is disabled for this customer account.')
    idle_limit = timedelta(minutes=MOBILE_IDLE_MINUTES if is_mobile else (30 if privileged else 120))
    last_active = datetime.fromisoformat(session.get('last_active', session['created_at']))
    if datetime.now(timezone.utc) - last_active > idle_limit:
        await db.sessions.update_one({'id': session['id']}, {'$set': {'revoked': True}})
        fail(401, 'SESSION_EXPIRED', 'Your session expired. Please sign in again.')
    if not is_mobile and request.method not in ('GET','HEAD','OPTIONS'):
        if request.headers.get('origin') not in ALLOWED_ORIGINS or not hmac.compare_digest(request.headers.get('x-csrf-token',''), session['csrf']):
            fail(403, 'CSRF_REJECTED', 'Request verification failed. Refresh and try again.')
    if (any(r not in ('customer','dealer') for r in user['roles']) or user.get('mfa_enabled')) and not session.get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'Multi-factor authentication is required.')
    await db.sessions.update_one({'id': session['id']}, {'$set': {'last_active': now()}})
    user['_session'] = session
    return user

async def issue_session(user, response, mfa=False, trusted_device_id=None):
    await attach_role_capability_overrides(user)
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(24)
    hours = 4 if any(r not in ('customer','dealer') for r in user['roles']) else 12
    session=document(user_id=user['id'], token_hash=digest(token), csrf=csrf,
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat(), revoked=False, mfa_verified=mfa,
        security_version=user.get('security_version',0),trusted_device_id=trusted_device_id,client_type='web')
    await db.sessions.insert_one(session.copy())
    if trusted_device_id:
        still_trusted=await db.trusted_devices.find_one({'id':trusted_device_id,'user_id':user['id'],
            'revoked':False,'expires_at':{'$gt':now()},'security_version':user.get('security_version',0)},
            {'_id':0,'id':1})
        if not still_trusted:
            await db.sessions.update_one({'id':session['id']},{'$set':{'revoked':True}})
            clear_trusted_device_cookie(response)
            await audit(user,'auth.trusted_device_rejected','trusted_device',trusted_device_id)
            fresh=await db.users.find_one({'id':user['id'],'status':'active'},{'_id':0})
            if not fresh:fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
            response.headers['Cache-Control']='no-store'
            response.headers['Pragma']='no-cache'
            return await challenge_for(fresh)
    response.set_cookie(COOKIE, token, httponly=True, secure=True, samesite='lax', max_age=hours*3600, path='/')
    await audit(user, 'auth.login_success')
    return {'user': safe_user(user), 'csrf': csrf}

async def issue_mobile_session(user,mfa=False,trusted_device_id=None):
    # Recheck the live account at the point a bearer credential is minted. Role
    # changes increment security_version, but the role check also keeps this
    # boundary explicit if a stale caller reaches it.
    current=await db.users.find_one({'id':user['id'],'status':'active'},{'_id':0})
    roles=set(current.get('roles') or []) if current else set()
    if (not current or not roles or not roles.issubset({'customer','dealer'})
            or current.get('security_version',0)!=user.get('security_version',0)):
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    user=current
    token=secrets.token_urlsafe(40)
    expires=(datetime.now(timezone.utc)+timedelta(minutes=MOBILE_ACCESS_MINUTES)).isoformat()
    session=document(user_id=user['id'],token_hash=digest(token),
        expires_at=expires,revoked=False,mfa_verified=mfa,csrf='',
        security_version=user.get('security_version',0),trusted_device_id=trusted_device_id,
        client_type='mobile',last_active=now())
    await db.sessions.insert_one(session.copy())
    if trusted_device_id:
        still_trusted=await db.trusted_devices.find_one({'id':trusted_device_id,'user_id':user['id'],
            'revoked':False,'expires_at':{'$gt':now()},'security_version':user.get('security_version',0),
            'client_type':'mobile'},{'_id':0,'id':1})
        if not still_trusted:
            await db.sessions.update_one({'id':session['id']},{'$set':{'revoked':True}})
            await audit(user,'auth.trusted_device_rejected','trusted_device',trusted_device_id)
            fresh=await db.users.find_one({'id':user['id'],'status':'active'},{'_id':0})
            if not fresh:fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
            return await challenge_for(fresh,client_type='mobile')
    await audit(user,'auth.mobile_login_success','session',session['id'])
    return {'user':safe_user(user),'access_token':token,'token_type':'Bearer',
        'expires_at':expires,'expires_in':MOBILE_ACCESS_MINUTES*60}

class Credentials(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

class MobileCredentials(Credentials):
    trusted_device_token: str | None = Field(default=None, min_length=32, max_length=256)

class Registration(Credentials):
    name: str = Field(min_length=2, max_length=120)
    account_type: Literal['individual', 'business'] = 'individual'
    business_name: str = Field(default='', max_length=180)
    country_code: str = Field(default='CY', min_length=2, max_length=2)
    vat_number: str = Field(default='', max_length=40)
    language: str = Field(default='en', pattern='^(en|el)$')

class RegistrationVatCheck(Input):
    country_code: str = Field(min_length=2, max_length=2)
    vat_number: str = Field(min_length=2, max_length=40)

class Setup(Input):
    token: str
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)

class MFA(Input):
    challenge: str
    code: str = Field(min_length=1, max_length=64)
    remember_device_days: Literal[30,60,90] | None = None

class PasswordResetRequest(Input):
    email: EmailStr

class FirstLoginComplete(Input):
    token: str = Field(min_length=32, max_length=100)
    new_password: str = Field(min_length=12, max_length=256)
    confirm_password: str = Field(min_length=12, max_length=256)

class PasswordResetComplete(Input):
    token: str = Field(min_length=32, max_length=100)
    new_password: str = Field(min_length=12, max_length=256)
    confirm_password: str = Field(min_length=12, max_length=256)

class EmailVerification(Input):
    token: str = Field(min_length=32, max_length=100)

def password_policy(password):
    if len(password) < 12 or password.lower() in {'password12345','password123456','rteqsolutions'}:
        fail(422, 'PASSWORD_POLICY', 'Use a unique password of at least 12 characters.')

async def challenge_for(user, enroll=False, client_type='web'):
    if not user.get('mfa_secret'):
        fail(401,'MFA_UNAVAILABLE','Authenticator configuration is unavailable. Contact an authorized administrator.')
    key = secrets.token_urlsafe(32)
    await db.auth_challenges.insert_one(document(token_hash=digest(key), user_id=user['id'], attempts=0, used=False,
        expires_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat(),security_version=user.get('security_version',0),
        client_type=client_type))
    result = {'mfa_required': True, 'challenge': key, 'enrollment': enroll,
        'remember_device_allowed': trusted_device_allowed(user),
        'recovery_available': bool(user.get('recovery_code_hashes'))}
    if enroll:
        secret = crypto.decrypt(user['mfa_secret'].encode()).decode()
        result['provisioning_uri'] = pyotp.TOTP(secret).provisioning_uri(user['email'], issuer_name='RTEQ OS')
        result['secret'] = secret
    return result

@router.get('/setup-status', response_model=Result)
async def setup_status():
    return {'setup_required': not bool(await db.users.find_one({'bootstrap_owner': True}, {'_id': 0, 'id': 1}))}

@router.post('/setup', response_model=Result)
async def setup(body: Setup, request: Request, response: Response):
    await rate_limit('setup:'+request.client.host, 5, 300)
    if not hmac.compare_digest(body.token, os.environ['BOOTSTRAP_TOKEN']):
        fail(403, 'INVALID_SETUP', 'The owner setup link is invalid.')
    if await db.users.find_one({'bootstrap_owner': True}, {'_id': 0, 'id': 1}):
        fail(409, 'ALREADY_CONFIGURED', 'Owner setup is already complete. Please sign in.')
    password_policy(body.password)
    user = document(name=body.name, email=os.environ['OWNER_EMAIL'].lower(), password_hash=hasher.hash(body.password),
        roles=['super_admin'], grants=[], denials=[], status='pending_mfa', bootstrap_owner=True,
        language='en', customer_ids=[], organization_id='rteq', mfa_enabled=False,
        mfa_secret=crypto.encrypt(pyotp.random_base32().encode()).decode())
    await db.users.insert_one(user.copy())
    await audit(user, 'auth.owner_setup_started')
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return await challenge_for(user, True)

@router.post('/registration/vies-check', response_model=Result)
async def registration_vies_check(body: RegistrationVatCheck, request: Request):
    """Public, rate-limited VIES preview. Only the server can create verification evidence."""
    from vies import normalize_vat, check_provider
    await rate_limit('registration-vies:'+request.client.host, 5, 300)
    country, vat = normalize_vat(body.country_code, body.vat_number)
    result = await check_provider(country, vat) if os.environ.get('VIES_API_URL') else {'state':'unavailable'}
    possible=await db.customers.find_one({'vat_number':country+vat,
        'onboarding_state':{'$ne':'pending'},
        'registration_review_state':{'$nin':['pending','rejected','linked']}},
        {'_id':0,'id':1})
    # Expose only a generic possible-match flag, never the existing customer's
    # name/email or ID. VIES evidence alone does not authorize account linking.
    return {'country_code': country, 'vat_number': country+vat,
            'state': result['state'], 'business_name': result.get('business_name',''),
            'existing_customer_possible':bool(possible),'checked_at': now()}

@router.post('/register', response_model=Result)
async def register(body: Registration, request: Request, response: Response):
    await rate_limit('register:'+request.client.host, 5, 300)
    password_policy(body.password)
    email = body.email.lower()
    # Do not create a duplicate CRM profile if this mailbox already has a
    # sign-in. Respond with neutral guidance; the owner can use recovery.
    existing_user=await db.users.find_one({'email':{'$regex':'^'+re.escape(email)+'

    is_business = body.account_type == 'business'
    if is_business and (len(body.business_name.strip()) < 2 or not body.vat_number.strip()):
        fail(422, 'BUSINESS_DETAILS_REQUIRED', 'Business registration requires a company name and VAT number.')
    if not is_business and (body.vat_number or body.business_name):
        fail(422, 'INDIVIDUAL_DETAILS_ONLY', 'Individual registration does not accept business fields.')
    vat_number = ''
    vat_evidence = {'state':'not_required'}
    if is_business:
        from vies import normalize_vat, check_provider
        country, vat = normalize_vat(body.country_code, body.vat_number)
        vat_number = country + vat
        result = await check_provider(country, vat) if os.environ.get('VIES_API_URL') else {'state':'unavailable'}
        vat_evidence = {'state':result['state'], 'source':'EC_VIES', 'checked_at':now(),
                        'request_identifier':result.get('request_identifier','')}
    from registration_match import find_crm_matches,receive_existing_match
    existing_crm=await find_crm_matches(email,vat_number)
    if existing_crm:
        result=await receive_existing_match(
            body.name,email,body.account_type,existing_crm,vat_number,body.language)
        result['delivery_available']=await _managed_mail_ready()
        return result
    customer = document(business_name=body.business_name if is_business else body.name, name=body.name,
        email=email, phone='', country_code=body.country_code.upper(), city='',
        customer_type=body.account_type, status='active', owner_org_id='rteq', source='website',
        vat_number=vat_number, vat_validation=vat_evidence, marketing_consent=False,
        business_approval_state='pending' if is_business else 'not_required',
        registration_review_state='pending',onboarding_state='ready',record_version=1)
    user = document(name=body.name, email=email, password_hash=hasher.hash(body.password), roles=['customer'],
        grants=[], denials=[], status='active', language=body.language, customer_ids=[customer['id']], organization_id=customer['id'], mfa_enabled=False,
        account_type=body.account_type, business_approval_state=customer['business_approval_state'],
        registration_source='website',registration_review_state='pending',
        email_verified=False,email_verification_status='unverified')
    # Non-financial onboarding is a compensating workflow on a standalone dev DB.
    # Financial posting never uses this fallback (see core.transaction).
    try:
        await db.customers.insert_one(customer.copy())
        await db.wallets.insert_one(document(customer_id=customer['id'], available=0, reserved=0))
        await db.users.insert_one(user.copy())
    except Exception:
        await db.customers.delete_one({'id': customer['id']})
        await db.wallets.delete_one({'customer_id': customer['id']})
        raise
    await audit(user, 'customer.registered', 'customer', customer['id'])
    # Registration succeeds even during an alert-delivery outage; the durable
    # pending approval row remains visible in the admin review queue.
    try:
        from notification_center import notify
        await notify('customer.registration_requested',customer['id'],
            summary='New registration awaiting approval: '+customer['business_name'],
            recipient_roles=['admin','super_admin'],
            source_event_id='registration:'+customer['id'])
    except Exception as exc:
        logging.warning('registration_staff_alert_failed error_type=%s',type(exc).__name__)
    verification_queued=await queue_verification_email(user)
    result=await issue_session(user, response)
    result['email_verification_queued']=verification_queued
    result['email_verification_available']=await _managed_mail_ready()
    return result

async def _managed_mail_ready():
    from delivery_settings import smtp_delivery_ready
    return await smtp_delivery_ready()

async def queue_verification_email(user):
    if user.get('email_verified') or not await _managed_mail_ready():return False
    token=new_email_action_token();expires=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
    result=await db.users.update_one({'id':user['id'],'email':user['email'],'email_verified':{'$ne':True}},
        {'$set':{'email_verification':{'token_hash':email_action_token_digest(token),'email':user['email'],'expires_at':expires,'created_at':now()},
            'email_verification_status':'pending'}})
    if not result.modified_count:return False
    try:await queue_account_email(user,'verify',token,expires)
    except Exception as exc:
        try:await db.users.update_one({'id':user['id'],'email_verification.token_hash':email_action_token_digest(token)},
            {'$unset':{'email_verification':''},'$set':{'email_verification_status':'unverified'}})
        except Exception:pass
        logging.warning('account_email_enqueue_failed error_type=%s',type(exc).__name__)
        return False
    return True

async def maybe_queue_unactivated_invitation(user):
    """Email a new one-use setup link only to an already-approved portal user.

    The sender must not reveal whether a mailbox exists. Automatic retries
    are throttled by the user row and use conditional updates: a repeated
    registration cannot invalidate a recent valid invitation or claim a
    customer account that was never approved.
    """
    if (user.get('status')!='pending_activation'
            or user.get('account_setup_pending') is not True
            or user.get('registration_review_state') not in (None,'approved')):
        return False
    roles=set(user.get('roles') or [])
    if not roles or not roles.issubset({'customer','dealer'}):
        return False
    if not await _managed_mail_ready():
        return False
    cutoff=(datetime.now(timezone.utc)-timedelta(minutes=30)).isoformat()
    issued=user.get('first_login') or {}
    if isinstance(issued,dict) and issued.get('created_at','')>cutoff:
        return False
    token=new_email_action_token()
    expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
    query={'id':user['id'],'status':'pending_activation',
           'account_setup_pending':True,
           'registration_review_state':{'$nin':['pending','rejected','linked']},
           '$or':[{'first_login.created_at':{'$lt':cutoff}},
                  {'first_login':{'$exists':False}}]}
    changed=await db.users.update_one(query,{'$set':{
        'first_login':{'token_hash':email_action_token_digest(token),
                       'expires_at':expires,'created_at':now()},
        'updated_at':now()}})
    if changed.modified_count!=1:
        return False
    try:
        await queue_account_email(user,'invite',token,expires)
    except Exception:
        # Do not leave an unusable active setup link if its outbox insert
        # failed. The next deliberate attempt may retry without a duplicate.
        try:await db.users.update_one({
            'id':user['id'],'first_login.token_hash':email_action_token_digest(token)},
            {'$unset':{'first_login':''}})
        except Exception:pass
        raise
    return True


async def queue_account_email(user,kind,token,expires):
    if kind not in {'verify','reset','invite'}:raise ValueError('Unsupported account email action')
    row=document(user_id=user['id'],kind=kind,
        token_ciphertext=crypto.encrypt(token.encode()).decode(),token_expires_at=expires,
        state='pending',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.insert_one(row.copy())

async def queue_sales_quote_email(quote_id,token,token_hash,expires):
    row=document(quote_id=quote_id,kind='sales_quote',token_hash=token_hash,
        token_ciphertext=crypto.encrypt(token.encode()).decode(),token_expires_at=expires,
        state='waiting',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.insert_one(row.copy())
    return row

async def queue_notification_email(user_id,customer_id,notice_id,session=None):
    delivery_key=f"notification:{notice_id}:{user_id}:email"
    delivery=document(notification_id=notice_id,recipient_user_id=user_id,customer_id=customer_id,
        channel='email',state='queued',attempts=0,next_attempt_at=now(),delivery_key=delivery_key)
    await db.notification_deliveries.update_one({'delivery_key':delivery_key},
        {'$setOnInsert':delivery},upsert=True,session=session)
    saved=await db.notification_deliveries.find_one({'delivery_key':delivery_key},{'_id':0,'id':1},session=session)
    expires=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
    job=document(user_id=user_id,customer_id=customer_id,notification_id=notice_id,delivery_id=saved['id'],
        delivery_key=delivery_key,kind='notification',token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.update_one({'delivery_key':delivery_key},
        {'$setOnInsert':job},upsert=True,session=session)

async def _set_notification_delivery(job,state,**fields):
    if job and job.get('kind')=='notification' and job.get('delivery_id'):
        await db.notification_deliveries.update_one({'id':job['delivery_id']},
            {'$set':{'state':state,'updated_at':now(),**fields}})

async def _set_sales_quote_delivery(job,state,**fields):
    if job and job.get('kind')=='sales_quote' and job.get('quote_id'):
        from sales_quotes import set_quote_delivery_status
        await set_quote_delivery_status(job,state,**fields)

async def notification_email_context(job):
    user=await db.users.find_one({'id':job['user_id'],'status':'active','email_verified':True},
        {'_id':0,'id':1,'name':1,'email':1,'language':1,'roles':1,'customer_ids':1,'organization_id':1,
         'grants':1,'denials':1,'notification_preferences':1})
    if not user:return None
    roles=set(user.get('roles') or [])
    if not roles or not roles.issubset({'customer','dealer'}) or 'message.read' in user.get('denials',[]):return None
    scope=await customer_scope(user,'message.read')
    customer=await db.customers.find_one({'$and':[scope,{'id':job['customer_id'],'status':'active',
        'portal_enabled':{'$ne':False},'notification_email':{'$ne':False}}]},{'_id':0,'id':1})
    if not customer:return None
    opted_out_contact=await db.customer_contacts.find_one({'customer_id':job['customer_id'],'portal_user_id':user['id'],
        'transactional_email':False},{'_id':0,'id':1})
    if not notification_email_eligible(user,job['customer_id'],[customer['id']],contact_email_allowed=not bool(opted_out_contact)):return None
    notice=await db.notifications.find_one({'id':job['notification_id'],'customer_id':job['customer_id'],'channel':{'$in':['in_app','email']}},
        {'_id':0,'id':1,'read_by':1})
    if not notice or user['id'] in notice.get('read_by',[]):return None
    return user

async def account_email_worker():
    collection=db.account_email_outbox
    while True:
        job=None;lease_token=''
        try:
            current=now()
            expired=await collection.find_one_and_update({'state':{'$in':['waiting','pending','retry','sending']},'token_expires_at':{'$lte':current}},
                {'$set':{'state':'expired','updated_at':current,'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                 '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':''}},
                sort=[('token_expires_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0})
            if expired:
                await _set_notification_delivery(expired,'expired')
                await _set_sales_quote_delivery(expired,'expired')
                continue
            from delivery_settings import smtp_delivery_ready
            if not await smtp_delivery_ready():
                await asyncio.sleep(5)
                continue
            lease_token=secrets.token_urlsafe(18)
            job=await collection.find_one_and_update({'$or':[
                {'state':{'$in':['pending','retry']},'next_attempt_at':{'$lte':current}},
                {'state':'sending','lease_expires_at':{'$lte':current}},
            ]},{'$set':{'state':'sending','lease_token':lease_token,'lease_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat(),'updated_at':current},
                '$inc':{'attempts':1}},sort=[('created_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0})
            if not job:
                await asyncio.sleep(1)
                continue
            await _set_notification_delivery(job,'sending',attempts=job.get('attempts',1))
            token=''
            if job['kind']=='notification':
                user=await notification_email_context(job)
            elif job['kind'] in {'verify','reset','invite'}:
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                field={'verify':'email_verification','reset':'password_reset',
                       'invite':'first_login'}[job['kind']]
                user=await db.users.find_one({'id':job['user_id'],
                    'status':'pending_activation' if job['kind']=='invite' else 'active',
                    field+'.token_hash':email_action_token_digest(token),
                    field+'.expires_at':{'$gt':now()}},
                    {'_id':0,'id':1,'name':1,'email':1,'language':1})
            elif job['kind']=='match_verify':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                match=await db.registration_match_requests.find_one({
                    'id':job['match_request_id'],'state':'pending',
                    'email_verification.token_hash':email_action_token_digest(token),
                    'email_verification.expires_at':{'$gt':now()}},
                    {'_id':0,'name':1,'email':1,'language':1})
                user=match
            elif job['kind']=='marketing_opt_in':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                from marketing_consent import pending_confirmation_context
                user=await pending_confirmation_context(job,token)
            elif job['kind']=='sales_quote':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                from sales_quotes import sales_quote_email_context
                quote_context=await sales_quote_email_context(job,token)
                user=quote_context
            else:
                user=None
            if not user:
                await collection.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
                    {'$set':{'state':'cancelled','updated_at':now(),'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                     '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':''}})
                await _set_notification_delivery(job,'cancelled')
                await _set_sales_quote_delivery(job,'cancelled')
                continue
            if job['kind']=='notification':link=public_app_url()+'/portal'
            elif job['kind']=='sales_quote':link=account_action_link('/quote-response',token)
            elif job['kind']=='marketing_opt_in':link=account_action_link('/marketing/consent',token)
            elif job['kind']=='invite':link=account_action_link('/first-login',token)
            elif job['kind']=='match_verify':link=account_action_link('/registration-match/verify-email',token)
            else:link=account_action_link('/verify-email' if job['kind']=='verify' else '/password-reset',token)
            subject,text_body,html_body=account_email_content(job['kind'],user.get('name',''),link,user.get('language','en'))
            await send_account_email(user['email'],subject,text_body,html_body)
            await collection.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
                {'$set':{'state':'sent','sent_at':now(),'updated_at':now(),'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                 '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':'','last_error':''}})
            await _set_notification_delivery(job,'sent',sent_at=now())
            await _set_sales_quote_delivery(job,'sent',sent_at=now())
        except EmailDeliveryError as exc:
            try:await _retry_account_email_job(job,type(exc).__name__,lease_token if job else '')
            except Exception as retry_exc:
                logging.warning('account_email_retry_failed error_type=%s',type(retry_exc).__name__)
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('account_email_worker_failed error_type=%s',type(exc).__name__)
            try:await _retry_account_email_job(job,type(exc).__name__,lease_token if job else '')
            except Exception as retry_exc:
                logging.warning('account_email_retry_failed error_type=%s',type(retry_exc).__name__)
            await asyncio.sleep(2)

async def _retry_account_email_job(job,error_type,lease_token):
    if not job:return
    attempts=job.get('attempts',1)
    current=now()
    if retries_exhausted(attempts):
        changes={'state':'dead','last_error':error_type,'updated_at':current,
            'purge_at':datetime.now(timezone.utc)+timedelta(days=30)}
        unset={'token_ciphertext':'','lease_expires_at':'','lease_token':''}
    else:
        changes={'state':'retry','last_error':error_type,'updated_at':current,
            'next_attempt_at':(datetime.now(timezone.utc)+timedelta(seconds=retry_delay_seconds(attempts))).isoformat()}
        unset={'lease_expires_at':'','lease_token':''}
    retried=await db.account_email_outbox.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
        {'$set':changes,'$unset':unset})
    if not retried.modified_count:return
    delivery_state='dead' if retries_exhausted(attempts) else 'retry'
    delivery_fields={'last_error':error_type,'attempts':attempts}
    if not retries_exhausted(attempts):delivery_fields['next_attempt_at']=changes['next_attempt_at']
    await _set_notification_delivery(job,delivery_state,**delivery_fields)
    await _set_sales_quote_delivery(job,delivery_state,**delivery_fields)

@router.post('/verify-email', response_model=Result)
async def verify_email(body:EmailVerification,request:Request):
    await rate_limit('verify-email-ip:'+(request.client.host if request.client else 'unknown'),20,300)
    token_hash=email_action_token_digest(body.token)
    row=await db.users.find_one({'email_verification.token_hash':token_hash,
        'email_verification.expires_at':{'$gt':now()},'email_verification.email':{'$type':'string'}},
        {'_id':0,'id':1,'email':1,'email_verification':1})
    if not row:fail(400,'EMAIL_VERIFICATION_INVALID','This email verification link is invalid or expired. Request a new link.')
    changed=await db.users.update_one({'id':row['id'],'email':row['email'],
        'email_verification.token_hash':token_hash,'email_verification.expires_at':{'$gt':now()}},
        {'$set':{'email_verified':True,'email_verification_status':'verified','email_verified_at':now(),'updated_at':now()},
         '$unset':{'email_verification':''},'$inc':{'record_version':1}})
    if not changed.modified_count:fail(400,'EMAIL_VERIFICATION_INVALID','This email verification link is invalid or expired. Request a new link.')
    await audit({'id':row['id'],'name':'Account user'},'auth.email_verified','user',row['id'])
    return {'ok':True}

@router.post('/first-login/resend',response_model=Result)
async def first_login_resend(body:PasswordResetRequest,request:Request):
    email=str(body.email).casefold()
    await rate_limit('invite-resend-ip:'+(request.client.host if request.client else 'unknown'),10,300)
    await rate_limit('invite-resend-mail:'+email,3,3600)
    existing=await db.users.find_one({
        'email':email,'status':'pending_activation','account_setup_pending':True},
        {'_id':0,'id':1,'email':1,'name':1,'language':1})
    if existing:
        token=new_email_action_token()
        expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
        changed=await db.users.update_one({
            'id':existing['id'],'status':'pending_activation','account_setup_pending':True},
            {'$set':{'first_login':{'token_hash':email_action_token_digest(token),
                       'expires_at':expires,'created_at':now()}}})
        if changed.modified_count:
            try:await queue_account_email(existing,'invite',token,expires)
            except Exception as exc:
                logging.warning('invite_resend_queue_failed error_type=%s',type(exc).__name__)
    return {'ok':True,'delivery_available':await _managed_mail_ready()}

@router.post('/password-reset', response_model=Result)
async def password_reset_request(body:PasswordResetRequest,request:Request):
    email=body.email.lower();ip=request.client.host if request.client else 'unknown'
    await rate_limit('password-reset-ip:'+ip,20,300)
    await rate_limit('password-reset-email:'+email,5,900)
    user=await db.users.find_one({'email':email,'status':'active'},{'_id':0,'id':1,'name':1,'email':1,'language':1})
    if user and await _managed_mail_ready():
        token=new_email_action_token();expires=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
        issued=await db.users.update_one({'id':user['id'],'email':email,'status':'active'},
            {'$set':{'password_reset':{'token_hash':email_action_token_digest(token),'expires_at':expires,'created_at':now()}}})
        if not issued.modified_count:return {'ok':True,'delivery_available':await _managed_mail_ready()}
        try:await queue_account_email(user,'reset',token,expires)
        except Exception as exc:
            try:await db.users.update_one({'id':user['id'],'password_reset.token_hash':email_action_token_digest(token)},{'$unset':{'password_reset':''}})
            except Exception:pass
            logging.warning('account_email_enqueue_failed error_type=%s',type(exc).__name__)
    # The same successful response is used for known and unknown addresses.
    return {'ok':True,'delivery_available':await _managed_mail_ready()}

@router.post('/first-login/complete', response_model=Result)
async def first_login_complete(body:FirstLoginComplete,request:Request):
    await rate_limit('first-login-complete-ip:'+(request.client.host if request.client else 'unknown'),20,300)
    if body.new_password!=body.confirm_password:
        fail(422,'PASSWORD_MISMATCH','Passwords do not match.')
    password_policy(body.new_password)
    token_hash=email_action_token_digest(body.token)
    user=await db.users.find_one({
        'first_login.token_hash':token_hash,
        'first_login.expires_at':{'$gt':now()},
        'status':'pending_activation','account_setup_pending':True},
        {'_id':0,'id':1,'email':1})
    if not user:fail(400,'FIRST_LOGIN_INVALID','This invitation is invalid or expired.')
    changed=await db.users.update_one({
        'id':user['id'],'first_login.token_hash':token_hash,
        'first_login.expires_at':{'$gt':now()},'status':'pending_activation',
        'account_setup_pending':True},
        {'$set':{'password_hash':hasher.hash(body.new_password),'status':'active',
                 'account_setup_pending':False,'password_changed_at':now(),
                 'updated_at':now()},
         '$unset':{'first_login':''},'$inc':{'security_version':1,'record_version':1}})
    if changed.modified_count!=1:fail(400,'FIRST_LOGIN_INVALID','This invitation has already been used.')
    await audit({'id':user['id'],'name':'Invited portal user'},
                'auth.first_login_completed','user',user['id'],
                after={'activated':True,'email_verified':True})
    return {'ok':True}

@router.post('/password-reset/complete', response_model=Result)
async def password_reset_complete(body:PasswordResetComplete,request:Request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('password-reset-complete-ip:'+ip,20,300)
    if body.new_password!=body.confirm_password:fail(422,'PASSWORD_MISMATCH','The new passwords do not match.')
    password_policy(body.new_password)
    token_hash=email_action_token_digest(body.token)
    user=await db.users.find_one({'password_reset.token_hash':token_hash,
        'password_reset.expires_at':{'$gt':now()},'status':'active'},
        {'_id':0,'id':1,'email_verified':1,'security_version':1})
    if not user:fail(400,'PASSWORD_RESET_INVALID','This password reset link is invalid or expired. Request a new link.')
    changed=await db.users.update_one({'id':user['id'],'password_reset.token_hash':token_hash,
        'password_reset.expires_at':{'$gt':now()},'status':'active'},
        {'$set':{'password_hash':hasher.hash(body.new_password),'password_changed_at':now(),'updated_at':now(),
            'email_verified':True,'email_verification_status':'verified','email_verified_at':now()},
         '$unset':{'password_reset':'','email_verification':''},'$inc':{'security_version':1,'record_version':1}})
    if not changed.modified_count:fail(400,'PASSWORD_RESET_INVALID','This password reset link is invalid or expired. Request a new link.')
    await db.sessions.update_many({'user_id':user['id'],'revoked':False},{'$set':{'revoked':True}})
    await audit({'id':user['id'],'name':'Account user'},'auth.password_reset_completed','user',user['id'],
        after={'sessions_revoked':True,'email_verified':True})
    return {'ok':True}

@router.post('/login', response_model=Result)
async def login(body: Credentials, request: Request, response: Response):
    await rate_limit('login-ip:'+request.client.host, 30, 300)
    await rate_limit('login:'+body.email.lower(), 8, 300)
    user = await db.users.find_one({'email': body.email.lower()}, {'_id': 0})
    valid = False
    try:
        verified = hasher.verify(user.get('password_hash') or dummy_hash if user else dummy_hash, body.password)
        valid = bool(user) and verified
    except (VerifyMismatchError, VerificationError):
        pass
    if not valid or user['status'] not in ('active','pending_mfa'):
        await audit(None, 'auth.login_failed')
        fail(401, 'INVALID_CREDENTIALS', 'Email or password is incorrect.')
    trusted=await trusted_device_for_login(request,user)
    if trusted:
        await audit(user,'auth.trusted_device_used','trusted_device',trusted['id'])
        return await issue_session(user,response,True,trusted_device_id=trusted['id'])
    if request.cookies.get(TRUSTED_DEVICE_COOKIE):clear_trusted_device_cookie(response)
    if any(r not in ('customer','dealer') for r in user['roles']) or user.get('mfa_enabled'):
        challenge=await challenge_for(user, not user.get('mfa_enabled'))
        response.headers['Cache-Control']='no-store'
        response.headers['Pragma']='no-cache'
        return challenge
    return await issue_session(user, response)

@router.post('/mobile/login', response_model=Result)
async def mobile_login(body:MobileCredentials,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('login-ip:'+ip,30,300)
    await rate_limit('login:'+body.email.lower(),8,300)
    user=await db.users.find_one({'email':body.email.lower()},{'_id':0})
    valid=False
    try:
        verified=hasher.verify((user.get('password_hash') or dummy_hash) if user else dummy_hash,body.password)
        valid=bool(user) and verified
    except (VerifyMismatchError,VerificationError):
        pass
    allowed_roles=set(user.get('roles') or []) if user else set()
    if (not valid or not allowed_roles or not allowed_roles.issubset({'customer','dealer'})
            or user.get('status') not in ('active','pending_mfa')):
        await audit(None,'auth.login_failed')
        fail(401,'INVALID_CREDENTIALS','Email or password is incorrect.')
    trusted=await trusted_mobile_device_for_login(user,body.trusted_device_token)
    if trusted:
        await audit(user,'auth.trusted_device_used','trusted_device',trusted['id'],after={'client_type':'mobile'})
        return await issue_mobile_session(user,True,trusted_device_id=trusted['id'])
    if user.get('mfa_enabled') or user.get('status')=='pending_mfa':
        challenge=await challenge_for(user,not user.get('mfa_enabled'),client_type='mobile')
        return challenge
    return await issue_mobile_session(user)

@router.post('/mfa', response_model=Result)
async def verify_mfa(body: MFA, request: Request, response: Response):
    return await complete_mfa(body,request,response,'web')

@router.post('/mobile/mfa', response_model=Result)
async def verify_mobile_mfa(body:MFA,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return await complete_mfa(body,request,response,'mobile')

async def complete_mfa(body:MFA,request:Request,response:Response,client_type:str):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('mfa:'+ip,20,300)
    client_filter={'client_type':'mobile'} if client_type=='mobile' else {'client_type':{'$ne':'mobile'}}
    challenge = await db.auth_challenges.find_one_and_update({'token_hash': digest(body.challenge), 'used': False,
        'expires_at': {'$gt': now()}, 'attempts': {'$lt': 5},**client_filter},
        {'$inc': {'attempts': 1}}, projection={'_id': 0})
    if not challenge:
        fail(401, 'CHALLENGE_EXPIRED', 'This verification expired. Please sign in again.')
    user = await db.users.find_one({'id': challenge['user_id'], 'status': {'$in': ['active','pending_mfa']}}, {'_id': 0})
    if user and challenge.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    if client_type=='mobile' and (not user or not user.get('roles')
            or not set(user['roles']).issubset({'customer','dealer'})):
        # A role change can happen while an MFA challenge is outstanding. Consume
        # that challenge rather than completing mobile enrollment for a new role.
        await db.auth_challenges.update_one({'id':challenge['id'],'used':False},{'$set':{'used':True}})
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    valid_totp=False
    try:
        valid_totp=bool(user and user.get('mfa_secret') and pyotp.TOTP(crypto.decrypt(user['mfa_secret'].encode()).decode()).verify(body.code, valid_window=1))
    except Exception:
        valid_totp=False
    recovery_hash=recovery_code_hash(user['id'],body.code) if user else None
    valid_recovery=bool(recovery_hash and recovery_hash in user.get('recovery_code_hashes',[]))
    factor='authenticator' if valid_totp else ('recovery' if valid_recovery else '')
    if not user or not factor:
        await audit(user, 'auth.mfa_failed')
        fail(401, 'INVALID_CODE', 'Verification code is incorrect.')
    if body.remember_device_days is not None and factor=='recovery':
        fail(403,'RECOVERY_DEVICE_FORBIDDEN','A recovery code cannot be used to remember this browser.')
    if body.remember_device_days is not None and not trusted_device_allowed(user):
        fail(403,'TRUSTED_DEVICE_FORBIDDEN','Your role policy does not allow remembering this device.')
    consumed = await db.auth_challenges.update_one({'id': challenge['id'], 'used': False}, {'$set': {'used': True}})
    if not consumed.modified_count:
        fail(401, 'CHALLENGE_USED', 'This verification has already been used.')
    if factor=='recovery':
        version=user.get('security_version',0)
        code_filter={'id':user['id'],'recovery_code_hashes':recovery_hash}
        code_filter.update({'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version})
        used=await db.users.update_one(code_filter,{'$pull':{'recovery_code_hashes':recovery_hash},'$set':{'recovery_code_last_used_at':now()},'$inc':{'record_version':1}})
        if not used.modified_count:
            await audit(user,'auth.mfa_failed',after={'factor':'recovery'})
            fail(401,'INVALID_CODE','This recovery code has already been used. Use another code or sign in again.')
        await audit(user,'auth.mfa_recovery_used','user',user['id'],after={'factor':'recovery'})
    else:
        replay_key = digest(user['id']+body.code)
        try:
            await db.mfa_replays.update_one({'key': replay_key, 'until': {'$lte': now()}},
                {'$set': {'until': (datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()}}, upsert=True)
        except DuplicateKeyError:
            fail(401, 'CODE_USED', 'Wait for the next authenticator code and sign in again.')
    version=user.get('security_version',0)
    condition={'id':user['id'],'status':{'$in':['active','pending_mfa']}}
    version_match={'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version}
    condition['$and']=[version_match]
    recovery_codes=[]
    update={'$set':{'mfa_enabled':True,'status':'active'},'$inc':{'record_version':1}}
    if not user.get('mfa_enabled') and not user.get('recovery_code_hashes') and factor=='authenticator':
        recovery_codes=generate_recovery_codes()
        update['$set']['recovery_code_hashes']=[recovery_code_hash(user['id'],code) for code in recovery_codes]
        update['$set']['recovery_codes_generated_at']=now()
        # Only the first successful enrollment creates a set. Concurrent enrollments
        # may still sign in, but cannot invalidate a set already shown to the user.
        condition['$and'].extend([{'mfa_enabled':{'$ne':True}}, {'$or':[{'recovery_code_hashes':{'$exists':False}},{'recovery_code_hashes':[]},{'recovery_code_hashes':None}]}])
    updated=await db.users.update_one(condition,update)
    if not updated.matched_count and recovery_codes:
        recovery_codes=[]
        existing_filter={'id':user['id'],'status':'active'}
        existing_filter.update({'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version})
        user=await db.users.find_one(existing_filter,{'_id':0})
        if not user or not user.get('mfa_enabled'):fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    elif not updated.matched_count:
        fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    else:
        user.update(mfa_enabled=True, status='active')
        if recovery_codes:
            user['recovery_code_hashes']=[recovery_code_hash(user['id'],code) for code in recovery_codes]
    trusted_device_id=None
    if body.remember_device_days is not None:
        token=secrets.token_urlsafe(48)
        expires=(datetime.now(timezone.utc)+timedelta(days=body.remember_device_days)).isoformat()
        device=document(user_id=user['id'],token_hash=digest(token),security_version=version,
            created_by='user_opt_in',created_from_user_agent=request.headers.get('user-agent','')[:240],
            created_at=now(),last_used_at=now(),expires_at=expires,revoked=False,client_type=client_type)
        await db.trusted_devices.insert_one(device.copy())
        trusted_device_id=device['id']
        if client_type=='web':
            response.set_cookie(TRUSTED_DEVICE_COOKIE,token,httponly=True,secure=True,samesite='lax',
                max_age=body.remember_device_days*24*60*60,path='/')
        await audit(user,'auth.trusted_device_added','trusted_device',trusted_device_id,
            after={'duration_days':body.remember_device_days,'expires_at':expires,'client_type':client_type})
    if client_type=='mobile':
        result=await issue_mobile_session(user,True,trusted_device_id=trusted_device_id)
        if trusted_device_id:result['trusted_device_token']=token
    else:
        result=await issue_session(user,response,True,trusted_device_id=trusted_device_id)
    result['trusted_device_saved']=bool(trusted_device_id)
    if recovery_codes:result['recovery_codes']=recovery_codes
    return result

@router.get('/business-account', response_model=Result)
async def business_account(user=Depends(current_user)):
    """Business management data is withheld until authorized staff approve the account."""
    if user.get('account_type') != 'business' or user.get('business_approval_state') != 'approved':
        fail(403, 'BUSINESS_APPROVAL_REQUIRED', 'Your business account must be approved first.')
    customer_ids = user.get('customer_ids') or []
    if not customer_ids:
        fail(404, 'BUSINESS_NOT_FOUND', 'No business customer record is linked.')
    row = await db.customers.find_one({'id':{'$in':customer_ids},'customer_type':'business',
                                      'business_approval_state':'approved','status':'active'},
                                     {'_id':0,'id':1,'business_name':1,'legal_name':1,'country_code':1,
                                      'vat_number':1,'vat_validation.state':1,'city':1,'address':1})
    if not row:
        fail(403, 'BUSINESS_APPROVAL_REQUIRED', 'This business account is not currently approved.')
    return row

@router.get('/me', response_model=Result)
async def me(user=Depends(current_user)):
    return {'user': safe_user(user), 'csrf': user['_session']['csrf']}

@router.get('/mobile/me',response_model=Result)
async def mobile_me(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    return {'user':safe_user(user)}

@router.get('/session', response_model=Result)
async def session_status(request: Request):
    try:
        user = await current_user(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return {'user': None, 'csrf': ''}
        raise
    return {'user': safe_user(user), 'csrf': user['_session']['csrf']}

@router.post('/logout', response_model=Result)
async def logout(response: Response, user=Depends(current_user)):
    if user['_session'].get('client_type')=='mobile':fail(400,'MOBILE_LOGOUT_ROUTE_REQUIRED','Use the mobile logout endpoint.')
    await db.sessions.update_one({'id': user['_session']['id']}, {'$set': {'revoked': True}})
    response.delete_cookie(COOKIE, path='/', secure=True, httponly=True)
    return {'ok': True}

@router.get('/sessions', response_model=list[Result])
async def sessions(user=Depends(current_user)):
    rows = await db.sessions.find({'user_id':user['id'],'revoked':False,'expires_at':{'$gt':now()}},
        {'_id':0,'token_hash':0,'csrf':0}).to_list(100)
    return [{**r,'current':r['id']==user['_session']['id']} for r in rows]

@router.post('/mobile/logout',response_model=Result)
async def mobile_logout(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    await db.sessions.update_one({'id':user['_session']['id'],'client_type':'mobile','revoked':False},
        {'$set':{'revoked':True,'revoked_at':now()}})
    await audit(user,'auth.mobile_logout','session',user['_session']['id'])
    return {'ok':True}

@router.get('/mobile/sessions',response_model=list[Result])
async def mobile_sessions(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    rows=await db.sessions.find({'user_id':user['id'],'client_type':'mobile','revoked':False,
        'expires_at':{'$gt':now()}},{'_id':0,'token_hash':0,'csrf':0}).sort('created_at',-1).limit(100).to_list(100)
    return [{**row,'current':row['id']==user['_session']['id']} for row in rows]

@router.delete('/mobile/sessions/{session_id}',response_model=Result)
async def revoke_mobile_session(session_id:str,user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    revoked=await db.sessions.update_one({'id':session_id,'user_id':user['id'],'client_type':'mobile','revoked':False},
        {'$set':{'revoked':True,'revoked_at':now()}})
    if revoked.modified_count:await audit(user,'auth.mobile_session_revoked','session',session_id)
    return {'ok':True}

@router.delete('/sessions/{session_id}', response_model=Result)
async def revoke(session_id: str, user=Depends(current_user)):
    await db.sessions.update_one({'id':session_id,'user_id':user['id']}, {'$set':{'revoked':True}})
    await audit(user,'auth.session_revoked','session',session_id)
    return {'ok':True}
,'$options':'i'}},
        {'_id':0,'id':1,'name':1,'email':1,'language':1,'status':1,
         'roles':1,'account_setup_pending':1,'registration_review_state':1,
         'first_login.created_at':1})
    if email == os.environ['OWNER_EMAIL'].lower() or existing_user:
        # Never issue an invitation to an established account just because a
        # stranger entered its email on public registration. A genuinely
        # never-activated, already-approved customer login is the only case.
        if existing_user:
            try:await maybe_queue_unactivated_invitation(existing_user)
            except Exception as exc:
                logging.warning('first_login_automatic_invitation_failed error_type=%s',type(exc).__name__)
        return {'registration_status':'existing_profile_review',
                'delivery_available':await _managed_mail_ready()}

    is_business = body.account_type == 'business'
    if is_business and (len(body.business_name.strip()) < 2 or not body.vat_number.strip()):
        fail(422, 'BUSINESS_DETAILS_REQUIRED', 'Business registration requires a company name and VAT number.')
    if not is_business and (body.vat_number or body.business_name):
        fail(422, 'INDIVIDUAL_DETAILS_ONLY', 'Individual registration does not accept business fields.')
    vat_number = ''
    vat_evidence = {'state':'not_required'}
    if is_business:
        from vies import normalize_vat, check_provider
        country, vat = normalize_vat(body.country_code, body.vat_number)
        vat_number = country + vat
        result = await check_provider(country, vat) if os.environ.get('VIES_API_URL') else {'state':'unavailable'}
        vat_evidence = {'state':result['state'], 'source':'EC_VIES', 'checked_at':now(),
                        'request_identifier':result.get('request_identifier','')}
    from registration_match import find_crm_matches,receive_existing_match
    existing_crm=await find_crm_matches(email,vat_number)
    if existing_crm:
        result=await receive_existing_match(
            body.name,email,body.account_type,existing_crm,vat_number,body.language)
        result['delivery_available']=await _managed_mail_ready()
        return result
    customer = document(business_name=body.business_name if is_business else body.name, name=body.name,
        email=email, phone='', country_code=body.country_code.upper(), city='',
        customer_type=body.account_type, status='active', owner_org_id='rteq', source='website',
        vat_number=vat_number, vat_validation=vat_evidence, marketing_consent=False,
        business_approval_state='pending' if is_business else 'not_required',
        registration_review_state='pending',onboarding_state='ready',record_version=1)
    user = document(name=body.name, email=email, password_hash=hasher.hash(body.password), roles=['customer'],
        grants=[], denials=[], status='active', language=body.language, customer_ids=[customer['id']], organization_id=customer['id'], mfa_enabled=False,
        account_type=body.account_type, business_approval_state=customer['business_approval_state'],
        registration_source='website',registration_review_state='pending',
        email_verified=False,email_verification_status='unverified')
    # Non-financial onboarding is a compensating workflow on a standalone dev DB.
    # Financial posting never uses this fallback (see core.transaction).
    try:
        await db.customers.insert_one(customer.copy())
        await db.wallets.insert_one(document(customer_id=customer['id'], available=0, reserved=0))
        await db.users.insert_one(user.copy())
    except Exception:
        await db.customers.delete_one({'id': customer['id']})
        await db.wallets.delete_one({'customer_id': customer['id']})
        raise
    await audit(user, 'customer.registered', 'customer', customer['id'])
    # Registration succeeds even during an alert-delivery outage; the durable
    # pending approval row remains visible in the admin review queue.
    try:
        from notification_center import notify
        await notify('customer.registration_requested',customer['id'],
            summary='New registration awaiting approval: '+customer['business_name'],
            recipient_roles=['admin','super_admin'],
            source_event_id='registration:'+customer['id'])
    except Exception as exc:
        logging.warning('registration_staff_alert_failed error_type=%s',type(exc).__name__)
    verification_queued=await queue_verification_email(user)
    result=await issue_session(user, response)
    result['email_verification_queued']=verification_queued
    result['email_verification_available']=await _managed_mail_ready()
    return result

async def _managed_mail_ready():
    from delivery_settings import smtp_delivery_ready
    return await smtp_delivery_ready()

async def queue_verification_email(user):
    if user.get('email_verified') or not await _managed_mail_ready():return False
    token=new_email_action_token();expires=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
    result=await db.users.update_one({'id':user['id'],'email':user['email'],'email_verified':{'$ne':True}},
        {'$set':{'email_verification':{'token_hash':email_action_token_digest(token),'email':user['email'],'expires_at':expires,'created_at':now()},
            'email_verification_status':'pending'}})
    if not result.modified_count:return False
    try:await queue_account_email(user,'verify',token,expires)
    except Exception as exc:
        try:await db.users.update_one({'id':user['id'],'email_verification.token_hash':email_action_token_digest(token)},
            {'$unset':{'email_verification':''},'$set':{'email_verification_status':'unverified'}})
        except Exception:pass
        logging.warning('account_email_enqueue_failed error_type=%s',type(exc).__name__)
        return False
    return True

async def queue_account_email(user,kind,token,expires):
    if kind not in {'verify','reset','invite'}:raise ValueError('Unsupported account email action')
    row=document(user_id=user['id'],kind=kind,
        token_ciphertext=crypto.encrypt(token.encode()).decode(),token_expires_at=expires,
        state='pending',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.insert_one(row.copy())

async def queue_sales_quote_email(quote_id,token,token_hash,expires):
    row=document(quote_id=quote_id,kind='sales_quote',token_hash=token_hash,
        token_ciphertext=crypto.encrypt(token.encode()).decode(),token_expires_at=expires,
        state='waiting',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.insert_one(row.copy())
    return row

async def queue_notification_email(user_id,customer_id,notice_id,session=None):
    delivery_key=f"notification:{notice_id}:{user_id}:email"
    delivery=document(notification_id=notice_id,recipient_user_id=user_id,customer_id=customer_id,
        channel='email',state='queued',attempts=0,next_attempt_at=now(),delivery_key=delivery_key)
    await db.notification_deliveries.update_one({'delivery_key':delivery_key},
        {'$setOnInsert':delivery},upsert=True,session=session)
    saved=await db.notification_deliveries.find_one({'delivery_key':delivery_key},{'_id':0,'id':1},session=session)
    expires=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
    job=document(user_id=user_id,customer_id=customer_id,notification_id=notice_id,delivery_id=saved['id'],
        delivery_key=delivery_key,kind='notification',token_expires_at=expires,state='pending',attempts=0,next_attempt_at=now())
    await db.account_email_outbox.update_one({'delivery_key':delivery_key},
        {'$setOnInsert':job},upsert=True,session=session)

async def _set_notification_delivery(job,state,**fields):
    if job and job.get('kind')=='notification' and job.get('delivery_id'):
        await db.notification_deliveries.update_one({'id':job['delivery_id']},
            {'$set':{'state':state,'updated_at':now(),**fields}})

async def _set_sales_quote_delivery(job,state,**fields):
    if job and job.get('kind')=='sales_quote' and job.get('quote_id'):
        from sales_quotes import set_quote_delivery_status
        await set_quote_delivery_status(job,state,**fields)

async def notification_email_context(job):
    user=await db.users.find_one({'id':job['user_id'],'status':'active','email_verified':True},
        {'_id':0,'id':1,'name':1,'email':1,'language':1,'roles':1,'customer_ids':1,'organization_id':1,
         'grants':1,'denials':1,'notification_preferences':1})
    if not user:return None
    roles=set(user.get('roles') or [])
    if not roles or not roles.issubset({'customer','dealer'}) or 'message.read' in user.get('denials',[]):return None
    scope=await customer_scope(user,'message.read')
    customer=await db.customers.find_one({'$and':[scope,{'id':job['customer_id'],'status':'active',
        'portal_enabled':{'$ne':False},'notification_email':{'$ne':False}}]},{'_id':0,'id':1})
    if not customer:return None
    opted_out_contact=await db.customer_contacts.find_one({'customer_id':job['customer_id'],'portal_user_id':user['id'],
        'transactional_email':False},{'_id':0,'id':1})
    if not notification_email_eligible(user,job['customer_id'],[customer['id']],contact_email_allowed=not bool(opted_out_contact)):return None
    notice=await db.notifications.find_one({'id':job['notification_id'],'customer_id':job['customer_id'],'channel':{'$in':['in_app','email']}},
        {'_id':0,'id':1,'read_by':1})
    if not notice or user['id'] in notice.get('read_by',[]):return None
    return user

async def account_email_worker():
    collection=db.account_email_outbox
    while True:
        job=None;lease_token=''
        try:
            current=now()
            expired=await collection.find_one_and_update({'state':{'$in':['waiting','pending','retry','sending']},'token_expires_at':{'$lte':current}},
                {'$set':{'state':'expired','updated_at':current,'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                 '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':''}},
                sort=[('token_expires_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0})
            if expired:
                await _set_notification_delivery(expired,'expired')
                await _set_sales_quote_delivery(expired,'expired')
                continue
            from delivery_settings import smtp_delivery_ready
            if not await smtp_delivery_ready():
                await asyncio.sleep(5)
                continue
            lease_token=secrets.token_urlsafe(18)
            job=await collection.find_one_and_update({'$or':[
                {'state':{'$in':['pending','retry']},'next_attempt_at':{'$lte':current}},
                {'state':'sending','lease_expires_at':{'$lte':current}},
            ]},{'$set':{'state':'sending','lease_token':lease_token,'lease_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat(),'updated_at':current},
                '$inc':{'attempts':1}},sort=[('created_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0})
            if not job:
                await asyncio.sleep(1)
                continue
            await _set_notification_delivery(job,'sending',attempts=job.get('attempts',1))
            token=''
            if job['kind']=='notification':
                user=await notification_email_context(job)
            elif job['kind'] in {'verify','reset','invite'}:
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                field={'verify':'email_verification','reset':'password_reset',
                       'invite':'first_login'}[job['kind']]
                user=await db.users.find_one({'id':job['user_id'],
                    'status':'pending_activation' if job['kind']=='invite' else 'active',
                    field+'.token_hash':email_action_token_digest(token),
                    field+'.expires_at':{'$gt':now()}},
                    {'_id':0,'id':1,'name':1,'email':1,'language':1})
            elif job['kind']=='match_verify':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                match=await db.registration_match_requests.find_one({
                    'id':job['match_request_id'],'state':'pending',
                    'email_verification.token_hash':email_action_token_digest(token),
                    'email_verification.expires_at':{'$gt':now()}},
                    {'_id':0,'name':1,'email':1,'language':1})
                user=match
            elif job['kind']=='marketing_opt_in':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                from marketing_consent import pending_confirmation_context
                user=await pending_confirmation_context(job,token)
            elif job['kind']=='sales_quote':
                token=crypto.decrypt(job['token_ciphertext'].encode()).decode()
                from sales_quotes import sales_quote_email_context
                quote_context=await sales_quote_email_context(job,token)
                user=quote_context
            else:
                user=None
            if not user:
                await collection.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
                    {'$set':{'state':'cancelled','updated_at':now(),'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                     '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':''}})
                await _set_notification_delivery(job,'cancelled')
                await _set_sales_quote_delivery(job,'cancelled')
                continue
            if job['kind']=='notification':link=public_app_url()+'/portal'
            elif job['kind']=='sales_quote':link=account_action_link('/quote-response',token)
            elif job['kind']=='marketing_opt_in':link=account_action_link('/marketing/consent',token)
            elif job['kind']=='invite':link=account_action_link('/first-login',token)
            elif job['kind']=='match_verify':link=account_action_link('/registration-match/verify-email',token)
            else:link=account_action_link('/verify-email' if job['kind']=='verify' else '/password-reset',token)
            subject,text_body,html_body=account_email_content(job['kind'],user.get('name',''),link,user.get('language','en'))
            await send_account_email(user['email'],subject,text_body,html_body)
            await collection.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
                {'$set':{'state':'sent','sent_at':now(),'updated_at':now(),'purge_at':datetime.now(timezone.utc)+timedelta(days=30)},
                 '$unset':{'token_ciphertext':'','lease_expires_at':'','lease_token':'','last_error':''}})
            await _set_notification_delivery(job,'sent',sent_at=now())
            await _set_sales_quote_delivery(job,'sent',sent_at=now())
        except EmailDeliveryError as exc:
            try:await _retry_account_email_job(job,type(exc).__name__,lease_token if job else '')
            except Exception as retry_exc:
                logging.warning('account_email_retry_failed error_type=%s',type(retry_exc).__name__)
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('account_email_worker_failed error_type=%s',type(exc).__name__)
            try:await _retry_account_email_job(job,type(exc).__name__,lease_token if job else '')
            except Exception as retry_exc:
                logging.warning('account_email_retry_failed error_type=%s',type(retry_exc).__name__)
            await asyncio.sleep(2)

async def _retry_account_email_job(job,error_type,lease_token):
    if not job:return
    attempts=job.get('attempts',1)
    current=now()
    if retries_exhausted(attempts):
        changes={'state':'dead','last_error':error_type,'updated_at':current,
            'purge_at':datetime.now(timezone.utc)+timedelta(days=30)}
        unset={'token_ciphertext':'','lease_expires_at':'','lease_token':''}
    else:
        changes={'state':'retry','last_error':error_type,'updated_at':current,
            'next_attempt_at':(datetime.now(timezone.utc)+timedelta(seconds=retry_delay_seconds(attempts))).isoformat()}
        unset={'lease_expires_at':'','lease_token':''}
    retried=await db.account_email_outbox.update_one({'id':job['id'],'state':'sending','lease_token':lease_token},
        {'$set':changes,'$unset':unset})
    if not retried.modified_count:return
    delivery_state='dead' if retries_exhausted(attempts) else 'retry'
    delivery_fields={'last_error':error_type,'attempts':attempts}
    if not retries_exhausted(attempts):delivery_fields['next_attempt_at']=changes['next_attempt_at']
    await _set_notification_delivery(job,delivery_state,**delivery_fields)
    await _set_sales_quote_delivery(job,delivery_state,**delivery_fields)

@router.post('/verify-email', response_model=Result)
async def verify_email(body:EmailVerification,request:Request):
    await rate_limit('verify-email-ip:'+(request.client.host if request.client else 'unknown'),20,300)
    token_hash=email_action_token_digest(body.token)
    row=await db.users.find_one({'email_verification.token_hash':token_hash,
        'email_verification.expires_at':{'$gt':now()},'email_verification.email':{'$type':'string'}},
        {'_id':0,'id':1,'email':1,'email_verification':1})
    if not row:fail(400,'EMAIL_VERIFICATION_INVALID','This email verification link is invalid or expired. Request a new link.')
    changed=await db.users.update_one({'id':row['id'],'email':row['email'],
        'email_verification.token_hash':token_hash,'email_verification.expires_at':{'$gt':now()}},
        {'$set':{'email_verified':True,'email_verification_status':'verified','email_verified_at':now(),'updated_at':now()},
         '$unset':{'email_verification':''},'$inc':{'record_version':1}})
    if not changed.modified_count:fail(400,'EMAIL_VERIFICATION_INVALID','This email verification link is invalid or expired. Request a new link.')
    await audit({'id':row['id'],'name':'Account user'},'auth.email_verified','user',row['id'])
    return {'ok':True}

@router.post('/first-login/resend',response_model=Result)
async def first_login_resend(body:PasswordResetRequest,request:Request):
    email=str(body.email).casefold()
    await rate_limit('invite-resend-ip:'+(request.client.host if request.client else 'unknown'),10,300)
    await rate_limit('invite-resend-mail:'+email,3,3600)
    existing=await db.users.find_one({
        'email':email,'status':'pending_activation','account_setup_pending':True},
        {'_id':0,'id':1,'email':1,'name':1,'language':1})
    if existing:
        token=new_email_action_token()
        expires=(datetime.now(timezone.utc)+timedelta(hours=48)).isoformat()
        changed=await db.users.update_one({
            'id':existing['id'],'status':'pending_activation','account_setup_pending':True},
            {'$set':{'first_login':{'token_hash':email_action_token_digest(token),
                       'expires_at':expires,'created_at':now()}}})
        if changed.modified_count:
            try:await queue_account_email(existing,'invite',token,expires)
            except Exception as exc:
                logging.warning('invite_resend_queue_failed error_type=%s',type(exc).__name__)
    return {'ok':True,'delivery_available':await _managed_mail_ready()}

@router.post('/password-reset', response_model=Result)
async def password_reset_request(body:PasswordResetRequest,request:Request):
    email=body.email.lower();ip=request.client.host if request.client else 'unknown'
    await rate_limit('password-reset-ip:'+ip,20,300)
    await rate_limit('password-reset-email:'+email,5,900)
    user=await db.users.find_one({'email':email,'status':'active'},{'_id':0,'id':1,'name':1,'email':1,'language':1})
    if user and await _managed_mail_ready():
        token=new_email_action_token();expires=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
        issued=await db.users.update_one({'id':user['id'],'email':email,'status':'active'},
            {'$set':{'password_reset':{'token_hash':email_action_token_digest(token),'expires_at':expires,'created_at':now()}}})
        if not issued.modified_count:return {'ok':True,'delivery_available':await _managed_mail_ready()}
        try:await queue_account_email(user,'reset',token,expires)
        except Exception as exc:
            try:await db.users.update_one({'id':user['id'],'password_reset.token_hash':email_action_token_digest(token)},{'$unset':{'password_reset':''}})
            except Exception:pass
            logging.warning('account_email_enqueue_failed error_type=%s',type(exc).__name__)
    # The same successful response is used for known and unknown addresses.
    return {'ok':True,'delivery_available':await _managed_mail_ready()}

@router.post('/first-login/complete', response_model=Result)
async def first_login_complete(body:FirstLoginComplete,request:Request):
    await rate_limit('first-login-complete-ip:'+(request.client.host if request.client else 'unknown'),20,300)
    if body.new_password!=body.confirm_password:
        fail(422,'PASSWORD_MISMATCH','Passwords do not match.')
    password_policy(body.new_password)
    token_hash=email_action_token_digest(body.token)
    user=await db.users.find_one({
        'first_login.token_hash':token_hash,
        'first_login.expires_at':{'$gt':now()},
        'status':'pending_activation','account_setup_pending':True},
        {'_id':0,'id':1,'email':1})
    if not user:fail(400,'FIRST_LOGIN_INVALID','This invitation is invalid or expired.')
    changed=await db.users.update_one({
        'id':user['id'],'first_login.token_hash':token_hash,
        'first_login.expires_at':{'$gt':now()},'status':'pending_activation',
        'account_setup_pending':True},
        {'$set':{'password_hash':hasher.hash(body.new_password),'status':'active',
                 'account_setup_pending':False,'password_changed_at':now(),
                 'updated_at':now()},
         '$unset':{'first_login':''},'$inc':{'security_version':1,'record_version':1}})
    if changed.modified_count!=1:fail(400,'FIRST_LOGIN_INVALID','This invitation has already been used.')
    await audit({'id':user['id'],'name':'Invited portal user'},
                'auth.first_login_completed','user',user['id'],
                after={'activated':True,'email_verified':True})
    return {'ok':True}

@router.post('/password-reset/complete', response_model=Result)
async def password_reset_complete(body:PasswordResetComplete,request:Request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('password-reset-complete-ip:'+ip,20,300)
    if body.new_password!=body.confirm_password:fail(422,'PASSWORD_MISMATCH','The new passwords do not match.')
    password_policy(body.new_password)
    token_hash=email_action_token_digest(body.token)
    user=await db.users.find_one({'password_reset.token_hash':token_hash,
        'password_reset.expires_at':{'$gt':now()},'status':'active'},
        {'_id':0,'id':1,'email_verified':1,'security_version':1})
    if not user:fail(400,'PASSWORD_RESET_INVALID','This password reset link is invalid or expired. Request a new link.')
    changed=await db.users.update_one({'id':user['id'],'password_reset.token_hash':token_hash,
        'password_reset.expires_at':{'$gt':now()},'status':'active'},
        {'$set':{'password_hash':hasher.hash(body.new_password),'password_changed_at':now(),'updated_at':now(),
            'email_verified':True,'email_verification_status':'verified','email_verified_at':now()},
         '$unset':{'password_reset':'','email_verification':''},'$inc':{'security_version':1,'record_version':1}})
    if not changed.modified_count:fail(400,'PASSWORD_RESET_INVALID','This password reset link is invalid or expired. Request a new link.')
    await db.sessions.update_many({'user_id':user['id'],'revoked':False},{'$set':{'revoked':True}})
    await audit({'id':user['id'],'name':'Account user'},'auth.password_reset_completed','user',user['id'],
        after={'sessions_revoked':True,'email_verified':True})
    return {'ok':True}

@router.post('/login', response_model=Result)
async def login(body: Credentials, request: Request, response: Response):
    await rate_limit('login-ip:'+request.client.host, 30, 300)
    await rate_limit('login:'+body.email.lower(), 8, 300)
    user = await db.users.find_one({'email': body.email.lower()}, {'_id': 0})
    valid = False
    try:
        verified = hasher.verify(user.get('password_hash') or dummy_hash if user else dummy_hash, body.password)
        valid = bool(user) and verified
    except (VerifyMismatchError, VerificationError):
        pass
    if not valid or user['status'] not in ('active','pending_mfa'):
        await audit(None, 'auth.login_failed')
        fail(401, 'INVALID_CREDENTIALS', 'Email or password is incorrect.')
    trusted=await trusted_device_for_login(request,user)
    if trusted:
        await audit(user,'auth.trusted_device_used','trusted_device',trusted['id'])
        return await issue_session(user,response,True,trusted_device_id=trusted['id'])
    if request.cookies.get(TRUSTED_DEVICE_COOKIE):clear_trusted_device_cookie(response)
    if any(r not in ('customer','dealer') for r in user['roles']) or user.get('mfa_enabled'):
        challenge=await challenge_for(user, not user.get('mfa_enabled'))
        response.headers['Cache-Control']='no-store'
        response.headers['Pragma']='no-cache'
        return challenge
    return await issue_session(user, response)

@router.post('/mobile/login', response_model=Result)
async def mobile_login(body:MobileCredentials,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('login-ip:'+ip,30,300)
    await rate_limit('login:'+body.email.lower(),8,300)
    user=await db.users.find_one({'email':body.email.lower()},{'_id':0})
    valid=False
    try:
        verified=hasher.verify((user.get('password_hash') or dummy_hash) if user else dummy_hash,body.password)
        valid=bool(user) and verified
    except (VerifyMismatchError,VerificationError):
        pass
    allowed_roles=set(user.get('roles') or []) if user else set()
    if (not valid or not allowed_roles or not allowed_roles.issubset({'customer','dealer'})
            or user.get('status') not in ('active','pending_mfa')):
        await audit(None,'auth.login_failed')
        fail(401,'INVALID_CREDENTIALS','Email or password is incorrect.')
    trusted=await trusted_mobile_device_for_login(user,body.trusted_device_token)
    if trusted:
        await audit(user,'auth.trusted_device_used','trusted_device',trusted['id'],after={'client_type':'mobile'})
        return await issue_mobile_session(user,True,trusted_device_id=trusted['id'])
    if user.get('mfa_enabled') or user.get('status')=='pending_mfa':
        challenge=await challenge_for(user,not user.get('mfa_enabled'),client_type='mobile')
        return challenge
    return await issue_mobile_session(user)

@router.post('/mfa', response_model=Result)
async def verify_mfa(body: MFA, request: Request, response: Response):
    return await complete_mfa(body,request,response,'web')

@router.post('/mobile/mfa', response_model=Result)
async def verify_mobile_mfa(body:MFA,request:Request,response:Response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return await complete_mfa(body,request,response,'mobile')

async def complete_mfa(body:MFA,request:Request,response:Response,client_type:str):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('mfa:'+ip,20,300)
    client_filter={'client_type':'mobile'} if client_type=='mobile' else {'client_type':{'$ne':'mobile'}}
    challenge = await db.auth_challenges.find_one_and_update({'token_hash': digest(body.challenge), 'used': False,
        'expires_at': {'$gt': now()}, 'attempts': {'$lt': 5},**client_filter},
        {'$inc': {'attempts': 1}}, projection={'_id': 0})
    if not challenge:
        fail(401, 'CHALLENGE_EXPIRED', 'This verification expired. Please sign in again.')
    user = await db.users.find_one({'id': challenge['user_id'], 'status': {'$in': ['active','pending_mfa']}}, {'_id': 0})
    if user and challenge.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    if client_type=='mobile' and (not user or not user.get('roles')
            or not set(user['roles']).issubset({'customer','dealer'})):
        # A role change can happen while an MFA challenge is outstanding. Consume
        # that challenge rather than completing mobile enrollment for a new role.
        await db.auth_challenges.update_one({'id':challenge['id'],'used':False},{'$set':{'used':True}})
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    valid_totp=False
    try:
        valid_totp=bool(user and user.get('mfa_secret') and pyotp.TOTP(crypto.decrypt(user['mfa_secret'].encode()).decode()).verify(body.code, valid_window=1))
    except Exception:
        valid_totp=False
    recovery_hash=recovery_code_hash(user['id'],body.code) if user else None
    valid_recovery=bool(recovery_hash and recovery_hash in user.get('recovery_code_hashes',[]))
    factor='authenticator' if valid_totp else ('recovery' if valid_recovery else '')
    if not user or not factor:
        await audit(user, 'auth.mfa_failed')
        fail(401, 'INVALID_CODE', 'Verification code is incorrect.')
    if body.remember_device_days is not None and factor=='recovery':
        fail(403,'RECOVERY_DEVICE_FORBIDDEN','A recovery code cannot be used to remember this browser.')
    if body.remember_device_days is not None and not trusted_device_allowed(user):
        fail(403,'TRUSTED_DEVICE_FORBIDDEN','Your role policy does not allow remembering this device.')
    consumed = await db.auth_challenges.update_one({'id': challenge['id'], 'used': False}, {'$set': {'used': True}})
    if not consumed.modified_count:
        fail(401, 'CHALLENGE_USED', 'This verification has already been used.')
    if factor=='recovery':
        version=user.get('security_version',0)
        code_filter={'id':user['id'],'recovery_code_hashes':recovery_hash}
        code_filter.update({'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version})
        used=await db.users.update_one(code_filter,{'$pull':{'recovery_code_hashes':recovery_hash},'$set':{'recovery_code_last_used_at':now()},'$inc':{'record_version':1}})
        if not used.modified_count:
            await audit(user,'auth.mfa_failed',after={'factor':'recovery'})
            fail(401,'INVALID_CODE','This recovery code has already been used. Use another code or sign in again.')
        await audit(user,'auth.mfa_recovery_used','user',user['id'],after={'factor':'recovery'})
    else:
        replay_key = digest(user['id']+body.code)
        try:
            await db.mfa_replays.update_one({'key': replay_key, 'until': {'$lte': now()}},
                {'$set': {'until': (datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()}}, upsert=True)
        except DuplicateKeyError:
            fail(401, 'CODE_USED', 'Wait for the next authenticator code and sign in again.')
    version=user.get('security_version',0)
    condition={'id':user['id'],'status':{'$in':['active','pending_mfa']}}
    version_match={'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version}
    condition['$and']=[version_match]
    recovery_codes=[]
    update={'$set':{'mfa_enabled':True,'status':'active'},'$inc':{'record_version':1}}
    if not user.get('mfa_enabled') and not user.get('recovery_code_hashes') and factor=='authenticator':
        recovery_codes=generate_recovery_codes()
        update['$set']['recovery_code_hashes']=[recovery_code_hash(user['id'],code) for code in recovery_codes]
        update['$set']['recovery_codes_generated_at']=now()
        # Only the first successful enrollment creates a set. Concurrent enrollments
        # may still sign in, but cannot invalidate a set already shown to the user.
        condition['$and'].extend([{'mfa_enabled':{'$ne':True}}, {'$or':[{'recovery_code_hashes':{'$exists':False}},{'recovery_code_hashes':[]},{'recovery_code_hashes':None}]}])
    updated=await db.users.update_one(condition,update)
    if not updated.matched_count and recovery_codes:
        recovery_codes=[]
        existing_filter={'id':user['id'],'status':'active'}
        existing_filter.update({'$or':[{'security_version':0},{'security_version':{'$exists':False}}]} if version==0 else {'security_version':version})
        user=await db.users.find_one(existing_filter,{'_id':0})
        if not user or not user.get('mfa_enabled'):fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    elif not updated.matched_count:
        fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
    else:
        user.update(mfa_enabled=True, status='active')
        if recovery_codes:
            user['recovery_code_hashes']=[recovery_code_hash(user['id'],code) for code in recovery_codes]
    trusted_device_id=None
    if body.remember_device_days is not None:
        token=secrets.token_urlsafe(48)
        expires=(datetime.now(timezone.utc)+timedelta(days=body.remember_device_days)).isoformat()
        device=document(user_id=user['id'],token_hash=digest(token),security_version=version,
            created_by='user_opt_in',created_from_user_agent=request.headers.get('user-agent','')[:240],
            created_at=now(),last_used_at=now(),expires_at=expires,revoked=False,client_type=client_type)
        await db.trusted_devices.insert_one(device.copy())
        trusted_device_id=device['id']
        if client_type=='web':
            response.set_cookie(TRUSTED_DEVICE_COOKIE,token,httponly=True,secure=True,samesite='lax',
                max_age=body.remember_device_days*24*60*60,path='/')
        await audit(user,'auth.trusted_device_added','trusted_device',trusted_device_id,
            after={'duration_days':body.remember_device_days,'expires_at':expires,'client_type':client_type})
    if client_type=='mobile':
        result=await issue_mobile_session(user,True,trusted_device_id=trusted_device_id)
        if trusted_device_id:result['trusted_device_token']=token
    else:
        result=await issue_session(user,response,True,trusted_device_id=trusted_device_id)
    result['trusted_device_saved']=bool(trusted_device_id)
    if recovery_codes:result['recovery_codes']=recovery_codes
    return result

@router.get('/business-account', response_model=Result)
async def business_account(user=Depends(current_user)):
    """Business management data is withheld until authorized staff approve the account."""
    if user.get('account_type') != 'business' or user.get('business_approval_state') != 'approved':
        fail(403, 'BUSINESS_APPROVAL_REQUIRED', 'Your business account must be approved first.')
    customer_ids = user.get('customer_ids') or []
    if not customer_ids:
        fail(404, 'BUSINESS_NOT_FOUND', 'No business customer record is linked.')
    row = await db.customers.find_one({'id':{'$in':customer_ids},'customer_type':'business',
                                      'business_approval_state':'approved','status':'active'},
                                     {'_id':0,'id':1,'business_name':1,'legal_name':1,'country_code':1,
                                      'vat_number':1,'vat_validation.state':1,'city':1,'address':1})
    if not row:
        fail(403, 'BUSINESS_APPROVAL_REQUIRED', 'This business account is not currently approved.')
    return row

@router.get('/me', response_model=Result)
async def me(user=Depends(current_user)):
    return {'user': safe_user(user), 'csrf': user['_session']['csrf']}

@router.get('/mobile/me',response_model=Result)
async def mobile_me(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    return {'user':safe_user(user)}

@router.get('/session', response_model=Result)
async def session_status(request: Request):
    try:
        user = await current_user(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return {'user': None, 'csrf': ''}
        raise
    return {'user': safe_user(user), 'csrf': user['_session']['csrf']}

@router.post('/logout', response_model=Result)
async def logout(response: Response, user=Depends(current_user)):
    if user['_session'].get('client_type')=='mobile':fail(400,'MOBILE_LOGOUT_ROUTE_REQUIRED','Use the mobile logout endpoint.')
    await db.sessions.update_one({'id': user['_session']['id']}, {'$set': {'revoked': True}})
    response.delete_cookie(COOKIE, path='/', secure=True, httponly=True)
    return {'ok': True}

@router.get('/sessions', response_model=list[Result])
async def sessions(user=Depends(current_user)):
    rows = await db.sessions.find({'user_id':user['id'],'revoked':False,'expires_at':{'$gt':now()}},
        {'_id':0,'token_hash':0,'csrf':0}).to_list(100)
    return [{**r,'current':r['id']==user['_session']['id']} for r in rows]

@router.post('/mobile/logout',response_model=Result)
async def mobile_logout(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    await db.sessions.update_one({'id':user['_session']['id'],'client_type':'mobile','revoked':False},
        {'$set':{'revoked':True,'revoked_at':now()}})
    await audit(user,'auth.mobile_logout','session',user['_session']['id'])
    return {'ok':True}

@router.get('/mobile/sessions',response_model=list[Result])
async def mobile_sessions(user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    rows=await db.sessions.find({'user_id':user['id'],'client_type':'mobile','revoked':False,
        'expires_at':{'$gt':now()}},{'_id':0,'token_hash':0,'csrf':0}).sort('created_at',-1).limit(100).to_list(100)
    return [{**row,'current':row['id']==user['_session']['id']} for row in rows]

@router.delete('/mobile/sessions/{session_id}',response_model=Result)
async def revoke_mobile_session(session_id:str,user=Depends(current_user)):
    if user['_session'].get('client_type')!='mobile':fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    revoked=await db.sessions.update_one({'id':session_id,'user_id':user['id'],'client_type':'mobile','revoked':False},
        {'$set':{'revoked':True,'revoked_at':now()}})
    if revoked.modified_count:await audit(user,'auth.mobile_session_revoked','session',session_id)
    return {'ok':True}

@router.delete('/sessions/{session_id}', response_model=Result)
async def revoke(session_id: str, user=Depends(current_user)):
    await db.sessions.update_one({'id':session_id,'user_id':user['id']}, {'$set':{'revoked':True}})
    await audit(user,'auth.session_revoked','session',session_id)
    return {'ok':True}
