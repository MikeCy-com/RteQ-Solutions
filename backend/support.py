import re,logging
from datetime import date,datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter,Depends,Header,Response
from pydantic import Field,field_validator,model_validator
from core import db,Input,Result,document,now,fail,audit,event,require,customer_record,customer_scope,scoped_rows,staff,rate_limit
from auth import current_user
from assistant_policy import learn_from_reply
from customer_assistance import classify
from crm import entitlement
from device_coverage import technical_query, UNAVAILABLE
from pymongo.errors import DuplicateKeyError,PyMongoError
from core import digest
from tuning_skills import normalize_technician_skills,technician_is_qualified
from support_routing import ticket_is_claimable,select_routing_policy,choose_qualified_technician
from support_sla import snapshot_for_policy,deadlines_for_snapshot,business_minutes_between,add_business_minutes,sla_projection,sla_report,DAY_KEYS
from customer360_notifications import create_support_ticket_reply_notice,create_staff_support_reply_notice

from portal_devices import router as portal_devices_router

router=APIRouter()
router.include_router(portal_devices_router)

_STAFF_TICKET_FIELDS={'assigned_user_id','required_technician_skills','technician_skills_configured','assignment_reason',
    'routing_policy_id','routing_context','routing_state','suggested_topic'}

def ticket_view(row,user):
    row.pop('_skill_claimable',None)
    row.pop('registration_serial_encrypted',None)
    row['sla']=sla_projection(row)
    for field in ('sla_snapshot','sla_first_response_due_at','sla_resolution_due_at','sla_first_response_at',
            'sla_resolved_at','sla_resolution_paused_at','sla_resolution_pause_minutes_total'):
        row.pop(field,None)
    if not staff(user):
        for field in _STAFF_TICKET_FIELDS:row.pop(field,None)
        for field in ('ai_request_key','ai_request_hash','ai_run_id','source'):row.pop(field,None)
    return row

class Ticket(Input):
    customer_id:str|None=None
    subject:str=Field(min_length=3,max_length=200)
    description:str=Field(min_length=5,max_length=5000)
    category:Literal['technical','sales']='technical'
    priority:Literal['normal','high','urgent']='normal'
    tool_id:str|None=None
    vehicle_id:str|None=None

class Message(Input):
    body:str=Field(min_length=1,max_length=5000)
    internal:bool=False

class TicketChange(Input):
    status:Literal['open','working','waiting','resolved','closed']
    priority:Literal['normal','high','urgent']='normal'

class SupportRoutingPolicy(Input):
    name:str=Field(min_length=2,max_length=120)
    category:Literal['technical','sales']
    vehicle_make_id:str|None=Field(default=None,max_length=100)
    product_id:str|None=Field(default=None,max_length=100)
    required_technician_skills:list[str]=Field(min_length=1,max_length=30)
    enabled:bool=True
    record_version:int|None=Field(default=None,ge=1)

    @field_validator('required_technician_skills')
    @classmethod
    def normalized_skills(cls,value):
        try:return normalize_technician_skills(value)
        except ValueError as exc:raise ValueError(str(exc)) from exc

    @model_validator(mode='after')
    def require_skills(self):
        if not self.required_technician_skills:raise ValueError('Select at least one technician skill.')
        return self

class SupportSLABusinessWindow(Input):
    start:str
    end:str

    @field_validator('start','end')
    @classmethod
    def valid_local_time(cls,value):
        try:parsed=time.fromisoformat(value)
        except (TypeError,ValueError):raise ValueError('Business hours must use HH:MM.')
        if parsed.second or parsed.microsecond or parsed.tzinfo:raise ValueError('Business hours must use local HH:MM values.')
        return parsed.strftime('%H:%M')

    @model_validator(mode='after')
    def increasing_window(self):
        if time.fromisoformat(self.start)>=time.fromisoformat(self.end):
            raise ValueError('The business-hours end time must be after its start time.')
        return self

class SupportSLATarget(Input):
    first_response_minutes:int=Field(gt=0,le=10080)
    resolution_minutes:int=Field(gt=0,le=43200)

    @model_validator(mode='after')
    def resolution_is_not_faster_than_first_reply(self):
        if self.resolution_minutes<self.first_response_minutes:
            raise ValueError('The resolution target must be at least as long as the first-response target.')
        return self

class SupportSLAPolicy(Input):
    enabled:bool=False
    timezone:str=Field(min_length=1,max_length=100)
    business_hours:dict[str,SupportSLABusinessWindow]=Field(default_factory=dict)
    holidays:list[str]=Field(default_factory=list,max_length=200)
    targets:dict[str,dict[str,SupportSLATarget]]=Field(default_factory=dict)
    pause_resolution_when_waiting:bool=True
    record_version:int=Field(ge=0)

    @field_validator('timezone')
    @classmethod
    def valid_timezone(cls,value):
        try:ZoneInfo(value)
        except (ZoneInfoNotFoundError,ValueError):raise ValueError('Select a valid IANA timezone.')
        return value

    @field_validator('holidays')
    @classmethod
    def valid_holidays(cls,values):
        normalized=[]
        for value in values:
            if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
                raise ValueError('Holiday dates must use YYYY-MM-DD.')
            try:normalized.append(date.fromisoformat(value).isoformat())
            except (TypeError,ValueError):raise ValueError('Holiday dates must use YYYY-MM-DD.')
        if len(set(normalized))!=len(normalized):raise ValueError('Holiday dates must be unique.')
        return sorted(normalized)

    @model_validator(mode='after')
    def enabled_policy_is_complete(self):
        if set(self.business_hours)-set(DAY_KEYS):raise ValueError('Business-hour day keys are invalid.')
        if set(self.targets)-{'technical','sales'}:raise ValueError('Support target categories are invalid.')
        for category,priorities in self.targets.items():
            if set(priorities)-{'normal','high','urgent'}:raise ValueError('Support target priorities are invalid.')
        if self.enabled:
            if not self.business_hours:raise ValueError('Configure business hours before enabling the SLA policy.')
            for category in ('technical','sales'):
                if set(self.targets.get(category,{}))!={'normal','high','urgent'}:
                    raise ValueError('Configure response and resolution targets for every category and priority.')
        return self

class TechnicianSkillsUpdate(Input):
    revision:int=Field(ge=1)
    skills:list[str]=Field(default_factory=list,max_length=30)
    reason:str=Field(min_length=3,max_length=1000)

    @field_validator('skills')
    @classmethod
    def normalized_skills(cls,value):
        try:return normalize_technician_skills(value)
        except ValueError as exc:raise ValueError(str(exc)) from exc

async def get_ticket(user,ticket_id):
    rows=await scoped_rows(user,'tickets','support.read',{'id':ticket_id},1)
    if not rows and 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}):
        candidate=await db.tickets.find_one({'id':ticket_id,'assigned_user_id':None,'status':{'$in':['open','working','waiting']}},{'_id':0})
        profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
        if candidate and ticket_is_claimable(candidate,profile):
            candidate['_skill_claimable']=True
            return candidate
    if not rows:fail(404,'NOT_FOUND','Request not found.')
    return rows[0]

@router.get('/support/tickets',response_model=list[Result])
async def tickets(user=Depends(current_user)):
    rows=await scoped_rows(user,'tickets','support.read')
    if rows:
        # Recheck the live customer scope in one batch before returning any names.
        ids=list({row['customer_id'] for row in rows})
        scope=await customer_scope(user,'support.read')
        query={'id':{'$in':ids},'onboarding_state':{'$ne':'pending'}}
        if not staff(user):
            query['portal_enabled']={'$ne':False}
        customers=await db.customers.find({'$and':[scope,query]},
            {'_id':0,'id':1,'business_name':1,'name':1}).to_list(len(ids))
        names={c['id']:c.get('business_name') or c.get('name') or c['id'] for c in customers}
        rows=[row for row in rows if row['customer_id'] in names]
        for row in rows:
            row['customer_name']=names[row['customer_id']]
            ticket_view(row,user)
    if 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}):
        profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
        candidates=await db.tickets.find({'assigned_user_id':None,'status':{'$in':['open','working','waiting']},
            'technician_skills_configured':True},{'_id':0}).sort('created_at',-1).limit(200).to_list(200)
        for candidate in candidates:
            if not ticket_is_claimable(candidate,profile):continue
            for field in ('customer_id','created_by','ai_request_key','ai_run_id','source'):
                candidate.pop(field,None)
            candidate['customer_name']='Unassigned support request'
            candidate['_skill_claimable']=True
            rows.append(ticket_view(candidate,user))
    if staff(user) and not await db.ai_settings.find_one({'id':'gateway','ticket_classification':False},{'_id':1}):
        for ticket in rows:
            ticket['suggested_topic']=classify(ticket.get('subject',''),ticket.get('description',''))
    return rows

async def _support_technician_rows():
    rows=await db.users.find({'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'job_title':1,'technician_skills':1,'technician_skills_revision':1}).sort('name',1).limit(200).to_list(200)
    ids=[row['id'] for row in rows]
    workload={}
    if ids:
        counts=await db.tickets.aggregate([
            {'$match':{'assigned_user_id':{'$in':ids},'status':{'$nin':['resolved','closed']}}},
            {'$group':{'_id':'$assigned_user_id','count':{'$sum':1}}}
        ]).to_list(200)
        workload={row['_id']:row['count'] for row in counts}
    for row in rows:
        try:row['technician_skills']=normalize_technician_skills(row.get('technician_skills',[]))
        except (TypeError,ValueError):row['technician_skills']=[]
        row['workload_count']=workload.get(row['id'],0)
    return rows

def _routing_rule_key(category,vehicle_make_id,product_id):
    return digest('|'.join((category,vehicle_make_id or '',product_id or '')))

async def _validate_routing_refs(body):
    if body.vehicle_make_id and not await db.vehicle_makes.find_one({'id':body.vehicle_make_id,'status':'active'},{'_id':0,'id':1}):
        fail(422,'INVALID_VEHICLE_MAKE','Select an active vehicle make from the catalogue.')
    if body.product_id and not await db.products.find_one({'id':body.product_id,'status':{'$nin':['archived','discontinued']}},{'_id':0,'id':1}):
        fail(422,'INVALID_PRODUCT','Select an active product from the catalogue.')

@router.get('/support/technicians',response_model=Result)
async def support_technicians(user=Depends(current_user)):
    await require(user,'support.assign')
    rows=await _support_technician_rows()
    return {'technicians':rows,'skill_options':sorted({skill for row in rows for skill in row['technician_skills']})}

@router.put('/support/technicians/{technician_user_id}/skills',response_model=Result)
async def update_support_technician_skills(technician_user_id:str,body:TechnicianSkillsUpdate,user=Depends(current_user)):
    await require(user,'support.assign')
    target=await db.users.find_one({'id':technician_user_id,'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'technician_skills':1,'technician_skills_revision':1})
    if not target:fail(404,'TECHNICIAN_NOT_FOUND','Active technician not found.')
    revision=target.get('technician_skills_revision',1)
    if body.revision!=revision:fail(409,'VERSION_CONFLICT','This technician profile changed. Reload before editing it.')
    filter={'id':technician_user_id}
    filter['technician_skills_revision']=revision if 'technician_skills_revision' in target else {'$exists':False}
    next_revision=revision+1
    result=await db.users.update_one(filter,{'$set':{'technician_skills':body.skills,
        'technician_skills_revision':next_revision,'technician_skills_updated_at':now()}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','This technician profile changed. Reload before editing it.')
    await audit(user,'technician.skills_updated','user',technician_user_id,
        before={'technician_skills':target.get('technician_skills',[]),'revision':revision},
        after={'technician_skills':body.skills,'revision':next_revision,'reason':body.reason})
    return {'ok':True,'id':technician_user_id,'technician_skills':body.skills,'technician_skills_revision':next_revision}

@router.get('/support/routing',response_model=Result)
async def support_routing_data(user=Depends(current_user)):
    await require(user,'support.assign')
    policies=await db.support_routing_policies.find({},{'_id':0}).sort([('category',1),('name',1)]).limit(500).to_list(500)
    makes=await db.vehicle_makes.find({'status':'active'},{'_id':0,'id':1,'name':1}).sort('name',1).limit(500).to_list(500)
    products=await db.products.find({'status':{'$nin':['archived','discontinued']}},
        {'_id':0,'id':1,'title':1,'brand':1,'sku':1}).sort('title',1).limit(1000).to_list(1000)
    technicians=await _support_technician_rows()
    skills=sorted({skill for row in technicians for skill in row['technician_skills']})
    return {'policies':policies,'vehicle_makes':makes,'products':products,
        'technicians':technicians,'skill_options':skills}

@router.get('/support/sla-policy',response_model=Result)
async def support_sla_policy(user=Depends(current_user)):
    await require(user,'support.assign')
    row=await db.support_sla_policies.find_one({'id':'support-default'},{'_id':0})
    return {'policy':row,'record_version':row.get('record_version',1) if row else 0}

@router.put('/support/sla-policy',response_model=Result)
async def save_support_sla_policy(body:SupportSLAPolicy,user=Depends(current_user)):
    await require(user,'support.assign')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to change customer-support response targets.')
    old=await db.support_sla_policies.find_one({'id':'support-default'},{'_id':0})
    current=old.get('record_version',1) if old else 0
    if body.record_version!=current:fail(409,'VERSION_CONFLICT','The support SLA policy changed. Reload before saving.')
    saved_version=current+1
    data=body.model_dump(exclude={'record_version'})
    row=document(id='support-default',**data,record_version=saved_version,updated_by=user['id'],updated_at=now())
    if old:
        result=await db.support_sla_policies.update_one({'id':'support-default','record_version':current},
            {'$set':{**data,'record_version':saved_version,'updated_by':user['id'],'updated_at':row['updated_at']}})
        if not result.modified_count:fail(409,'VERSION_CONFLICT','The support SLA policy changed. Reload before saving.')
    else:
        try:await db.support_sla_policies.insert_one(row.copy())
        except DuplicateKeyError:fail(409,'VERSION_CONFLICT','The support SLA policy was created by another administrator. Reload before saving.')
    await audit(user,'support.sla_policy_saved','support_sla_policy','support-default',
        before={'enabled':old.get('enabled'),'record_version':current} if old else None,
        after={'enabled':body.enabled,'timezone':body.timezone,'business_hours':data['business_hours'],
            'holidays':body.holidays,'targets':data['targets'],'pause_resolution_when_waiting':body.pause_resolution_when_waiting,
            'record_version':saved_version})
    return row

@router.get('/support/sla-report',response_model=Result)
async def support_sla_report(from_date:date|None=None,to_date:date|None=None,user=Depends(current_user)):
    await require(user,'support.assign')
    if from_date and to_date and from_date>to_date:
        fail(422,'INVALID_REPORT_DATE_RANGE','The start date must be on or before the end date.')
    query={'sla_snapshot':{'$exists':True}}
    bounds={}
    if from_date:
        bounds['$gte']=datetime.combine(from_date,datetime.min.time(),tzinfo=timezone.utc).isoformat()
    if to_date:
        if to_date==date.max:fail(422,'INVALID_REPORT_DATE_RANGE','The end date must be before year 9999.')
        bounds['$lt']=datetime.combine(to_date+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc).isoformat()
    if bounds:query['created_at']=bounds
    rows=await db.tickets.find(query,{'_id':0,'created_at':1,'category':1,'priority':1,'status':1,
        'sla_snapshot':1,'sla_first_response_due_at':1,'sla_resolution_due_at':1,
        'sla_first_response_at':1,'sla_resolved_at':1,'sla_resolution_paused_at':1,
        'sla_resolution_pause_minutes_total':1}).sort([('created_at',1),('id',1)]).limit(10001).to_list(10001)
    if len(rows)>10000:fail(413,'REPORT_TOO_LARGE','Narrow the reporting period to at most 10,000 support requests.')
    report=sla_report(rows)
    return {**report,'from_date':from_date.isoformat() if from_date else None,
        'to_date':to_date.isoformat() if to_date else None}

@router.post('/support/routing-policies',response_model=Result)
async def create_support_routing_policy(body:SupportRoutingPolicy,user=Depends(current_user)):
    await require(user,'support.assign')
    await _validate_routing_refs(body)
    data=body.model_dump(exclude={'record_version'})
    rule_key=_routing_rule_key(body.category,body.vehicle_make_id,body.product_id)
    if await db.support_routing_policies.find_one({'rule_key':rule_key},{'_id':0,'id':1}):
        fail(409,'ROUTING_POLICY_EXISTS','A routing policy already uses this category, make and product combination.')
    row=document(**data,rule_key=rule_key,created_by=user['id'])
    try:await db.support_routing_policies.insert_one(row.copy())
    except DuplicateKeyError:fail(409,'ROUTING_POLICY_EXISTS','A routing policy already uses this category, make and product combination.')
    await audit(user,'support.routing_policy_created','support_routing_policy',row['id'],
        after={'category':body.category,'vehicle_make_id':body.vehicle_make_id,'product_id':body.product_id,
            'required_technician_skills':body.required_technician_skills})
    return row

@router.put('/support/routing-policies/{policy_id}',response_model=Result)
async def update_support_routing_policy(policy_id:str,body:SupportRoutingPolicy,user=Depends(current_user)):
    await require(user,'support.assign')
    await _validate_routing_refs(body)
    old=await db.support_routing_policies.find_one({'id':policy_id},{'_id':0})
    if not old:fail(404,'ROUTING_POLICY_NOT_FOUND','Routing policy not found.')
    revision=old.get('record_version',1)
    if body.record_version!=revision:fail(409,'VERSION_CONFLICT','This routing policy changed. Reload before editing it.')
    rule_key=_routing_rule_key(body.category,body.vehicle_make_id,body.product_id)
    duplicate=await db.support_routing_policies.find_one({'rule_key':rule_key,'id':{'$ne':policy_id}},{'_id':0,'id':1})
    if duplicate:fail(409,'ROUTING_POLICY_EXISTS','A routing policy already uses this category, make and product combination.')
    data=body.model_dump(exclude={'record_version'})
    filter={'id':policy_id}
    filter['record_version']=revision if 'record_version' in old else {'$exists':False}
    try:
        result=await db.support_routing_policies.update_one(filter,
            {'$set':{**data,'rule_key':rule_key,'updated_at':now()},'$inc':{'record_version':1}})
    except DuplicateKeyError:fail(409,'ROUTING_POLICY_EXISTS','A routing policy already uses this category, make and product combination.')
    if not result.modified_count:fail(409,'VERSION_CONFLICT','This routing policy changed. Reload before editing it.')
    updated=await db.support_routing_policies.find_one({'id':policy_id},{'_id':0})
    await audit(user,'support.routing_policy_updated','support_routing_policy',policy_id,
        before={'category':old['category'],'vehicle_make_id':old.get('vehicle_make_id'),'product_id':old.get('product_id'),
            'required_technician_skills':old.get('required_technician_skills',[]),'enabled':old.get('enabled',True)},
        after={'category':body.category,'vehicle_make_id':body.vehicle_make_id,'product_id':body.product_id,
            'required_technician_skills':body.required_technician_skills,'enabled':body.enabled})
    return updated

@router.get('/support/request-accounts',response_model=list[Result])
async def request_accounts(user=Depends(current_user)):
    if staff(user):fail(403,'CUSTOMER_INITIATED','Use your own customer login.')
    scope=[await customer_scope(user,permission) for permission in ('support.read','support.write')]
    return await db.customers.find({'$and':scope+[{'status':'active','support_enabled':{'$ne':False}}]},
        {'_id':0,'id':1,'business_name':1,'name':1}).sort([('business_name',1),('id',1)]).limit(1000).to_list(1000)


async def tool_coverage(cid,tool_id):
    """Check only the selected registered tool. Manufacturer updates are separate."""
    if not tool_id:fail(422,'SUPPORT_TOOL_REQUIRED','Choose a registered tool for technical support.')
    tool=await db.customer_tools.find_one({'id':tool_id,'customer_id':cid,
        'status':{'$nin':list(UNAVAILABLE)}},{'_id':0,'id':1})
    if not tool:fail(404,'NOT_FOUND','Tool unavailable for this account.')
    query=technical_query(cid,tool_id)
    current=now()
    fields={'_id':0,'ends_at':1,'starts_at':1}
    active=await db.entitlements.find_one({**query,'status':'active','starts_at':{'$lte':current},
        'ends_at':{'$gt':current}},fields,sort=[('ends_at',-1)])
    if active:return {'state':'active','ends_at':active['ends_at']}
    future=await db.entitlements.find_one({**query,'status':'active','starts_at':{'$gt':current},
        'ends_at':{'$gt':current}},fields,sort=[('starts_at',1)])
    if future:return {'state':'scheduled','starts_at':future['starts_at']}
    if await db.entitlements.find_one({**query,'status':'suspended'},fields):return {'state':'suspended'}
    past=await db.entitlements.find_one({'$and':[query,{'$or':[{'status':'expired'},
        {'status':'active','ends_at':{'$lte':current}}]}]},fields,sort=[('ends_at',-1)])
    return {'state':'expired','ends_at':past.get('ends_at')} if past else {'state':'missing'}


@router.get('/support/tool-coverage',response_model=Result)
async def check_tool_coverage(customer_id:str,tool_id:str,user=Depends(current_user),response:Response=None):
    if response is not None:response.headers['Cache-Control']='private, no-store'
    if staff(user):fail(403,'CUSTOMER_INITIATED','Use your own customer login.')
    await customer_record(user,customer_id,'support.read')
    customer=await customer_record(user,customer_id,'support.write')
    if customer.get('support_enabled') is False or customer.get('status')!='active':
        fail(403,'SUPPORT_DISABLED','Support is unavailable for this account.')
    coverage=await tool_coverage(customer_id,tool_id)
    # This optional preview must never determine whether a new request is allowed.
    try:
        query={'customer_id':customer_id,'tool_id':tool_id,'status':{'$in':['open','working','waiting']}}
        fields={'_id':0,'id':1,'ticket_no':1,'subject':1,'status':1}
        recent=await db.tickets.find(query,fields).sort([('created_at',-1),('id',-1)]).limit(4).to_list(4)
    except PyMongoError:
        logging.getLogger(__name__).warning('Device request preview unavailable')
        return coverage
    return {**coverage,'open_requests':recent[:3],'more_open_requests':len(recent)>3}


@router.get('/support/ticket-options',response_model=Result)
async def support_ticket_options(customer_id:str|None=None,user=Depends(current_user)):
    cid=customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    customer=await customer_record(user,cid,'support.write')
    if customer.get('support_enabled') is False:fail(403,'SUPPORT_DISABLED','Support access is disabled for this customer.')
    vehicles=[];tools=[]
    if staff(user):
        await require(user,'tools.read')
        scope=await customer_scope(user,'tools.read')
        visible_ids=await db.customers.distinct('id',scope)
        if cid not in visible_ids:fail(404,'NOT_FOUND','Record not found.')
    # Portal users can choose only records already scoped to their own customer account.
    vehicles=await db.vehicles.find({'customer_id':cid},{'_id':0,'id':1,'make':1,'model':1,'year':1,'engine':1}).sort('created_at',-1).limit(200).to_list(200)
    tools=await db.customer_tools.find({'customer_id':cid,'status':{'$nin':list(UNAVAILABLE)}},
        {'_id':0,'id':1,'name':1,'brand':1,'product_id':1,'sku':1,'serial_number':1}).sort('created_at',-1).to_list(None)
    from sensitive_data import mask_identifier
    for tool in tools:
        tool['serial_hint']=mask_identifier(tool.pop('serial_number',None))
    return {'vehicles':vehicles,'tools':tools}

async def _resolve_vehicle_make_id(value):
    text=str(value or '').strip()
    if not text:return None
    escaped=re.escape(text)
    normalized=' '.join(text.replace('-',' ').split()).casefold().replace(' ','-')
    rows=await db.vehicle_makes.find({'status':'active','$or':[
        {'name':{'$regex':'^'+escaped+'$','$options':'i'}},
        {'aliases':{'$regex':'^'+escaped+'$','$options':'i'}},
        {'slug':{'$regex':'^'+escaped+'$','$options':'i'}},
        {'slug_key':normalized},
    ]},{'_id':0,'id':1}).limit(3).to_list(3)
    return rows[0]['id'] if len(rows)==1 else None

async def _route_support_ticket(cid,ticket_data):
    vehicle=await db.vehicles.find_one({'id':ticket_data.get('vehicle_id'),'customer_id':cid},{'_id':0,'make':1}) if ticket_data.get('vehicle_id') else None
    tool=await db.customer_tools.find_one({'id':ticket_data.get('tool_id'),'customer_id':cid},{'_id':0,'product_id':1}) if ticket_data.get('tool_id') else None
    make_id=await _resolve_vehicle_make_id(vehicle.get('make')) if vehicle else None
    product_id=tool.get('product_id') if tool else None
    context={'category':ticket_data.get('category'),'vehicle_make_id':make_id,'product_id':product_id}
    policies=await db.support_routing_policies.find({'category':ticket_data.get('category'),'enabled':True},{'_id':0}).limit(500).to_list(500)
    policy=select_routing_policy(policies,context['category'],make_id,product_id)
    if not policy:
        return {'assigned_user_id':None,'required_technician_skills':[],'technician_skills_configured':False,
            'routing_policy_id':None,'routing_context':context,'routing_state':'unmatched'}
    required=normalize_technician_skills(policy.get('required_technician_skills',[]))
    technician=choose_qualified_technician(required,await _support_technician_rows())
    assigned=technician.get('id') if technician else None
    return {'assigned_user_id':assigned,'required_technician_skills':required,'technician_skills_configured':bool(required),
        'routing_policy_id':policy['id'],'routing_context':context,
        'routing_state':'routed' if assigned else 'unassigned_fallback',
        'assignment_reason':'Automatic assignment by configured support routing policy.' if assigned else None}

@router.post('/support/tickets',response_model=Result)
async def create_ticket(body:Ticket,user=Depends(current_user),
                        idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if idempotency_key is not None and not 8<=len(idempotency_key)<=120:
        fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
    return ticket_view(await open_ticket(body,user,idempotency_key=idempotency_key),user)

async def open_ticket(body:Ticket,user,idempotency_key=None,source='portal',ai_run_id=None,staff_origin=False,idempotency_scope=None,registration=None):
    if staff(user) and not staff_origin:fail(403,'CUSTOMER_INITIATED','Customers must submit support requests from their own account.')
    if staff_origin and not staff(user):fail(403,'STAFF_ONLY','This intake path is restricted to authorized staff.')
    await rate_limit('ticket:'+user['id'],15,300)
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    customer=await customer_record(user,cid,'support.write')
    if body.tool_id and not await db.customer_tools.find_one({'id':body.tool_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Tool not found.')
    if body.vehicle_id and not await db.vehicles.find_one({'id':body.vehicle_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Vehicle not found.')
    if customer.get('support_enabled') is False:fail(403,'SUPPORT_DISABLED','Support access is disabled for this customer.')
    if body.category=='technical':
        if staff_origin:
            if not await entitlement(cid,body.tool_id):
                fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required.')
        else:
            await customer_record(user,cid,'support.read')
            coverage=await tool_coverage(cid,body.tool_id)
            if coverage['state']!='active':
                fail(409,'ENTITLEMENT_REQUIRED','Support for this tool is no longer active. Check coverage or request renewal.')
    if customer['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is not active.')
    data=body.model_dump(exclude={'customer_id'})
    idempotency_digest=None
    request_hash=None
    if idempotency_key:
        idempotency_digest=(digest(idempotency_scope+':'+idempotency_key) if idempotency_scope
            else digest(user['id']+':'+cid+':'+idempotency_key))
        request_hash=digest(repr((cid,body.subject,body.description,body.category,body.priority,body.tool_id,body.vehicle_id)))
        if registration:
            request_hash=digest(request_hash+':'+registration.serial_number)
        existing_query={'ai_request_key':idempotency_digest}
        if not idempotency_scope:existing_query['customer_id']=cid
        existing=await db.tickets.find_one(existing_query,{'_id':0})
        if existing:
            saved_hash=existing.get('ai_request_hash')
            legacy_ai_replay=not saved_hash and source=='ai_confirmed' and existing.get('source')=='ai_confirmed'
            if saved_hash!=request_hash and not legacy_ai_replay:
                fail(409,'REQUEST_CONFLICT','This request identifier was used for different support details.')
            return existing
    route=await _route_support_ticket(cid,data)
    row=document(**data,customer_id=cid,status='open',created_by=user['id'],**route)
    policy=await db.support_sla_policies.find_one({'id':'support-default','enabled':True},{'_id':0})
    snapshot=snapshot_for_policy(policy,body.category,body.priority) if policy else None
    if snapshot:
        row['sla_snapshot']=snapshot
        row.update(deadlines_for_snapshot(row['created_at'],snapshot))
    if idempotency_key:
        row.update(ai_request_key=idempotency_digest,ai_request_hash=request_hash,source=source,ai_run_id=ai_run_id)
    if registration:
        from sensitive_data import encrypt_identifier
        row.update(registration_serial_encrypted=encrypt_identifier(registration.serial_number),
                   registration={'name':registration.name,'brand':registration.brand})
    row['ticket_no']='RT-'+row['id'][:8].upper()
    try:await db.tickets.insert_one(row.copy())
    except DuplicateKeyError:
        if not idempotency_digest:raise
        existing_query={'ai_request_key':row.get('ai_request_key')}
        if not idempotency_scope:existing_query['customer_id']=cid
        existing=await db.tickets.find_one(existing_query,{'_id':0})
        if existing:
            saved_hash=existing.get('ai_request_hash')
            legacy_ai_replay=not saved_hash and source=='ai_confirmed' and existing.get('source')=='ai_confirmed'
            if saved_hash!=request_hash and not legacy_ai_replay:
                fail(409,'REQUEST_CONFLICT','This request identifier was used for different support details.')
            return existing
        raise
    await audit(user,'support.ticket_created','ticket',row['id'],after={'customer_id':cid,
        'routing_policy_id':row.get('routing_policy_id'),'assigned_user_id':row.get('assigned_user_id'),
        'routing_state':row.get('routing_state')})
    await event('support.ticket.created',cid,row['id'])
    return row

@router.get('/support/tickets/{ticket_id}',response_model=Result)
async def ticket_detail(ticket_id:str,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
    claimable=ticket.pop('_skill_claimable',False)
    query={'ticket_id':ticket_id}
    if not staff(user) or claimable:query['internal']=False
    messages=await db.ticket_messages.find(query,{'_id':0,'request_key':0,'request_hash':0}).sort('created_at',1).to_list(300)
    customer_name='Unassigned support request'
    if not claimable:
        customer=await customer_record(user,ticket['customer_id'],'support.read')
        customer_name=customer.get('business_name') or customer.get('name') or ticket['customer_id']
    eligible=await entitlement(ticket['customer_id'],ticket.get('tool_id'))
    if claimable:
        for field in ('customer_id','created_by','ai_request_key','ai_run_id','source'):ticket.pop(field,None)
    attachments=[]
    if not claimable:
        attachments=await db.ticket_attachments.find(
            {'ticket_id':ticket_id,'customer_id':ticket['customer_id'],'is_deleted':{'$ne':True}},
            {'_id':0,'id':1,'ticket_id':1,'original_filename':1,'content_type':1,'size':1,'status':1,'created_at':1},

        ).sort([('created_at',1),('id',1)]).limit(100).to_list(100)
    if staff(user) and not await db.ai_settings.find_one({'id':'gateway','ticket_classification':False},{'_id':1}):
        ticket['suggested_topic']=classify(ticket.get('subject',''),ticket.get('description',''))
    return {**ticket_view(ticket,user),'customer_name':customer_name,'messages':messages,'eligible':eligible,'attachments':attachments}

@router.post('/support/tickets/{ticket_id}/messages',response_model=Result)
async def ticket_message(ticket_id:str,body:Message,user=Depends(current_user),
                         idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not isinstance(idempotency_key,str):idempotency_key=None
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('_skill_claimable'):fail(409,'TICKET_NOT_ASSIGNED','Claim this request before replying.')
    await customer_record(user,ticket['customer_id'],'support.write')
    if staff(user):await require(user,'support.write')
    elif body.internal:fail(403,'FORBIDDEN','Only staff can create internal notes.')
    if ticket['status']=='closed':fail(409,'TICKET_CLOSED','This request is closed.')
    # Conservative boundary until DEC-16 is approved: no new paid-support work after expiry.
    if ticket['category']=='technical' and not await entitlement(ticket['customer_id'],ticket.get('tool_id')) and not body.internal:
        fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required.')
    await rate_limit('message:'+user['id'],40,60)
    request_filter=None
    request_hash=None
    if idempotency_key is not None:
        if not 8<=len(idempotency_key)<=120:fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
        request_filter={'request_key':digest(user['id']+':support-message:'+ticket_id+':'+idempotency_key)}
        request_hash=digest(f'{ticket_id}\0{body.internal}\0{body.body}')
        existing=await db.ticket_messages.find_one(request_filter,{'_id':0,'id':1,'ticket_id':1,'customer_id':1,
            'author_id':1,'author_name':1,'body':1,'internal':1,'created_at':1,'request_hash':1})
        if existing:
            if (existing.get('ticket_id')!=ticket_id or existing.get('customer_id')!=ticket['customer_id']
                    or existing.get('author_id')!=user['id'] or existing.get('request_hash')!=request_hash):
                fail(409,'REQUEST_CONFLICT','This request identifier was used for a different message.')
            return {key:value for key,value in existing.items() if key not in {'request_key','request_hash'}}
    row=document(**body.model_dump(),ticket_id=ticket_id,customer_id=ticket['customer_id'],author_id=user['id'],author_name=user['name'])
    if staff(user) and not body.internal:row['staff_resolution_candidate']=True
    if request_filter:
        row.update(request_key=request_filter['request_key'],request_hash=request_hash)
    try:await db.ticket_messages.insert_one(row.copy())
    except DuplicateKeyError:
        if not request_filter:raise
        existing=await db.ticket_messages.find_one(request_filter,{'_id':0,'id':1,'ticket_id':1,'customer_id':1,
            'author_id':1,'author_name':1,'body':1,'internal':1,'created_at':1,'request_hash':1})
        if (not existing or existing.get('ticket_id')!=ticket_id or existing.get('customer_id')!=ticket['customer_id']
                or existing.get('author_id')!=user['id'] or existing.get('request_hash')!=request_hash):
            fail(409,'REQUEST_CONFLICT','This request identifier was used for a different message.')
        return {key:value for key,value in existing.items() if key not in {'request_key','request_hash'}}
    await audit(user,'support.message_sent','ticket',ticket_id)
    if staff(user) and not body.internal:
        await db.tickets.update_one({'id':ticket_id,'sla_snapshot':{'$exists':True},
            'sla_first_response_at':{'$exists':False}},
            {'$set':{'sla_first_response_at':row['created_at']},'$inc':{'record_version':1}})
        await learn_from_reply(user,body.body,'support')
        try:await create_support_ticket_reply_notice(ticket,row)
        except Exception as exc:logging.warning('support_reply_notice_enqueue_failed error_type=%s',type(exc).__name__)
    elif not staff(user) and not body.internal:
        try:await create_staff_support_reply_notice(ticket,row)
        except Exception as exc:logging.warning('support_customer_reply_notice_enqueue_failed error_type=%s',type(exc).__name__)
    return {key:value for key,value in row.items() if key not in {'request_key','request_hash'}}

@router.patch('/support/tickets/{ticket_id}',response_model=Result)
async def change_ticket(ticket_id:str,body:TicketChange,user=Depends(current_user)):
    await require(user,'support.write');old=await get_ticket(user,ticket_id)
    if 'technician' in user.get('roles',[]) and not (set(user.get('roles',[])) & {'admin','super_admin','customer_support'}) and old.get('assigned_user_id')!=user['id']:
        fail(403,'TICKET_NOT_ASSIGNED','Claim this request before changing it.')
    changed_at=now();changes={**body.model_dump(),'updated_at':changed_at};unset={}
    snapshot=old.get('sla_snapshot');shifted_waiting_time=False
    if snapshot:
        if body.priority!=old.get('priority'):
            snapshot={**snapshot,'priority':body.priority}
            changes['sla_snapshot']=snapshot
            deadlines=deadlines_for_snapshot(old.get('created_at'),snapshot)
            changes['sla_first_response_due_at']=deadlines['sla_first_response_due_at']
            pause_total=max(0,int(old.get('sla_resolution_pause_minutes_total',0) or 0))
            if old.get('status')=='waiting' and old.get('sla_resolution_paused_at'):
                pause_total+=business_minutes_between(old['sla_resolution_paused_at'],changed_at,
                    snapshot['timezone'],snapshot['business_hours'],snapshot.get('holidays',[]))
                if body.status=='waiting':changes['sla_resolution_paused_at']=changed_at
                else:unset['sla_resolution_paused_at']='';shifted_waiting_time=True
            changes['sla_resolution_pause_minutes_total']=pause_total
            changes['sla_resolution_due_at']=add_business_minutes(deadlines['sla_resolution_due_at'],pause_total,
                snapshot['timezone'],snapshot['business_hours'],snapshot.get('holidays',[])) if pause_total else deadlines['sla_resolution_due_at']
        if snapshot.get('pause_resolution_when_waiting'):
            if body.status=='waiting' and old.get('status')!='waiting':
                changes['sla_resolution_paused_at']=changed_at
            elif old.get('status')=='waiting' and body.status!='waiting' and old.get('sla_resolution_paused_at') and not shifted_waiting_time:
                paused=business_minutes_between(old['sla_resolution_paused_at'],changed_at,snapshot['timezone'],
                    snapshot['business_hours'],snapshot.get('holidays',[]))
                if paused and old.get('sla_resolution_due_at'):
                    changes['sla_resolution_due_at']=add_business_minutes(old['sla_resolution_due_at'],paused,
                        snapshot['timezone'],snapshot['business_hours'],snapshot.get('holidays',[]))
                changes['sla_resolution_pause_minutes_total']=max(0,int(old.get('sla_resolution_pause_minutes_total',0) or 0))+paused
                unset['sla_resolution_paused_at']=''
        if old.get('status') in ('resolved','closed') and body.status not in ('resolved','closed'):
            unset['sla_resolved_at']=''
        if body.status in ('resolved','closed') and old.get('status') not in ('resolved','closed') and not old.get('sla_resolved_at'):
            changes['sla_resolved_at']=changed_at
    ticket_filter={'id':ticket_id}
    version=old.get('record_version',1)
    ticket_filter['record_version']=version if 'record_version' in old else {'$exists':False}
    update={'$set':changes,'$inc':{'record_version':1}}
    if unset:update['$unset']=unset
    saved=await db.tickets.update_one(ticket_filter,update)
    if not saved.modified_count:fail(409,'VERSION_CONFLICT','This request changed. Reload before updating it.')
    await audit(user,'support.status_changed','ticket',ticket_id,before={'status':old['status']},after={'status':body.status})
    await event('support.ticket.updated',old['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

@router.post('/support/tickets/{ticket_id}/claim',response_model=Result)
async def claim(ticket_id:str,user=Depends(current_user)):
    await require(user,'support.write')
    if 'technician' not in user.get('roles',[]):fail(403,'TECHNICIAN_REQUIRED','Only an active technician can claim this request.')
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('status') not in ('open','working','waiting'):
        fail(409,'TICKET_NOT_CLAIMABLE','Only active support requests can be claimed.')
    if ticket.get('assigned_user_id') not in (None,user['id']):fail(409,'ALREADY_ASSIGNED','This request is assigned to another technician.')
    required=ticket.get('required_technician_skills') or []
    profile=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},{'_id':0,'technician_skills':1}) or {}
    if not required:fail(409,'TECHNICIAN_SKILLS_UNCONFIGURED','A manager must configure required skills and assign this request.')
    if not technician_is_qualified(required,profile.get('technician_skills',[]),configured=True):
        fail(403,'TECHNICIAN_SKILL_MISMATCH','Your technician profile does not match the required skills.')
    claim_filter={'id':ticket_id,'assigned_user_id':ticket.get('assigned_user_id')}
    claim_filter['record_version']=ticket['record_version'] if 'record_version' in ticket else {'$exists':False}
    result=await db.tickets.update_one(claim_filter,
        {'$set':{'assigned_user_id':user['id'],'status':'working','routing_state':'claimed',
            'assignment_reason':'Claimed by qualified technician.','updated_at':now()},'$inc':{'record_version':1}})
    if result.modified_count!=1:
        fail(409,'TICKET_CHANGED','This request changed before it could be claimed. Reload the queue and try again.')
    await audit(user,'support.assigned','ticket',ticket_id)
    updated=await get_ticket(user,ticket_id)
    await event('support.ticket.assigned',updated['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

class Assignment(Input):
    assigned_user_id:str|None=None
    required_technician_skills:list[str]|None=Field(default=None,max_length=30)
    reason:str=Field(min_length=3,max_length=1000)

    @field_validator('required_technician_skills')
    @classmethod
    def normalized_skills(cls,value):
        if value is None:return value
        try:return normalize_technician_skills(value)
        except ValueError as exc:raise ValueError(str(exc)) from exc

@router.post('/support/tickets/{ticket_id}/assign',response_model=Result)
async def assign_ticket(ticket_id:str,body:Assignment,user=Depends(current_user)):
    await require(user,'support.assign');await require(user,'support.write')
    ticket=await get_ticket(user,ticket_id)
    assigned_user_id=body.assigned_user_id if 'assigned_user_id' in body.model_fields_set else ticket.get('assigned_user_id')
    required=body.required_technician_skills if body.required_technician_skills is not None else ticket.get('required_technician_skills',[])
    target=None
    if assigned_user_id:
        target=await db.users.find_one({'id':assigned_user_id,'status':'active','roles':'technician'},
            {'_id':0,'id':1,'technician_skills':1})
        if not target:fail(422,'INVALID_TECHNICIAN','Select an active technician.')
        if required and not technician_is_qualified(required,target.get('technician_skills',[]),configured=True):
            fail(422,'TECHNICIAN_SKILL_MISMATCH','The selected technician does not have all required skills.')
        if not required and not body.reason.strip():fail(422,'ASSIGNMENT_REASON_REQUIRED','Explain the manual assignment when no skills are configured.')
    changes={'assigned_user_id':assigned_user_id,'required_technician_skills':required,
        'technician_skills_configured':bool(required),'assignment_reason':body.reason.strip(),
        'routing_state':'manual_assigned' if assigned_user_id else 'manual_unassigned','updated_at':now()}
    assignment_filter={'id':ticket_id}
    assignment_filter['record_version']=ticket['record_version'] if 'record_version' in ticket else {'$exists':False}
    result=await db.tickets.update_one(assignment_filter,
        {'$set':changes,'$inc':{'record_version':1}})
    if result.modified_count!=1:fail(409,'RECORD_CHANGED','This request changed. Reload it and try again.')
    await audit(user,'support.assigned','ticket',ticket_id,
        before={'assigned_user_id':ticket.get('assigned_user_id'),'required_technician_skills':ticket.get('required_technician_skills',[])},
        after={'customer_id':ticket['customer_id'],'assigned_user_id':assigned_user_id,
            'required_technician_skills':required,'reason':body.reason.strip()})
    await event('support.ticket.assigned',ticket['customer_id'],ticket_id)
    return await ticket_detail(ticket_id,user)

@router.post('/support/tickets/{ticket_id}/remote',response_model=Result)
async def remote(ticket_id:str,user=Depends(current_user)):
    ticket=await get_ticket(user,ticket_id)
    if not await entitlement(ticket['customer_id']):fail(409,'ENTITLEMENT_REQUIRED','Active support entitlement required.')
    fail(503,'REMOTE_NOT_CONFIGURED','TeamViewer account, device compatibility and consent enforcement must be verified before remote access.')

class Conversation(Input):
    customer_id:str|None=None
    subject:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=1,max_length=5000)
    ticket_id:str|None=None

@router.get('/conversations',response_model=list[Result])
async def conversations(user=Depends(current_user)):
    return await scoped_rows(user,'conversations','message.read')

@router.get('/conversations/accounts',response_model=list[Result])
async def conversation_accounts(user=Depends(current_user)):
    if staff(user):await require(user,'message.read')
    scope=await customer_scope(user,'message.read')
    return await db.customers.find({'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]},
        {'_id':0,'id':1,'business_name':1}).sort([('business_name',1),('id',1)]).limit(1000).to_list(1000)

@router.post('/conversations',response_model=Result)
async def create_conversation(body:Conversation,user=Depends(current_user)):
    if staff(user):await require(user,'message.write')
    cid=body.customer_id or next(iter(user.get('customer_ids',[])),None)
    if not cid:fail(422,'CUSTOMER_REQUIRED','Select a customer.')
    c=await customer_record(user,cid,'message.write')
    if c['status']!='active':fail(403,'CUSTOMER_INACTIVE','This customer account is inactive.')
    if body.ticket_id:
        ticket=await get_ticket(user,body.ticket_id)
        if ticket['customer_id']!=cid:fail(404,'NOT_FOUND','Ticket not found for this customer.')
    row=document(customer_id=cid,customer_name=c['business_name'],subject=body.subject,status='open',channel='portal',created_by=user['id'])
    row['ticket_id']=body.ticket_id
    await db.conversations.insert_one(row.copy())
    await db.communications.insert_one(document(conversation_id=row['id'],customer_id=cid,body=body.body,author_name=user['name'],author_id=user['id'],channel='portal',internal=False))
    if staff(user):await learn_from_reply(user,body.body,'message')
    await audit(user,'message.conversation_created','conversation',row['id']);return row

@router.get('/conversations/{conversation_id}',response_model=Result)
async def conversation_detail(conversation_id:str,user=Depends(current_user)):
    rows=await scoped_rows(user,'conversations','message.read',{'id':conversation_id},1)
    if not rows:fail(404,'NOT_FOUND','Conversation not found.')
    return {**rows[0],'messages':await db.communications.find({'conversation_id':conversation_id,'internal':False},{'_id':0}).sort('created_at',1).to_list(300)}

@router.post('/conversations/{conversation_id}/read',response_model=Result)
async def mark_conversation_read(conversation_id:str,user=Depends(current_user)):
    await conversation_detail(conversation_id,user)
    marker=document(conversation_id=conversation_id,user_id=user['id'],read_at=now())
    await db.conversation_reads.update_one({'conversation_id':conversation_id,'user_id':user['id']},
        {'$set':{'read_at':marker['read_at']},'$setOnInsert':{'id':marker['id'],'created_at':marker['created_at']}},upsert=True)
    return {'ok':True,'read_at':marker['read_at']}

@router.post('/conversations/{conversation_id}/messages',response_model=Result)
async def conversation_message(conversation_id:str,body:Message,user=Depends(current_user)):
    if staff(user):await require(user,'message.write')
    conversation=await conversation_detail(conversation_id,user)
    await customer_record(user,conversation['customer_id'],'message.write')
    if body.internal:fail(422,'INVALID_CHANNEL','Use the ticket workspace for internal notes.')
    row=document(conversation_id=conversation_id,customer_id=conversation['customer_id'],body=body.body,author_name=user['name'],author_id=user['id'],channel='portal',internal=False)
    await db.communications.insert_one(row.copy())
    if staff(user):await learn_from_reply(user,body.body,'message')
    await audit(user,'message.sent','conversation',conversation_id)
    return row

class ResolutionDraft(Input):
    message_id:str=Field(min_length=1,max_length=100)
    language:Literal['en','el']
    title:str=Field(min_length=3,max_length=180)
    guidance:str=Field(min_length=20,max_length=3000)
    redacted:Literal[True]


@router.post('/support/tickets/{ticket_id}/resolution-draft',response_model=Result)
async def resolution_draft(ticket_id:str,body:ResolutionDraft,user=Depends(current_user)):
    """Only newly written general guidance is retained. Never copy ticket or message text."""
    from ai_knowledge import Article, normalized_article, redact
    from assistant_policy import restricted_guidance
    if not staff(user):fail(403,'STAFF_ONLY','Staff access required.')
    await require(user,'support.write')
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('_skill_claimable') or ticket['status'] not in ('resolved','closed'):
        fail(409,'RESOLUTION_REQUIRED','Resolve the request before proposing guidance.')
    await customer_record(user,ticket['customer_id'],'support.write')
    reply=await db.ticket_messages.find_one({'id':body.message_id,'ticket_id':ticket_id,
        'customer_id':ticket['customer_id'],'internal':False,'staff_resolution_candidate':True},{'_id':0,'id':1})
    if not reply:fail(422,'STAFF_REPLY_REQUIRED','Choose a non-private staff response.')
    text=body.title+' '+body.guidance
    if redact(text)!=text or restricted_guidance(text):
        fail(422,'REVIEW_REQUIRED','Remove personal details, identifiers and technical procedures.')
    await rate_limit('resolution:'+user['id'],20,60)
    article=Article(title=body.title,content=body.guidance,language=body.language,
                    visibility='customer',category='Support',tags=['resolution'])
    row=document()
    data=normalized_article(article.model_dump(exclude={'revision'}),row['id'])
    row.update(**data,body=body.guidance,status='draft',revision=1,created_by=user['id'],
               ai_approval=None,approved_snapshot=None,website_visible=False,
               knowledge_schema_version=2,resolution_origin=True)
    row['_id']=digest('resolution:'+ticket_id+':'+body.message_id)
    try:await db.knowledge_articles.insert_one(row)
    except DuplicateKeyError:
        fail(409,'ALREADY_PROPOSED','This reply has already been proposed for review.')
    await audit(user,'knowledge.resolution_proposed','knowledge_article',row['id'])
    return {'ok':True,'status':'draft'}
