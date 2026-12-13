import re
import os
import hmac
import base64
import binascii
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter, Depends, Query, Header
from pydantic import Field, EmailStr, field_validator, model_validator
from pymongo.errors import DuplicateKeyError
import hashlib,json
from auth import current_user
from core import db, Input, Result, document, now, fail, audit, require, customer_scope, customer_record, permissions, staff,event

router=APIRouter()

class Customer(Input):
    business_name:str=Field(min_length=2,max_length=180)
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr|Literal['']=''
    phone:str=Field(default='',max_length=40)
    secondary_phone:str=Field(default='',max_length=40)
    country_code:str=Field(default='CY',pattern=r'^(?:[A-Z]{2})?$')
    city:str=Field(default='',max_length=100)
    vat_number:str=Field(default='',max_length=40)
    legal_name:str=Field(default='',max_length=250)
    address:str=Field(default='',max_length=1000)
    postal_code:str=Field(default='',max_length=30)
    region:str=Field(default='',max_length=100)
    tax_identification:str=Field(default='',max_length=120)
    billing_address:str=Field(default='',max_length=1000)
    shipping_address:str=Field(default='',max_length=1000)
    website:str=Field(default='',max_length=250)
    internal_reference:str=Field(default='',max_length=120)
    internal_description:str=Field(default='',max_length=5000)
    customer_type:Literal['business','individual','unclassified']='business'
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
    @field_validator('email',mode='before')
    @classmethod
    def strip_contact_email(cls,v):return v.strip() if isinstance(v,str) else v
    @field_validator('email',mode='after')
    @classmethod
    def normalize_email(cls,v):return str(v).lower()
    @model_validator(mode='after')
    def vat_country_required(self):
        if self.vat_number and not self.country_code:
            raise ValueError('A country is required when entering a VAT number.')
        return self

def normalized_customer(data):
    vat=re.sub(r'[\s.\-/]','',data['vat_number']).upper();country=data['country_code']
    prefix='EL' if country=='GR' else country
    if vat:
        if country=='GR' and vat.startswith('GR'):vat='EL'+vat[2:]
        elif country=='GB' and vat.startswith('XI'):pass
        elif not vat.startswith(prefix):vat=prefix+vat
    data['vat_number']=vat
    data['phone_normalized']=re.sub(r'\D','',data.get('phone',''))
    data['secondary_phone_normalized']=re.sub(r'\D','',data.get('secondary_phone',''))
    return data

def _crm_filters(status,owner_org_id,country_code,assigned_technician_id,customer_type):
    filters={}
    if status:filters['status']=status
    if owner_org_id:filters['owner_org_id']=owner_org_id
    if country_code:filters['country_code']=country_code.upper()
    if assigned_technician_id:filters['assigned_technician_id']=assigned_technician_id
    if customer_type:filters['customer_type']=customer_type
    return filters

async def _license_expiry_customer_ids(window,user):
    await require(user,'licenses.read')
    scope=await customer_scope(user,'licenses.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})
    if not customer_ids:return []
    current=datetime.now(timezone.utc).isoformat()
    if window=='expired_today':
        try:zone=ZoneInfo(user.get('timezone') or 'Europe/Nicosia')
        except (ZoneInfoNotFoundError,ValueError):zone=ZoneInfo('UTC')
        today=datetime.now(zone).date()
        start=datetime.combine(today,datetime.min.time(),zone).astimezone(timezone.utc).isoformat()
        end=datetime.combine(today+timedelta(days=1),datetime.min.time(),zone).astimezone(timezone.utc).isoformat()
        date_filter={'status':{'$in':['active','expired']},'ends_at':{'$gte':start,'$lt':end,'$lte':current}}
    else:
        deadline=(datetime.now(timezone.utc)+timedelta(days=int(window))).isoformat()
        date_filter={'status':'active','starts_at':{'$lte':current},'ends_at':{'$gt':current,'$lte':deadline}}
    matching=set()
    for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}}),('subscriptions',{'migrated_to':{'$exists':False}})):
        matching.update(await db[collection].distinct('customer_id',{'customer_id':{'$in':customer_ids},**date_filter,**extra}))
    return list(matching)

def _prefix_query(query,prefix):
    return {f'{prefix}.{key}':value for key,value in query.items()}

def _customer_search_conditions(search):
    q=search.strip()[:100]
    if not q:return []
    regex={'$regex':re.escape(q),'$options':'i'}
    conditions=[{key:regex} for key in ('business_name','legal_name','name','email','vat_number','city','country_code')]
    digits=re.sub(r'\D','',q)
    if len(digits)>=4:
        conditions.extend([
            {'phone_normalized':{'$regex':re.escape(digits)}},
            {'secondary_phone_normalized':{'$regex':re.escape(digits)}},
            {'phone':{'$regex':r'\D*'.join(re.escape(digit) for digit in digits),'$options':'i'}},
            {'secondary_phone':{'$regex':r'\D*'.join(re.escape(digit) for digit in digits),'$options':'i'}},
        ])
    return conditions

def _customer_cursor_context(search,filters,limit,user):
    return hashlib.sha256(json.dumps({'user_id':user['id'],'search':search.casefold(),'filters':filters,'limit':limit},sort_keys=True,separators=(',',':')).encode()).hexdigest()

def _customer_cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(),b'rteq-crm-cursor-v1',hashlib.sha256).digest()

def _encode_customer_cursor(row,context,user):
    payload=json.dumps({'v':1,'user_id':user['id'],'context':context,'created_at':row['created_at'],'id':row['id']},sort_keys=True,separators=(',',':')).encode()
    signature=hmac.new(_customer_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip('=')+'.'+signature.decode()

def _decode_customer_cursor(token,context,user):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,1000}\.[a-f0-9]{64}',token or ''):
        fail(400,'INVALID_CURSOR','This search cursor is invalid. Restart the search.')
    encoded,signature=token.split('.',1)
    try:
        payload=base64.urlsafe_b64decode(encoded+'='*((4-len(encoded)%4)%4))
        expected=hmac.new(_customer_cursor_key(),payload,hashlib.sha256).hexdigest()
        data=json.loads(payload)
    except (ValueError,TypeError,binascii.Error,json.JSONDecodeError):
        fail(400,'INVALID_CURSOR','This search cursor is invalid. Restart the search.')
    if not hmac.compare_digest(signature,expected) or data.get('v')!=1 or data.get('user_id')!=user['id'] or data.get('context')!=context or not isinstance(data.get('created_at'),str) or not isinstance(data.get('id'),str):
        fail(400,'INVALID_CURSOR','This search cursor does not match the current search. Restart the search.')
    return {'created_at':data['created_at'],'id':data['id']}

def _after_customer_cursor(created_at,id,prefix=''):
    created_key=f'{prefix}created_at';id_key=f'{prefix}id'
    return {'$or':[{created_key:{'$lt':created_at}},{created_key:created_at,id_key:{'$lt':id}}]}

async def _related_customer_matches(collection,permission,fields,search,filters,user,limit=100,row_scope=None,after=None,customer_ids_filter=None):
    if permission not in permissions(user):return []
    q=search.strip()[:100]
    if not q:return []
    regex={'$regex':re.escape(q),'$options':'i'}
    conditions=[{field:regex} for field in fields]
    digits=re.sub(r'\D','',q)
    if 'teamviewer_id' in fields and len(digits)>=6:
        normalized={'$regex':r'\D*'.join(re.escape(digit) for digit in digits),'$options':'i'}
        conditions.extend([{'teamviewer_id':normalized},{'remote_endpoints.teamviewer_id':normalized}])
    match={'$or':conditions}
    if row_scope:match={'$and':[match,row_scope]}
    scope=await customer_scope(user,permission)
    parent_match=[_prefix_query(scope,'crm_customer'),{'crm_customer.onboarding_state':{'$ne':'pending'}}]
    if filters:parent_match.append(_prefix_query(filters,'crm_customer'))
    if customer_ids_filter is not None:parent_match.append({'crm_customer.id':{'$in':customer_ids_filter}})
    if after:parent_match.append(_after_customer_cursor(after['created_at'],after['id'],'crm_customer.'))
    pipeline=[
        {'$match':match},
        {'$lookup':{'from':'customers','localField':'customer_id','foreignField':'id','as':'crm_customer'}},
        {'$unwind':'$crm_customer'},
        {'$match':{'$and':parent_match}},
        {'$sort':{'crm_customer.created_at':-1,'crm_customer.id':-1,'created_at':-1,'id':-1}},
        {'$group':{'_id':'$customer_id','entity_id':{'$first':'$id'},'created_at':{'$first':'$crm_customer.created_at'}}},
        {'$sort':{'created_at':-1,'_id':-1}},
        {'$limit':limit},
    ]
    return [{'customer_id':row['_id'],'entity_id':row.get('entity_id')} for row in await db[collection].aggregate(pipeline).to_list(length=limit)]

async def _crm_summary_by_customer(customer_ids,user):
    summary={cid:{} for cid in customer_ids}
    if not customer_ids:return summary
    if 'licenses.read' in permissions(user):
        scope=await customer_scope(user,'licenses.read')
        allowed_ids=await db.customers.distinct('id',{'$and':[scope,{'id':{'$in':customer_ids}},{'onboarding_state':{'$ne':'pending'}}]})
        if allowed_ids:
            for cid in allowed_ids:summary[cid]['active_licenses']=0
            for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}})):
                query={'customer_id':{'$in':allowed_ids},'status':'active','starts_at':{'$lte':now()},'ends_at':{'$gt':now()},**extra}
                counts=await db[collection].aggregate([{'$match':query},{'$group':{'_id':'$customer_id','count':{'$sum':1}}}]).to_list(length=len(allowed_ids))
                for row in counts:summary[row['_id']]['active_licenses']+=row['count']
    if 'support.read' in permissions(user):
        scope=await customer_scope(user,'support.read')
        allowed_ids=await db.customers.distinct('id',{'$and':[scope,{'id':{'$in':customer_ids}},{'onboarding_state':{'$ne':'pending'}}]})
        if allowed_ids:
            for cid in allowed_ids:summary[cid]['open_tickets']=0
            query={'customer_id':{'$in':allowed_ids},'status':{'$nin':['resolved','closed']}}
            if 'technician' in user.get('roles',[]) and not set(user.get('roles',[]))&{'admin','super_admin'}:query['assigned_user_id']=user['id']
            counts=await db.tickets.aggregate([{'$match':query},{'$group':{'_id':'$customer_id','count':{'$sum':1}}}]).to_list(length=len(allowed_ids))
            for row in counts:summary[row['_id']]['open_tickets']=row['count']
    return summary

@router.get('/crm/search-options',response_model=Result)
async def customer_search_options(user=Depends(current_user)):
    scope=await customer_scope(user)
    visible={'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]}
    owner_ids=await db.customers.distinct('owner_org_id',{**visible,'owner_org_id':{'$type':'string'}})
    orgs=await db.organizations.find({'id':{'$in':owner_ids}},{'_id':0,'id':1,'name':1}).to_list(200) if owner_ids else []
    org_names={row['id']:row.get('name') or row['id'] for row in orgs}
    owners=[{'id':org_id,'name':org_names.get(org_id,'RTEQ' if org_id=='rteq' else org_id)} for org_id in sorted(owner_ids)]
    technician_ids=await db.customers.distinct('assigned_technician_id',{**visible,'assigned_technician_id':{'$type':'string','$ne':''}})
    tech_rows=await db.users.find({'id':{'$in':technician_ids}},{'_id':0,'id':1,'name':1}).sort('name',1).to_list(200) if technician_ids else []
    countries=await db.customers.distinct('country_code',{**visible,'country_code':{'$type':'string'}})
    return {'owners':owners,'technicians':tech_rows,'countries':sorted(country for country in countries if country)}

@router.get('/customers',response_model=list[Result])
async def customers(
    search:str=Query(default='',max_length=100),
    limit:int=Query(100,ge=1,le=200),
    include_summary:bool=Query(default=False),
    status:Literal['lead','prospect','active','inactive','suspended','blocked','archived']|None=None,
    owner_org_id:str|None=Query(default=None,max_length=120),
    country_code:str|None=Query(default=None,min_length=2,max_length=2,pattern=r'^[A-Za-z]{2}$'),
    assigned_technician_id:str|None=Query(default=None,max_length=120),
    customer_type:Literal['business','individual','unclassified']|None=None,
    license_expiry_days:Literal['7','30','60','90','expired_today']|None=None,
    user=Depends(current_user),
):
    page=await _customer_search_page(search,limit,include_summary,status,owner_org_id,country_code,assigned_technician_id,customer_type,license_expiry_days,None,user)
    return page['items']

@router.get('/crm/customers',response_model=Result)
async def crm_customer_search(
    search:str=Query(default='',max_length=100),
    limit:int=Query(50,ge=1,le=100),
    cursor:str|None=Query(default=None,max_length=1100),
    include_summary:bool=Query(default=True),
    status:Literal['lead','prospect','active','inactive','suspended','blocked','archived']|None=None,
    owner_org_id:str|None=Query(default=None,max_length=120),
    country_code:str|None=Query(default=None,min_length=2,max_length=2,pattern=r'^[A-Za-z]{2}$'),
    assigned_technician_id:str|None=Query(default=None,max_length=120),
    customer_type:Literal['business','individual','unclassified']|None=None,
    license_expiry_days:Literal['7','30','60','90','expired_today']|None=None,
    user=Depends(current_user),
):
    return await _customer_search_page(search,limit,include_summary,status,owner_org_id,country_code,assigned_technician_id,customer_type,license_expiry_days,cursor,user)

async def _customer_search_page(search,limit,include_summary,status,owner_org_id,country_code,assigned_technician_id,customer_type,license_expiry_days,cursor,user):
    scope=await customer_scope(user)
    filters=_crm_filters(status,owner_org_id,country_code,assigned_technician_id,customer_type)
    expiry_customer_ids=await _license_expiry_customer_ids(license_expiry_days,user) if license_expiry_days else None
    q=search.strip()[:100]
    context_filters={**filters,'license_expiry_days':license_expiry_days} if license_expiry_days else filters
    context=_customer_cursor_context(q,context_filters,limit,user)
    after=_decode_customer_cursor(cursor,context,user) if cursor else None
    base_parts=[scope,{'onboarding_state':{'$ne':'pending'}},filters]
    if expiry_customer_ids is not None:base_parts.append({'id':{'$in':expiry_customer_ids}})
    if after:base_parts.append(_after_customer_cursor(after['created_at'],after['id']))
    base={'$and':base_parts}
    matched_by={}
    matched_targets={}
    if not q:
        rows=await db.customers.find(base,{'_id':0}).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    else:
        candidates=set()
        direct=await db.customers.find({'$and':[base,{'$or':_customer_search_conditions(q)}]},{'_id':0,'id':1}).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
        for row in direct:candidates.add(row['id'])
        if len(q)>=3:
            related=[
                ('customer_tools','tools.read',['serial_number'],'tool_serial',None),
                ('devices','tools.read',['serial_number','device_identifier'],'device_serial',None),
                ('customer_tools','remote.read',['remote_endpoints.device_identifier'],'device_serial',None),
                ('devices','remote.read',['teamviewer_id'],'remote_id',None),
                ('customer_tools','remote.read',['teamviewer_id','remote_endpoints.teamviewer_id'],'remote_id',None),
                ('invoices','finance.read',['invoice_no','invoice_number','number'],'invoice_number',None),
                ('tickets','support.read',['ticket_no','ticket_number','number'],'ticket_number',
                    {'assigned_user_id':user['id']} if 'technician' in user.get('roles',[]) and not set(user.get('roles',[]))&{'admin','super_admin'} else None),
            ]
            for collection,permission,fields,kind,row_scope in related:
                matches=await _related_customer_matches(collection,permission,fields,q,filters,user,limit+1,row_scope,after,expiry_customer_ids)
                for match in matches:
                    cid=match['customer_id']
                    candidates.add(cid)
                    matched_by.setdefault(cid,set()).add(kind)
                    matched_targets.setdefault(cid,[]).append({'kind':kind,'id':match['entity_id']})
        if not candidates:return {'items':[],'next_cursor':None}
        query={'$and':[base,{'id':{'$in':list(candidates)}}]}
        rows=await db.customers.find(query,{'_id':0}).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    has_more=len(rows)>limit
    rows=rows[:limit]
    from customer360_policy import customer_view
    summaries=await _crm_summary_by_customer([row['id'] for row in rows],user) if include_summary else {}
    result=[]
    for row in rows:
        view=customer_view(row,user)
        if include_summary and staff(user) and 'assigned_technician_id' in row:view['assigned_technician_id']=row.get('assigned_technician_id')
        if summaries.get(row['id']):view['crm_summary']=summaries[row['id']]
        if q and matched_by.get(row['id']):
            view['matched_by']=sorted(matched_by[row['id']])
            ticket_targets=[target for target in matched_targets.get(row['id'],[]) if target['kind']=='ticket_number']
            if ticket_targets:view['matched_targets']=ticket_targets
        result.append(view)
    next_cursor=_encode_customer_cursor(rows[-1],context,user) if has_more and rows else None
    return {'items':result,'next_cursor':next_cursor}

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
        if key in ('tickets','files') and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:query['assigned_user_id']=user['id']
        counts[key]=await db[collection].count_documents(query)
    from customer360_policy import customer_view,allowed
    domain={'vehicles':'tools.read','tools':'tools.read','entitlements':'licenses.read','tickets':'support.read','files':'file.read'}
    counts={k:v for k,v in counts.items() if await allowed(user,customer_id,domain[k])}
    return {**customer_view(row,user),'counts':counts}

@router.put('/customers/{customer_id}',response_model=Result)
async def update_customer(customer_id:str,body:Customer,user=Depends(current_user)):
    await require(user,'customer.write');old=await customer_record(user,customer_id)
    if body.status!=old['status']:await require(user,'customer.settings.write')
    if body.customer_type!=old.get('customer_type','business'):
        fail(409,'ACCOUNT_TYPE_WORKFLOW_REQUIRED','Use the audited business account conversion workflow.')
    data=normalized_customer(body.model_dump(exclude={'creation_method','vies_lookup_id','vies_fallback_acknowledged'}));reason=data.pop('reason')
    for key in ('region','tax_identification','billing_address','shipping_address','website','internal_reference','internal_description'):
        if key not in body.model_fields_set:data.pop(key,None)
    if 'secondary_phone' not in body.model_fields_set:
        data.pop('secondary_phone',None);data.pop('secondary_phone_normalized',None)
    if body.vies_lookup_id:
        from vies import evidence_for_save
        data['vat_validation']=await evidence_for_save(user,body.vies_lookup_id,data['country_code'],data['vat_number'],body.creation_method)
    elif old.get('country_code')!=data['country_code'] or old.get('vat_number','')!=data['vat_number']:
        data['vat_validation']={'state':'unverified','source':'manual','previous_verification_superseded':True}
    if old['status']!=body.status and body.status in ('suspended','blocked') and not reason:
        fail(422,'REASON_REQUIRED','A reason is required to suspend a customer.')
    vat_changed=(old.get('vat_number','')!=data.get('vat_number','') or old.get('country_code')!=data.get('country_code'))
    if vat_changed and old.get('customer_type')=='business' and old.get('business_approval_state')=='approved':
        data['business_approval_state']='pending'
    await db.customers.update_one({'id':customer_id},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if data.get('business_approval_state')=='pending':
        await db.users.update_many({'customer_ids':customer_id,'account_type':'business'},
                                   {'$set':{'business_approval_state':'pending'}})
    if old['status']!=body.status:
        await db.customer_status_history.insert_one(document(customer_id=customer_id,old_status=old['status'],new_status=body.status,reason=reason,actor_id=user['id']))
    await audit(user,'customer.updated','customer',customer_id,before={'status':old['status']},after={'status':body.status,'reason':reason})
    await event('customer.updated',customer_id,customer_id)
    return await customer_detail(customer_id,user)

class BusinessAccountDecision(Input):
    action: Literal['convert', 'approve', 'reject', 'individual']
    reason: str = Field(min_length=8, max_length=1000)
    business_name: str = Field(default='', max_length=180)
    country_code: str = Field(default='', max_length=2)
    vat_number: str = Field(default='', max_length=40)

@router.post('/customers/{customer_id}/business-approval', response_model=Result)
async def business_approval(customer_id: str, body: BusinessAccountDecision, user=Depends(current_user)):
    """Staff-only, reasoned business conversion and approval; no client-side role toggles."""
    await require(user, 'customer.settings.write')
    if not staff(user):
        fail(403, 'STAFF_ONLY', 'Business account approval is restricted to authorized staff.')
    row = await customer_record(user, customer_id)
    if row.get('onboarding_state') not in (None, 'ready'):
        fail(409, 'ONBOARDING_PENDING', 'Customer onboarding is not complete.')
    if (row.get('business_application') or {}).get('state') == 'pending':
        fail(409, 'APPLICATION_PENDING', 'Review the pending business application in Customers first.')
    new_type = row.get('customer_type', 'individual')
    new_state = row.get('business_approval_state','not_required')
    details = {}
    if body.action == 'convert':
        if new_type == 'business':
            fail(409, 'ALREADY_BUSINESS', 'This customer is already a business.')
        if len(body.business_name.strip()) < 2 or not body.vat_number:
            fail(422, 'BUSINESS_DETAILS_REQUIRED', 'Company name and VAT number are required.')
        from vies import normalize_vat, check_provider
        country, vat = normalize_vat(body.country_code, body.vat_number)
        import os
        evidence = await check_provider(country, vat) if os.environ.get('VIES_API_URL') else {'state':'unavailable'}
        details = {'business_name':body.business_name.strip(), 'country_code':body.country_code.upper(),
                   'vat_number':country+vat, 'vat_validation':{'state':evidence['state'],'source':'EC_VIES',
                       'checked_at':now(),'request_identifier':evidence.get('request_identifier','')}}
        new_type, new_state = 'business', 'pending'
    elif body.action == 'approve':
        if new_type != 'business':
            fail(409, 'BUSINESS_REQUIRED', 'Only business accounts can be approved.')
        if row.get('vat_validation',{}).get('state') != 'valid':
            fail(409, 'VIES_REQUIRED', 'Valid VIES evidence is required before approval.')
        from vies import normalize_vat, check_provider
        import os
        country, vat = normalize_vat(row.get('country_code',''), row.get('vat_number',''))
        rechecked = await check_provider(country, vat) if os.environ.get('VIES_API_URL') else {'state':'unavailable'}
        if rechecked['state'] != 'valid':
            fail(409, 'VIES_REQUIRED', 'Live VIES verification must succeed before approving business access.')
        details['vat_validation']={'state':'valid','source':'EC_VIES','checked_at':now(),
                                   'request_identifier':rechecked.get('request_identifier','')}
        if row.get('status') != 'active':
            fail(409, 'ACCOUNT_INACTIVE', 'The customer account must be active.')
        linked = await db.users.find({'customer_ids':customer_id},
                                     {'_id':0,'email_verified':1}).to_list(100)
        if not linked or not any(v.get('email_verified') for v in linked):
            fail(409, 'EMAIL_VERIFICATION_REQUIRED', 'A linked account must verify its email before approval.')
        new_state = 'approved'
    elif body.action == 'reject':
        if new_type != 'business':
            fail(409, 'BUSINESS_REQUIRED', 'Only business accounts can be rejected.')
        new_state = 'rejected'
    elif body.action == 'individual':
        if new_type != 'business':
            fail(409, 'BUSINESS_REQUIRED', 'The account is already individual.')
        new_type, new_state = 'individual', 'not_required'
        details = {'vat_validation':{'state':'not_required'},'vat_number':''}
    if new_type == row.get('customer_type') and new_state == row.get('business_approval_state'):
        fail(409, 'NO_ACCOUNT_CHANGE', 'The requested account state is already set.')
    changed = await db.customers.update_one(
        {'id':customer_id,'record_version':row.get('record_version',1)},
        {'$set':{**details,'customer_type':new_type,'business_approval_state':new_state,
                 'business_approval_actor_id':user['id'],'business_approval_at':now(),'updated_at':now()},
         '$inc':{'record_version':1}})
    if changed.matched_count != 1:
        fail(409, 'STALE_CUSTOMER', 'Customer details changed. Refresh before making this decision.')
    await db.users.update_many({'customer_ids':customer_id},
                               {'$set':{'account_type':new_type,'business_approval_state':new_state}})
    await audit(user,'customer.business_account_decision','customer',customer_id,
                before={'customer_type':row.get('customer_type'),'state':row.get('business_approval_state')},
                after={'customer_type':new_type,'state':new_state,'action':body.action,'reason':body.reason})
    await event('customer.updated',customer_id,customer_id)
    return {'customer_id':customer_id,'account_type':new_type,'business_approval_state':new_state}

@router.get('/customers/{customer_id}/records/{kind}',response_model=list[Result])
async def records(customer_id:str,kind:str,user=Depends(current_user)):
    from customer360_records import list_records
    if kind=='devices':
        from customer360 import endpoints
        return await endpoints(customer_id,user)
    if kind=='documents':
        from customer360_documents import list_documents
        return await list_documents(customer_id,user)
    return await list_records(customer_id,'support-licenses' if kind=='entitlements' else kind,0,200,user)

@router.post('/customers/{customer_id}/records/{kind}',response_model=Result)
async def create_record(customer_id:str,kind:str,body:dict,user=Depends(current_user)):
    from customer360_records import save_record
    if kind=='devices':fail(410,'TOOL_ENDPOINT_REQUIRED','Manage remote access inside the purchased tool.')
    if kind=='entitlements' and body.pop('type','support') not in ('support','Support'):fail(410,'CUSTOMER360_REQUIRED','Register update licenses in the dedicated Customer 360 section.')
    return await save_record(customer_id,'support-licenses' if kind=='entitlements' else kind,body,user)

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

async def entitlement(customer_id,tool_id=None,remote=False,category='technical'):
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},{'_id':0,'id':1})
    if not customer:return False
    c=await db.customers.find_one({'id':customer_id},{'_id':0,'support_enabled':1})
    if c and c.get('support_enabled') is False:return False
    query={'customer_id':customer_id,'status':'active','type':{'$in':['support','Support']},'issuer':{'$ne':'manufacturer'},'starts_at':{'$lte':now()},'ends_at':{'$gt':now()}}
    query['migrated_to']={'$exists':False}
    if remote:query['remote_eligible']=True
    query['$and']=[{'$or':[{'categories':{'$exists':False}},{'categories':category}]}]
    if tool_id:query['$or']=[{'tool_id':None},{'tool_id':tool_id}]
    else:query['tool_id']=None
    return bool(await db.entitlements.find_one(query,{'_id':0,'id':1}))
