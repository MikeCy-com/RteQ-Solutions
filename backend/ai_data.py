"""Typed domain fields and content-bound attestations. Presence is never verification."""
import hashlib,json,re
from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field,EmailStr,field_validator
from core import db,Input,Result,document,now,fail,require,audit,event,customer_record,permissions,staff
from auth import current_user

router=APIRouter(prefix='/ai')
COLLECTIONS={'customer':'customers','tools':'customer_tools','licenses':'entitlements','devices':'devices','vehicles':'vehicles'}
FIELDS={
 'customer':['customer_type','business_name','legal_name','vat_number','tax_office','country_code','city','address','postal_code','website','industry','primary_first_name','primary_last_name','email','phone','mobile','status','support_enabled','preferred_language','communication_channel'],
 'tools':['brand','model','serial_number','purchase_date','warranty_date','support_status','technician_group'],
 'licenses':['name','type','tier','starts_at','ends_at','status','issuer'],
 'devices':['name','platform','teamviewer_id','host_installed','android_linked'],
 'vehicles':['make','model','year','engine','fuel_type','vin','license_plate'],
}
OPTIONAL={'customer':{'legal_name'},'tools':set(),'licenses':set(),'devices':set(),'vehicles':{'vin','license_plate'}}
IDENTITY_FIELDS=['customer_type','country_code','primary_first_name','primary_last_name','email','phone','status']

def value_hash(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
def current_verification(record,field):
    proofs=record.get('ai_verification')
    proof=proofs.get(field) if isinstance(proofs,dict) else None
    return bool(isinstance(proof,dict) and proof.get('state')=='verified' and proof.get('value_hash')==value_hash(record.get(field))
        and isinstance(proof.get('expires_at'),str) and proof['expires_at']>now() and proof.get('reviewed_by') and proof.get('reviewed_at'))

def present(value):return value is not None and (not isinstance(value,str) or bool(value.strip()))

def field_valid(kind,key,value):
    if not present(value):return False
    if key not in ('host_installed','android_linked','support_enabled','year') and not isinstance(value,str):return False
    if key=='email':return bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',str(value)))
    if key in ('phone','mobile'):return len(re.sub(r'\D','',str(value)))>=6
    if key=='website':return bool(re.fullmatch(r'https://[^\s]+',str(value)))
    if key in ('host_installed','android_linked','support_enabled'):return isinstance(value,bool)
    if key=='year':return isinstance(value,int) and 1900<=value<=datetime.now().year+2
    if key.endswith('_date') or key in ('starts_at','ends_at'):
        try:datetime.fromisoformat(str(value).replace('Z','+00:00'));return True
        except ValueError:return False
    return True

async def entity(user,cid,kind,id=None):
    customer=await customer_record(user,cid,'customer.read')
    if kind not in COLLECTIONS:fail(404,'NOT_FOUND','Record type not found.')
    if kind=='customer':return customer
    record=await db[COLLECTIONS[kind]].find_one({'id':id,'customer_id':cid},{'_id':0})
    if not record:fail(404,'NOT_FOUND','Record not found.')
    return record

class SecondaryContact(Input):
    first_name:str=Field(default='',max_length=100)
    last_name:str=Field(default='',max_length=100)
    email:EmailStr|None=None
    phone:str=Field(default='',max_length=40)

class CustomerData(Input):
    customer_type:Literal['business','individual']
    business_name:str=Field(min_length=2,max_length=180)
    legal_name:str=Field(default='',max_length=250)
    vat_number:str=Field(default='',max_length=40)
    tax_office:str=Field(default='',max_length=150)
    country_code:str=Field(pattern='^[A-Z]{2}$')
    city:str=Field(default='',max_length=100)
    address:str=Field(default='',max_length=1000)
    postal_code:str=Field(default='',max_length=30)
    website:str=Field(default='',max_length=300)
    industry:str=Field(default='',max_length=150)
    primary_first_name:str=Field(default='',max_length=100)
    primary_last_name:str=Field(default='',max_length=100)
    email:EmailStr
    phone:str=Field(default='',max_length=40)
    mobile:str=Field(default='',max_length=40)
    status:Literal['active','inactive','blocked','suspended']='active'
    support_enabled:bool|None=None
    preferred_language:Literal['en','el']='en'
    communication_channel:Literal['portal','email','phone']='portal'
    secondary_contact:SecondaryContact=Field(default_factory=SecondaryContact)
    revision:int=Field(ge=1)
    change_reason:str=Field(default='',max_length=500)
    @field_validator('website')
    @classmethod
    def website_safe(cls,v):
        if v and not re.fullmatch(r'https://[^\s]+',v):raise ValueError('Use an HTTPS website URL.')
        return v

@router.get('/customers/{cid}/structured',response_model=Result)
async def get_structured(cid:str,user=Depends(current_user)):
    await require(user,'ai.use');c=await customer_record(user,cid,'customer.read')
    return {'customer':{k:c.get(k) for k in FIELDS['customer']},'secondary_contact':c.get('secondary_contact',{}),
        'id':c['id'],'revision':c.get('record_version',1),'relationship_owner':c.get('owner_org_id'),'can_edit':'customer.write' in permissions(user)}

@router.put('/customers/{cid}/structured',response_model=Result)
async def update_structured(cid:str,body:CustomerData,user=Depends(current_user)):
    await require(user,'customer.write');old=await customer_record(user,cid)
    if old.get('status')!=body.status and body.status in ('blocked','suspended') and len(body.change_reason)<5:
        fail(422,'REASON_REQUIRED','Give a reason before blocking or suspending this customer.')
    data=body.model_dump(exclude={'revision','change_reason'});data['email']=str(data['email']).lower()
    if data['primary_first_name'] and data['primary_last_name']:data['name']=data['primary_first_name']+' '+data['primary_last_name']
    if old.get('country_code')!=data['country_code'] or old.get('vat_number','')!=data['vat_number']:
        data['vat_validation']={'state':'unverified','source':'manual','previous_verification_superseded':True}
    changed=[k for k,v in data.items() if old.get(k)!=v]
    r=await db.customers.update_one({'id':cid,'record_version':body.revision},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Customer data changed. Reload before saving.')
    from ai_text import redact
    await audit(user,'ai.structured_customer_updated','customer',cid,after={'fields':changed,'reason':redact(body.change_reason)})
    if old.get('status')!=body.status:await db.customer_status_history.insert_one(document(customer_id=cid,old_status=old.get('status'),new_status=body.status,reason=redact(body.change_reason),actor_id=user['id']))
    await event('customer.updated',cid,cid)
    return await get_structured(cid,user)

class ToolData(Input):
    brand:str=Field(min_length=1,max_length=100)
    model:str=Field(min_length=1,max_length=150)
    serial_number:str=Field(min_length=1,max_length=120)
    purchase_date:str=Field(default='',max_length=40)
    warranty_date:str=Field(default='',max_length=40)
    support_status:Literal['active','expired','unknown']='unknown'
    technician_group:str=Field(default='',max_length=100)

class LicenseData(Input):
    name:str=Field(min_length=2,max_length=150)
    type:Literal['support','updates','license']='support'
    tier:str=Field(default='',max_length=80)
    starts_at:str=Field(min_length=10,max_length=40)
    ends_at:str=Field(min_length=10,max_length=40)
    status:Literal['active','suspended','expired']='active'
    issuer:Literal['rteq','manufacturer']='rteq'
    tool_id:str|None=None

class DeviceData(Input):
    name:str=Field(min_length=2,max_length=120)
    platform:Literal['Windows','Android','macOS','Linux']
    teamviewer_id:str=Field(default='',max_length=50)
    host_installed:bool|None=None
    android_linked:bool|None=None

class VehicleData(Input):
    make:str=Field(min_length=1,max_length=80)
    model:str=Field(min_length=1,max_length=100)
    year:int|None=Field(default=None,ge=1900,le=2100)
    engine:str=Field(default='',max_length=120)
    fuel_type:Literal['petrol','diesel','hybrid','electric','other','unknown']='unknown'
    vin:str=Field(default='',max_length=17)
    license_plate:str=Field(default='',max_length=30)

ASSET_MODELS={'tools':ToolData,'licenses':LicenseData,'devices':DeviceData,'vehicles':VehicleData}

@router.get('/schemas',response_model=Result)
async def schemas(user=Depends(current_user)):
    await require(user,'ai.use')
    return {'customer':CustomerData.model_json_schema(),**{k:v.model_json_schema() for k,v in ASSET_MODELS.items()}}

@router.get('/customers/{cid}/assets/{kind}',response_model=list[Result])
async def assets(cid:str,kind:str,user=Depends(current_user)):
    await customer_record(user,cid,'customer.read')
    if kind not in ASSET_MODELS:fail(404,'NOT_FOUND','Record type not found.')
    return await db[COLLECTIONS[kind]].find({'customer_id':cid},{'_id':0,'ai_verification':0}).sort('created_at',-1).to_list(100)

async def save_asset(cid,kind,body,user,id=None):
    await require(user,'customer.write');await customer_record(user,cid)
    if kind not in ASSET_MODELS:fail(404,'NOT_FOUND','Record type not found.')
    from pydantic import ValidationError
    try:data=ASSET_MODELS[kind].model_validate(body).model_dump()
    except ValidationError:fail(422,'VALIDATION_ERROR','Check the structured record fields and values.')
    for k in ('purchase_date','warranty_date','starts_at','ends_at'):
        if data.get(k):
            try:
                parsed=datetime.fromisoformat(data[k].replace('Z','+00:00'))
                data[k]=(parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)).isoformat()
            except ValueError:fail(422,'INVALID_DATES','Enter valid dates.')
    if kind=='licenses':
        if data['ends_at']<=data['starts_at']:fail(422,'INVALID_DATES','Expiry must follow the start date.')
        if data.get('tool_id') and not await db.customer_tools.find_one({'id':data['tool_id'],'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Tool not found.')
        data['provider_status']='unknown' # No manufacturer activation provider is connected.
    if kind=='devices':data.update(connection_status='unknown',last_connection=None)
    if kind=='tools':data['name']=data['brand']+' '+data['model']
    if id:
        old=await entity(user,cid,kind,id)
        if kind=='licenses' and old.get('tool_id')!=data.get('tool_id'):data['ai_verification']={}
        await db[COLLECTIONS[kind]].update_one({'id':id,'customer_id':cid},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    else:
        row=document(**data,customer_id=cid,created_by=user['id']);id=row['id'];await db[COLLECTIONS[kind]].insert_one(row.copy())
    await audit(user,'ai.structured_asset_saved',kind,id,after={'customer_id':cid})
    await event(f'{kind}.updated',cid,id)
    return await db[COLLECTIONS[kind]].find_one({'id':id,'customer_id':cid},{'_id':0,'ai_verification':0})

@router.post('/customers/{cid}/assets/{kind}',response_model=Result)
async def create_asset(cid:str,kind:str,body:dict,user=Depends(current_user)):return await save_asset(cid,kind,body,user)

@router.put('/customers/{cid}/assets/{kind}/{id}',response_model=Result)
async def update_asset(cid:str,kind:str,id:str,body:dict,user=Depends(current_user)):return await save_asset(cid,kind,body,user,id)

class Verification(Input):
    fields:list[str]=Field(min_length=1,max_length=30)
    action:Literal['verify','revoke']='verify'
    evidence_reference:str=Field(min_length=5,max_length=300)
    valid_days:int=Field(default=90,ge=1,le=365)
    revision:int=Field(ge=1)

@router.post('/customers/{cid}/verify/{kind}/{id}',response_model=Result)
async def verify_record(cid:str,kind:str,id:str,body:Verification,user=Depends(current_user)):
    await require(user,'ai.verify');record=await entity(user,cid,kind,id)
    if kind=='customer' and id!=cid:fail(404,'NOT_FOUND','Record not found.')
    if any(f not in FIELDS[kind] for f in body.fields):fail(422,'FIELD_NOT_VERIFIABLE','A requested field is not available for staff verification.')
    if 'vat_number' in body.fields:fail(422,'PROVIDER_EVIDENCE_REQUIRED','VAT validity comes from trusted VIES evidence, not a manual verification toggle.')
    if body.action=='verify' and any(not field_valid(kind,f,record.get(f)) or record.get(f)=='unknown' for f in body.fields):fail(422,'INCOMPLETE_RECORD','Complete the selected fields before verifying them.')
    proof=dict(record.get('ai_verification') or {});expires=(datetime.now(timezone.utc)+timedelta(days=body.valid_days)).isoformat()
    for field in body.fields:proof[field]={'state':'verified' if body.action=='verify' else 'revoked','value_hash':value_hash(record.get(field)),
        'reviewed_by':user['id'],'reviewed_at':now(),'expires_at':expires,'evidence_kind':'staff_review','evidence_reference':body.evidence_reference}
    result=await db[COLLECTIONS[kind]].update_one({'id':record['id'],'record_version':body.revision},{'$set':{'ai_verification':proof},'$inc':{'record_version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','The record changed. Review its current values before verifying.')
    await audit(user,'ai.data_'+body.action,kind,record['id'],after={'fields':body.fields,'customer_id':cid})
    await event('verification.changed',cid,record['id'])
    return {'ok':True,'revision':body.revision+1}