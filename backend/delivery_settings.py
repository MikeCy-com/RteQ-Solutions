"""Administrator-managed outbound provider profiles; secrets never returned to clients."""
import asyncio
import base64
import ipaddress
import os
import re
import smtplib
import socket
import ssl
import urllib.request
from dataclasses import asdict
from email.utils import parseaddr
from fastapi import APIRouter, Depends
from pydantic import Field
from cryptography.fernet import InvalidToken
from core import db, Input, Result, now, fail, require, audit, rate_limit
from auth import current_user, crypto
from profile import StepUp, step_up
from email_delivery import SMTPSettings, smtp_settings, public_app_url

router=APIRouter(prefix='/settings/delivery')
PROVIDERS=('smtp','twilio')
HOST=re.compile(r'^(?=.{4,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$')
TWILIO_SID=re.compile(r'^AC[a-f0-9]{32}$')
SENDER=re.compile(r'^\+[1-9][0-9]{7,14}$')
DEFAULTS={'smtp':{'host':'','port':587,'security':'starttls','sender':'','username':'','password_ciphertext':None},
          'twilio':{'account_sid':'','sender_number':'','messaging_service_sid':'','token_ciphertext':None}}

def redact(row,provider):
    base={k:row.get(k) for k in ('id','revision','validated','validated_at','updated_at')}
    if provider=='smtp':
        return {**base,**{k:row.get(k) for k in ('host','port','security','sender','username')},
          'password_configured':bool(row.get('password_ciphertext')),
          'test_sent_at':row.get('test_sent_at'),
          'ready':bool(row.get('validated') and row.get('host') and row.get('sender'))}
    return {**base,**{k:row.get(k) for k in ('account_sid','sender_number','messaging_service_sid')},
      'token_configured':bool(row.get('token_ciphertext')),
      'ready':bool(row.get('validated') and row.get('account_sid') and row.get('token_ciphertext')),
      'sms_send_enabled':False,
      'sms_release_gates':{'verified_phone_ownership':False,
        'verified_sms_consent':False,'stop_start_webhook_tested':False,
        'sandbox_delivery_tested':False}}

async def config(provider):
    if provider not in PROVIDERS:fail(404,'PROVIDER_UNKNOWN','Unsupported delivery provider.')
    await db.delivery_provider_settings.update_one({'id':provider},
        {'$setOnInsert':{'id':provider,'revision':1,'validated':False,'validated_at':None,**DEFAULTS[provider]}},upsert=True)
    return await db.delivery_provider_settings.find_one({'id':provider},{'_id':0})

async def authority(user):
    await require(user,'settings.write')
    if not ({'super_admin','admin'} & set(user.get('roles') or [])):
        fail(403,'ADMIN_REQUIRED','Administrator permission required.')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','A verified MFA session is required.')

def validate_host(value):
    if not HOST.fullmatch(value or '') or value.lower().endswith(('.local','.internal','.localhost')):
        fail(422,'SMTP_HOST_INVALID','Use a public, fully qualified SMTP hostname.')

def public_dns(host):
    # Mitigate SSRF and accidental connection to internal infrastructure.
    resolved=socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)
    if not resolved:raise ValueError('No DNS results')
    for result in resolved:
        addr=ipaddress.ip_address(result[4][0])
        if not addr.is_global:raise ValueError('SMTP hostname resolved to nonpublic network')
    return True

class SMTPUpdate(StepUp):
    revision:int=Field(ge=1)
    host:str=Field(min_length=4,max_length=253)
    port:int=Field(ge=1,le=65535)
    security:str=Field(pattern=r'^(starttls|ssl)$')
    sender:str=Field(min_length=5,max_length=255)
    username:str=Field(default='',max_length=255)
    password:str|None=Field(default=None,min_length=1,max_length=1024)
    clear_password:bool=False

class TwilioUpdate(StepUp):
    revision:int=Field(ge=1)
    account_sid:str=Field(pattern=r'^AC[a-f0-9]{32}$')
    sender_number:str=Field(default='',max_length=20)
    messaging_service_sid:str=Field(default='',max_length=40)
    auth_token:str|None=Field(default=None,min_length=10,max_length=255)
    clear_token:bool=False

class VerifyRequest(StepUp):
    revision:int=Field(ge=1)

class Activation(StepUp):
    revision:int=Field(ge=1)
    enabled:bool

@router.get('',response_model=Result)
async def get_settings(user=Depends(current_user)):
    await authority(user)
    mail=await config('smtp'); sms=await config('twilio')
    policy=await db.delivery_provider_settings.find_one({'id':'event_policy'},{'_id':0}) or {}
    return {'smtp':redact(mail,'smtp'),'twilio':redact(sms,'twilio'),
      'event_email':{'enabled':bool(policy.get('enabled')),
        'revision':int(policy.get('revision',1)),
        'environment_override':os.environ.get('EVENT_AUTOMATION_EMAIL_ENABLED','managed'),
        'effective_enabled':await event_email_enabled()}}

@router.put('/smtp',response_model=Result)
async def save_smtp(body:SMTPUpdate,user=Depends(current_user)):
    await authority(user)
    validate_host(body.host)
    if parseaddr(body.sender)[1]!=body.sender or '@' not in body.sender:
        fail(422,'SMTP_SENDER_INVALID','Use a valid sender email address.')
    if body.port not in (465,587,2525):
        fail(422,'SMTP_PORT_INVALID','Use a supported secure SMTP port (465, 587, 2525).')
    if body.security=='ssl' and body.port!=465:
        fail(422,'SMTP_SECURITY_INVALID','Port 465 requires SSL.')
    if body.security=='starttls' and body.port==465:
        fail(422,'SMTP_SECURITY_INVALID','Port 465 cannot use STARTTLS.')
    await step_up(user,body)
    old=await config('smtp')
    if body.revision!=old['revision']:fail(409,'VERSION_CONFLICT','Settings changed.')
    same_endpoint=(old.get('host')==body.host and old.get('username')==body.username)
    if not same_endpoint and old.get('password_ciphertext') and not body.password and not body.clear_password:
        fail(422,'NEW_PASSWORD_REQUIRED','Changing a destination requires a new password.')
    encrypted=(crypto.encrypt(body.password.encode()).decode() if body.password
      else None if body.clear_password or not same_endpoint else old.get('password_ciphertext'))
    changes={'host':body.host,'port':body.port,'security':body.security,'sender':body.sender,'username':body.username,
      'password_ciphertext':encrypted,'validated':False,'validated_at':None,'test_sent_at':None,'test_recipient_user_id':None,'updated_at':now()}
    result=await db.delivery_provider_settings.update_one({'id':'smtp','revision':body.revision},
      {'$set':changes,'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Settings changed.')
    await db.delivery_provider_settings.update_one({'id':'event_policy'},{'$set':{'enabled':False}})
    await audit(user,'settings.smtp_changed','delivery_provider','smtp',after={'host':body.host,'sender':body.sender,'verified':False})
    return redact(await config('smtp'),'smtp')

@router.put('/twilio',response_model=Result)
async def save_twilio(body:TwilioUpdate,user=Depends(current_user)):
    await authority(user)
    if not (body.sender_number or body.messaging_service_sid):
        fail(422,'TWILIO_SENDER_REQUIRED','Enter a sender number or Messaging Service SID.')
    if body.sender_number and not SENDER.fullmatch(body.sender_number):
        fail(422,'TWILIO_SENDER_INVALID','Use an E.164 sender number.')
    if body.messaging_service_sid and not re.fullmatch(r'MG[a-f0-9]{32}',body.messaging_service_sid):
        fail(422,'TWILIO_SERVICE_INVALID','Invalid Messaging Service SID.')
    await step_up(user,body)
    old=await config('twilio')
    if body.revision!=old['revision']:fail(409,'VERSION_CONFLICT','Settings changed.')
    same_account=old.get('account_sid')==body.account_sid
    if not same_account and old.get('token_ciphertext') and not body.auth_token and not body.clear_token:
        fail(422,'NEW_TOKEN_REQUIRED','Changing Twilio account requires its own token.')
    encrypted=(crypto.encrypt(body.auth_token.encode()).decode() if body.auth_token
        else None if body.clear_token or not same_account else old.get('token_ciphertext'))
    changes={'account_sid':body.account_sid,'sender_number':body.sender_number,'messaging_service_sid':body.messaging_service_sid,
        'token_ciphertext':encrypted,'validated':False,'validated_at':None,'updated_at':now()}
    result=await db.delivery_provider_settings.update_one({'id':'twilio','revision':body.revision},{'$set':changes,'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Settings changed.')
    await audit(user,'settings.twilio_changed','delivery_provider','twilio',after={'verified':False})
    return redact(await config('twilio'),'twilio')

def _smtp_connect(settings):
    public_dns(settings.host)
    context=ssl.create_default_context()
    if settings.security=='ssl':
        client=smtplib.SMTP_SSL(settings.host,settings.port,timeout=10,context=context)
    else:
        client=smtplib.SMTP(settings.host,settings.port,timeout=10)
    with client:
        client.ehlo()
        if settings.security=='starttls':
            if not client.has_extn('STARTTLS'):raise ValueError('Server does not advertise STARTTLS')
            client.starttls(context=context);client.ehlo()
        if settings.username:client.login(settings.username,settings.password)
    return True

def _twilio_check(sid,token):
    url='https://api.twilio.com/2010-04-01/Accounts/'+sid+'.json'
    auth=base64.b64encode((sid+':'+token).encode()).decode()
    request=urllib.request.Request(url,headers={'Authorization':'Basic '+auth,'Accept':'application/json'})
    with urllib.request.urlopen(request,timeout=10) as response:
        return response.status==200

@router.post('/{provider}/verify',response_model=Result)
async def verify_provider(provider:str,body:VerifyRequest,user=Depends(current_user)):
    await authority(user)
    await rate_limit('delivery-test:'+user['id'],4,300)
    await step_up(user,body)
    row=await config(provider)
    if body.revision!=row['revision']:fail(409,'VERSION_CONFLICT','Settings changed.')
    try:
        if provider=='smtp':
            password=crypto.decrypt(row['password_ciphertext'].encode()).decode() if row.get('password_ciphertext') else ''
            settings=SMTPSettings(row['host'],row['port'],row['security'],row['sender'],row.get('username',''),password)
            verified=await asyncio.wait_for(asyncio.to_thread(_smtp_connect,settings),timeout=20)
        else:
            if not row.get('token_ciphertext'):fail(409,'TWILIO_TOKEN_REQUIRED','Save a Twilio token first.')
            token=crypto.decrypt(row['token_ciphertext'].encode()).decode()
            verified=await asyncio.wait_for(asyncio.to_thread(_twilio_check,row['account_sid'],token),timeout=20)
    except Exception as exc:
        await db.delivery_provider_settings.update_one({'id':provider,'revision':body.revision},{'$set':{'validated':False,'validated_at':None}})
        await audit(user,'settings.delivery_verification_failed','delivery_provider',provider,after={'error_type':type(exc).__name__})
        fail(502,'DELIVERY_VERIFY_FAILED','Provider verification failed. Delivery remains disabled.')
    if not verified:fail(502,'DELIVERY_VERIFY_FAILED','Provider verification failed.')
    updated=await db.delivery_provider_settings.update_one({'id':provider,'revision':body.revision},
        {'$set':{'validated':True,'validated_at':now()},'$inc':{'revision':1}})
    if not updated.modified_count:fail(409,'VERSION_CONFLICT','Settings changed during verification.')
    await audit(user,'settings.delivery_verified','delivery_provider',provider)
    return redact(await config(provider),provider)

async def managed_smtp_settings():
    row=await db.delivery_provider_settings.find_one({'id':'smtp'},{'_id':0})
    # An explicitly saved profile is authoritative across all outbound mail.
    # A new empty settings record may still use the legacy deployment relay.
    if row and (row.get('host') or row.get('sender') or row.get('password_ciphertext') or row.get('validated')):
        if row.get('validated') is not True:
            return None
        try:
            await asyncio.wait_for(asyncio.to_thread(public_dns,row['host']),timeout=8)
            return SMTPSettings(row['host'],row['port'],row['security'],row['sender'],row.get('username',''),
             crypto.decrypt(row['password_ciphertext'].encode()).decode() if row.get('password_ciphertext') else '')
        except (InvalidToken,ValueError,KeyError,OSError,asyncio.TimeoutError):return None
    return smtp_settings()

async def smtp_delivery_ready():
    return bool(public_app_url() and await managed_smtp_settings())

async def event_email_enabled():
    policy=await db.delivery_provider_settings.find_one({'id':'event_policy'},{'_id':0})
    override=os.environ.get('EVENT_AUTOMATION_EMAIL_ENABLED','managed')
    return bool(override!='0' and policy and policy.get('enabled') and await smtp_delivery_ready())

@router.post('/smtp/test-email',response_model=Result)
async def send_smtp_test(body:VerifyRequest,user=Depends(current_user)):
    await authority(user)
    await rate_limit('smtp-test-send:'+user['id'],3,3600)
    await step_up(user,body)
    smtp=await config('smtp')
    if body.revision!=smtp['revision']:fail(409,'VERSION_CONFLICT','Settings changed.')
    if not smtp.get('validated'):fail(409,'SMTP_VERIFICATION_REQUIRED','Verify SMTP connection first.')
    if not user.get('email_verified') or not user.get('email'):
        fail(409,'VERIFIED_ADMIN_EMAIL_REQUIRED','Verify your administrator email before testing.')
    from email_delivery import send_account_email
    try:
        await send_account_email(user['email'],'RTEQ SMTP delivery test',
          'This message confirms the configured RTEQ SMTP delivery account can send to your verified administrator address.',
          '<p>This message confirms the configured RTEQ SMTP delivery account can send to your verified administrator address.</p>')
    except Exception as exc:
        await audit(user,'settings.smtp_test_failed','delivery_provider','smtp',after={'error_type':type(exc).__name__})
        fail(502,'SMTP_TEST_FAILED','Test delivery failed. Check the SMTP provider settings.')
    await db.delivery_provider_settings.update_one({'id':'smtp','revision':body.revision},
        {'$set':{'test_sent_at':now(),'test_recipient_user_id':user['id']}})
    await audit(user,'settings.smtp_test_delivered','delivery_provider','smtp')
    return {'sent':True,'recipient':'verified_administrator_email'}

@router.put('/events/email',response_model=Result)
async def set_event_email(body:Activation,user=Depends(current_user)):
    await authority(user);await step_up(user,body)
    if body.enabled:
        smtp=await config('smtp')
        if not smtp.get('validated') or not smtp.get('test_sent_at'):
            fail(409,'SMTP_TEST_REQUIRED','Verify SMTP and send a successful test to your verified administrator email first.')
        if os.environ.get('EVENT_AUTOMATION_EMAIL_ENABLED','managed')=='0':
            fail(409,'ENV_KILL_SWITCH','Environment setting explicitly disables event emails.')
    changed=await db.delivery_provider_settings.update_one({'id':'event_policy','revision':body.revision},
       {'$set':{'enabled':body.enabled,'updated_at':now()},'$inc':{'revision':1}})
    if not changed.matched_count:
        existing=await db.delivery_provider_settings.find_one({'id':'event_policy'},{'_id':0,'revision':1})
        if existing or body.revision!=1:fail(409,'VERSION_CONFLICT','Policy revision changed.')
        try:await db.delivery_provider_settings.insert_one({'id':'event_policy','revision':2,'enabled':body.enabled,'updated_at':now()})
        except Exception:fail(409,'VERSION_CONFLICT','Policy revision changed.')
    await audit(user,'settings.event_email_policy_changed','delivery_provider','event_policy',after={'enabled':body.enabled})
    return {'enabled':body.enabled,'effective_enabled':await event_email_enabled()}
