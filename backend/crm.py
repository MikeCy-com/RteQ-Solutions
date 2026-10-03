import re
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import Field, EmailStr
from auth import current_user
from core import db, Input, Result, document, now, fail, audit, require, customer_scope, customer_record, permissions, staff

router=APIRouter()

class Customer(Input):
    business_name:str=Field(min_length=2,max_length=180)
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr
    phone:str=Field(default='',max_length=40)
    country_code:str=Field(default='CY',pattern=r'^[A-Z]{2}$')
    city:str=Field(default='',max_length=100)
    vat_number:str=Field(default='',max_length=40)
    customer_type:Literal['business','individual']='business'
    status:Literal['active','inactive','suspended']='active'
    reason:str=Field(default='',max_length=1000)

@router.get('/customers',response_model=list[Result])
async def customers(search:str='',limit:int=Query(100,ge=1,le=200),user=Depends(current_user)):
    scope=await customer_scope(user)
    query={'$and':[scope]}
    if search:
        q={'$regex':re.escape(search[:100]),'$options':'i'}
        query['$and'].append({'$or':[{k:q} for k in ('business_name','name','email','vat_number','city','phone','country_code')]})
    return await db.customers.find(query,{'_id':0}).sort('created_at',-1).limit(limit).to_list(limit)

@router.post('/customers',response_model=Result)
async def create_customer(body:Customer,user=Depends(current_user)):
    await require(user,'customer.write')
    data=body.model_dump();reason=data.pop('reason')
    if body.status=='suspended' and not reason:fail(422,'REASON_REQUIRED','A reason is required to suspend a customer.')
    row=document(**data,owner_org_id='rteq',source='admin',created_by=user['id'],marketing_consent=False)
    await db.customers.insert_one(row.copy())
    await db.wallets.insert_one(document(customer_id=row['id'],available=0,reserved=0))
    await audit(user,'customer.created','customer',row['id'],after={'status':body.status,'reason':reason})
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
    data=body.model_dump();reason=data.pop('reason')
    if old['status']!=body.status and body.status=='suspended' and not reason:
        fail(422,'REASON_REQUIRED','A reason is required to suspend a customer.')
    await db.customers.update_one({'id':customer_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if old['status']!=body.status:
        await db.customer_status_history.insert_one(document(customer_id=customer_id,old_status=old['status'],new_status=body.status,reason=reason,actor_id=user['id']))
    await audit(user,'customer.updated','customer',customer_id,before={'status':old['status']},after={'status':body.status,'reason':reason})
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
    return {'ok':True}

async def entitlement(customer_id):
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},{'_id':0,'id':1})
    if not customer:return False
    return bool(await db.entitlements.find_one({'customer_id':customer_id,'status':'active','starts_at':{'$lte':now()},'ends_at':{'$gt':now()}},{'_id':0,'id':1}))