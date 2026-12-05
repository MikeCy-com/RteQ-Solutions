"""Dedicated staff POS mobile credentials; never accepted by the customer/web API."""
from datetime import datetime,timezone,timedelta
import secrets,re
import pyotp
from argon2.exceptions import VerifyMismatchError,VerificationError
from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter,Depends,Request,Response
from pydantic import Field
from auth import Credentials,hasher,dummy_hash,crypto,attach_role_capability_overrides
from core import Input,Result,db,document,digest,now,fail,audit,permissions,rate_limit,staff

router=APIRouter(prefix='/pos/mobile')
CLIENT='pos_mobile'
ACCESS_MINUTES=15
IDLE_MINUTES=5

class PosMobileMFA(Input):
    challenge:str=Field(min_length=32,max_length=128)
    code:str=Field(pattern=r'^[0-9]{6}$')

async def eligible(user):
    if not user or user.get('status')!='active' or not staff(user) or not user.get('mfa_enabled') or not user.get('mfa_secret'):
        return False
    await attach_role_capability_overrides(user)
    return 'pos.sell' in permissions(user)

def no_cache(response):
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'

@router.post('/login',response_model=Result)
async def login(body:Credentials,request:Request,response:Response):
    no_cache(response)
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('login-ip:'+ip,30,300)
    await rate_limit('login:'+body.email.lower(),8,300)
    user=await db.users.find_one({'email':body.email.lower()},{'_id':0})
    valid=False
    try:valid=bool(hasher.verify(user['password_hash'] if user else dummy_hash,body.password) and user)
    except (VerifyMismatchError,VerificationError):pass
    if not valid or not await eligible(user):
        await audit(None,'auth.pos_mobile_login_failed')
        fail(401,'INVALID_CREDENTIALS','Invalid credentials or staff POS access unavailable.')
    token=secrets.token_urlsafe(32)
    await db.auth_challenges.insert_one(document(token_hash=digest(token),user_id=user['id'],
        security_version=user.get('security_version',0),client_type=CLIENT,used=False,attempts=0,
        expires_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()))
    return {'mfa_required':True,'challenge':token,'remember_device_allowed':False,'recovery_available':False}

@router.post('/mfa',response_model=Result)
async def mfa(body:PosMobileMFA,request:Request,response:Response):
    no_cache(response)
    await rate_limit('mfa:'+(request.client.host if request.client else 'unknown'),20,300)
    challenge=await db.auth_challenges.find_one_and_update({'token_hash':digest(body.challenge),
        'client_type':CLIENT,'used':False,'expires_at':{'$gt':now()},'attempts':{'$lt':5}},
        {'$inc':{'attempts':1}},projection={'_id':0})
    if not challenge:fail(401,'CHALLENGE_EXPIRED','Verification expired.')
    user=await db.users.find_one({'id':challenge['user_id']},{'_id':0})
    if not await eligible(user) or challenge.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Staff access changed.')
    try:valid=pyotp.TOTP(crypto.decrypt(user['mfa_secret'].encode()).decode()).verify(body.code,valid_window=1)
    except Exception:valid=False
    if not valid:
        await audit(user,'auth.pos_mobile_mfa_failed')
        fail(401,'INVALID_CODE','Verification code is incorrect.')
    consumed=await db.auth_challenges.update_one({'id':challenge['id'],'client_type':CLIENT,'used':False},{'$set':{'used':True}})
    if not consumed.modified_count:fail(401,'CHALLENGE_USED','Verification already used.')
    try:
        await db.mfa_replays.update_one({'key':digest(user['id']+body.code),'until':{'$lte':now()}},
            {'$set':{'until':(datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()}},upsert=True)
    except DuplicateKeyError:fail(401,'CODE_USED','Wait for the next authenticator code.')
    fresh=await db.users.find_one({'id':user['id']},{'_id':0})
    if not await eligible(fresh) or fresh.get('security_version',0)!=challenge.get('security_version',0):
        fail(401,'SESSION_REVOKED','Staff access changed.')
    token=secrets.token_urlsafe(40)
    expires=(datetime.now(timezone.utc)+timedelta(minutes=ACCESS_MINUTES)).isoformat()
    session=document(user_id=fresh['id'],token_hash=digest(token),expires_at=expires,revoked=False,
        mfa_verified=True,csrf='',security_version=fresh.get('security_version',0),client_type=CLIENT,last_active=now())
    await db.sessions.insert_one(session.copy())
    await audit(fresh,'auth.pos_mobile_login_success','session',session['id'])
    return {'access_token':token,'token_type':'Bearer','expires_at':expires,'expires_in':ACCESS_MINUTES*60,
        'user':{'id':fresh['id'],'name':fresh.get('name',''),'language':fresh.get('language','en')}}

async def pos_mobile_user(request:Request):
    header=request.headers.get('authorization','')
    match=re.fullmatch(r'Bearer ([A-Za-z0-9_-]{40,128})',header,re.IGNORECASE)
    if not match:fail(401,'AUTH_REQUIRED','Staff mobile sign-in required.')
    session=await db.sessions.find_one({'token_hash':digest(match.group(1)),'client_type':CLIENT,'revoked':False,
        'expires_at':{'$gt':now()},'mfa_verified':True},{'_id':0})
    if not session:fail(401,'AUTH_REQUIRED','Staff mobile sign-in required.')
    user=await db.users.find_one({'id':session['user_id']},{'_id':0})
    if not await eligible(user) or session.get('security_version',0)!=user.get('security_version',0):
        fail(401,'SESSION_REVOKED','Staff access changed.')
    try:idle=datetime.now(timezone.utc)-datetime.fromisoformat(session['last_active'])
    except (KeyError,ValueError,TypeError):fail(401,'SESSION_EXPIRED','Staff session expired.')
    if idle>timedelta(minutes=IDLE_MINUTES):
        await db.sessions.update_one({'id':session['id']},{'$set':{'revoked':True}})
        fail(401,'SESSION_EXPIRED','Staff session expired.')
    changed=await db.sessions.update_one({'id':session['id'],'client_type':CLIENT,'revoked':False,
        'expires_at':{'$gt':now()}},{'$set':{'last_active':now()}})
    if not changed.matched_count:fail(401,'SESSION_REVOKED','Staff session revoked.')
    user['_session']=session
    return user

@router.get('/me',response_model=Result)
async def me(response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    return {'id':user['id'],'name':user.get('name',''),'language':user.get('language','en')}

@router.post('/logout',response_model=Result)
async def logout(response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    await db.sessions.update_one({'id':user['_session']['id'],'client_type':CLIENT},{'$set':{'revoked':True}})
    await audit(user,'auth.pos_mobile_logout','session',user['_session']['id'])
    return {'ok':True}


@router.get('/sales',response_model=list[Result])
async def pending_sales(response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    from pos_card_sale import public_sale
    # A mobile cashier may only resume their own locked Stripe sale.
    rows=await db.pos_transactions.find({'cashier_user_id':user['id'],'provider':'stripe',
        'status':'pending_provider_payment'},{'_id':0}).sort('created_at',-1).limit(30).to_list(30)
    return [public_sale(row) for row in rows]


@router.post('/sales/{sale_id}/collection',response_model=Result)
async def collection(sale_id:str,response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    await rate_limit('pos-stripe-collection:'+user['id'],10,60)
    from pos_stripe_terminal import mobile_collection,stripe_ready
    await stripe_ready()
    # Revalidate and claim one collection session before exposing credentials.
    sale=await db.pos_transactions.find_one({'id':sale_id,'cashier_user_id':user['id'],'provider':'stripe',
        'status':'pending_provider_payment','provider_phase':'awaiting_capture'},{'_id':0})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Pending Stripe sale not found.')
    session_id=user['_session']['id']
    claim=await db.pos_transactions.update_one({'id':sale_id,'cashier_user_id':user['id'],'provider':'stripe',
        'status':'pending_provider_payment','provider_phase':'awaiting_capture',
        '$or':[{'collector_session_id':{'$exists':False}},{'collector_session_id':session_id}]},
        {'$set':{'collector_session_id':session_id,'collection_authorized_at':now()}})
    if not claim.matched_count:
        fail(409,'POS_COLLECTION_ALREADY_CLAIMED','Another mobile session claimed this payment. Verify or cancel before starting again.')
    return await mobile_collection(sale_id,user)


@router.post('/sales/{sale_id}/verify',response_model=Result)
async def verify(sale_id:str,response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    await rate_limit('pos-mobile-verify:'+user['id'],30,60)
    sale=await db.pos_transactions.find_one({'id':sale_id,'cashier_user_id':user['id'],'provider':'stripe'},{'_id':1})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
    from pos_card_sale import check_card
    return await check_card(sale_id,user)


@router.post('/sales/{sale_id}/connection-token',response_model=Result)
async def connection_token(sale_id:str,response:Response,user=Depends(pos_mobile_user)):
    no_cache(response)
    await rate_limit('pos-stripe-token:'+user['id'],20,60)
    sale=await db.pos_transactions.find_one({'id':sale_id,'cashier_user_id':user['id'],'provider':'stripe',
        'collector_session_id':user['_session']['id'],'status':'pending_provider_payment',
        'provider_phase':'awaiting_capture'},{'_id':0})
    if not sale:fail(409,'POS_COLLECTION_ALREADY_CLAIMED','Use the original authorized mobile collection session.')
    from pos_stripe_terminal import stripe_ready,verify_intent
    adapter=await stripe_ready()
    intent=await adapter.retrieve_pos_payment_intent(sale['provider_intent_id'])
    verify_intent(sale,intent)
    if intent.get('status') not in ('requires_payment_method','requires_confirmation'):
        fail(409,'POS_PAYMENT_REVIEW','Verify the existing payment.')
    if not await db.pos_shifts.find_one({'id':sale['shift_id'],'status':'open','cashier_user_id':user['id']},{'_id':1}):
        fail(409,'POS_SHIFT_CHANGED','The original cashier shift must remain open.')
    return {'secret':await adapter.pos_connection_token(sale['provider_location_id'])}
