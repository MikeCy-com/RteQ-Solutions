import base64
import hashlib
import hmac
import json
import math
import os
import re
from datetime import date,datetime,timedelta,timezone
from typing import Literal
from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter,Depends,Header,Query
from pydantic import Field, field_validator, model_validator
from core import db,Input,Result,document,now,uid,fail,audit,event,require,customer_record,customer_scope,scoped_rows,staff,transaction
from auth import current_user
from customer360_notifications import create_file_order_status_notice
from tuning_catalog import resolve_compatibility_batch, variant_matches_customer_vehicle, public_control_unit_view
from tuning_skills import normalize_technician_skills

router=APIRouter()

def _file_order_cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(),b'rteq-file-order-cursor-v1',hashlib.sha256).digest()

def _file_order_cursor_context(customer_ids,assigned_user_id,limit,user_id):
    raw=json.dumps([sorted(customer_ids),assigned_user_id,limit,user_id],separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

def _encode_file_order_cursor(row,context,user_id):
    payload=json.dumps({'v':1,'user_id':user_id,'context':context,'created_at':row.get('created_at',''),'id':row['id']},separators=(',',':')).encode()
    signature=hmac.new(_file_order_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload+b'.'+signature).decode().rstrip('=')

def _decode_file_order_cursor(token,context,user_id):
    try:
        raw=base64.urlsafe_b64decode(token+'='*(-len(token)%4))
        payload,signature=raw.rsplit(b'.',1)
        data=json.loads(payload)
        expected=hmac.new(_file_order_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    except Exception:
        fail(400,'INVALID_CURSOR','This file-order cursor is invalid. Restart the list.')
    if (not hmac.compare_digest(signature,expected) or data.get('v')!=1 or data.get('user_id')!=user_id
            or data.get('context')!=context or not isinstance(data.get('created_at'),str) or not isinstance(data.get('id'),str)):
        fail(400,'INVALID_CURSOR','This file-order cursor does not match the current access scope. Restart the list.')
    return data

def _after_file_order_cursor(created_at,row_id):
    return {'$or':[{'created_at':{'$lt':created_at}},{'created_at':created_at,'id':{'$lt':row_id}}]}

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

@router.get('/mobile/wallet-accounts',response_model=list[Result])
async def mobile_wallet_accounts(user=Depends(current_user)):
    if user.get('_session',{}).get('client_type')!='mobile':
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    scope=await customer_scope(user,'finance.read')
    query={'$and':[scope,{'onboarding_state':{'$ne':'pending'}},{'portal_enabled':{'$ne':False}}]}
    rows=await db.customers.find(query,{'_id':0,'id':1,'business_name':1,'name':1,'status':1,'wallet_enabled':1})\
        .sort([('business_name',1),('id',1)]).limit(1000).to_list(1000)
    return rows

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
    turnaround_target_hours:int|None=Field(default=None,ge=1,le=8760)
    technician_skills:list[str]=Field(default_factory=list,max_length=30)

    @field_validator('technician_skills')
    @classmethod
    def normalize_skills(cls,value):
        return normalize_technician_skills(value)

def service_deadline(submitted_at,target_hours):
    if target_hours is None:return None
    started=datetime.fromisoformat(str(submitted_at).replace('Z','+00:00'))
    if started.tzinfo is None:started=started.replace(tzinfo=timezone.utc)
    return (started+timedelta(hours=target_hours)).isoformat()

def validate_fields(fields):
    keys=[]
    for field in fields:
        if not isinstance(field,dict) or set(field)-{'key','label','type','required','options','min','max','max_length','show_if'}:
            fail(422,'INVALID_FIELD_SCHEMA','Invalid dynamic field schema.')
        key=field.get('key')
        if not isinstance(key,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,39}',key):fail(422,'INVALID_FIELD_SCHEMA','Invalid field key.')
        field_type=field.get('type')
        if field_type not in ('text','textarea','number','select','checkbox','email','date'):
            fail(422,'INVALID_FIELD_SCHEMA','Invalid field type.')
        if 'required' in field and not isinstance(field['required'],bool):
            fail(422,'INVALID_FIELD_SCHEMA','The required setting must be a boolean.')
        label=field.get('label')
        if label is not None:
            if isinstance(label,str):
                if len(label)>160:fail(422,'INVALID_FIELD_SCHEMA','Field labels must be 160 characters or less.')
            elif isinstance(label,dict):
                if set(label)!={'en','el'} or any(not isinstance(label.get(lang),str) or not label[lang].strip() or len(label[lang])>160 for lang in ('en','el')):
                    fail(422,'INVALID_FIELD_SCHEMA','Provide English and Greek field labels.')
            else:fail(422,'INVALID_FIELD_SCHEMA','Field labels must be text or localized text.')
        if field_type=='select':
            options=field.get('options')
            if not isinstance(options,list) or not 1<=len(options)<=100 or any(not isinstance(v,str) or not v.strip() or len(v)>120 for v in options):
                fail(422,'INVALID_FIELD_SCHEMA','Dropdown fields need 1–100 non-empty options of at most 120 characters.')
            if len(set(options))!=len(options):fail(422,'INVALID_FIELD_SCHEMA','Dropdown options must be unique.')
        elif field.get('options') is not None:
            fail(422,'INVALID_FIELD_SCHEMA','Options are allowed only on dropdown fields.')
        if field_type=='number':
            for key in ('min','max'):
                value=field.get(key)
                if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value)):
                    fail(422,'INVALID_FIELD_SCHEMA','Number limits must be finite numeric values.')
            if field.get('min') is not None and field.get('max') is not None and field['min']>field['max']:
                fail(422,'INVALID_FIELD_SCHEMA','The minimum cannot exceed the maximum.')
        elif field.get('min') is not None or field.get('max') is not None:
            fail(422,'INVALID_FIELD_SCHEMA','Minimum and maximum are allowed only on number fields.')
        if 'max_length' in field:
            if field_type not in ('text','textarea','email') or isinstance(field['max_length'],bool) or not isinstance(field['max_length'],int) or not 1<=field['max_length']<=5000:
                fail(422,'INVALID_FIELD_SCHEMA','Maximum length is invalid for this field type.')
        condition=field.get('show_if')
        if condition is not None:
            if not isinstance(condition,dict) or set(condition)!={'field_key','equals'} or not isinstance(condition.get('field_key'),str) or condition.get('field_key') not in keys:
                fail(422,'INVALID_FIELD_SCHEMA','Conditional fields must reference an earlier field.')
            parent=next(item for item in fields if item['key']==condition['field_key'])
            expected=condition.get('equals')
            parent_type=parent.get('type')
            if expected is None:
                fail(422,'INVALID_FIELD_SCHEMA','A condition must include a value to match.')
            if parent_type=='checkbox' and not isinstance(expected,bool):
                fail(422,'INVALID_FIELD_SCHEMA','Checkbox conditions must match true or false.')
            if parent_type=='number' and (isinstance(expected,bool) or not isinstance(expected,(int,float)) or not math.isfinite(expected)):
                fail(422,'INVALID_FIELD_SCHEMA','Number conditions must match a finite number.')
            if parent_type=='number' and ((parent.get('min') is not None and expected<parent['min']) or (parent.get('max') is not None and expected>parent['max'])):
                fail(422,'INVALID_FIELD_SCHEMA','Number conditions must match a value within the earlier field limits.')
            if parent_type=='select' and (not isinstance(expected,str) or expected not in parent.get('options',[])):
                fail(422,'INVALID_FIELD_SCHEMA','Dropdown conditions must match one of the earlier options.')
            if parent_type in ('text','textarea','email','date') and (not isinstance(expected,str) or not expected or len(expected)>5000):
                fail(422,'INVALID_FIELD_SCHEMA','Text conditions must match a non-empty value.')
            if parent_type=='email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',expected):
                fail(422,'INVALID_FIELD_SCHEMA','Email conditions must match a valid email address.')
            if parent_type=='date':
                try:
                    if date.fromisoformat(expected).isoformat()!=expected:raise ValueError
                except ValueError:fail(422,'INVALID_FIELD_SCHEMA','Date conditions must match a valid date.')
        keys.append(field['key'])
    if len(keys)!=len(set(keys)):fail(422,'INVALID_FIELD_SCHEMA','Field keys must be unique.')


def validate_file_answers(services,answers):
    expected={}
    for service in services:
        for field in service.get('fields',[]):
            expected[f"{service['id']}:{field['key']}"]=(service['id'],field)
    if set(answers)-set(expected):fail(422,'INVALID_FIELDS','Remove answers that do not belong to the selected services.')

    normalized={}
    for answer_key,(service_id,field) in expected.items():
        value=answers.get(answer_key)
        condition=field.get('show_if')
        if condition:
            # Conditions reference earlier fields, so use the normalized value
            # validated above (for example, "245" becomes 245 for numeric fields).
            parent_value=normalized.get(f"{service_id}:{condition['field_key']}")
            if parent_value!=condition['equals']:
                if value is not None and value!='':fail(422,'INVALID_FIELDS','An answer was provided for a hidden service field.')
                continue
        is_blank=value is None or (isinstance(value,str) and not value.strip())
        field_type=field.get('type','text')
        if field.get('required') and (is_blank or (field_type=='checkbox' and value is not True)):
            fail(422,'REQUIRED_FIELDS','Complete all required service fields.')
        if is_blank:continue
        if field_type=='checkbox':
            if not isinstance(value,bool):fail(422,'INVALID_FIELDS','Checkbox answers must be true or false.')
            normalized[answer_key]=value
        elif field_type=='number':
            if isinstance(value,bool):fail(422,'INVALID_FIELDS','Enter a valid number for this service field.')
            try:number=float(value)
            except (OverflowError,TypeError,ValueError):fail(422,'INVALID_FIELDS','Enter a valid number for this service field.')
            if not math.isfinite(number):fail(422,'INVALID_FIELDS','Enter a valid number for this service field.')
            if (field.get('min') is not None and number<field['min']) or (field.get('max') is not None and number>field['max']):
                fail(422,'INVALID_FIELDS','A service number is outside its allowed range.')
            normalized[answer_key]=int(number) if number.is_integer() else number
        elif field_type=='select':
            if not isinstance(value,str) or value not in field.get('options',[]):fail(422,'INVALID_FIELDS','Select a valid service option.')
            normalized[answer_key]=value
        else:
            if not isinstance(value,str):fail(422,'INVALID_FIELDS','Enter text for this service field.')
            text=value.strip()
            max_length=field.get('max_length',254 if field_type=='email' else 10 if field_type=='date' else 1000 if field_type=='text' else 5000)
            if len(text)>max_length:fail(422,'INVALID_FIELDS','A service answer is too long.')
            if field_type=='email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',text):
                fail(422,'INVALID_FIELDS','Enter a valid email address.')
            if field_type=='date':
                try:
                    if date.fromisoformat(text).isoformat()!=text:raise ValueError
                except ValueError:fail(422,'INVALID_FIELDS','Enter a valid date.')
            normalized[answer_key]=text
    return normalized


def order_status_history_entry(previous_status,next_status,user,reason='',customer_message='',evidence=None):
    if previous_status==next_status:return None
    entry={'id':uid(),'from_status':previous_status,'to_status':next_status,'actor_user_id':user['id'],
        'actor_name':user.get('name',''),'occurred_at':now(),'reason':reason[:2000],
        'customer_message':customer_message[:2000],'customer_visible':True}
    if evidence:entry['evidence']=evidence
    return entry


def order_status_history_push(previous_status,next_status,user,reason='',customer_message='',evidence=None):
    entry=order_status_history_entry(previous_status,next_status,user,reason,customer_message,evidence)
    return {'$push':{'status_history':{'$each':[entry],'$slice':-500}}} if entry else {}


def visible_order_status_history(history,include_internal=False):
    rows=history or []
    if include_internal:return rows
    return [{key:value for key,value in entry.items() if key not in ('actor_user_id','actor_name','reason','evidence')}
        for entry in rows if entry.get('customer_visible',False)]

def visible_item_quality_reviews(items,include_internal=False):
    rows=[]
    visible_fields={'technician_note','revision_number','decision','submitted_at','action','reason','checklist','reviewed_at','output_version_no','additional_charge_tokens','billing_status'}
    customer_revision_fields={'id','status','reason','requested_at','output_version_no','included','billing_status',
        'additional_charge_tokens','revision_number','completed_at','completed_output_version_no','quote_version',
        'quote_amount_tokens','quote_reason','quote_issued_at','accepted_at','declined_at'}
    for source in items or []:
        item=dict(source)
        if not include_internal:
            review=item.get('quality_review')
            if isinstance(review,dict):item['quality_review']={key:value for key,value in review.items() if key in visible_fields}
            history=item.get('quality_review_history')
            if isinstance(history,list):
                item['quality_review_history']=[{key:value for key,value in entry.items() if key in visible_fields}
                    for entry in history if isinstance(entry,dict)]
            requests=item.get('customer_revision_requests')
            if isinstance(requests,list):
                item['customer_revision_requests']=[{key:value for key,value in entry.items() if key in customer_revision_fields}
                    for entry in requests if isinstance(entry,dict)]
        rows.append(item)
    return rows

def visible_file_order(row,user):
    view=dict(row)
    quality_permissions={'tuning.quality.review','tuning.files.work','tuning.orders.manage','tuning.audit.read'}
    include_internal=bool(quality_permissions & set(user.get('permissions',[])))
    view['status_history']=visible_order_status_history(view.get('status_history'),include_internal=include_internal)
    view['items']=visible_item_quality_reviews(view.get('items'),include_internal=include_internal)
    view.pop('technician_skills',None)
    view.pop('technician_skills_configured',None)
    for item in view.get('items',[]):item.pop('technician_skills',None)
    if not include_internal:
        for key in ('held_from_status','hold_reason','held_by','held_at','escalation_reason','escalated_by',
                'escalated_at','escalation_history','escalation_resolution','escalation_resolved_by','escalation_resolved_at'):
            view.pop(key,None)
        if not staff(user):view.pop('escalation_status',None)
    if not staff(user):view.pop('cancel_reason',None)
    return view


FILE_ASSET_CATEGORIES_BY_ROLE={
    'input':{'original','supporting_attachment','diagnostic_report'},
    'output':{'working_version','return_file'},
}


def retention_metadata_for_file_asset(role,category):
    if category not in FILE_ASSET_CATEGORIES_BY_ROLE.get(role,set()):
        raise ValueError('File category does not match the selected role.')
    return {'retention_policy':'retain_until_manual_review','retention_review_status':'pending'}


def normalize_file_asset_category(role,category=None):
    allowed=FILE_ASSET_CATEGORIES_BY_ROLE.get(role)
    if not allowed:raise ValueError('Invalid file role.')
    default='original' if role=='input' else 'return_file'
    normalized=category.strip().lower() if isinstance(category,str) else ''
    normalized=normalized or default
    if normalized not in allowed:raise ValueError('File category does not match the selected role.')
    return normalized


def file_asset_category(asset):
    role=asset.get('role')
    category=asset.get('category')
    if category in FILE_ASSET_CATEGORIES_BY_ROLE.get(role,set()):return category
    if category not in (None,''):return 'other'
    return 'original' if role=='input' else 'return_file' if role=='output' else 'other'


def has_clean_original_upload(assets):
    return any(asset.get('role')=='input' and asset.get('status')=='clean'
        and asset.get('is_deleted') is not True and file_asset_category(asset)=='original'
        for asset in assets or [])


def is_return_file_asset(asset):
    return bool(asset and asset.get('role')=='output' and file_asset_category(asset)=='return_file')


def can_access_internal_file_assets(user):
    internal_permissions={'tuning.quality.review','tuning.files.work','tuning.orders.manage','tuning.audit.read'}
    return bool(internal_permissions & set(user.get('permissions',[])))


RETENTION_PRIVATE_FIELDS={'retention_policy','retention_review_status','retention_review_decision','retention_reviewed_at','retention_reviewed_by','retention_review_reason'}


def visible_file_assets(assets,order,user):
    for asset in assets or []:
        for field in RETENTION_PRIVATE_FIELDS:asset.pop(field,None)
    if can_access_internal_file_assets(user):return assets
    delivered_ids={item.get('delivery_asset_id') for item in order.get('items',[])
        if item.get('state')=='fulfilled' and item.get('delivery_asset_id')}
    return [asset for asset in assets if asset.get('role')!='output'
        or asset.get('id') in delivered_ids and is_return_file_asset(asset)]

async def resolve_file_order_read_method(method_id):
    if not method_id:return None
    row=await db.file_read_methods.find_one({'id':method_id,'status':'active'},
        {'_id':0,'id':1,'code':1,'name':1})
    if not row:fail(422,'INVALID_READ_METHOD','Select an active read method.')
    return row


class FileReadMethod(Input):
    code:str=Field(min_length=2,max_length=48,pattern=r'^[a-z][a-z0-9_-]*
async def services(user=Depends(current_user)):
    from core import permissions
    query={} if 'catalog.write' in permissions(user) else {'status':'active'}
    rows=await db.file_services.find(query,{'_id':0}).to_list(200)
    if 'catalog.write' not in permissions(user):
        for row in rows:row.pop('technician_skills',None)
    return rows

@router.post('/file-services',response_model=Result)
async def create_service(body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    row=document(**body.model_dump(),created_by=user['id']);await db.file_services.insert_one(row.copy())
    await audit(user,'file_service.created','file_service',row['id']);return row

@router.put('/file-services/{service_id}',response_model=Result)
async def update_service(service_id:str,body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    old=await db.file_services.find_one({'id':service_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Service not found.')
    data=body.model_dump()
    if 'turnaround_target_hours' not in body.model_fields_set:data['turnaround_target_hours']=old.get('turnaround_target_hours')
    result=await db.file_services.update_one({'id':service_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Service not found.')
    await audit(user,'file_service.updated','file_service',service_id)
    return await db.file_services.find_one({'id':service_id},{'_id':0})

def customer_vehicle_technical_snapshot(vehicle):
    if not vehicle:return None
    fields=('make','model','year','engine','transmission','fuel_type','ecu_identifier','tcu_identifier',
        'registration_country','mileage_km','modifications','technical_details')
    snapshot={key:vehicle.get(key) for key in fields if vehicle.get(key) not in (None,'')}
    raw_units=vehicle.get('technical_control_units')
    if isinstance(raw_units,list):
        saved_units=[]
        for unit in raw_units[:20]:
            if not isinstance(unit,dict):continue
            saved={'unit_type':unit.get('unit_type') if unit.get('unit_type') in ('ecu','tcu','other') else 'other',
                'manufacturer':unit.get('manufacturer','') if isinstance(unit.get('manufacturer',''),str) else '',
                'model':unit.get('model','') if isinstance(unit.get('model',''),str) else ''}
            for key in ('hardware_ids','software_ids','calibration_ids'):
                values=unit.get(key,[])
                saved[key]=[value.strip() for value in values[:20] if isinstance(value,str) and value.strip()] if isinstance(values,list) else []
            saved_units.append(saved)
        if saved_units:snapshot['technical_control_units']=saved_units
    return snapshot or None


class ReportedControlUnit(Input):
    unit_type:Literal['ecu','tcu','other']='ecu'
    manufacturer:str=Field(default='',max_length=120)
    model:str=Field(default='',max_length=120)
    hardware_ids:list[str]=Field(default_factory=list,max_length=20)
    software_ids:list[str]=Field(default_factory=list,max_length=20)
    calibration_ids:list[str]=Field(default_factory=list,max_length=20)

    @field_validator('hardware_ids','software_ids','calibration_ids',mode='before')
    @classmethod
    def normalize_reported_identifiers(cls,value):
        if value is None:return []
        if not isinstance(value,list):raise ValueError('Reported identifiers must be provided as a list.')
        cleaned=[];seen=set()
        for identifier in value:
            if not isinstance(identifier,str):raise ValueError('Reported identifiers must be text.')
            identifier=identifier.strip()
            if not identifier:continue
            if len(identifier)>160:raise ValueError('Reported identifiers must be 160 characters or less.')
            key=identifier.casefold()
            if key not in seen:cleaned.append(identifier);seen.add(key)
        return cleaned


class ReportedVehicleIntake(Input):
    vehicle_type:Literal['car','van','truck','bus','motorcycle','agricultural','marine','other']|None=None
    make:str=Field(default='',max_length=100)
    model:str=Field(default='',max_length=120)
    generation:str=Field(default='',max_length=100)
    model_year:int|None=Field(default=None,ge=1886,le=2100)
    production_year:int|None=Field(default=None,ge=1886,le=2100)
    market:str=Field(default='',max_length=80)
    body_style:str=Field(default='',max_length=80)
    drivetrain:str=Field(default='',max_length=80)
    fuel_type:str=Field(default='',max_length=80)
    displacement_cc:int|None=Field(default=None,ge=0,le=20000)
    engine_code:str=Field(default='',max_length=100)
    cylinders:int|None=Field(default=None,ge=0,le=32)
    power_kw:int|None=Field(default=None,ge=0,le=5000)
    transmission:str=Field(default='',max_length=100)
    registration_country:str=Field(default='',max_length=2,pattern=r'^[A-Z]{0,2}$')
    mileage_km:int|None=Field(default=None,ge=0,le=2000000)
    modifications:str=Field(default='',max_length=2000)
    technical_notes:str=Field(default='',max_length=2000)
    hardware_number:str=Field(default='',max_length=160)
    software_number:str=Field(default='',max_length=160)
    ecu_type:str=Field(default='',max_length=120)
    license_plate:str=Field(default='',max_length=32)
    read_method_id:str=Field(default='',max_length=120)


class CustomerReportedTechnicalIntake(Input):
    vehicle:ReportedVehicleIntake=Field(default_factory=ReportedVehicleIntake)
    control_units:list[ReportedControlUnit]=Field(default_factory=list,max_length=20)


class FileOrder(Input):
    customer_id:str|None=None
    vehicle_id:str|None=Field(default=None,max_length=100)
    catalog_variant_id:str|None=Field(default=None,max_length=100)
    control_unit_id:str|None=Field(default=None,max_length=100)
    control_unit_ids:list[str]=Field(default_factory=list,max_length=20)
    service_ids:list[str]=Field(min_length=1,max_length=20)
    vehicle:str=Field(min_length=2,max_length=200)
    ecu:str=Field(default='',max_length=120)
    notes:str=Field(default='',max_length=5000)
    answers:dict=Field(default_factory=dict,max_length=600)
    technical_intake:CustomerReportedTechnicalIntake=Field(default_factory=CustomerReportedTechnicalIntake)

    @model_validator(mode='after')
    def control_unit_needs_variant(self):
        if self.control_unit_id and self.control_unit_id not in self.control_unit_ids:
            self.control_unit_ids=[self.control_unit_id,*self.control_unit_ids]
        self.control_unit_ids=list(dict.fromkeys(self.control_unit_ids))
        if len(self.control_unit_ids)>20:
            raise ValueError('Select no more than 20 control units.')
        if self.control_unit_ids and not self.catalog_variant_id:
            raise ValueError('Select a catalogue vehicle variant before selecting a control unit.')
        return self


def combine_control_unit_fitments(control_unit_ids,unit_results):
    """A service is confirmed only when every selected control unit is confirmed."""
    if not unit_results:return {}
    service_ids=unit_results[0].keys()
    rank={'confirmed':0,'needs_review':1,'unsupported':2,'restricted':3}
    message={'needs_review':'Compatibility and lawful service availability are not fully confirmed.',
        'unsupported':'This service is not supported for the selected vehicle fitment.',
        'restricted':'This service is restricted for the selected vehicle fitment.'}
    combined={}
    for service_id in service_ids:
        rows=[result.get(service_id,{'state':'needs_review'}) for result in unit_results]
        states=[row.get('state') if row.get('state') in rank else 'needs_review' for row in rows]
        state=max(states,key=lambda value:rank.get(value,1))
        if all(value=='confirmed' for value in states):state='confirmed'
        verified=[row.get('verified_on') for row in rows if row.get('verified_on')]
        confidence=[row.get('confidence') for row in rows if row.get('confidence') is not None]
        combined[service_id]={'state':state,'verified_on':min(verified) if state=='confirmed' and verified else None,
            'confidence':min(confidence) if state=='confirmed' and confidence else None,'final_price_available':False,
            'message':message.get(state),'control_units':[{'id':unit_id,'state':row.get('state','needs_review')}
                for unit_id,row in zip(control_unit_ids,rows)]}
    return combined


async def resolve_file_order_fitments(service_ids,variant_id,control_unit_ids=None,session=None):
    """Recheck every selected control unit against the current catalogue before submission."""
    unit_ids=list(dict.fromkeys(unit_id for unit_id in (control_unit_ids or []) if isinstance(unit_id,str) and unit_id))
    if not unit_ids:
        return await resolve_compatibility_batch(service_ids,variant_id,session=session)
    rows=await db.vehicle_control_units.find({'id':{'$in':unit_ids},'variant_id':variant_id,'status':'active'},
        {'_id':0,'id':1},session=session).to_list(len(unit_ids))
    if len({row.get('id') for row in rows})!=len(unit_ids):
        fail(409,'FITMENT_REVIEW_REQUIRED','A selected control unit is no longer active for this vehicle variant.')
    unit_results=[]
    for unit_id in unit_ids:
        unit_results.append(await resolve_compatibility_batch(service_ids,variant_id,unit_id,session=session))
    return combine_control_unit_fitments(unit_ids,unit_results)

@router.get('/file-orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    rows=await scoped_rows(user,'file_orders','file.read')
    return [visible_file_order(row,user) for row in rows]

@router.get('/file-orders/page',response_model=Result)
async def orders_page(limit:int=Query(50,ge=1,le=100),cursor:str|None=Query(None,max_length=1100),user=Depends(current_user)):
    if staff(user):await require(user,'file.read')
    scope=await customer_scope(user,'file.read')
    customer_ids=await db.customers.distinct('id',scope)
    roles=set(user.get('roles',[]))
    assigned_user_id=user['id'] if 'technician' in roles and not roles & {'admin','super_admin','tuning_manager','customer_support'} else None
    query={'customer_id':{'$in':customer_ids}}
    if assigned_user_id:query['assigned_user_id']=assigned_user_id
    context=_file_order_cursor_context(customer_ids,assigned_user_id,limit,user['id'])
    after=_decode_file_order_cursor(cursor,context,user['id']) if cursor else None
    if after:query={'$and':[query,_after_file_order_cursor(after['created_at'],after['id'])]}
    rows=await db.file_orders.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    has_more=len(rows)>limit
    rows=rows[:limit]
    items=[visible_file_order(row,user) for row in rows]
    next_cursor=_encode_file_order_cursor(rows[-1],context,user['id']) if has_more and rows else None
    return {'items':items,'next_cursor':next_cursor}

def require_customer_file_order_request(user):
    if staff(user):
        fail(403,'CUSTOMER_REQUEST_REQUIRED','Customers must request file services from their portal; staff continue work inside the submitted order.')


@router.post('/file-orders',response_model=Result)
async def order_create(body:FileOrder,user=Depends(current_user)):
    require_customer_file_order_request(user)
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'file.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is inactive.')
    if c.get('file_services_enabled') is False:fail(403,'FILE_SERVICES_DISABLED','File services are disabled for this customer.')
    services=await db.file_services.find({'id':{'$in':body.service_ids},'status':'active'},{'_id':0}).to_list(20)
    if len(body.service_ids)!=len(set(body.service_ids)) or len(services)!=len(set(body.service_ids)):
        fail(422,'INVALID_SERVICE','One or more selected services are duplicated or unavailable.')
    customer_vehicle=None
    if body.vehicle_id:
        customer_vehicle=await db.vehicles.find_one({'id':body.vehicle_id,'customer_id':cid},{'_id':0})
        if not customer_vehicle:fail(404,'NOT_FOUND','Vehicle not found for this customer.')
    vehicle_fitment_matches=True
    if body.catalog_variant_id and customer_vehicle:
        vehicle_fitment_matches=await variant_matches_customer_vehicle(customer_vehicle,body.catalog_variant_id)
    control_unit_ids=body.control_unit_ids
    control_units=[]
    if control_unit_ids:
        control_unit_rows=await db.vehicle_control_units.find({'id':{'$in':control_unit_ids},
            'variant_id':body.catalog_variant_id,'status':'active'},
            {'_id':0,'id':1,'unit_type':1,'manufacturer':1,'model':1,'hardware_ids':1,'software_ids':1,
                'calibration_ids':1,'read_methods':1,'write_methods':1,'verification_state':1,'source_reference':1,'verified_on':1}).to_list(len(control_unit_ids))
        by_id={row['id']:row for row in control_unit_rows}
        if len(by_id)!=len(control_unit_ids):fail(422,'INVALID_CONTROL_UNIT','A selected control unit is not active for this vehicle variant.')
        control_units=[public_control_unit_view(by_id[unit_id]) for unit_id in control_unit_ids]
    if body.catalog_variant_id:
        if control_unit_ids:
            per_unit=[]
            for unit_id in control_unit_ids:
                per_unit.append(await resolve_compatibility_batch(body.service_ids,body.catalog_variant_id,unit_id))
            fitment_by_service=combine_control_unit_fitments(control_unit_ids,per_unit)
        else:
            fitment_by_service=await resolve_compatibility_batch(body.service_ids,body.catalog_variant_id)
        if not vehicle_fitment_matches:
            fitment_by_service={service_id:{**fitment,'state':'needs_review','verified_on':None,'confidence':None,
                'message':'The selected catalogue fitment does not match the linked customer vehicle.'}
                for service_id,fitment in fitment_by_service.items()}
    else:
        fitment_by_service={service_id:{'state':'needs_review','verified_on':None,'confidence':None,'final_price_available':False,
            'message':'A verified catalogue vehicle fitment has not been selected.'} for service_id in body.service_ids}
    # Snapshot the selected method so future catalogue edits never rewrite prior orders.
    read_method=await resolve_file_order_read_method(body.technical_intake.vehicle.read_method_id)
    answers=validate_file_answers(services,body.answers)
    items=[{'id':document()['id'],'service_id':s['id'],'name':s['name'],'token_price':s['token_price'],'schema_version':s['record_version'],
        'turnaround_target_hours':s.get('turnaround_target_hours'),
        'technician_skills':normalize_technician_skills(s.get('technician_skills',[])),
        'fields':s['fields'],'requires_file':s['requires_file'],'state':'draft','fitment':fitment_by_service[s['id']]} for s in services]
    required_technician_skills=sorted({skill for item in items for skill in item['technician_skills']})
    technician_skills_configured=all(bool(item['technician_skills']) for item in items)
    created_at=now()
    row=document(customer_id=cid,customer_name=c['business_name'],vehicle=body.vehicle,ecu=body.ecu,notes=body.notes,answers=answers,
        items=items,token_total=sum(s['token_price'] for s in services),status='draft',assigned_user_id=None,created_by=user['id'],
        technician_skills=required_technician_skills,technician_skills_configured=technician_skills_configured,
        created_at=created_at,updated_at=created_at,
        status_history=[{'id':uid(),'from_status':None,'to_status':'draft','actor_user_id':user['id'],'actor_name':user.get('name',''),
            'occurred_at':created_at,'reason':'','customer_message':'','customer_visible':True}])
    row['order_no']='FS-'+row['id'][:8].upper()
    row['vehicle_id']=body.vehicle_id
    row['catalog_variant_id']=body.catalog_variant_id
    row['control_unit_id']=control_unit_ids[0] if control_unit_ids else None
    row['control_unit_ids']=control_unit_ids
    row['control_units']=control_units
    row['technical_intake']={'vehicle':customer_vehicle_technical_snapshot(customer_vehicle),
        'customer_report':body.technical_intake.model_dump(exclude_none=True),
        'read_method':read_method,
        'control_units':control_units,'catalog_variant_id':body.catalog_variant_id}
    row['fitment_by_service']=fitment_by_service
    await db.file_orders.insert_one(row.copy());await audit(user,'file_order.draft_created','file_order',row['id']);return row

@router.get('/file-orders/{order_id}',response_model=Result)
async def order_detail(order_id:str,user=Depends(current_user)):
    rows=await scoped_rows(user,'file_orders','file.read',{'id':order_id},1)
    if not rows:fail(404,'NOT_FOUND','Order not found.')
    row=visible_file_order(rows[0],user)
    assets=await db.file_assets.find({'order_id':order_id,'is_deleted':{'$ne':True}},{'_id':0,'storage_path':0}).sort([('created_at',1),('id',1)]).to_list(1000)
    assets=visible_file_assets(assets,rows[0],user)
    return {**row,'assets':assets}

@router.post('/file-orders/{order_id}/submit',response_model=Result)
async def submit_order(order_id:str,user=Depends(current_user)):
    order=await order_detail(order_id,user)
    c=await customer_record(user,order['customer_id'],'file.write')
    if c['status']!='active' or c.get('file_services_enabled') is False or c.get('wallet_enabled') is False:fail(403,'CUSTOMER_RESTRICTED','New file-service submission is disabled for this customer.')
    if staff(user):await require(user,'file.write')
    if any(i['requires_file'] for i in order['items']) and not has_clean_original_upload(order['assets']):
        fail(409,'CLEAN_FILE_REQUIRED','A scanned original file is required before submission.')
    async def commit(session):
        current=await db.file_orders.find_one({'id':order_id},{'_id':0},session=session)
        if current['status']=='submitted':return {'ok':True,'status':'submitted'}
        if current['status']!='draft':fail(409,'INVALID_STATE','Order is not a draft.')
        cid=current['customer_id']
        if not current.get('items'):fail(409,'INVALID_STATE','The draft no longer contains services.')
        variant_id=current.get('catalog_variant_id')
        if not variant_id:fail(409,'FITMENT_REVIEW_REQUIRED','Select a catalogue vehicle fitment before submitting this order.')
        linked_vehicle=None
        if current.get('vehicle_id'):
            linked_vehicle=await db.vehicles.find_one({'id':current['vehicle_id'],'customer_id':cid},{'_id':0},session=session)
            if not linked_vehicle:fail(409,'FITMENT_REVIEW_REQUIRED','The linked customer vehicle is no longer available.')
            if not await variant_matches_customer_vehicle(linked_vehicle,variant_id,session=session):
                fail(409,'FITMENT_REVIEW_REQUIRED','The selected catalogue fitment does not match the linked customer vehicle.')
        unit_ids=current.get('control_unit_ids') or ([current['control_unit_id']] if current.get('control_unit_id') else [])
        current_fitments=await resolve_file_order_fitments(
            [item['service_id'] for item in current['items']],variant_id,unit_ids,session=session)
        for fitment in current_fitments.values():
            if fitment.get('state')!='confirmed':
                fail(409,'FITMENT_REVIEW_REQUIRED',fitment.get('message') or 'The selected service fitment requires review.')
        submitted_at=now()
        current_items=[]
        for item in current.get('items',[]):
            saved_item={**item,'fitment':current_fitments[item['service_id']],'submitted_at':submitted_at}
            due_at=service_deadline(submitted_at,item.get('turnaround_target_hours'))
            if due_at:saved_item['sla_due_at']=due_at
            else:saved_item.pop('sla_due_at',None)
            current_items.append(saved_item)
        amount=current['token_total']
        updated=await db.wallets.update_one({'customer_id':cid,'available':{'$gte':amount}}, {'$inc':{'available':-amount,'reserved':amount,'record_version':1}},session=session)
        if not updated.matched_count:fail(409,'INSUFFICIENT_TOKENS','Insufficient available tokens.')
        await db.wallet_entries.insert_one(document(customer_id=cid,type='hold',amount_tokens=amount,reference_id=order_id,idempotency_key='reserve:'+order_id,created_by=user['id']),session=session)
        saved=await db.file_orders.update_one({'id':order_id,'status':'draft','record_version':current.get('record_version',1)},{'$set':{
            'status':'submitted','submitted_at':submitted_at,'updated_at':submitted_at,'items':current_items,'fitment_by_service':current_fitments},'$inc':{'record_version':1},
            **order_status_history_push('draft','submitted',user)},session=session)
        if not saved.matched_count:fail(409,'VERSION_CONFLICT','The order changed during submission. Reload and retry.')
        await create_file_order_status_notice(current,'draft','submitted',current.get('record_version',1)+1,session=session)
        await audit(user,'file_order.submitted','file_order',order_id,session=session)
        await event('file_order.created',cid,order_id,session)
        return {'ok':True,'status':'submitted'}
    return await transaction(commit)
)
    name:dict[str,str]
    status:Literal['active','inactive']='active'
    sort_order:int=Field(default=0,ge=0,le=10000)

    @model_validator(mode='after')
    def check_languages(self):
        if set(self.name)!={'en','el'} or any(not isinstance(self.name.get(lang),str) or
            not self.name[lang].strip() or len(self.name[lang])>100 for lang in ('en','el')):
            raise ValueError('Provide an English and Greek read-method name (1–100 characters each).')
        self.name={key:value.strip() for key,value in self.name.items()}
        return self


@router.get('/file-read-methods',response_model=list[Result])
async def list_file_read_methods(user=Depends(current_user)):
    from core import permissions
    manager='catalog.write' in permissions(user)
    query={} if manager else {'status':'active'}
    rows=await db.file_read_methods.find(query,{'_id':0}).sort([('sort_order',1),('code',1)]).to_list(200)
    if manager:return rows
    return [{key:row.get(key) for key in ('id','code','name','status','sort_order')} for row in rows]


@router.post('/file-read-methods',response_model=Result)
async def create_file_read_method(body:FileReadMethod,user=Depends(current_user)):
    await require(user,'catalog.write')
    row=document(**body.model_dump(),created_by=user['id'])
    try:await db.file_read_methods.insert_one(row.copy())
    except DuplicateKeyError:fail(409,'READ_METHOD_EXISTS','A read method with this code already exists.')
    await audit(user,'file_read_method.created','file_read_method',row['id'])
    return row


@router.put('/file-read-methods/{method_id}',response_model=Result)
async def update_file_read_method(method_id:str,body:FileReadMethod,user=Depends(current_user)):
    await require(user,'catalog.write')
    old=await db.file_read_methods.find_one({'id':method_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Read method not found.')
    if old['code']!=body.code:fail(409,'READ_METHOD_CODE_IMMUTABLE','The code cannot change. Rename or deactivate this method.')
    result=await db.file_read_methods.update_one({'id':method_id},
        {'$set':{**body.model_dump(),'updated_at':now()},'$inc':{'record_version':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Read method not found.')
    await audit(user,'file_read_method.updated','file_read_method',method_id,
        after={'status':body.status})
    return await db.file_read_methods.find_one({'id':method_id},{'_id':0})


@router.get('/file-services',response_model=list[Result])
async def services(user=Depends(current_user)):
    from core import permissions
    query={} if 'catalog.write' in permissions(user) else {'status':'active'}
    rows=await db.file_services.find(query,{'_id':0}).to_list(200)
    if 'catalog.write' not in permissions(user):
        for row in rows:row.pop('technician_skills',None)
    return rows

@router.post('/file-services',response_model=Result)
async def create_service(body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    row=document(**body.model_dump(),created_by=user['id']);await db.file_services.insert_one(row.copy())
    await audit(user,'file_service.created','file_service',row['id']);return row

@router.put('/file-services/{service_id}',response_model=Result)
async def update_service(service_id:str,body:Service,user=Depends(current_user)):
    await require(user,'catalog.write');validate_fields(body.fields)
    old=await db.file_services.find_one({'id':service_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Service not found.')
    data=body.model_dump()
    if 'turnaround_target_hours' not in body.model_fields_set:data['turnaround_target_hours']=old.get('turnaround_target_hours')
    result=await db.file_services.update_one({'id':service_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Service not found.')
    await audit(user,'file_service.updated','file_service',service_id)
    return await db.file_services.find_one({'id':service_id},{'_id':0})

def customer_vehicle_technical_snapshot(vehicle):
    if not vehicle:return None
    fields=('make','model','year','engine','transmission','fuel_type','ecu_identifier','tcu_identifier',
        'registration_country','mileage_km','modifications','technical_details')
    snapshot={key:vehicle.get(key) for key in fields if vehicle.get(key) not in (None,'')}
    raw_units=vehicle.get('technical_control_units')
    if isinstance(raw_units,list):
        saved_units=[]
        for unit in raw_units[:20]:
            if not isinstance(unit,dict):continue
            saved={'unit_type':unit.get('unit_type') if unit.get('unit_type') in ('ecu','tcu','other') else 'other',
                'manufacturer':unit.get('manufacturer','') if isinstance(unit.get('manufacturer',''),str) else '',
                'model':unit.get('model','') if isinstance(unit.get('model',''),str) else ''}
            for key in ('hardware_ids','software_ids','calibration_ids'):
                values=unit.get(key,[])
                saved[key]=[value.strip() for value in values[:20] if isinstance(value,str) and value.strip()] if isinstance(values,list) else []
            saved_units.append(saved)
        if saved_units:snapshot['technical_control_units']=saved_units
    return snapshot or None


class ReportedControlUnit(Input):
    unit_type:Literal['ecu','tcu','other']='ecu'
    manufacturer:str=Field(default='',max_length=120)
    model:str=Field(default='',max_length=120)
    hardware_ids:list[str]=Field(default_factory=list,max_length=20)
    software_ids:list[str]=Field(default_factory=list,max_length=20)
    calibration_ids:list[str]=Field(default_factory=list,max_length=20)

    @field_validator('hardware_ids','software_ids','calibration_ids',mode='before')
    @classmethod
    def normalize_reported_identifiers(cls,value):
        if value is None:return []
        if not isinstance(value,list):raise ValueError('Reported identifiers must be provided as a list.')
        cleaned=[];seen=set()
        for identifier in value:
            if not isinstance(identifier,str):raise ValueError('Reported identifiers must be text.')
            identifier=identifier.strip()
            if not identifier:continue
            if len(identifier)>160:raise ValueError('Reported identifiers must be 160 characters or less.')
            key=identifier.casefold()
            if key not in seen:cleaned.append(identifier);seen.add(key)
        return cleaned


class ReportedVehicleIntake(Input):
    vehicle_type:Literal['car','van','truck','bus','motorcycle','agricultural','marine','other']|None=None
    make:str=Field(default='',max_length=100)
    model:str=Field(default='',max_length=120)
    generation:str=Field(default='',max_length=100)
    model_year:int|None=Field(default=None,ge=1886,le=2100)
    production_year:int|None=Field(default=None,ge=1886,le=2100)
    market:str=Field(default='',max_length=80)
    body_style:str=Field(default='',max_length=80)
    drivetrain:str=Field(default='',max_length=80)
    fuel_type:str=Field(default='',max_length=80)
    displacement_cc:int|None=Field(default=None,ge=0,le=20000)
    engine_code:str=Field(default='',max_length=100)
    cylinders:int|None=Field(default=None,ge=0,le=32)
    power_kw:int|None=Field(default=None,ge=0,le=5000)
    transmission:str=Field(default='',max_length=100)
    registration_country:str=Field(default='',max_length=2,pattern=r'^[A-Z]{0,2}$')
    mileage_km:int|None=Field(default=None,ge=0,le=2000000)
    modifications:str=Field(default='',max_length=2000)
    technical_notes:str=Field(default='',max_length=2000)


class CustomerReportedTechnicalIntake(Input):
    vehicle:ReportedVehicleIntake=Field(default_factory=ReportedVehicleIntake)
    control_units:list[ReportedControlUnit]=Field(default_factory=list,max_length=20)


class FileOrder(Input):
    customer_id:str|None=None
    vehicle_id:str|None=Field(default=None,max_length=100)
    catalog_variant_id:str|None=Field(default=None,max_length=100)
    control_unit_id:str|None=Field(default=None,max_length=100)
    control_unit_ids:list[str]=Field(default_factory=list,max_length=20)
    service_ids:list[str]=Field(min_length=1,max_length=20)
    vehicle:str=Field(min_length=2,max_length=200)
    ecu:str=Field(default='',max_length=120)
    notes:str=Field(default='',max_length=5000)
    answers:dict=Field(default_factory=dict,max_length=600)
    technical_intake:CustomerReportedTechnicalIntake=Field(default_factory=CustomerReportedTechnicalIntake)

    @model_validator(mode='after')
    def control_unit_needs_variant(self):
        if self.control_unit_id and self.control_unit_id not in self.control_unit_ids:
            self.control_unit_ids=[self.control_unit_id,*self.control_unit_ids]
        self.control_unit_ids=list(dict.fromkeys(self.control_unit_ids))
        if len(self.control_unit_ids)>20:
            raise ValueError('Select no more than 20 control units.')
        if self.control_unit_ids and not self.catalog_variant_id:
            raise ValueError('Select a catalogue vehicle variant before selecting a control unit.')
        return self


def combine_control_unit_fitments(control_unit_ids,unit_results):
    """A service is confirmed only when every selected control unit is confirmed."""
    if not unit_results:return {}
    service_ids=unit_results[0].keys()
    rank={'confirmed':0,'needs_review':1,'unsupported':2,'restricted':3}
    message={'needs_review':'Compatibility and lawful service availability are not fully confirmed.',
        'unsupported':'This service is not supported for the selected vehicle fitment.',
        'restricted':'This service is restricted for the selected vehicle fitment.'}
    combined={}
    for service_id in service_ids:
        rows=[result.get(service_id,{'state':'needs_review'}) for result in unit_results]
        states=[row.get('state') if row.get('state') in rank else 'needs_review' for row in rows]
        state=max(states,key=lambda value:rank.get(value,1))
        if all(value=='confirmed' for value in states):state='confirmed'
        verified=[row.get('verified_on') for row in rows if row.get('verified_on')]
        confidence=[row.get('confidence') for row in rows if row.get('confidence') is not None]
        combined[service_id]={'state':state,'verified_on':min(verified) if state=='confirmed' and verified else None,
            'confidence':min(confidence) if state=='confirmed' and confidence else None,'final_price_available':False,
            'message':message.get(state),'control_units':[{'id':unit_id,'state':row.get('state','needs_review')}
                for unit_id,row in zip(control_unit_ids,rows)]}
    return combined


async def resolve_file_order_fitments(service_ids,variant_id,control_unit_ids=None,session=None):
    """Recheck every selected control unit against the current catalogue before submission."""
    unit_ids=list(dict.fromkeys(unit_id for unit_id in (control_unit_ids or []) if isinstance(unit_id,str) and unit_id))
    if not unit_ids:
        return await resolve_compatibility_batch(service_ids,variant_id,session=session)
    rows=await db.vehicle_control_units.find({'id':{'$in':unit_ids},'variant_id':variant_id,'status':'active'},
        {'_id':0,'id':1},session=session).to_list(len(unit_ids))
    if len({row.get('id') for row in rows})!=len(unit_ids):
        fail(409,'FITMENT_REVIEW_REQUIRED','A selected control unit is no longer active for this vehicle variant.')
    unit_results=[]
    for unit_id in unit_ids:
        unit_results.append(await resolve_compatibility_batch(service_ids,variant_id,unit_id,session=session))
    return combine_control_unit_fitments(unit_ids,unit_results)

@router.get('/file-orders',response_model=list[Result])
async def orders(user=Depends(current_user)):
    rows=await scoped_rows(user,'file_orders','file.read')
    return [visible_file_order(row,user) for row in rows]

@router.get('/file-orders/page',response_model=Result)
async def orders_page(limit:int=Query(50,ge=1,le=100),cursor:str|None=Query(None,max_length=1100),user=Depends(current_user)):
    if staff(user):await require(user,'file.read')
    scope=await customer_scope(user,'file.read')
    customer_ids=await db.customers.distinct('id',scope)
    roles=set(user.get('roles',[]))
    assigned_user_id=user['id'] if 'technician' in roles and not roles & {'admin','super_admin','tuning_manager','customer_support'} else None
    query={'customer_id':{'$in':customer_ids}}
    if assigned_user_id:query['assigned_user_id']=assigned_user_id
    context=_file_order_cursor_context(customer_ids,assigned_user_id,limit,user['id'])
    after=_decode_file_order_cursor(cursor,context,user['id']) if cursor else None
    if after:query={'$and':[query,_after_file_order_cursor(after['created_at'],after['id'])]}
    rows=await db.file_orders.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    has_more=len(rows)>limit
    rows=rows[:limit]
    items=[visible_file_order(row,user) for row in rows]
    next_cursor=_encode_file_order_cursor(rows[-1],context,user['id']) if has_more and rows else None
    return {'items':items,'next_cursor':next_cursor}

def require_customer_file_order_request(user):
    if staff(user):
        fail(403,'CUSTOMER_REQUEST_REQUIRED','Customers must request file services from their portal; staff continue work inside the submitted order.')


@router.post('/file-orders',response_model=Result)
async def order_create(body:FileOrder,user=Depends(current_user)):
    require_customer_file_order_request(user)
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'file.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is inactive.')
    if c.get('file_services_enabled') is False:fail(403,'FILE_SERVICES_DISABLED','File services are disabled for this customer.')
    services=await db.file_services.find({'id':{'$in':body.service_ids},'status':'active'},{'_id':0}).to_list(20)
    if len(body.service_ids)!=len(set(body.service_ids)) or len(services)!=len(set(body.service_ids)):
        fail(422,'INVALID_SERVICE','One or more selected services are duplicated or unavailable.')
    customer_vehicle=None
    if body.vehicle_id:
        customer_vehicle=await db.vehicles.find_one({'id':body.vehicle_id,'customer_id':cid},{'_id':0})
        if not customer_vehicle:fail(404,'NOT_FOUND','Vehicle not found for this customer.')
    vehicle_fitment_matches=True
    if body.catalog_variant_id and customer_vehicle:
        vehicle_fitment_matches=await variant_matches_customer_vehicle(customer_vehicle,body.catalog_variant_id)
    control_unit_ids=body.control_unit_ids
    control_units=[]
    if control_unit_ids:
        control_unit_rows=await db.vehicle_control_units.find({'id':{'$in':control_unit_ids},
            'variant_id':body.catalog_variant_id,'status':'active'},
            {'_id':0,'id':1,'unit_type':1,'manufacturer':1,'model':1,'hardware_ids':1,'software_ids':1,
                'calibration_ids':1,'read_methods':1,'write_methods':1,'verification_state':1,'source_reference':1,'verified_on':1}).to_list(len(control_unit_ids))
        by_id={row['id']:row for row in control_unit_rows}
        if len(by_id)!=len(control_unit_ids):fail(422,'INVALID_CONTROL_UNIT','A selected control unit is not active for this vehicle variant.')
        control_units=[public_control_unit_view(by_id[unit_id]) for unit_id in control_unit_ids]
    if body.catalog_variant_id:
        if control_unit_ids:
            per_unit=[]
            for unit_id in control_unit_ids:
                per_unit.append(await resolve_compatibility_batch(body.service_ids,body.catalog_variant_id,unit_id))
            fitment_by_service=combine_control_unit_fitments(control_unit_ids,per_unit)
        else:
            fitment_by_service=await resolve_compatibility_batch(body.service_ids,body.catalog_variant_id)
        if not vehicle_fitment_matches:
            fitment_by_service={service_id:{**fitment,'state':'needs_review','verified_on':None,'confidence':None,
                'message':'The selected catalogue fitment does not match the linked customer vehicle.'}
                for service_id,fitment in fitment_by_service.items()}
    else:
        fitment_by_service={service_id:{'state':'needs_review','verified_on':None,'confidence':None,'final_price_available':False,
            'message':'A verified catalogue vehicle fitment has not been selected.'} for service_id in body.service_ids}
    answers=validate_file_answers(services,body.answers)
    items=[{'id':document()['id'],'service_id':s['id'],'name':s['name'],'token_price':s['token_price'],'schema_version':s['record_version'],
        'turnaround_target_hours':s.get('turnaround_target_hours'),
        'technician_skills':normalize_technician_skills(s.get('technician_skills',[])),
        'fields':s['fields'],'requires_file':s['requires_file'],'state':'draft','fitment':fitment_by_service[s['id']]} for s in services]
    required_technician_skills=sorted({skill for item in items for skill in item['technician_skills']})
    technician_skills_configured=all(bool(item['technician_skills']) for item in items)
    created_at=now()
    row=document(customer_id=cid,customer_name=c['business_name'],vehicle=body.vehicle,ecu=body.ecu,notes=body.notes,answers=answers,
        items=items,token_total=sum(s['token_price'] for s in services),status='draft',assigned_user_id=None,created_by=user['id'],
        technician_skills=required_technician_skills,technician_skills_configured=technician_skills_configured,
        created_at=created_at,updated_at=created_at,
        status_history=[{'id':uid(),'from_status':None,'to_status':'draft','actor_user_id':user['id'],'actor_name':user.get('name',''),
            'occurred_at':created_at,'reason':'','customer_message':'','customer_visible':True}])
    row['order_no']='FS-'+row['id'][:8].upper()
    row['vehicle_id']=body.vehicle_id
    row['catalog_variant_id']=body.catalog_variant_id
    row['control_unit_id']=control_unit_ids[0] if control_unit_ids else None
    row['control_unit_ids']=control_unit_ids
    row['control_units']=control_units
    row['technical_intake']={'vehicle':customer_vehicle_technical_snapshot(customer_vehicle),
        'customer_report':body.technical_intake.model_dump(exclude_none=True),
        'control_units':control_units,'catalog_variant_id':body.catalog_variant_id}
    row['fitment_by_service']=fitment_by_service
    await db.file_orders.insert_one(row.copy());await audit(user,'file_order.draft_created','file_order',row['id']);return row

@router.get('/file-orders/{order_id}',response_model=Result)
async def order_detail(order_id:str,user=Depends(current_user)):
    rows=await scoped_rows(user,'file_orders','file.read',{'id':order_id},1)
    if not rows:fail(404,'NOT_FOUND','Order not found.')
    row=visible_file_order(rows[0],user)
    assets=await db.file_assets.find({'order_id':order_id,'is_deleted':{'$ne':True}},{'_id':0,'storage_path':0}).sort([('created_at',1),('id',1)]).to_list(1000)
    assets=visible_file_assets(assets,rows[0],user)
    return {**row,'assets':assets}

@router.post('/file-orders/{order_id}/submit',response_model=Result)
async def submit_order(order_id:str,user=Depends(current_user)):
    order=await order_detail(order_id,user)
    c=await customer_record(user,order['customer_id'],'file.write')
    if c['status']!='active' or c.get('file_services_enabled') is False or c.get('wallet_enabled') is False:fail(403,'CUSTOMER_RESTRICTED','New file-service submission is disabled for this customer.')
    if staff(user):await require(user,'file.write')
    if any(i['requires_file'] for i in order['items']) and not has_clean_original_upload(order['assets']):
        fail(409,'CLEAN_FILE_REQUIRED','A scanned original file is required before submission.')
    async def commit(session):
        current=await db.file_orders.find_one({'id':order_id},{'_id':0},session=session)
        if current['status']=='submitted':return {'ok':True,'status':'submitted'}
        if current['status']!='draft':fail(409,'INVALID_STATE','Order is not a draft.')
        cid=current['customer_id']
        if not current.get('items'):fail(409,'INVALID_STATE','The draft no longer contains services.')
        variant_id=current.get('catalog_variant_id')
        if not variant_id:fail(409,'FITMENT_REVIEW_REQUIRED','Select a catalogue vehicle fitment before submitting this order.')
        linked_vehicle=None
        if current.get('vehicle_id'):
            linked_vehicle=await db.vehicles.find_one({'id':current['vehicle_id'],'customer_id':cid},{'_id':0},session=session)
            if not linked_vehicle:fail(409,'FITMENT_REVIEW_REQUIRED','The linked customer vehicle is no longer available.')
            if not await variant_matches_customer_vehicle(linked_vehicle,variant_id,session=session):
                fail(409,'FITMENT_REVIEW_REQUIRED','The selected catalogue fitment does not match the linked customer vehicle.')
        unit_ids=current.get('control_unit_ids') or ([current['control_unit_id']] if current.get('control_unit_id') else [])
        current_fitments=await resolve_file_order_fitments(
            [item['service_id'] for item in current['items']],variant_id,unit_ids,session=session)
        for fitment in current_fitments.values():
            if fitment.get('state')!='confirmed':
                fail(409,'FITMENT_REVIEW_REQUIRED',fitment.get('message') or 'The selected service fitment requires review.')
        submitted_at=now()
        current_items=[]
        for item in current.get('items',[]):
            saved_item={**item,'fitment':current_fitments[item['service_id']],'submitted_at':submitted_at}
            due_at=service_deadline(submitted_at,item.get('turnaround_target_hours'))
            if due_at:saved_item['sla_due_at']=due_at
            else:saved_item.pop('sla_due_at',None)
            current_items.append(saved_item)
        amount=current['token_total']
        updated=await db.wallets.update_one({'customer_id':cid,'available':{'$gte':amount}}, {'$inc':{'available':-amount,'reserved':amount,'record_version':1}},session=session)
        if not updated.matched_count:fail(409,'INSUFFICIENT_TOKENS','Insufficient available tokens.')
        await db.wallet_entries.insert_one(document(customer_id=cid,type='hold',amount_tokens=amount,reference_id=order_id,idempotency_key='reserve:'+order_id,created_by=user['id']),session=session)
        saved=await db.file_orders.update_one({'id':order_id,'status':'draft','record_version':current.get('record_version',1)},{'$set':{
            'status':'submitted','submitted_at':submitted_at,'updated_at':submitted_at,'items':current_items,'fitment_by_service':current_fitments},'$inc':{'record_version':1},
            **order_status_history_push('draft','submitted',user)},session=session)
        if not saved.matched_count:fail(409,'VERSION_CONFLICT','The order changed during submission. Reload and retry.')
        await create_file_order_status_notice(current,'draft','submitted',current.get('record_version',1)+1,session=session)
        await audit(user,'file_order.submitted','file_order',order_id,session=session)
        await event('file_order.created',cid,order_id,session)
        return {'ok':True,'status':'submitted'}
    return await transaction(commit)
