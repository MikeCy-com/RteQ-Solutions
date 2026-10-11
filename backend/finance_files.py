from typing import Literal
from fastapi import APIRouter,Depends,Header
from pydantic import Field
from core import db,Input,Result,document,now,fail,audit,event,require,customer_record,scoped_rows,staff,transaction
from auth import current_user

router=APIRouter()
class Funding(Input):
    customer_id:str|None=None
    amount_tokens:int=Field(gt=0,le=100000)
    method:Literal['bank','cash']
    reference:str=Field(min_length=3,max_length=160)

@router.get('/wallet/{customer_id}',response_model=Result)
async def wallet(customer_id:str,user=Depends(current_user)):
    await customer_record(user,customer_id,'finance.read')
    row=await db.wallets.find_one({'customer_id':customer_id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Wallet not found.')
    entries=await db.wallet_entries.find({'customer_id':customer_id},{'_id':0}).sort('created_at',-1).to_list(200)
    funding=await db.funding_requests.find({'customer_id':customer_id},{'_id':0}).sort('created_at',-1).to_list(200)
    return {**row,'entries':entries,'funding_requests':funding}

@router.post('/funding',response_model=Result)
async def funding(body:Funding,user=Depends(current_user)):
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'finance.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','Customer account is inactive.')
    if c.get('wallet_enabled') is False:fail(403,'WALLET_DISABLED','Wallet operations are disabled for this customer.')
    row=document(**body.model_dump(exclude={'customer_id'}),customer_id=cid,customer_name=c['business_name'],status='pending',created_by=user['id'])
    await db.funding_requests.insert_one(row.copy());await audit(user,'wallet.funding_requested','funding',row['id'])
    return row

@router.get('/finance/funding',response_model=list[Result])
async def funding_list(user=Depends(current_user)):
    return await scoped_rows(user,'funding_requests','finance.read')

class Approval(Input):
    reference:str=Field(min_length=5,max_length=300)

@router.post('/finance/funding/{funding_id}/approve',response_model=Result)
async def approve(funding_id:str,body:Approval,user=Depends(current_user)):
    await require(user,'finance.approve')
    if not user['_session'].get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required.')
    rows=await scoped_rows(user,'funding_requests','finance.read',{'id':funding_id},1)
    if not rows:fail(404,'NOT_FOUND','Funding request not found.')
    request=rows[0]
    if request['created_by']==user['id']:fail(403,'SELF_APPROVAL','A different authorized Finance user must verify the receipt.')
    async def commit(session):
        current=await db.funding_requests.find_one({'id':funding_id},{'_id':0},session=session)
        if current['status']=='approved':return {'ok':True,'id':funding_id,'status':'approved'}
        if current['status']!='pending':fail(409,'INVALID_STATE','This request is not pending.')
        amount=current['amount_tokens'];cid=current['customer_id']
        await db.wallets.update_one({'customer_id':cid},{'$inc':{'available':amount,'record_version':1}},session=session)
        await db.wallet_entries.insert_one(document(customer_id=cid,type='credit',amount_tokens=amount,reference_id=funding_id,
            idempotency_key='funding:'+funding_id,created_by=user['id'],reason=body.reference),session=session)
        await db.funding_requests.update_one({'id':funding_id,'status':'pending'},{'$set':{'status':'approved','verified_by':user['id'],'receipt_reference':body.reference}},session=session)
        await audit(user,'wallet.funding_verified','funding',funding_id,after={'amount_tokens':amount,'reference':body.reference},session=session)
        await event('wallet.credited',cid,funding_id,session)
        return {'ok':True,'id':funding_id,'status':'approved'}
    return await transaction(commit)

@router.get('/finance/invoices',response_model=list[Result])
async def invoices(user=Depends(current_user)):
    return await scoped_rows(user,'invoices','finance.read')

class Service(Input):
    name:dict
    description:dict
    token_price:int=Field(ge=0,le=100000)
    category:str=Field(min_length=1,max_length=80)
    status:Literal['draft','active','inactive']='draft'
    requires_file:bool=True
    fields:list[dict]=Field(default_factory=list,max_length=30)

def validate_fields(fields):
    import re
    keys=[]
    for field in fields:
        if set(field)-{'key','label','type','required','options'}:fail(422,'INVALID_FIELD_SCHEMA','Invalid dynamic field schema.')
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,39}',field.get('key','')):fail(422,'INVALID_FIELD_SCHEMA','Invalid field key.')
        if field.get('type') not in ('text','number','select','checkbox'):fail(422,'INVALID_FIELD_SCHEMA','Invalid field type.')
        keys.append(field['key'])
    if len(keys)!=len(set(keys)):fail(422,'INVALID_FIELD_SCHEMA','Field keys must be unique.')

@router.get('/file-services',response_model=list[Result])
async def services(user=Depends(current_user)):
    from core import permissions
    query={} if 'catalog.write' in permissions(user) else {'status':'active'}
    return await db.file_services.find(query,{'_id':0}).to_list(200)

@router.post('/file-services',response_model=Result)
async def create_service(body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    row=document(**body.model_dump(),created_by=user['id']);await db.file_services.insert_one(row.copy())
    await audit(user,'file_service.created','file_service',row['id']);return row

@router.put('/file-services/{service_id}',response_model=Result)
async def update_service(service_id:str,body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    result=await db.file_services.update_one({'id':service_id},{'$set':{**body.model_dump(),'updated_at':now()},'$inc':{'record_version':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Service not found.')
    await audit(user,'file_service.updated','file_service',service_id)
    return await db.file_services.find_one({'id':service_id},{'_id':0})

class FileOrder(Input):
    customer_id:str|None=None
    vehicle_id:str|None=None
    service_ids:list[str]=Field(min_length=1,max_length=20)
    vehicle:str=Field(min_length=2,max_length=200)
    ecu:str=Field(default='',max_length=120)
    notes:str=Field(default='',max_length=5000)
    answers:dict=Field(default_factory=dict)

@router.get('/file-orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    return await scoped_rows(user,'file_orders','file.read')

@router.post('/file-orders',response_model=Result)
async def order_create(body:FileOrder,user=Depends(current_user)):
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'file.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is inactive.')
    if c.get('file_services_enabled') is False:fail(403,'FILE_SERVICES_DISABLED','File services are disabled for this customer.')
    if staff(user):await require(user,'file.write')
    services=await db.file_services.find({'id':{'$in':body.service_ids},'status':'active'},{'_id':0}).to_list(20)
    if body.vehicle_id and not await db.vehicles.find_one({'id':body.vehicle_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Vehicle not found for this customer.')
    if len(services)!=len(set(body.service_ids)):fail(422,'INVALID_SERVICE','One or more selected services are unavailable.')
    for s in services:
        for field in s['fields']:
            value=body.answers.get(s['id']+':'+field['key'])
            if field.get('required') and (value is None or value==''):fail(422,'REQUIRED_FIELDS','Complete all required service fields.')
            if field.get('type')=='select' and value is not None and value not in field.get('options',[]):fail(422,'INVALID_FIELDS','Invalid service option.')
    items=[{'id':document()['id'],'service_id':s['id'],'name':s['name'],'token_price':s['token_price'],'schema_version':s['record_version'],'fields':s['fields'],'requires_file':s['requires_file'],'state':'draft'} for s in services]
    row=document(customer_id=cid,customer_name=c['business_name'],vehicle=body.vehicle,ecu=body.ecu,notes=body.notes,answers=body.answers,
        items=items,token_total=sum(s['token_price'] for s in services),status='draft',assigned_user_id=None,created_by=user['id'])
    row['order_no']='FS-'+row['id'][:8].upper()
    row['vehicle_id']=body.vehicle_id
    await db.file_orders.insert_one(row.copy());await audit(user,'file_order.draft_created','file_order',row['id']);return row

@router.get('/file-orders/{order_id}',response_model=Result)
async def order_detail(order_id:str,user=Depends(current_user)):
    rows=await scoped_rows(user,'file_orders','file.read',{'id':order_id},1)
    if not rows:fail(404,'NOT_FOUND','Order not found.')
    assets=await db.file_assets.find({'order_id':order_id},{'_id':0,'storage_path':0}).to_list(100)
    return {**rows[0],'assets':assets}

@router.post('/file-orders/{order_id}/submit',response_model=Result)
async def submit_order(order_id:str,user=Depends(current_user)):
    order=await order_detail(order_id,user)
    c=await customer_record(user,order['customer_id'],'file.write')
    if c['status']!='active' or c.get('file_services_enabled') is False or c.get('wallet_enabled') is False:fail(403,'CUSTOMER_RESTRICTED','New file-service submission is disabled for this customer.')
    if staff(user):await require(user,'file.write')
    if any(i['requires_file'] for i in order['items']) and not any(f['status']=='clean' and f['role']=='input' for f in order['assets']):
        fail(409,'CLEAN_FILE_REQUIRED','A scanned original file is required before submission.')
    async def commit(session):
        current=await db.file_orders.find_one({'id':order_id},{'_id':0},session=session)
        if current['status']=='submitted':return {'ok':True,'status':'submitted'}
        if current['status']!='draft':fail(409,'INVALID_STATE','Order is not a draft.')
        amount=current['token_total'];cid=current['customer_id']
        updated=await db.wallets.update_one({'customer_id':cid,'available':{'$gte':amount}}, {'$inc':{'available':-amount,'reserved':amount,'record_version':1}},session=session)
        if not updated.matched_count:fail(409,'INSUFFICIENT_TOKENS','Insufficient available tokens.')
        await db.wallet_entries.insert_one(document(customer_id=cid,type='hold',amount_tokens=amount,reference_id=order_id,idempotency_key='reserve:'+order_id,created_by=user['id']),session=session)
        await db.file_orders.update_one({'id':order_id,'status':'draft'},{'$set':{'status':'submitted','updated_at':now()}},session=session)
        await audit(user,'file_order.submitted','file_order',order_id,session=session)
        await event('file_order.created',cid,order_id,session)
        return {'ok':True,'status':'submitted'}
    return await transaction(commit)