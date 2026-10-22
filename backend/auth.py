import os
import secrets
import hmac
from datetime import datetime, timezone, timedelta
from typing import Literal
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from cryptography.fernet import Fernet
from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter, Depends, Request, Response, HTTPException
from pydantic import EmailStr, Field
from core import db, Input, Result, document, digest, now, fail, audit, permissions, rate_limit, require, transaction, ORIGIN, ALLOWED_ORIGINS
from mfa_recovery import generate_recovery_codes, recovery_code_hash

router = APIRouter(prefix='/auth')
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
crypto = Fernet(os.environ['ENCRYPTION_KEY'].encode())
COOKIE = '__Host-rteq-session'
TRUSTED_DEVICE_COOKIE = '__Host-rteq-device'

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
    },{'_id':0,'id':1,'user_id':1,'token_hash':1,'expires_at':1})
    if row:
        await db.trusted_devices.update_one({'id':row['id'],'revoked':False},{'$set':{'last_used_at':now()}})
    return row

def safe_user(user):
    public={k:user.get(k) for k in ('id','name','email','phone','job_title','bio','country_code','city','address','postal_code','timezone','roles','status','language','customer_ids','organization_id','mfa_enabled')}
    public.update(permissions=sorted(permissions(user)),email_verified=bool(user.get('email_verified')),
        avatar_url='/api/v1/auth/profile/avatar?v='+user['avatar_version'] if user.get('avatar_version') else None)
    return public

async def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    session = await db.sessions.find_one({'token_hash': digest(token or ''), 'expires_at': {'$gt': now()}, 'revoked': False}, {'_id': 0})
    if not session:
        fail(401, 'AUTH_REQUIRED', 'Please sign in to continue.')
    user = await db.users.find_one({'id': session['user_id'], 'status': 'active'}, {'_id': 0})
    if not user:
        fail(401, 'SESSION_REVOKED', 'Your session has been revoked.')
    if session.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Account security changed. Please sign in again.')
    privileged = any(r not in ('customer','dealer') for r in user['roles'])
    if not privileged and user.get('customer_ids'):
        disabled=await db.customer_contacts.distinct('customer_id',{'portal_user_id':user['id'],'portal_enabled':False})
        accessible=await db.customers.find_one({'id':{'$in':[cid for cid in user['customer_ids'] if cid not in disabled]},'portal_enabled':{'$ne':False}}, {'_id':0,'id':1})
        if not accessible:fail(403,'PORTAL_DISABLED','Portal access is disabled for this customer account.')
    idle_limit = timedelta(minutes=30 if privileged else 120)
    last_active = datetime.fromisoformat(session.get('last_active', session['created_at']))
    if datetime.now(timezone.utc) - last_active > idle_limit:
        await db.sessions.update_one({'id': session['id']}, {'$set': {'revoked': True}})
        fail(401, 'SESSION_EXPIRED', 'Your session expired. Please sign in again.')
    if request.method not in ('GET','HEAD','OPTIONS'):
        if request.headers.get('origin') not in ALLOWED_ORIGINS or not hmac.compare_digest(request.headers.get('x-csrf-token',''), session['csrf']):
            fail(403, 'CSRF_REJECTED', 'Request verification failed. Refresh and try again.')
    if (any(r not in ('customer','dealer') for r in user['roles']) or user.get('mfa_enabled')) and not session.get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'Multi-factor authentication is required.')
    await db.sessions.update_one({'id': session['id']}, {'$set': {'last_active': now()}})
    user['_session'] = session
    return user

async def issue_session(user, response, mfa=False, trusted_device_id=None):
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(24)
    hours = 4 if any(r not in ('customer','dealer') for r in user['roles']) else 12
    session=document(user_id=user['id'], token_hash=digest(token), csrf=csrf,
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat(), revoked=False, mfa_verified=mfa,
        security_version=user.get('security_version',0),trusted_device_id=trusted_device_id)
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

class Credentials(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

class Registration(Credentials):
    name: str = Field(min_length=2, max_length=120)
    business_name: str = Field(min_length=2, max_length=180)
    language: str = Field(default='en', pattern='^(en|el)$')

class Setup(Input):
    token: str
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)

class MFA(Input):
    challenge: str
    code: str = Field(min_length=1, max_length=64)
    remember_device_days: Literal[30,60,90] | None = None

def password_policy(password):
    if len(password) < 12 or password.lower() in {'password12345','password123456','rteqsolutions'}:
        fail(422, 'PASSWORD_POLICY', 'Use a unique password of at least 12 characters.')

async def challenge_for(user, enroll=False):
    if not user.get('mfa_secret'):
        fail(401,'MFA_UNAVAILABLE','Authenticator configuration is unavailable. Contact an authorized administrator.')
    key = secrets.token_urlsafe(32)
    await db.auth_challenges.insert_one(document(token_hash=digest(key), user_id=user['id'], attempts=0, used=False,
        expires_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat(),security_version=user.get('security_version',0)))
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

@router.post('/register', response_model=Result)
async def register(body: Registration, request: Request, response: Response):
    await rate_limit('register:'+request.client.host, 5, 300)
    password_policy(body.password)
    email = body.email.lower()
    if email == os.environ['OWNER_EMAIL'].lower() or await db.users.find_one({'email': email}, {'_id': 0, 'id': 1}):
        fail(409, 'REGISTRATION_UNAVAILABLE', 'Registration is unavailable for this address. Please sign in.')
    customer = document(business_name=body.business_name, name=body.name, email=email, phone='', country_code='CY',
        city='', customer_type='business', status='active', owner_org_id='rteq', source='website', vat_number='', marketing_consent=False)
    user = document(name=body.name, email=email, password_hash=hasher.hash(body.password), roles=['customer'],
        grants=[], denials=[], status='active', language=body.language, customer_ids=[customer['id']], organization_id=customer['id'], mfa_enabled=False)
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
    return await issue_session(user, response)

@router.post('/login', response_model=Result)
async def login(body: Credentials, request: Request, response: Response):
    await rate_limit('login-ip:'+request.client.host, 30, 300)
    await rate_limit('login:'+body.email.lower(), 8, 300)
    user = await db.users.find_one({'email': body.email.lower()}, {'_id': 0})
    valid = False
    try:
        verified = hasher.verify(user['password_hash'] if user else dummy_hash, body.password)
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

@router.post('/mfa', response_model=Result)
async def verify_mfa(body: MFA, request: Request, response: Response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    await rate_limit('mfa:'+request.client.host, 20, 300)
    challenge = await db.auth_challenges.find_one_and_update({'token_hash': digest(body.challenge), 'used': False,
        'expires_at': {'$gt': now()}, 'attempts': {'$lt': 5}}, {'$inc': {'attempts': 1}}, projection={'_id': 0})
    if not challenge:
        fail(401, 'CHALLENGE_EXPIRED', 'This verification expired. Please sign in again.')
    user = await db.users.find_one({'id': challenge['user_id'], 'status': {'$in': ['active','pending_mfa']}}, {'_id': 0})
    if user and challenge.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Account security changed. Start a new sign-in.')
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
            created_at=now(),last_used_at=now(),expires_at=expires,revoked=False)
        await db.trusted_devices.insert_one(device.copy())
        trusted_device_id=device['id']
        response.set_cookie(TRUSTED_DEVICE_COOKIE,token,httponly=True,secure=True,samesite='lax',
            max_age=body.remember_device_days*24*60*60,path='/')
        await audit(user,'auth.trusted_device_added','trusted_device',trusted_device_id,
            after={'duration_days':body.remember_device_days,'expires_at':expires})
    result=await issue_session(user,response,True,trusted_device_id=trusted_device_id)
    result['trusted_device_saved']=bool(trusted_device_id)
    if recovery_codes:result['recovery_codes']=recovery_codes
    return result

@router.get('/me', response_model=Result)
async def me(user=Depends(current_user)):
    return {'user': safe_user(user), 'csrf': user['_session']['csrf']}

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
    await db.sessions.update_one({'id': user['_session']['id']}, {'$set': {'revoked': True}})
    response.delete_cookie(COOKIE, path='/', secure=True, httponly=True)
    return {'ok': True}

@router.get('/sessions', response_model=list[Result])
async def sessions(user=Depends(current_user)):
    rows = await db.sessions.find({'user_id':user['id'],'revoked':False,'expires_at':{'$gt':now()}},
        {'_id':0,'token_hash':0,'csrf':0}).to_list(100)
    return [{**r,'current':r['id']==user['_session']['id']} for r in rows]

@router.delete('/sessions/{session_id}', response_model=Result)
async def revoke(session_id: str, user=Depends(current_user)):
    await db.sessions.update_one({'id':session_id,'user_id':user['id']}, {'$set':{'revoked':True}})
    await audit(user,'auth.session_revoked','session',session_id)
    return {'ok':True}
