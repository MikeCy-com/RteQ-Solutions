"""Self-only profile and step-up account management for every authenticated role."""
import secrets,hmac,hashlib,io,asyncio,os
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError,available_timezones
from fastapi import APIRouter,Depends,Response,UploadFile,File
from pydantic import Field,EmailStr,field_validator
from argon2.exceptions import VerificationError
from pymongo.errors import DuplicateKeyError
from PIL import Image,UnidentifiedImageError
import pyotp
from core import db,Input,Result,now,digest,fail,audit,rate_limit,document
from auth import current_user,safe_user,hasher,crypto,issue_session,issue_mobile_session,TRUSTED_DEVICE_COOKIE,queue_verification_email
from email_delivery import smtp_configured
from notification_policy import notification_preferences
from mobile_push import disable_user_push_devices, enable_push_preference, push_configured
from mfa_recovery import generate_recovery_codes as new_mfa_recovery_codes, recovery_code_hash
from vies import COUNTRIES

async def _smtp_delivery_ready():
    from delivery_settings import smtp_delivery_ready
    return await smtp_delivery_ready()

router=APIRouter(prefix='/auth/profile')

def needs_mfa(user):
    return bool(user.get('mfa_enabled')) or any(r not in ('customer','dealer') for r in user['roles'])

def version_condition(user):
    v=user.get('security_version',0)
    return {'id':user['id'],'$or':[{'security_version':v},{'security_version':{'$exists':False}}]} if v==0 else {'id':user['id'],'security_version':v}

async def consume_code(user,code):
    try:
        valid=bool(user.get('mfa_secret')) and pyotp.TOTP(crypto.decrypt(user['mfa_secret'].encode()).decode()).verify(code,valid_window=1)
    except Exception:valid=False
    if valid:
        try:
            await db.mfa_replays.update_one({'key':digest(user['id']+code),'until':{'$lte':now()}},{'$set':{'until':(datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()}},upsert=True)
        except DuplicateKeyError:fail(409,'CODE_USED','This code was already used. Wait for the next code in your authenticator.')
        return
    recovery_hash=recovery_code_hash(user['id'],code)
    if recovery_hash:
        condition=version_condition(user)
        condition['recovery_code_hashes']=recovery_hash
        consumed=await db.users.update_one(condition,{'$pull':{'recovery_code_hashes':recovery_hash},'$set':{'recovery_code_last_used_at':now()},'$inc':{'record_version':1}})
        if consumed.modified_count:
            await audit(user,'auth.mfa_recovery_used','user',user['id'],after={'factor':'recovery','purpose':'step_up'})
            return
    await audit(user,'auth.step_up_failed',after={'factor':'authenticator_or_recovery'})
    fail(401,'INVALID_CODE','Enter a current authenticator code or an unused recovery code.')

class StepUp(Input):
    current_password:str=Field(min_length=1,max_length=256)
    current_code:str=Field(default='',max_length=64)

async def step_up(user,body:StepUp):
    await rate_limit('profile-step-up:'+user['id'],8,300)
    try:valid=hasher.verify(user['password_hash'],body.current_password)
    except VerificationError:valid=False
    if not valid:
        await audit(user,'auth.step_up_failed',after={'factor':'password'})
        fail(401,'CURRENT_PASSWORD_INVALID','Your current password is incorrect.')
    if needs_mfa(user):await consume_code(user,body.current_code)

async def rotate_after_change(old_user,response):
    fresh=await db.users.find_one({'id':old_user['id']},{'_id':0})
    await db.sessions.update_many({'user_id':old_user['id'],'$or':[{'security_version':{'$lt':fresh['security_version']}},{'security_version':{'$exists':False}}]}, {'$set':{'revoked':True}})
    if old_user['_session'].get('client_type')=='mobile':
        return await issue_mobile_session(fresh,mfa=bool(fresh.get('mfa_enabled')))
    # Reissue this browser only; the user version invalidated all old sessions atomically.
    return await issue_session(fresh,response,mfa=bool(fresh.get('mfa_enabled')))

class Details(Input):
    name:str=Field(min_length=2,max_length=120)
    phone:str=Field(default='',max_length=40)
    job_title:str=Field(default='',max_length=120)
    bio:str=Field(default='',max_length=1000)
    country_code:str=Field(default='',max_length=2)
    city:str=Field(default='',max_length=100)
    address:str=Field(default='',max_length=500)
    postal_code:str=Field(default='',max_length=30)
    language:str=Field(default='en',pattern='^(en|el)$')
    timezone:str=Field(default='Europe/Nicosia',max_length=80)
    @field_validator('country_code')
    @classmethod
    def valid_country(cls,v):
        v=v.upper()
        if v and v not in COUNTRIES:raise ValueError('Select a supported country.')
        return v
    @field_validator('timezone')
    @classmethod
    def valid_timezone(cls,v):
        try:ZoneInfo(v)
        except (ZoneInfoNotFoundError,ValueError):raise ValueError('Select a valid timezone.')
        return v

@router.get('',response_model=Result)
async def get_profile(user=Depends(current_user)):
    fields={k:user.get(k,'') for k in ('name','phone','job_title','bio','country_code','city','address','postal_code')}
    fields.update(language=user.get('language','en'),timezone=user.get('timezone','Europe/Nicosia'))
    cid=next(iter(user.get('customer_ids',[])),None)
    customer=await db.customers.find_one({'id':cid},{'_id':0,'id':1,'marketing_consent':1}) if cid else None
    result={'details':fields,'user':safe_user(user),'mfa_required':needs_mfa(user),'can_disable_mfa':all(r in ('customer','dealer') for r in user['roles']),
        'recovery_codes_remaining':len(user.get('recovery_code_hashes') or []),
        'marketing_customer_id':customer['id'] if customer else None,'marketing_consent':bool(customer and customer.get('marketing_consent')),
        'email_verified':bool(user.get('email_verified')),'email_verification_available':await _smtp_delivery_ready(),'authenticator_change_pending':bool(user.get('pending_mfa') and user['pending_mfa'].get('expires_at','')>now())}
    result['notification_preferences']=notification_preferences(user)
    result['email_delivery_available']=await _smtp_delivery_ready()
    result['push_delivery_available']=push_configured()
    return result

class NotificationPreferenceChange(Input):
    in_app:bool|None=None
    email:bool|None=None
    push:bool|None=None

@router.patch('/notifications',response_model=Result)
async def update_notification_preferences(body:NotificationPreferenceChange,user=Depends(current_user)):
    await rate_limit('profile-notification-preferences:'+user['id'],12,300)
    if body.push is True and (body.in_app is False or (body.in_app is None and not notification_preferences(user)['in_app'])):
        fail(422,'PUSH_REQUIRES_IN_APP','Push notifications require in-app notifications to stay enabled.')
    preferences=notification_preferences(user)
    if body.in_app is not None:preferences['in_app']=body.in_app
    if body.email is not None:preferences['email']=body.email
    if body.push is not None:
        if body.push:await enable_push_preference(user)
        preferences['push']=body.push
    if not preferences['in_app']:
        preferences['push']=False
    if body.in_app is None and body.email is None and body.push is None:fail(422,'EMPTY_UPDATE','Choose at least one notification preference to update.')
    updated=await db.users.update_one(version_condition(user),
        {'$set':{'notification_preferences':preferences,'updated_at':now()},'$inc':{'record_version':1}})
    if not updated.matched_count:fail(409,'SECURITY_STATE_CHANGED','Account settings changed. Refresh and try again.')
    if not preferences['push']:
        await disable_user_push_devices(user['id'])
    await audit(user,'profile.notification_preferences_changed','user',user['id'],
        after={'in_app':preferences['in_app'],'email':preferences['email'],'push':preferences['push']})
    return {'notification_preferences':preferences}

@router.post('/verify-email',response_model=Result)
async def resend_email_verification(response:Response,user=Depends(current_user)):
    await rate_limit('email-verification-resend:'+user['id'],4,3600)
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    queued=await queue_verification_email(user)
    await audit(user,'auth.email_verification_requested','user',user['id'],after={'queued':queued})
    return {'ok':True,'queued':queued,'available':await _smtp_delivery_ready()}

@router.post('/recovery-codes',response_model=Result)
async def regenerate_recovery_codes(body:StepUp,response:Response,user=Depends(current_user)):
    if not user.get('mfa_enabled'):
        fail(409,'MFA_NOT_ENABLED','Enable an authenticator before generating recovery codes.')
    await step_up(user,body)
    fresh=await db.users.find_one({**version_condition(user),'mfa_enabled':True},{'_id':0,'record_version':1})
    if not fresh:fail(409,'SECURITY_STATE_CHANGED','Account security changed. Sign in again before retrying.')
    expected_record_version=fresh.get('record_version')
    codes=new_mfa_recovery_codes()
    hashes=[recovery_code_hash(user['id'],code) for code in codes]
    condition=version_condition(user)
    condition['record_version']=expected_record_version if expected_record_version is not None else {'$exists':False}
    result=await db.users.update_one(condition,{'$set':{'recovery_code_hashes':hashes,
        'recovery_codes_generated_at':now(),'updated_at':now()},'$inc':{'record_version':1}})
    if not result.modified_count:fail(409,'RECOVERY_CODES_CHANGED','Recovery codes changed in another request. Refresh and retry.')
    await audit(user,'profile.mfa_recovery_codes_regenerated','user',user['id'],after={'count':len(codes)})
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return {'recovery_codes':codes,'remaining':len(codes)}

@router.get('/trusted-devices',response_model=list[Result])
async def trusted_devices(user=Depends(current_user)):
    rows=await db.trusted_devices.find({'user_id':user['id'],'revoked':False,
        'expires_at':{'$gt':now()},'security_version':user.get('security_version',0)},
        {'_id':0,'id':1,'created_at':1,'last_used_at':1,'expires_at':1,'created_from_user_agent':1}).sort('last_used_at',-1).limit(100).to_list(100)
    current_id=user['_session'].get('trusted_device_id')
    return [{**row,'current':row['id']==current_id} for row in rows]

@router.delete('/trusted-devices/{device_id}',response_model=Result)
async def revoke_trusted_device(device_id:str,response:Response,user=Depends(current_user)):
    device=await db.trusted_devices.find_one({'id':device_id,'user_id':user['id'],'revoked':False,
        'security_version':user.get('security_version',0)},{'_id':0,'id':1})
    if not device:fail(404,'TRUSTED_DEVICE_NOT_FOUND','Trusted device not found.')
    result=await db.trusted_devices.update_one({'id':device_id,'user_id':user['id'],'revoked':False},
        {'$set':{'revoked':True,'revoked_at':now(),'revoked_by':user['id']}})
    if not result.modified_count:fail(409,'TRUSTED_DEVICE_CHANGED','Trusted device changed. Refresh before retrying.')
    current=user['_session'].get('trusted_device_id')==device_id
    await db.sessions.update_many({'user_id':user['id'],'trusted_device_id':device_id,'revoked':False,
        'id':{'$ne':user['_session']['id']}},{'$set':{'revoked':True}})
    if current:response.delete_cookie(TRUSTED_DEVICE_COOKIE,path='/',secure=True,httponly=True,samesite='lax')
    await audit(user,'auth.trusted_device_revoked','trusted_device',device_id,
        after={'current_session_preserved':current,'other_device_sessions_revoked':True})
    return {'ok':True,'current_session_preserved':current}

@router.get('/options',response_model=Result)
async def profile_options(user=Depends(current_user)):
    return {'countries':COUNTRIES,'timezones':sorted(available_timezones()),'languages':['en','el']}

@router.patch('',response_model=Result)
async def edit_profile(body:Details,user=Depends(current_user)):
    data=body.model_dump()
    await db.users.update_one({'id':user['id'],'status':'active'},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    await audit(user,'profile.updated','user',user['id'],after={'fields':[k for k,v in data.items() if user.get(k)!=v]})
    fresh=await db.users.find_one({'id':user['id']},{'_id':0})
    return {'user':safe_user(fresh),'csrf':user['_session']['csrf']}

class EmailChange(StepUp):
    email:EmailStr
    confirm_unverified:bool=False

@router.post('/email',response_model=Result)
async def change_email(body:EmailChange,response:Response,user=Depends(current_user)):
    email=body.email.lower()
    if email==user['email']:fail(422,'EMAIL_UNCHANGED','Enter a different email address.')
    if not body.confirm_unverified:fail(422,'EMAIL_ACKNOWLEDGEMENT_REQUIRED','Acknowledge that the new email is not ownership-verified yet.')
    existing=await db.users.find_one({'email':email},{'_id':0,'id':1})
    if existing:fail(409,'EMAIL_UNAVAILABLE','This email address is unavailable.')
    # The bootstrap email remains reserved if its owner has changed login addresses.
    if email==os.environ['OWNER_EMAIL'].lower() and not user.get('bootstrap_owner'):fail(409,'EMAIL_UNAVAILABLE','This email address is unavailable.')
    await step_up(user,body)
    result=await db.users.update_one(version_condition(user),{'$set':{'email':email,'email_verified':False,'email_verification_status':'unverified','email_changed_at':now(),'updated_at':now()},'$inc':{'security_version':1},'$unset':{'pending_mfa':'','password_reset':'','email_verification':''}})
    if not result.modified_count:fail(409,'SECURITY_STATE_CHANGED','Account security changed. Sign in again before retrying.')
    await audit(user,'profile.email_changed','user',user['id'],after={'email_verified':False,'other_sessions_revoked':True})
    updated_user=await db.users.find_one({'id':user['id']},{'_id':0})
    session=await rotate_after_change(user,response)
    session['email_verification_queued']=await queue_verification_email(updated_user)
    session['email_verification_available']=smtp_configured()
    return session

class PasswordChange(StepUp):
    new_password:str=Field(min_length=12,max_length=256)
    confirm_password:str=Field(min_length=12,max_length=256)

@router.post('/password',response_model=Result)
async def change_password(body:PasswordChange,response:Response,user=Depends(current_user)):
    from auth import password_policy
    if body.new_password!=body.confirm_password:fail(422,'PASSWORD_MISMATCH','The new passwords do not match.')
    if hmac.compare_digest(body.new_password,body.current_password):fail(422,'PASSWORD_UNCHANGED','Choose a different password.')
    password_policy(body.new_password);await step_up(user,body)
    hashed=hasher.hash(body.new_password)
    result=await db.users.update_one(version_condition(user),{'$set':{'password_hash':hashed,'password_changed_at':now(),'updated_at':now()},'$inc':{'security_version':1},'$unset':{'pending_mfa':'','password_reset':''}})
    if not result.modified_count:fail(409,'SECURITY_STATE_CHANGED','Account security changed. Sign in again before retrying.')
    await audit(user,'profile.password_changed','user',user['id'],after={'other_sessions_revoked':True})
    return await rotate_after_change(user,response)

@router.post('/authenticator/start',response_model=Result)
async def authenticator_start(body:StepUp,response:Response,user=Depends(current_user)):
    await step_up(user,body)
    token=secrets.token_urlsafe(32);secret=pyotp.random_base32();expires=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()
    pending={'token_hash':digest(token),'secret':crypto.encrypt(secret.encode()).decode(),'expires_at':expires,'attempts':0,'session_id':user['_session']['id']}
    result=await db.users.update_one(version_condition(user),{'$set':{'pending_mfa':pending}})
    if not result.modified_count:fail(409,'SECURITY_STATE_CHANGED','Account security changed. Sign in again.')
    await audit(user,'profile.authenticator_change_started','user',user['id'])
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return {'challenge':token,'secret':secret,'provisioning_uri':pyotp.TOTP(secret).provisioning_uri(user['email'],issuer_name='RTEQ OS'),
        'expires_at':expires,'old_authenticator_active':bool(user.get('mfa_enabled'))}

class ConfirmMFA(Input):
    challenge:str=Field(min_length=20,max_length=100)
    code:str=Field(pattern=r'^\d{6}$')

@router.post('/authenticator/confirm',response_model=Result)
async def authenticator_confirm(body:ConfirmMFA,response:Response,user=Depends(current_user)):
    await rate_limit('profile-mfa-confirm:'+user['id'],10,300)
    condition={**version_condition(user),'pending_mfa.token_hash':digest(body.challenge),'pending_mfa.expires_at':{'$gt':now()},'pending_mfa.attempts':{'$lt':5},'pending_mfa.session_id':user['_session']['id']}
    record=await db.users.find_one_and_update(condition,{'$inc':{'pending_mfa.attempts':1}},projection={'_id':0})
    if not record:fail(409,'MFA_CHANGE_EXPIRED','This authenticator setup expired or changed. Start again; your old authenticator is unchanged.')
    pending=record['pending_mfa'];secret=crypto.decrypt(pending['secret'].encode()).decode()
    if not pyotp.TOTP(secret).verify(body.code,valid_window=1):fail(401,'NEW_AUTHENTICATOR_INVALID','Enter the code from the NEW authenticator setup.')
    changes={'mfa_secret':pending['secret'],'mfa_enabled':True,'mfa_changed_at':now(),'updated_at':now()}
    recovery_codes=[]
    if not record.get('recovery_code_hashes'):
        recovery_codes=new_mfa_recovery_codes()
        changes['recovery_code_hashes']=[recovery_code_hash(user['id'],code) for code in recovery_codes]
        changes['recovery_codes_generated_at']=now()
    confirm_filter={**version_condition(user),'pending_mfa.token_hash':digest(body.challenge),'pending_mfa.session_id':user['_session']['id'],'pending_mfa.expires_at':{'$gt':now()}}
    if recovery_codes:
        confirm_filter['$and']=[{'$or':[{'recovery_code_hashes':{'$exists':False}},{'recovery_code_hashes':[]},{'recovery_code_hashes':None}]}]
    result=await db.users.update_one(confirm_filter,
        {'$set':changes,'$inc':{'security_version':1,'record_version':1},'$unset':{'pending_mfa':''}})
    if not result.modified_count:fail(409,'SECURITY_STATE_CHANGED','This setup has already been used or was replaced.')
    await db.mfa_replays.update_one({'key':digest(user['id']+body.code)},{'$set':{'until':(datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()}},upsert=True)
    await audit(user,'profile.authenticator_changed','user',user['id'],after={'other_sessions_revoked':True})
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    session=await rotate_after_change(user,response)
    if recovery_codes:session['recovery_codes']=recovery_codes
    return session

@router.delete('/authenticator/pending',response_model=Result)
async def cancel_authenticator(user=Depends(current_user)):
    await db.users.update_one({'id':user['id'],'pending_mfa.session_id':user['_session']['id']},{'$unset':{'pending_mfa':''}})
    await audit(user,'profile.authenticator_change_cancelled','user',user['id']);return {'ok':True}

@router.post('/authenticator/disable',response_model=Result)
async def disable_authenticator(body:StepUp,response:Response,user=Depends(current_user)):
    if any(r not in ('customer','dealer') for r in user['roles']):fail(403,'MFA_POLICY_REQUIRED','Your role requires an authenticator. You can replace it, but not disable it.')
    if not user.get('mfa_enabled'):fail(409,'MFA_NOT_ENABLED','No authenticator is enabled.')
    await step_up(user,body)
    r=await db.users.update_one(version_condition(user),{'$set':{'mfa_enabled':False,'updated_at':now()},'$unset':{'mfa_secret':'','pending_mfa':'','recovery_code_hashes':'','recovery_codes_generated_at':''},'$inc':{'security_version':1,'record_version':1}})
    if not r.modified_count:fail(409,'SECURITY_STATE_CHANGED','Account security changed. Sign in again.')
    await audit(user,'profile.authenticator_disabled','user',user['id']);return await rotate_after_change(user,response)

@router.post('/avatar',response_model=Result)
async def upload_avatar(file:UploadFile=File(...),user=Depends(current_user)):
    await rate_limit('profile-avatar:'+user['id'],8,300)
    raw=await file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024:fail(422,'AVATAR_TOO_LARGE','Profile images must be under 5 MB.')
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>12000000:raise ValueError()
            im.thumbnail((600,600));buf=io.BytesIO();im.convert('RGB').save(buf,format='WEBP',quality=86);clean=buf.getvalue()
    except (UnidentifiedImageError,ValueError,OSError,Image.DecompressionBombError):fail(422,'INVALID_IMAGE','Choose a JPEG, PNG or WebP photograph.')
    from storage import put_object
    version=secrets.token_hex(12)
    try:stored=await asyncio.to_thread(put_object,f"{os.environ['STORAGE_APP_NAME']}/profiles/{user['id']}/{version}.webp",clean,'image/webp')
    except Exception:fail(503,'STORAGE_UNAVAILABLE','Profile image storage is temporarily unavailable.')
    await db.users.update_one({'id':user['id']},{'$set':{'avatar_path':stored['path'],'avatar_version':version,'avatar_sha256':hashlib.sha256(clean).hexdigest()}})
    await audit(user,'profile.avatar_updated','user',user['id'])
    fresh=await db.users.find_one({'id':user['id']},{'_id':0});return {'user':safe_user(fresh),'csrf':user['_session']['csrf']}

@router.get('/avatar')
async def avatar(user=Depends(current_user)):
    if not user.get('avatar_path'):fail(404,'NOT_FOUND','Profile image not found.')
    from storage import get_object
    try:data=await asyncio.to_thread(get_object,user['avatar_path'])
    except Exception:fail(503,'STORAGE_UNAVAILABLE','Profile image is temporarily unavailable.')
    if hashlib.sha256(data).hexdigest()!=user.get('avatar_sha256'):fail(503,'INTEGRITY_FAILED','Image integrity verification failed.')
    return Response(data,media_type='image/webp',headers={'Cache-Control':'private, no-store'})

@router.delete('/avatar',response_model=Result)
async def remove_avatar(user=Depends(current_user)):
    await db.users.update_one({'id':user['id']},{'$unset':{'avatar_path':'','avatar_version':'','avatar_sha256':''}})
    await audit(user,'profile.avatar_removed','user',user['id']);fresh=await db.users.find_one({'id':user['id']},{'_id':0});return {'user':safe_user(fresh),'csrf':user['_session']['csrf']}
