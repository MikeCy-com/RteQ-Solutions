import re
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, Query, Header
from pydantic import Field, EmailStr, field_validator
from pymongo.errors import DuplicateKeyError
import hashlib,json
from auth import current_user
from core import db, Input, Result, document, now, fail, audit, require, customer_scope, customer_record, permissions, staff,event

router=APIRouter()

class Customer(Input):
    business_name:str=Field(min_length=2,max_length=180)
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    phone:str=Field(default='',max_length=40)
    country_code:str=Field(default='CY',pattern=r'^[A-Z]{2}$')
    city:str=Field(default='',max_length=100)
    vat_number:str=Field(default='',max_length=40)
    legal_name:str=Field(default='',max_length=250)
    address:str=Field(default='',max_length=1000)
    postal_code:str=Field(default='',max_length=30)
    customer_type:Literal['business','individual']='business'
    status:Literal['active','inactive','suspended','blocked']='active'
    reason:str=Field(default='',max_length=1000)
    creation_method:Literal['manual','vies']='manual'
    vies_lookup_id:str|None=Field(default=None,max_length=100)
    vies_fallback_acknowledged:bool=False
    @field_validator('country_code',mode='before')
    @classmethod
    def normalize_country(cls,v):
        if isinstance(v,str):return v.strip().upper()
        return v
    @field_validator('email',mode='after')
    @classmethod
    def normalize_email(cls,v):return str(v).lower()

def normalized_customer(data):
    vat=re.sub(r'[\s.\-/]','',data['vat_number']).upper();country=data['country_code']
    prefix='EL' if country=='GR' else country
    if vat:
        if country=='GR' and vat.startswith('GR'):vat='EL'+vat[2:]
        elif country=='GB' and vat.startswith('XI'):pass
        elif not vat.startswith(prefix):vat=prefix+vat
    data['vat_number']=vat
    return data

@router.get('/customers',response_model=list[Result])
async def customers(search:str='',limit:int=Query(100,ge=1,le=200),user=Depends(current_user)):
    scope=await customer_scope(user)
    query={'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]}
    if search:
        q={'$regex':re.escape(search[:100]),'$options':'i'}
        query['$and'].append({'$or':[{k:q} for k in ('business_name','name','email','vat_number','city','phone','country_code')]})
    return await db.customers.find(query,{'_id':0}).sort('created_at',-1).limit(limit).to_list(limit)

@router.post('/customers',response_model=Result)
async def create_customer(body:Customer,user=Depends(current_user),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    await require(user,'customer.write')
    from vies import evidence_for_save
    data=normalized_customer(body.model_dump(exclude={'creation_method','vies_lookup_id','vies_fallback_acknowledged'}));reason=data.pop('reason')
    if body.status in ('suspended','blocked') and not reason:fail(422,'REASON_REQUIRED','A reason is required to block or suspend a customer.')
    if body.creation_method=='vies' and body.customer_type!='business':fail(422,'VIES_BUSINESS_REQUIRED','VIES onboarding creates a business customer.')
    if body.creation_method=='manual' and body.vies_lookup_id and not body.vies_fallback_acknowledged:
        fail(422,'MANUAL_FALLBACK_ACKNOWLEDGEMENT','Confirm manual entry without VIES verification.')
    request_hash=hashlib.sha256(json.dumps(body.model_dump(),sort_keys=True).encode()).hexdigest()
    creation_key=None
    if idempotency_key:
        if not 8<=len(idempotency_key)<=120:fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid create request identifier.')
        creation_key=hashlib.sha256((user['id']+idempotency_key).encode()).hexdigest()
        existing=await db.customers.find_one({'creation_request_key':creation_key},{'_id':0})
        if existing:
            if existing.get('creation_request_hash')!=request_hash:fail(409,'IDEMPOTENCY_CONFLICT','The saved request has different details. Reopen the new-customer form.')
            if existing.get('onboarding_state')!='ready':fail(409,'ONBOARDING_PENDING','Customer setup is still in progress. Please retry shortly.')
            return existing
    evidence=await evidence_for_save(user,body.vies_lookup_id,data['country_code'],data['vat_number'],body.creation_method)
    if data['vat_number']:
        duplicate=await db.customers.find_one({'country_code':data['country_code'],'vat_number':data['vat_number'],'onboarding_state':{'$ne':'pending'}},{'_id':0,'id':1})
        if duplicate:fail(409,'CUSTOMER_VAT_EXISTS','A customer with this VAT number already exists. Search for the existing customer before creating a duplicate.')
    row=document(**data,owner_org_id='rteq',source='vies' if body.creation_method=='vies' else 'admin',created_by=user['id'],marketing_consent=False,
        vat_validation=evidence,onboarding_state='pending')
    if creation_key:row.update(creation_request_key=creation_key,creation_request_hash=request_hash)
    try:
        await db.customers.insert_one(row.copy())
    except DuplicateKeyError:
        existing=await db.customers.find_one({'creation_request_key':creation_key},{'_id':0}) if creation_key else None
        if existing and existing.get('creation_request_hash')==request_hash and existing.get('onboarding_state')=='ready':return existing
        fail(409,'CUSTOMER_CREATE_CONFLICT','This customer is being created. Refresh before retrying.')
    try:
        await db.wallets.update_one({'customer_id':row['id']},{'$setOnInsert':document(customer_id=row['id'],available=0,reserved=0)},upsert=True)
        await db.customers.update_one({'id':row['id']},{'$set':{'onboarding_state':'ready'}})
    except Exception:
        await db.customers.delete_one({'id':row['id'],'onboarding_state':'pending'})
        await db.wallets.delete_one({'customer_id':row['id'],'available':0,'reserved':0})
        raise
    row['onboarding_state']='ready'
    await audit(user,'customer.created','customer',row['id'],after={'status':body.status,'reason':reason})
    await event('customer.created',row['id'],row['id'])
    return row

@router.get('/customers/{customer_id}',response_model=Result)
async def customer_detail(customer_id:str,user=Depends(current_user)):
    row=await customer_record(user,customer_id)
    counts={}
    for key,collection in [('vehicles','vehicles'),('tools','customer_tools'),('entitlements','entitlements'),('tickets','tickets'),('files','file_orders')]:
        query={'customer_id':customer_id}
        if key=='tickets':query['status']={'$nin':['resolved','closed']}
        counts[key]=await db[collection].count_documents(query)
    return {**row,'counts':counts}

@router.put('/customers/{customer_id}',response_model=Result)
async def update_customer(customer_id:str,body:Customer,user=Depends(current_user)):
    await require(user,'customer.write');old=await customer_record(user,customer_id)
    data=normalized_customer(body.model_dump(exclude={'creation_method','vies_lookup_id','vies_fallback_acknowledged'}));reason=data.pop('reason')
    if body.vies_lookup_id:
        from vies import evidence_for_save
        data['vat_validation']=await evidence_for_save(user,body.vies_lookup_id,data['country_code'],data['vat_number'],body.creation_method)
    elif old.get('country_code')!=data['country_code'] or old.get('vat_number','')!=data['vat_number']:
        data['vat_validation']={'state':'unverified','source':'manual','previous_verification_superseded':True}
    if old['status']!=body.status and body.status in ('suspended','blocked') and not reason:
        fail(422,'REASON_REQUIRED','A reason is required to suspend a customer.')
    await db.customers.update_one({'id':customer_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if old['status']!=body.status:
        await db.customer_status_history.insert_one(document(customer_id=customer_id,old_status=old['status'],new_status=body.status,reason=reason,actor_id=user['id']))
    await audit(user,'customer.updated','customer',customer_id,before={'status':old['status']},after={'status':body.status,'reason':reason})
    await event('customer.updated',customer_id,customer_id)
    return await customer_detail(customer_id,user)

KINDS={'vehicles':'vehicles','tools':'customer_tools','entitlements':'entitlements','devices':'devices','contacts':'customer_contacts','documents':'file_assets'}
FIELDS={
 'vehicles':{'make','model','year','engine'},'tools':{'name','brand','serial_number'},
 'devices':{'name','platform','teamviewer_id'},'contacts':{'name','email','phone'},
 'entitlements':{'name','starts_at','ends_at','status','tier'}
}

@router.get('/customers/{customer_id}/records/{kind}',response_model=list[Result])
async def records(customer_id:str,kind:str,user=Depends(current_user)):
    await customer_record(user,customer_id)
    if kind not in KINDS:fail(404,'NOT_FOUND','Record type not found.')
    return await db[KINDS[kind]].find({'customer_id':customer_id},{'_id':0,'storage_path':0}).sort('created_at',-1).to_list(200)

@router.post('/customers/{customer_id}/records/{kind}',response_model=Result)
async def create_record(customer_id:str,kind:str,body:dict,user=Depends(current_user)):
    row=await customer_record(user,customer_id,'customer.write' if customer_id not in user.get('customer_ids',[]) else 'customer.read')
    if kind not in FIELDS:fail(404,'NOT_FOUND','Record type not found.')
    if staff(user) or kind not in ('vehicles','devices'):
        await require(user,'customer.write')
    if row['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is not active.')
    if set(body)-FIELDS[kind]:fail(422,'INVALID_FIELDS','Unexpected fields are not permitted.')
    if any(not isinstance(v,(str,int)) or len(str(v))>500 for v in body.values()):
        fail(422,'INVALID_FIELDS','Invalid record values.')
    required={'vehicles':['make','model'],'tools':['name','serial_number'],'devices':['name','platform'],'contacts':['name','email'],'entitlements':['name','starts_at','ends_at']}
    if any(not str(body.get(k,'')).strip() for k in required[kind]):fail(422,'REQUIRED_FIELDS','Complete the required fields.')
    if kind=='vehicles' and body.get('year') and not 1900<=int(body['year'])<=datetime.now().year+2:
        fail(422,'INVALID_YEAR','Enter a valid model year.')
    if kind=='entitlements':
        try:
            start=datetime.fromisoformat(body['starts_at']).replace(tzinfo=timezone.utc)
            end=datetime.fromisoformat(body['ends_at']).replace(tzinfo=timezone.utc)
            if end<=start:raise ValueError()
            body.update(starts_at=start.isoformat(),ends_at=end.isoformat(),status='active',type='support')
        except (ValueError,TypeError):fail(422,'INVALID_DATES','Choose valid start and expiry dates.')
    record=document(**body,customer_id=customer_id,created_by=user['id'])
    await db[KINDS[kind]].insert_one(record.copy())
    await audit(user,f'{kind}.created',kind,record['id'],after={'customer_id':customer_id})
    await event('licenses.updated' if kind=='entitlements' else f'{kind}.updated',customer_id,record['id'])
    return record

class Consent(Input):
    allowed:bool

@router.post('/customers/{customer_id}/consent',response_model=Result)
async def consent(customer_id:str,body:Consent,user=Depends(current_user)):
    if customer_id not in user.get('customer_ids',[]):fail(403,'FORBIDDEN','Only the customer can change this consent.')
    await customer_record(user,customer_id)
    await db.customer_consents.insert_one(document(customer_id=customer_id,contact_user_id=user['id'],sender_org_id='rteq',channel='email',purpose='marketing',allowed=body.allowed,source='portal'))
    await db.customers.update_one({'id':customer_id},{'$set':{'marketing_consent':body.allowed}})
    await audit(user,'consent.updated','customer',customer_id,after={'purpose':'marketing','allowed':body.allowed})
    await event('consent.updated',customer_id,customer_id)
    return {'ok':True}

async def entitlement(customer_id,tool_id=None):
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},{'_id':0,'id':1})
    if not customer:return False
    c=await db.customers.find_one({'id':customer_id},{'_id':0,'support_enabled':1})
    if c and c.get('support_enabled') is False:return False
    query={'customer_id':customer_id,'status':'active','type':{'$in':['support','Support']},'issuer':{'$ne':'manufacturer'},'starts_at':{'$lte':now()},'ends_at':{'$gt':now()}}
    if tool_id:query['$or']=[{'tool_id':None},{'tool_id':tool_id}]
    return bool(await db.entitlements.find_one(query,{'_id':0,'id':1}))