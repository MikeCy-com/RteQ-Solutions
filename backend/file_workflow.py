import base64
import hashlib
import hmac
import json
import os
from fastapi import APIRouter,Depends,Header,Query
from pydantic import Field,field_validator,model_validator
from typing import Literal
from datetime import datetime,timezone
from core import db,Input,Result,document,now,fail,require,audit,event,transaction,scoped_rows,staff,customer_record,customer_scope,permissions,digest
from auth import current_user
from pymongo.errors import DuplicateKeyError
from finance_files import order_detail,order_status_history_push,is_return_file_asset
from customer360_notifications import create_file_order_status_notice
from tuning_skills import normalize_technician_skills,order_skill_configuration_error,required_order_skills,technician_is_qualified
from file_reservations import cancel_file_order_item,outstanding_reserved_tokens
from file_revision_policy import customer_revision_request_is_open,quote_version_matches

router=APIRouter()

def latest_customer_revision_request(item):
    requests=item.get('customer_revision_requests',[])
    return requests[-1] if isinstance(requests,list) and requests and isinstance(requests[-1],dict) else {}


def is_included_customer_revision(item):
    request=latest_customer_revision_request(item)
    return request.get('status')=='approved' and request.get('included') is True and request.get('billing_status')=='included'


def quality_approval_capture_plan(item,price):
    request=latest_customer_revision_request(item)
    if request.get('status')=='accepted':
        if request.get('billing_status')!='reserved':return None
        try:
            amount=max(0,int(request.get('quote_amount_tokens',0) or 0))
            captured_tokens=max(0,int(item.get('captured_tokens',0) or 0))
            refunded_tokens=max(0,int(item.get('refunded_tokens',0) or 0))
        except (TypeError,ValueError):return None
        if amount<=0 or captured_tokens<price or refunded_tokens>captured_tokens:return None
        return {'additional_charge_tokens':amount,'captured_tokens':captured_tokens+amount,
            'refunded_tokens':refunded_tokens}
    if not is_included_customer_revision(item):
        return {'additional_charge_tokens':price,'captured_tokens':price,'refunded_tokens':0}
    try:captured_tokens=max(0,int(item.get('captured_tokens',0) or 0))
    except (TypeError,ValueError):captured_tokens=0
    try:refunded_tokens=max(0,int(item.get('refunded_tokens',0) or 0))
    except (TypeError,ValueError):refunded_tokens=0
    if captured_tokens<price or refunded_tokens>captured_tokens:return None
    return {'additional_charge_tokens':0,'captured_tokens':captured_tokens,'refunded_tokens':refunded_tokens}


def completed_customer_revision_requests(item,asset_id,version_no,completed_at):
    requests=item.get('customer_revision_requests',[])
    if not isinstance(requests,list):return []
    if not requests:return requests
    latest=requests[-1]
    if is_included_customer_revision(item):
        return requests[:-1]+[{**latest,'status':'completed','completed_at':completed_at,
            'completed_asset_id':asset_id,'completed_output_version_no':version_no}]
    if latest.get('status')=='accepted' and latest.get('billing_status')=='reserved':
        return requests[:-1]+[{**latest,'status':'completed','billing_status':'captured','completed_at':completed_at,
            'completed_asset_id':asset_id,'completed_output_version_no':version_no}]
    return requests


def pending_refund_total(rows):
    total=0
    for row in rows:
        try:total+=max(0,int(row.get('amount_tokens',0) or 0))
        except (TypeError,ValueError):continue
    return total


def order_status_after_items(items, current_status=None):
    if current_status == 'on_hold':
        return 'on_hold'
    states=[item.get('state') for item in items]
    if current_status == 'submitted' and states and all(state == 'draft' for state in states):
        return 'submitted'
    if any(latest_customer_revision_request(item).get('status')=='pending' for item in items):
        return 'revision_requested'
    if states and all(state in ('fulfilled','cancelled') for state in states):
        return 'fulfilled' if 'fulfilled' in states else 'cancelled'
    if 'quality_review' in states:return 'quality_review'
    if 'revision_requested' in states:return 'revision_requested'
    if 'fulfilled' in states or 'cancelled' in states:return 'partially_fulfilled'
    return 'working'


def file_asset_matches_item(asset,item_id,item_count):
    if asset.get('item_id')==item_id:return True
    return asset.get('item_id') is None and item_count==1


def tuning_order_summary(row, assigned_names=None, support_only=False):
    assigned_names=assigned_names or {}
    result={'id':row['id'],'order_no':row.get('order_no'),'customer_name':row.get('customer_name'),
        'status':row.get('status'),'created_at':row.get('created_at'),'updated_at':row.get('updated_at'),
        'assigned_user_id':row.get('assigned_user_id'),'assigned_user_name':assigned_names.get(row.get('assigned_user_id')),
        'service_count':len(row.get('items',[])),'escalation_status':row.get('escalation_status')}
    result.update(tuning_sla_summary(row))
    if not support_only:
        result.update(customer_id=row.get('customer_id'),items=row.get('items',[]),vehicle=row.get('vehicle',''),
            ecu=row.get('ecu',''),token_total=row.get('token_total',0),
            escalation_reason=row.get('escalation_reason'),escalated_at=row.get('escalated_at'),
            technician_skills=required_order_skills(row),
            technician_skills_configured=row.get('technician_skills_configured') is True)
    return result

def tuning_sla_summary(row,at=None):
    """Report configured initial-work targets; an estimate is not a delivery guarantee."""
    if row.get('status') in ('cancelled','fulfilled'):
        return {'sla_due_at':None,'sla_overdue':False}
    current=at or datetime.now(timezone.utc)
    active=[]
    for item in row.get('items',[]):
        if item.get('state') in ('fulfilled','cancelled') or item.get('fulfilled_at'):continue
        raw=item.get('sla_due_at')
        if not raw:continue
        try:
            due=datetime.fromisoformat(str(raw).replace('Z','+00:00'))
            if due.tzinfo is None:due=due.replace(tzinfo=timezone.utc)
        except (TypeError,ValueError):continue
        active.append(due)
    if not active:return {'sla_due_at':None,'sla_overdue':False}
    return {'sla_due_at':min(active).isoformat(),'sla_overdue':any(due<=current for due in active)}


CLAIMABLE_ORDER_STATUSES=('submitted','working','revision_requested','partially_fulfilled')

def normalized_profile_skills(user):
    try:return normalize_technician_skills(user.get('technician_skills',[]))
    except (TypeError,ValueError):return []

def technician_tuning_order_query(user_id,include_unassigned=False,technician_skills=()):
    assigned={'assigned_user_id':user_id}
    if not include_unassigned:return assigned
    try:skills=normalize_technician_skills(technician_skills)
    except (TypeError,ValueError):skills=[]
    if not skills:return assigned
    return {'$or':[assigned,{'$and':[{'status':{'$in':CLAIMABLE_ORDER_STATUSES}},
        {'$or':[{'assigned_user_id':None},{'assigned_user_id':{'$exists':False}}]},
        {'technician_skills_configured':True},
        {'$expr':{'$cond':[{'$isArray':'$technician_skills'},
            {'$and':[{'$gt':[{'$size':'$technician_skills'},0]},
                {'$setIsSubset':['$technician_skills',skills]}]},False]}}]}]}

def tuning_unassigned_summary(row):
    return {'id':row['id'],'order_no':row.get('order_no'),'status':row.get('status'),**tuning_sla_summary(row),
        'created_at':row.get('created_at'),'updated_at':row.get('updated_at'),
        'assigned_user_id':None,'assigned_user_name':'','service_count':len(row.get('items',[])),
        'technician_skills':required_order_skills(row),
        'technician_skills_configured':row.get('technician_skills_configured') is True,
        'queue_state':'unassigned','items':[{'id':item.get('id'),'service_id':item.get('service_id'),
            'name':item.get('name',{}),'state':item.get('state'),
            'fitment_state':(item.get('fitment') or {}).get('state')}
            for item in row.get('items',[])]}


def customer_revision_review_only(row):
    requests_pending=any(latest_customer_revision_request(item).get('status')=='pending'
        for item in row.get('items',[]))
    work_pending=any(item.get('state') in ('draft','working','quality_review','revision_requested')
        for item in row.get('items',[]))
    return requests_pending and not work_pending


def _tuning_queue_cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(),b'rteq-tuning-queue-cursor-v1',hashlib.sha256).digest()


def _tuning_queue_cursor_context(user_id,customer_ids,technician_queue,include_unassigned,support_only,limit,technician_skills=()):
    skills=normalize_technician_skills(technician_skills)
    raw=json.dumps([user_id,sorted(customer_ids),technician_queue,include_unassigned,support_only,limit,skills],separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _encode_tuning_queue_cursor(row,context,user_id):
    payload=json.dumps({'v':1,'user_id':user_id,'context':context,'updated_at':row.get('updated_at',''),'id':row['id']},separators=(',',':')).encode()
    signature=hmac.new(_tuning_queue_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload+b'.'+signature).decode().rstrip('=')


def _decode_tuning_queue_cursor(token,context,user_id):
    try:
        raw=base64.urlsafe_b64decode(token+'='*(-len(token)%4))
        payload,signature=raw.rsplit(b'.',1)
        data=json.loads(payload)
        expected=hmac.new(_tuning_queue_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    except Exception:
        fail(400,'INVALID_CURSOR','This tuning queue cursor is invalid. Restart the list.')
    if (not hmac.compare_digest(signature,expected) or data.get('v')!=1 or data.get('user_id')!=user_id
            or data.get('context')!=context or not isinstance(data.get('updated_at'),str) or not isinstance(data.get('id'),str)):
        fail(400,'INVALID_CURSOR','This tuning queue cursor does not match the current access scope. Restart the list.')
    return data


def _after_tuning_queue_cursor(updated_at,row_id):
    return {'$or':[{'updated_at':{'$lt':updated_at}},{'updated_at':updated_at,'id':{'$lt':row_id}}]}


def _file_history_cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(),b'rteq-file-history-cursor-v1',hashlib.sha256).digest()


def _file_history_cursor_context(order_id,user_id,limit):
    raw=json.dumps([order_id,user_id,limit],separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _encode_file_history_cursor(row,context,user_id):
    payload=json.dumps({'v':1,'user_id':user_id,'context':context,'created_at':row.get('created_at',''),'id':row['id']},separators=(',',':')).encode()
    signature=hmac.new(_file_history_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload+b'.'+signature).decode().rstrip('=')


def _decode_file_history_cursor(token,context,user_id):
    try:
        raw=base64.urlsafe_b64decode(token+'='*(-len(token)%4))
        payload,signature=raw.rsplit(b'.',1)
        data=json.loads(payload)
        expected=hmac.new(_file_history_cursor_key(),payload,hashlib.sha256).hexdigest().encode()
    except Exception:
        fail(400,'INVALID_CURSOR','This file-order history cursor is invalid. Restart the history list.')
    if (not hmac.compare_digest(signature,expected) or data.get('v')!=1 or data.get('user_id')!=user_id
            or data.get('context')!=context or not isinstance(data.get('created_at'),str) or not isinstance(data.get('id'),str)):
        fail(400,'INVALID_CURSOR','This file-order history cursor does not match the current order or access. Restart the history list.')
    return data


def _after_file_history_cursor(created_at,event_id):
    return {'$or':[{'created_at':{'$lt':created_at}},{'created_at':created_at,'id':{'$lt':event_id}}]}


@router.get('/tuning/orders',response_model=list[Result])
async def tuning_orders(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_REQUIRED','Tuning File Services orders are available to staff only.')
    await require(user,'tuning.orders.read')
    roles=set(user.get('roles',[]))
    technician_queue='technician' in roles and not roles & {'super_admin','admin','tuning_manager','customer_support'}
    if technician_queue:
        claim_permissions={'tuning.orders.claim','tuning.files.work','file.read'}
        query=technician_tuning_order_query(user['id'],claim_permissions.issubset(set(user.get('permissions',[]))))
    else:
        scope=await customer_scope(user,'tuning.orders.read')
        customer_ids=await db.customers.distinct('id',scope)
        query={'customer_id':{'$in':customer_ids}}
    rows=await db.file_orders.find(query,{'_id':0}).sort('updated_at',-1).limit(300).to_list(300)
    if technician_queue:
        assigned=[row for row in rows if row.get('assigned_user_id')==user['id']]
        unassigned=[row for row in rows if not row.get('assigned_user_id') and not customer_revision_review_only(row)]
        names={user['id']:user.get('name','')}
        summaries=[tuning_order_summary(row,names) for row in assigned]
        summaries.extend(tuning_unassigned_summary(row) for row in unassigned)
        return summaries
    assigned_ids=list({row.get('assigned_user_id') for row in rows if row.get('assigned_user_id')})
    users=await db.users.find({'id':{'$in':assigned_ids}},{'_id':0,'id':1,'name':1}).to_list(len(assigned_ids)) if assigned_ids else []
    names={row['id']:row['name'] for row in users}
    support_only='customer_support' in roles and not roles & {'super_admin','admin','tuning_manager'}
    return [tuning_order_summary(row,names,support_only) for row in rows]


@router.get('/tuning/orders/page',response_model=Result)
async def tuning_orders_page(limit:int=Query(50,ge=1,le=100),cursor:str|None=Query(None,max_length=1100),user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_REQUIRED','Tuning File Services orders are available to staff only.')
    await require(user,'tuning.orders.read')
    roles=set(user.get('roles',[]))
    technician_queue='technician' in roles and not roles & {'super_admin','admin','tuning_manager','customer_support'}
    support_only='customer_support' in roles and not roles & {'super_admin','admin','tuning_manager'}
    technician_skills=[]
    if technician_queue:
        claim_permissions={'tuning.orders.claim','tuning.files.work','file.read'}
        include_unassigned=claim_permissions.issubset(set(user.get('permissions',[])))
        customer_ids=[]
        if include_unassigned:
            technician_profile=await db.users.find_one({'id':user['id']},{'_id':0,'technician_skills':1}) or {}
            technician_skills=normalized_profile_skills(technician_profile)
        query=technician_tuning_order_query(user['id'],include_unassigned,technician_skills)
    else:
        include_unassigned=False
        scope=await customer_scope(user,'tuning.orders.read')
        customer_ids=await db.customers.distinct('id',scope)
        query={'customer_id':{'$in':customer_ids}}
    context=_tuning_queue_cursor_context(user['id'],customer_ids,technician_queue,include_unassigned,support_only,limit,technician_skills)
    after=_decode_tuning_queue_cursor(cursor,context,user['id']) if cursor else None
    if after:query={'$and':[query,_after_tuning_queue_cursor(after['updated_at'],after['id'])]}
    rows=await db.file_orders.find(query,{'_id':0}).sort([('updated_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    has_more=len(rows)>limit
    rows=rows[:limit]
    next_cursor=_encode_tuning_queue_cursor(rows[-1],context,user['id']) if has_more and rows else None
    if technician_queue:
        names={user['id']:user.get('name','')}
        summaries=[]
        for row in rows:
            if row.get('assigned_user_id')==user['id']:
                summaries.append(tuning_order_summary(row,names))
            elif not row.get('assigned_user_id') and not customer_revision_review_only(row):
                summaries.append(tuning_unassigned_summary(row))
        return {'items':summaries,'next_cursor':next_cursor}
    assigned_ids=list({row.get('assigned_user_id') for row in rows if row.get('assigned_user_id')})
    users=await db.users.find({'id':{'$in':assigned_ids}},{'_id':0,'id':1,'name':1}).to_list(len(assigned_ids)) if assigned_ids else []
    names={row['id']:row['name'] for row in users}
    return {'items':[tuning_order_summary(row,names,support_only) for row in rows],'next_cursor':next_cursor}


@router.get('/tuning/technicians',response_model=list[Result])
async def tuning_technicians(user=Depends(current_user)):
    await require(user,'tuning.orders.assign')
    technicians=await db.users.find({'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'job_title':1,'technician_skills':1,'technician_skills_revision':1}).sort('name',1).limit(200).to_list(200)
    technician_ids=[row['id'] for row in technicians]
    workload={}
    if technician_ids:
        counts=await db.file_orders.aggregate([
            {'$match':{'assigned_user_id':{'$in':technician_ids},
                'status':{'$in':['submitted','working','quality_review','revision_requested','partially_fulfilled','on_hold']}}},
            {'$group':{'_id':'$assigned_user_id','count':{'$sum':1}}},
        ]).to_list(len(technician_ids))
        workload={row['_id']:row['count'] for row in counts}
    return [{**row,'technician_skills':normalized_profile_skills(row),
        'technician_skills_revision':row.get('technician_skills_revision',1),
        'workload_count':workload.get(row['id'],0)} for row in technicians]


class TechnicianSkillsUpdate(Input):
    revision:int=Field(ge=1)
    skills:list[str]=Field(default_factory=list,max_length=30)
    reason:str=Field(min_length=3,max_length=1000)

    @field_validator('skills')
    @classmethod
    def normalize_skills(cls,value):
        return normalize_technician_skills(value)


@router.put('/tuning/technicians/{technician_user_id}/skills',response_model=Result)
async def update_technician_skills(technician_user_id:str,body:TechnicianSkillsUpdate,user=Depends(current_user)):
    await require(user,'tuning.orders.assign')
    target=await db.users.find_one({'id':technician_user_id,'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'technician_skills':1,'technician_skills_revision':1})
    if not target:fail(404,'TECHNICIAN_NOT_FOUND','Active technician not found.')
    current_revision=target.get('technician_skills_revision',1)
    if body.revision!=current_revision:fail(409,'VERSION_CONFLICT','This technician profile changed. Reload before editing it.')
    revision_filter={'id':technician_user_id}
    if 'technician_skills_revision' in target:revision_filter['technician_skills_revision']=current_revision
    else:revision_filter['technician_skills_revision']={'$exists':False}
    next_revision=current_revision+1
    result=await db.users.update_one(revision_filter,{'$set':{
        'technician_skills':body.skills,'technician_skills_revision':next_revision,
        'technician_skills_updated_at':now()}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','This technician profile changed. Reload before editing it.')
    await audit(user,'technician.skills_updated','user',technician_user_id,
        before={'technician_skills':target.get('technician_skills',[]),'revision':current_revision},
        after={'technician_skills':body.skills,'revision':next_revision,'reason':body.reason})
    return {'ok':True,'id':technician_user_id,'technician_skills':body.skills,'technician_skills_revision':next_revision}

@router.get('/file-orders/{id}/history',response_model=list[Result])
async def file_history(id:str,user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Audit history is available to authorized staff only.')
    if 'audit.read' in permissions(user):await require(user,'audit.read')
    else:await require(user,'tuning.audit.read')
    order=await order_detail(id,user)
    ids=[id]+[a['id'] for a in order.get('assets',[])]
    return await db.audit_events.find({'entity_id':{'$in':ids},'action':{'$regex':'^(file_order\\.|file\\.|wallet\\.)'}},{'_id':0,'id':1,'created_at':1,'actor_user_id':1,'actor_name':1,'action':1,'entity_type':1,'entity_id':1}).sort('created_at',-1).limit(300).to_list(300)


@router.get('/file-orders/{id}/history/page',response_model=Result)
async def file_history_page(id:str,limit:int=Query(50,ge=1,le=100),cursor:str|None=Query(None,max_length=1100),user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Audit history is available to authorized staff only.')
    if 'audit.read' in permissions(user):await require(user,'audit.read')
    else:await require(user,'tuning.audit.read')
    order=await order_detail(id,user)
    entity_ids=[id]+[a['id'] for a in order.get('assets',[])]
    context=_file_history_cursor_context(id,user['id'],limit)
    after=_decode_file_history_cursor(cursor,context,user['id']) if cursor else None
    query={'entity_id':{'$in':entity_ids},'action':{'$regex':'^(file_order\\.|file\\.|wallet\\.)'}}
    if after:query={'$and':[query,_after_file_history_cursor(after['created_at'],after['id'])]}
    projection={'_id':0,'id':1,'created_at':1,'actor_user_id':1,'actor_name':1,'action':1,'entity_type':1,'entity_id':1}
    rows=await db.audit_events.find(query,projection).sort([('created_at',-1),('id',-1)]).limit(limit+1).to_list(limit+1)
    has_more=len(rows)>limit
    items=rows[:limit]
    next_cursor=_encode_file_history_cursor(items[-1],context,user['id']) if has_more and items else None
    return {'items':items,'next_cursor':next_cursor}


class FileOrderMessage(Input):
    body:str=Field(min_length=2,max_length=5000)
    kind:Literal['message','information_request','internal_note','reply']='message'
    reply_to_id:str|None=Field(default=None,max_length=100)

    @field_validator('body')
    @classmethod
    def trim_body(cls,value):
        value=value.strip()
        if len(value)<2:raise ValueError('Enter a message.')
        return value


@router.get('/file-orders/{id}/messages',response_model=Result)
async def file_order_messages(id:str,user=Depends(current_user)):
    order=await order_detail(id,user)
    query={'order_id':id}
    if not staff(user):query['customer_visible']=True
    messages=await db.file_order_messages.find(query,{'_id':0,'request_key':0,'request_hash':0}).sort([('created_at',1),('id',1)]).limit(500).to_list(500)
    messages=[{key:value for key,value in row.items() if key not in {'request_key','request_hash'}} for row in messages]
    answered={row.get('reply_to_id') for row in messages if row.get('kind')=='reply' and row.get('reply_to_id')}
    for message in messages:
        if message.get('kind')=='information_request':message['answered']=message['id'] in answered
    return {'messages':messages,'action_required':sum(1 for row in messages if row.get('kind')=='information_request' and row['id'] not in answered)}


@router.post('/file-orders/{id}/messages',response_model=Result)
async def create_file_order_message(id:str,body:FileOrderMessage,user=Depends(current_user),
                                    idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not isinstance(idempotency_key,str):idempotency_key=None
    order=await order_detail(id,user)
    is_staff=staff(user)
    if is_staff:
        await require(user,'file.write')
        if body.kind=='reply':fail(422,'INVALID_MESSAGE','Only the customer can answer an information request.')
        if body.reply_to_id:fail(422,'INVALID_MESSAGE','A staff message cannot reply to a customer request.')
        if body.kind=='information_request' and len(body.body.strip())<5:fail(422,'INVALID_MESSAGE','Information requests must include a clear question.')
        customer_visible=body.kind!='internal_note'
        message_kind=body.kind
    else:
        await customer_record(user,order['customer_id'],'file.write')
        if body.kind not in ('message','reply'):fail(403,'FORBIDDEN','Customers can send replies or messages only.')
        if body.reply_to_id:
            question=await db.file_order_messages.find_one({'id':body.reply_to_id,'order_id':id,
                'kind':'information_request','customer_visible':True},{'_id':0,'id':1})
            if not question:fail(404,'NOT_FOUND','Information request not found.')
            message_kind='reply'
        else:
            if body.kind=='reply':fail(422,'INVALID_MESSAGE','Choose the information request you are answering.')
            message_kind='message'
        customer_visible=True
    request_filter=None
    request_hash=None
    if idempotency_key is not None:
        if not 8<=len(idempotency_key)<=120:fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
        request_filter={'request_key':digest(user['id']+':file-order-message:'+id+':'+idempotency_key)}
        request_hash=digest(f'{id}\0{message_kind}\0{body.body}\0{body.reply_to_id or ""}')
        existing=await db.file_order_messages.find_one(request_filter,{'_id':0,'id':1,'order_id':1,'customer_id':1,
            'author_id':1,'author_name':1,'kind':1,'body':1,'reply_to_id':1,'customer_visible':1,'created_at':1,'request_hash':1})
        if existing:
            if (existing.get('order_id')!=id or existing.get('customer_id')!=order['customer_id']
                    or existing.get('author_id')!=user['id'] or existing.get('request_hash')!=request_hash):
                fail(409,'REQUEST_CONFLICT','This request identifier was used for a different message.')
            return {key:value for key,value in existing.items() if key not in {'request_key','request_hash'}}
    if not is_staff and body.reply_to_id:
        if await db.file_order_messages.find_one({'reply_to_id':body.reply_to_id},{'_id':0,'id':1}):
            fail(409,'REQUEST_ALREADY_ANSWERED','This information request already has a reply.')
    row=document(order_id=id,customer_id=order['customer_id'],kind=message_kind,body=body.body.strip(),
        reply_to_id=body.reply_to_id or None,customer_visible=customer_visible,author_id=user['id'],author_name=user.get('name',''))
    if request_filter:row.update(request_key=request_filter['request_key'],request_hash=request_hash)
    try:await db.file_order_messages.insert_one(row.copy())
    except DuplicateKeyError:
        if not request_filter:raise
        existing=await db.file_order_messages.find_one(request_filter,{'_id':0,'id':1,'order_id':1,'customer_id':1,
            'author_id':1,'author_name':1,'kind':1,'body':1,'reply_to_id':1,'customer_visible':1,'created_at':1,'request_hash':1})
        if (not existing or existing.get('order_id')!=id or existing.get('customer_id')!=order['customer_id']
                or existing.get('author_id')!=user['id'] or existing.get('request_hash')!=request_hash):
            fail(409,'REQUEST_CONFLICT','This request identifier was used for a different message.')
        return {key:value for key,value in existing.items() if key not in {'request_key','request_hash'}}
    await db.file_orders.update_one({'id':id},{'$set':{'updated_at':row['created_at']},'$inc':{'record_version':1}})
    if message_kind=='information_request':
        customer=await db.customers.find_one({'id':order['customer_id'],'status':'active','notification_in_app':{'$ne':False}},
            {'_id':0,'id':1})
        if customer:
            notice=document(customer_id=order['customer_id'],kind='file_order_question',title=order.get('order_no') or id,
                order_id=id,order_no=order.get('order_no'),message_id=row['id'],customer_message=row['body'],
                channel='in_app',status='available',dedupe_key=f"file-order-question:{id}:{row['id']}",read_by=[])
            await db.notifications.update_one({'dedupe_key':notice['dedupe_key']},{'$setOnInsert':notice},upsert=True)
            from mobile_push import queue_notice_push
            await queue_notice_push(notice,order['customer_id'])
    await audit(user,'file_order.message_created','file_order',id,after={'message_id':row['id'],'kind':message_kind})
    return {key:value for key,value in row.items() if key not in {'request_key','request_hash'}}

@router.post('/file-orders/{id}/claim',response_model=Result)
async def claim(id:str,user=Depends(current_user)):
    if 'technician' not in user.get('roles',[]):fail(403,'TECHNICIAN_REQUIRED','Only an authorized Technician can claim unassigned work.')
    await require(user,'tuning.orders.claim');await require(user,'tuning.files.work');await require(user,'file.read')
    order=await db.file_orders.find_one({'id':id},{'_id':0})
    if not order:fail(404,'NOT_FOUND','Order not found.')
    if order['status'] not in CLAIMABLE_ORDER_STATUSES:fail(409,'ORDER_NOT_FUNDED','Only submitted, funded work can be claimed.')
    if customer_revision_review_only(order):fail(409,'REVISION_REVIEW_REQUIRED','A manager must review the customer revision request before work can be claimed.')
    if order.get('assigned_user_id') and order['assigned_user_id']!=user['id']:
        fail(409,'ALREADY_ASSIGNED','This order is assigned to another technician.')
    if order.get('assigned_user_id')==user['id'] and order['status']=='working':return await order_detail(id,user)
    technician=await db.users.find_one({'id':user['id'],'status':'active','roles':'technician'},
        {'_id':0,'technician_skills':1}) or user
    eligibility_error=order_skill_configuration_error(order,technician)
    if eligibility_error=='TECHNICIAN_SKILLS_UNCONFIGURED':
        fail(409,eligibility_error,'This service has no configured technician skills. A Tuning Manager must assign it manually.')
    if eligibility_error:
        fail(409,eligibility_error,'Your technician profile does not include every skill required for this order.')
    changed=await db.file_orders.update_one({'id':id,'status':order['status'],'record_version':order.get('record_version',1),
        '$or':[{'assigned_user_id':None},{'assigned_user_id':{'$exists':False}},{'assigned_user_id':user['id']}]},
        {'$set':{'status':'working','assigned_user_id':user['id'],'updated_at':now()},'$inc':{'record_version':1},
         **order_status_history_push(order['status'],'working',user,'Claimed by the assigned technician.')})
    if not changed.modified_count:fail(409,'ALREADY_ASSIGNED','This order changed or was assigned to another technician.')
    await create_file_order_status_notice(order,order['status'],'working',order.get('record_version',1)+1)
    await audit(user,'file_order.assigned','file_order',id,before={'assigned_user_id':order.get('assigned_user_id'),'status':order['status']},
        after={'assigned_user_id':user['id'],'status':'working','claim':True})
    return await order_detail(id,user)


class Assignment(Input):
    technician_user_id:str=Field(min_length=1,max_length=100)
    reason:str=Field(min_length=3,max_length=1000)


@router.post('/file-orders/{id}/assign',response_model=Result)
async def assign(id:str,body:Assignment,user=Depends(current_user)):
    await require(user,'tuning.orders.assign')
    await order_detail(id,user)
    order=await db.file_orders.find_one({'id':id},{'_id':0})
    if not order:fail(404,'NOT_FOUND','Order not found.')
    target=await db.users.find_one({'id':body.technician_user_id,'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'technician_skills':1})
    if not target:fail(422,'INVALID_TECHNICIAN','Select an active technician.')
    if order.get('status') not in ('submitted','working','revision_requested','partially_fulfilled'):fail(409,'INVALID_STATE','This order cannot be assigned in its current state.')
    if customer_revision_review_only(order):fail(409,'REVISION_REVIEW_REQUIRED','A manager must review the customer revision request before assigning work.')
    if order.get('technician_skills_configured') is True and not technician_is_qualified(
            required_order_skills(order),target.get('technician_skills',[]),configured=True):
        fail(422,'TECHNICIAN_SKILL_MISMATCH','The selected technician does not have every skill required for this order.')
    previous=order.get('assigned_user_id')
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'status':order['status']},{'$set':{'status':'working','assigned_user_id':target['id'],'updated_at':now()},'$inc':{'record_version':1},
        **order_status_history_push(order['status'],'working',user,body.reason,evidence={'technician_user_id':target['id']})})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before assigning it.')
    await create_file_order_status_notice(order,order['status'],'working',order.get('record_version',1)+1,'Your order is being processed.')
    await audit(user,'file_order.assigned','file_order',id,before={'assigned_user_id':previous},after={'assigned_user_id':target['id'],'reason':body.reason})
    await event('file_order.assigned',order['customer_id'],id)
    return {'ok':True,'id':id,'assigned_user_id':target['id'],'assigned_user_name':target['name'],'status':'working'}


HOLDABLE_ORDER_STATUSES={'submitted','working','quality_review','revision_requested','partially_fulfilled'}


class HoldAction(Input):
    reason:str=Field(min_length=5,max_length=2000)
    customer_message:str=Field(default='',max_length=500)

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('A meaningful hold reason is required.')
        return value


class ResumeAction(Input):
    reason:str=Field(min_length=3,max_length=1000)
    customer_message:str=Field(default='',max_length=500)

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):
        value=value.strip()
        if len(value)<3:raise ValueError('A meaningful resume reason is required.')
        return value


class EscalationAction(Input):
    reason:str=Field(min_length=5,max_length=2000)

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('A meaningful escalation reason is required.')
        return value


class EscalationResolution(Input):
    reason:str=Field(min_length=5,max_length=2000)

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('A meaningful resolution reason is required.')
        return value


@router.post('/file-orders/{id}/hold',response_model=Result)
async def hold_file_order(id:str,body:HoldAction,user=Depends(current_user)):
    order=await order_detail(id,user)
    await require(user,'tuning.orders.manage')
    if order.get('status') not in HOLDABLE_ORDER_STATUSES:
        fail(409,'INVALID_HOLD_STATE','Only active submitted work can be placed on hold.')
    if not any(item.get('state') not in ('fulfilled','cancelled') for item in order.get('items',[])):
        fail(409,'NO_ACTIVE_WORK','This order has no active work to place on hold.')
    held_at=now()
    message=body.customer_message.strip()
    update={'$set':{'status':'on_hold','held_from_status':order['status'],'hold_reason':body.reason.strip(),
        'held_by':user['id'],'held_at':held_at,'updated_at':held_at},'$inc':{'record_version':1},
        **order_status_history_push(order['status'],'on_hold',user,body.reason.strip(),message)}
    changed=await db.file_orders.update_one({'id':id,'status':order['status'],
        'record_version':order.get('record_version',1)},update)
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before placing it on hold.')
    await create_file_order_status_notice(order,order['status'],'on_hold',order.get('record_version',1)+1,
        message or 'Work on your order is temporarily on hold.')
    await audit(user,'file_order.held','file_order',id,before={'status':order['status']},
        after={'status':'on_hold','reason':body.reason.strip()})
    return {'ok':True,'id':id,'status':'on_hold'}


@router.post('/file-orders/{id}/resume',response_model=Result)
async def resume_file_order(id:str,body:ResumeAction,user=Depends(current_user)):
    order=await order_detail(id,user)
    await require(user,'tuning.orders.manage')
    held_from_status=order.get('held_from_status')
    if order.get('status')!='on_hold' or held_from_status not in HOLDABLE_ORDER_STATUSES:
        fail(409,'INVALID_RESUME_STATE','This order is not on hold or its previous state is invalid.')
    resume_status=order_status_after_items(order.get('items',[]),held_from_status)
    resumed_at=now()
    message=body.customer_message.strip()
    update={'$set':{'status':resume_status,'updated_at':resumed_at},'$inc':{'record_version':1},
        '$unset':{'held_from_status':'','hold_reason':'','held_by':'','held_at':''},
        **order_status_history_push('on_hold',resume_status,user,body.reason.strip(),message)}
    changed=await db.file_orders.update_one({'id':id,'status':'on_hold',
        'record_version':order.get('record_version',1)},update)
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before resuming it.')
    await create_file_order_status_notice(order,'on_hold',resume_status,order.get('record_version',1)+1,
        message or 'Work on your order has resumed.')
    await audit(user,'file_order.resumed','file_order',id,before={'status':'on_hold'},
        after={'status':resume_status,'reason':body.reason.strip()})
    return {'ok':True,'id':id,'status':resume_status}


@router.post('/file-orders/{id}/escalate',response_model=Result)
async def escalate_file_order(id:str,body:EscalationAction,user=Depends(current_user)):
    order=await order_detail(id,user)
    if not staff(user):fail(403,'STAFF_REQUIRED','Only assigned staff can escalate file-service work.')
    if 'tuning.orders.manage' not in permissions(user):
        await require(user,'tuning.files.work')
        if order.get('assigned_user_id')!=user['id']:
            fail(403,'ASSIGNMENT_REQUIRED','Technicians can escalate only work assigned to them.')
    if order.get('status') in ('draft','cancelled','fulfilled'):
        fail(409,'INVALID_ESCALATION_STATE','Only active file-service work can be escalated.')
    if order.get('escalation_status')=='open':
        fail(409,'ESCALATION_ALREADY_OPEN','Resolve the current escalation before opening another.')
    escalated_at=now()
    entry=document(status='open',reason=body.reason.strip(),actor_user_id=user['id'],actor_name=user.get('name',''),occurred_at=escalated_at)
    update={'$set':{'escalation_status':'open','escalation_reason':body.reason.strip(),'escalated_by':user['id'],
        'escalated_at':escalated_at,'updated_at':escalated_at},'$inc':{'record_version':1},
        '$push':{'escalation_history':{'$each':[entry],'$slice':-100}}}
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'escalation_status':{'$ne':'open'}},update)
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before escalating it.')
    await audit(user,'file_order.escalated','file_order',id,after={'reason':body.reason.strip()})
    return {'ok':True,'id':id,'escalation_status':'open'}


@router.post('/file-orders/{id}/resolve-escalation',response_model=Result)
async def resolve_file_order_escalation(id:str,body:EscalationResolution,user=Depends(current_user)):
    order=await order_detail(id,user)
    await require(user,'tuning.orders.manage')
    if order.get('escalation_status')!='open':
        fail(409,'NO_OPEN_ESCALATION','This order has no open escalation.')
    resolved_at=now()
    entry=document(status='resolved',reason=body.reason.strip(),actor_user_id=user['id'],actor_name=user.get('name',''),occurred_at=resolved_at)
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'escalation_status':'open'},{'$set':{'escalation_status':'resolved','escalation_resolution':body.reason.strip(),
            'escalation_resolved_by':user['id'],'escalation_resolved_at':resolved_at,'updated_at':resolved_at},
        '$inc':{'record_version':1},'$push':{'escalation_history':{'$each':[entry],'$slice':-100}}})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before resolving its escalation.')
    await audit(user,'file_order.escalation_resolved','file_order',id,after={'reason':body.reason.strip()})
    return {'ok':True,'id':id,'escalation_status':'resolved'}

class Fulfil(Input):
    item_id:str
    asset_id:str
    note:str=Field(min_length=3,max_length=2000)

@router.post('/file-orders/{id}/fulfil',response_model=Result)
async def fulfil(id:str,body:Fulfil,user=Depends(current_user)):
    await require(user,'tuning.files.work');order=await order_detail(id,user)
    if order.get('status')=='on_hold':fail(409,'ORDER_ON_HOLD','A manager must resume this order before work can be submitted.')
    if order.get('assigned_user_id')!=user['id']:fail(403,'ASSIGNMENT_REQUIRED','Only the assigned technician can submit work for quality review.')
    asset=await db.file_assets.find_one({'id':body.asset_id,'order_id':id,'customer_id':order['customer_id'],'role':'output','status':'clean','is_deleted':False},{'_id':0})
    if not asset or not is_return_file_asset(asset):fail(409,'CLEAN_OUTPUT_REQUIRED','A clean return file linked to this order is required.')
    items=order.get('items',[]);item=next((i for i in items if i['id']==body.item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    if not file_asset_matches_item(asset,body.item_id,len(items)):
        fail(409,'OUTPUT_ITEM_MISMATCH','The output file belongs to a different service item.')
    if item.get('state')=='quality_review' and item.get('review_asset_id')==body.asset_id:return {'ok':True,'already_submitted':True}
    if item.get('state') not in ('draft','working','revision_requested'):fail(409,'INVALID_STATE','This item is not ready for a quality review.')
    review={**item.get('quality_review',{}),'submitted_by':user['id'],'submitted_at':now(),'asset_id':body.asset_id,
        'technician_note':body.note,'revision_number':item.get('revision_count',0),'decision':None}
    new_items=[{**i,'state':'quality_review','review_asset_id':body.asset_id,'quality_review':review} if i['id']==body.item_id else i for i in items]
    next_status=order_status_after_items(new_items,order.get('status'))
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1)},
        {'$set':{'items':new_items,'status':next_status,'updated_at':now()},'$inc':{'record_version':1},
         **order_status_history_push(order['status'],next_status,user,body.note,evidence={'item_id':body.item_id,'asset_id':body.asset_id})})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed. Reload before submitting work.')
    await create_file_order_status_notice(order,order['status'],next_status,order.get('record_version',1)+1,'Your order has moved to quality review.')
    await audit(user,'file_order.quality_review_requested','file_order',id,after={'item_id':body.item_id,'asset_id':body.asset_id,'note':body.note})
    await event('file_order.quality_review_requested',order['customer_id'],id)
    return {'ok':True,'item_id':body.item_id,'status':'quality_review'}


class QualityDecision(Input):
    action:Literal['approve','request_revision']
    reason:str=Field(min_length=5,max_length=2000)
    checklist:list[str]=Field(default_factory=list,max_length=20)

    @field_validator('checklist')
    @classmethod
    def normalize_checklist(cls,items):
        normalized=[]
        for item in items:
            value=item.strip()
            if not value or len(value)>300:
                raise ValueError('Checklist items must contain 1–300 characters.')
            normalized.append(value)
        if len({item.casefold() for item in normalized})!=len(normalized):
            raise ValueError('Checklist items must be unique.')
        return normalized

    @model_validator(mode='after')
    def revision_requires_checklist(self):
        if self.action=='request_revision' and not self.checklist:
            raise ValueError('Add at least one requested revision check.')
        return self


class CustomerRevisionRequest(Input):
    reason:str=Field(min_length=15,max_length=2000)
    issue_type:Literal['performance','read_write','vehicle_fault','other']='other'

    @field_validator('reason')
    @classmethod
    def validate_reason(cls,value):
        value=value.strip()
        if len(value)<15:raise ValueError('Describe the file problem in at least 15 characters.')
        return value


class CustomerRevisionDecision(Input):
    request_id:str=Field(min_length=1,max_length=100)
    action:Literal['approve_included','require_quote','decline']
    reason:str=Field(min_length=5,max_length=2000)

    @field_validator('reason')
    @classmethod
    def validate_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('Add a review reason.')
        return value


class CustomerRevisionQuote(Input):
    amount_tokens:int=Field(gt=0,le=1000000)
    reason:str=Field(min_length=5,max_length=2000)

    @field_validator('reason')
    @classmethod
    def validate_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('Describe the quoted revision work.')
        return value


class CustomerRevisionQuoteResponse(Input):
    request_id:str=Field(min_length=1,max_length=100)
    quote_version:int=Field(ge=1)
    action:Literal['accept_quote','decline_quote']

    @field_validator('quote_version',mode='before')
    @classmethod
    def require_integer_quote_version(cls,value):
        if isinstance(value,bool) or not isinstance(value,int):
            raise ValueError('Quote version must be an integer.')
        return value


@router.post('/file-orders/{id}/items/{item_id}/revision-requests',response_model=Result)
async def request_customer_revision(id:str,item_id:str,body:CustomerRevisionRequest,user=Depends(current_user)):
    if staff(user):fail(403,'CUSTOMER_REQUIRED','Only the customer can create a customer revision request.')
    order=await order_detail(id,user)
    await customer_record(user,order['customer_id'],'file.write')
    if order.get('status') in ('cancelled','draft'):fail(409,'INVALID_STATE','Revision requests are available only for delivered service items.')
    item=next((row for row in order.get('items',[]) if row.get('id')==item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    if item.get('state')!='fulfilled' or not item.get('delivery_asset_id'):
        fail(409,'NOT_DELIVERED','Only delivered service items can be revised.')
    requests=item.get('customer_revision_requests',[])
    if not isinstance(requests,list):requests=[]
    if customer_revision_request_is_open(item):
        fail(409,'REVISION_REQUEST_OPEN','This service item already has an open revision request.')
    pending_refund=await db.refund_requests.find_one({'order_id':id,'item_id':item_id,
        'status':{'$in':['pending','pending_approval']}},{'_id':0,'id':1})
    if pending_refund:fail(409,'REFUND_REVIEW_OPEN','A revision request cannot be opened while this item has a refund under review.')
    asset=await db.file_assets.find_one({'id':item['delivery_asset_id'],'order_id':id,
        'customer_id':order['customer_id'],'role':'output','status':'clean','is_deleted':False},
        {'_id':0,'id':1,'item_id':1,'version_no':1,'role':1,'category':1})
    if not asset or not is_return_file_asset(asset) or not file_asset_matches_item(asset,item_id,len(order.get('items',[]))):
        fail(409,'DELIVERY_UNAVAILABLE','The delivered output is not currently available for revision review.')
    # Delivered-file problems are automatically included aftercare: reopen
    # without a quote, token reservation, or fresh charge. New delivery must
    # still pass malware scanning and independent MFA quality review.
    try:revision_number=max(0,int(item.get('revision_count',0) or 0))+1
    except (TypeError,ValueError):revision_number=1
    request=document(status='approved',kind='delivered_file_problem',
        reason=body.reason.strip(),issue_type=body.issue_type,requested_by=user['id'],requested_at=now(),
        output_asset_id=asset['id'],output_version_no=asset.get('version_no'),
        included=True,billing_status='included',additional_charge_tokens=0,
        revision_number=revision_number)
    updated_item={**item,'state':'revision_requested','review_asset_id':None,
        'revision_count':revision_number,
        'customer_revision_requests':requests+[request]}
    items=[updated_item if row.get('id')==item_id else row for row in order['items']]
    next_status=order_status_after_items(items,order.get('status'))
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'items':{'$elemMatch':{'id':item_id,'state':'fulfilled'} }},
        {'$set':{'items':items,'status':next_status,'updated_at':now()},
         '$unset':{'closed_at':''},'$inc':{'record_version':1},
         **order_status_history_push(order['status'],next_status,user,body.reason,
             'Your free file revision is being processed.',{'item_id':item_id,'request_id':request['id'],
                 'free_revision':True,'output_version_no':asset.get('version_no')})})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The delivered item changed. Reload and try again.')
    await create_file_order_status_notice(order,order['status'],next_status,order.get('record_version',1)+1,
        'Your free file revision is being processed.')
    await audit(user,'file_order.customer_revision_requested','file_order',id,
        after={'item_id':item_id,'request_id':request['id'],'reason':body.reason.strip(),
            'output_version_no':asset.get('version_no')})
    await event('file_order.customer_revision_requested',order['customer_id'],id)
    return {'ok':True,'item_id':item_id,'request_id':request['id'],
            'status':'approved','order_status':next_status,
            'included':True,'additional_charge_tokens':0}


@router.post('/file-orders/{id}/items/{item_id}/revision-requests/decision',response_model=Result)
async def decide_customer_revision(id:str,item_id:str,body:CustomerRevisionDecision,user=Depends(current_user)):
    await require(user,'tuning.orders.manage')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to review a customer revision request.')
    order=await order_detail(id,user)
    item=next((row for row in order.get('items',[]) if row.get('id')==item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    requests=item.get('customer_revision_requests',[])
    requests=list(requests) if isinstance(requests,list) else []
    if not requests or requests[-1].get('id')!=body.request_id or requests[-1].get('status')!='pending':
        fail(409,'REVISION_REQUEST_CHANGED','This customer revision request is no longer awaiting review.')
    request={**requests[-1],'reviewed_by':user['id'],'reviewed_at':now(),
        'review_reason':body.reason.strip(),'decision':body.action}
    updated_item=dict(item)
    if request.get('kind')=='delivered_file_problem' and body.action=='require_quote':
        fail(409,'FREE_FILE_REVISION','Delivered-file problem revisions are always free.')
    if body.action=='approve_included':
        try:revision_number=max(0,int(item.get('revision_count',0) or 0))+1
        except (TypeError,ValueError):revision_number=1
        request.update(status='approved',included=True,billing_status='included',additional_charge_tokens=0,
            revision_number=revision_number)
        updated_item.update(state='revision_requested',review_asset_id=None,revision_count=revision_number)
    elif body.action=='require_quote':
        request.update(status='awaiting_quote',included=False,billing_status='quote_required',additional_charge_tokens=None)
    else:
        request.update(status='declined',included=False,billing_status='no_work_authorized')
    requests[-1]=request
    updated_item['customer_revision_requests']=requests
    items=[updated_item if row.get('id')==item_id else row for row in order['items']]
    next_status=order_status_after_items(items,order.get('status'))
    customer_message={
        'approve_included':'Your included revision was approved and assigned for rework.',
        'require_quote':'A quote is required before this revision can proceed.',
        'decline':'Your revision request was declined after review.'}[body.action]
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'items':{'$elemMatch':{'id':item_id,'customer_revision_requests':{'$elemMatch':{'id':body.request_id,'status':'pending'}}}}},
        {'$set':{'items':items,'status':next_status,'updated_at':now()},'$inc':{'record_version':1},
         **order_status_history_push(order['status'],next_status,user,body.reason,customer_message,
             {'item_id':item_id,'request_id':body.request_id,'decision':body.action})})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The customer revision request changed. Reload and retry.')
    await create_file_order_status_notice(order,order['status'],next_status,order.get('record_version',1)+1,customer_message)
    await audit(user,'file_order.customer_revision_decided','file_order',id,
        before={'item_id':item_id,'request_id':body.request_id,'status':'pending'},
        after={'item_id':item_id,'request_id':body.request_id,'status':request['status'],
            'decision':body.action,'included':request.get('included'),'review_reason':body.reason.strip()})
    await event('file_order.customer_revision_decided',order['customer_id'],id)
    return {'ok':True,'item_id':item_id,'request_id':body.request_id,'status':request['status'],
        'order_status':next_status,'revision_number':request.get('revision_number')}


@router.post('/file-orders/{id}/items/{item_id}/revision-requests/quote',response_model=Result)
async def issue_customer_revision_quote(id:str,item_id:str,body:CustomerRevisionQuote,user=Depends(current_user)):
    await require(user,'tuning.orders.manage')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to issue a customer revision quote.')
    order=await order_detail(id,user)
    item=next((row for row in order.get('items',[]) if row.get('id')==item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    requests=item.get('customer_revision_requests',[])
    requests=list(requests) if isinstance(requests,list) else []
    if not requests or requests[-1].get('status') not in ('awaiting_quote','quote_issued'):
        fail(409,'REVISION_QUOTE_UNAVAILABLE','This revision request is not waiting for a quote.')
    quote_version=max(0,int(requests[-1].get('quote_version',0) or 0))+1
    issued_at=now()
    quote=document(version=quote_version,amount_tokens=body.amount_tokens,reason=body.reason.strip(),
        issued_by=user['id'],issued_at=issued_at)
    request={**requests[-1],'status':'quote_issued','billing_status':'quote_offered',
        'quote_version':quote_version,'quote_amount_tokens':body.amount_tokens,
        'quote_reason':body.reason.strip(),'quote_issued_by':user['id'],'quote_issued_at':issued_at,
        'quote_history':(requests[-1].get('quote_history',[])+[quote])[-20:]}
    requests[-1]=request
    items=[{**row,'customer_revision_requests':requests} if row.get('id')==item_id else row
        for row in order.get('items',[])]
    changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'items':{'$elemMatch':{'id':item_id,'customer_revision_requests':{'$elemMatch':{'id':request['id'],
            'status':{'$in':['awaiting_quote','quote_issued']}}}}}},
        {'$set':{'items':items,'updated_at':issued_at},'$inc':{'record_version':1}})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','The revision request changed. Reload before issuing a quote.')
    await create_file_order_status_notice(order,order['status'],order['status'],order.get('record_version',1)+1,
        'A token quote is ready for your requested revision.')
    await audit(user,'file_order.customer_revision_quote_issued','file_order',id,
        after={'item_id':item_id,'request_id':request['id'],'quote_version':quote_version,
            'amount_tokens':body.amount_tokens,'reason':body.reason.strip()})
    await event('file_order.customer_revision_quote_issued',order['customer_id'],id)
    return {'ok':True,'item_id':item_id,'request_id':request['id'],'status':'quote_issued',
        'quote_version':quote_version,'amount_tokens':body.amount_tokens}


@router.post('/file-orders/{id}/items/{item_id}/revision-requests/response',response_model=Result)
async def respond_to_customer_revision_quote(id:str,item_id:str,body:CustomerRevisionQuoteResponse,user=Depends(current_user)):
    if staff(user):fail(403,'CUSTOMER_REQUIRED','Only the customer can respond to a revision quote.')
    order=await order_detail(id,user)
    await customer_record(user,order['customer_id'],'file.write')
    item=next((row for row in order.get('items',[]) if row.get('id')==item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    latest=latest_customer_revision_request(item)
    if latest.get('id')!=body.request_id:fail(409,'REVISION_REQUEST_CHANGED','This revision quote is no longer current.')
    if not quote_version_matches(latest,body.quote_version):
        fail(409,'REVISION_QUOTE_CHANGED','This quote was updated. Reload the order before responding.')
    if body.action=='decline_quote':
        if latest.get('status')=='declined' and latest.get('billing_status')=='quote_declined':
            return {'ok':True,'already_declined':True,'status':'declined'}
        if latest.get('status')!='quote_issued':fail(409,'REVISION_QUOTE_UNAVAILABLE','This quote is no longer awaiting a response.')
        request={**latest,'status':'declined','billing_status':'quote_declined','declined_at':now(),
            'declined_by':user['id']}
        requests=item.get('customer_revision_requests',[])
        requests=list(requests) if isinstance(requests,list) else []
        requests[-1]=request
        items=[{**row,'customer_revision_requests':requests} if row.get('id')==item_id else row
            for row in order.get('items',[])]
        changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
            'items':{'$elemMatch':{'id':item_id,'customer_revision_requests':{'$elemMatch':{'id':body.request_id,
                'status':'quote_issued'}}}}},{'$set':{'items':items,'updated_at':now()},'$inc':{'record_version':1}})
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','The revision quote changed. Reload before responding.')
        await audit(user,'file_order.customer_revision_quote_declined','file_order',id,
            after={'item_id':item_id,'request_id':body.request_id,'quote_version':latest.get('quote_version')})
        await event('file_order.customer_revision_quote_declined',order['customer_id'],id)
        return {'ok':True,'status':'declined'}

    async def commit(session):
        current=await db.file_orders.find_one({'id':id,'customer_id':order['customer_id']},{'_id':0},session=session)
        if not current:fail(404,'NOT_FOUND','Order not found.')
        current_item=next((row for row in current.get('items',[]) if row.get('id')==item_id),None)
        if not current_item:fail(404,'NOT_FOUND','Order item not found.')
        request=latest_customer_revision_request(current_item)
        if request.get('id')!=body.request_id:fail(409,'REVISION_REQUEST_CHANGED','This revision quote is no longer current.')
        if not quote_version_matches(request,body.quote_version):
            fail(409,'REVISION_QUOTE_CHANGED','This quote was updated. Reload the order before responding.')
        if request.get('status')=='accepted' and request.get('billing_status')=='reserved':
            return {'ok':True,'already_accepted':True,'status':'accepted','amount_tokens':request.get('quote_amount_tokens')}
        if request.get('status')!='quote_issued' or request.get('billing_status')!='quote_offered':
            fail(409,'REVISION_QUOTE_UNAVAILABLE','This quote is no longer awaiting a response.')
        if current_item.get('state')!='fulfilled':fail(409,'INVALID_STATE','Only a delivered item can accept a revision quote.')
        pending_refund=await db.refund_requests.find_one({'order_id':id,'item_id':item_id,
            'status':{'$in':['pending','pending_approval']}},{'_id':0,'id':1},session=session)
        if pending_refund:fail(409,'REFUND_REVIEW_OPEN','A quote cannot be accepted while a refund is under review.')
        try:
            amount=int(request.get('quote_amount_tokens',0) or 0)
            revision_number=max(0,int(current_item.get('revision_count',0) or 0))+1
        except (TypeError,ValueError):fail(409,'INVALID_QUOTE','The quoted token amount is invalid.')
        if amount<=0:fail(409,'INVALID_QUOTE','The quoted token amount is invalid.')
        cid=current['customer_id']
        reserved=await db.wallets.update_one({'customer_id':cid,'available':{'$gte':amount}},
            {'$inc':{'available':-amount,'reserved':amount,'record_version':1}},session=session)
        if not reserved.matched_count:fail(409,'INSUFFICIENT_TOKENS','There are not enough available tokens to accept this quote.')
        await db.wallet_entries.insert_one(document(customer_id=cid,type='hold',amount_tokens=amount,reference_id=id,
            item_id=item_id,idempotency_key=f'revision-reserve:{id}:{item_id}:{body.request_id}',created_by=user['id']),session=session)
        accepted_at=now()
        request={**request,'status':'accepted','billing_status':'reserved','accepted_by':user['id'],
            'accepted_at':accepted_at,'additional_charge_tokens':amount,'revision_number':revision_number}
        requests=current_item.get('customer_revision_requests',[])
        requests=list(requests) if isinstance(requests,list) else []
        requests[-1]=request
        updated_item={**current_item,'state':'revision_requested','review_asset_id':None,
            'revision_count':revision_number,'customer_revision_requests':requests}
        items=[updated_item if row.get('id')==item_id else row for row in current['items']]
        next_status=order_status_after_items(items,current.get('status'))
        saved=await db.file_orders.update_one({'id':id,'record_version':current.get('record_version',1),
            'items':{'$elemMatch':{'id':item_id,'state':'fulfilled','customer_revision_requests':{'$elemMatch':{
                'id':body.request_id,'status':'quote_issued'}}}}},
            {'$set':{'items':items,'status':next_status,'updated_at':accepted_at},'$inc':{'record_version':1},
             **order_status_history_push(current.get('status'),next_status,user,
                'Customer accepted the revision quote.','Your accepted revision quote is reserved and work can proceed.',
                {'item_id':item_id,'request_id':body.request_id,'quote_version':request.get('quote_version'),
                 'amount_tokens':amount})},session=session)
        if not saved.modified_count:fail(409,'VERSION_CONFLICT','The revision quote changed. Reload before responding.')
        await create_file_order_status_notice(current,current.get('status'),next_status,
            current.get('record_version',1)+1,'Your accepted revision quote is reserved and work can proceed.',session=session)
        await audit(user,'file_order.customer_revision_quote_accepted','file_order',id,
            after={'item_id':item_id,'request_id':body.request_id,'quote_version':request.get('quote_version'),
                'amount_tokens':amount},session=session)
        await event('file_order.customer_revision_quote_accepted',cid,id,session)
        return {'ok':True,'status':'accepted','order_status':next_status,'amount_tokens':amount}
    return await transaction(commit)


@router.post('/file-orders/{id}/items/{item_id}/quality-review',response_model=Result)
async def quality_review(id:str,item_id:str,body:QualityDecision,user=Depends(current_user)):
    await require(user,'tuning.quality.review')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required for quality review.')
    order=await order_detail(id,user)
    if order.get('status')=='on_hold':fail(409,'ORDER_ON_HOLD','A manager must resume this order before quality review can continue.')
    item=next((i for i in order.get('items',[]) if i['id']==item_id),None)
    if not item:fail(404,'NOT_FOUND','Order item not found.')
    if item.get('state')=='fulfilled' and body.action=='approve':return {'ok':True,'already_approved':True}
    if item.get('state')!='quality_review':fail(409,'INVALID_STATE','This item is not awaiting quality review.')
    if item.get('quality_review',{}).get('submitted_by')==user['id'] or order.get('assigned_user_id')==user['id']:
        fail(403,'INDEPENDENT_REVIEW_REQUIRED','The assigned technician cannot review their own work.')
    asset_id=item.get('review_asset_id')
    asset=await db.file_assets.find_one({'id':asset_id,'order_id':id,'customer_id':order['customer_id'],'role':'output','status':'clean','is_deleted':False},{'_id':0,'id':1,'version_no':1,'role':1,'category':1})
    if not asset or not is_return_file_asset(asset):fail(409,'CLEAN_OUTPUT_REQUIRED','The proposed return file is no longer cleared for release.')
    try:current_revision=max(0,int(item.get('revision_count',0) or 0))
    except (TypeError,ValueError):current_revision=0
    revision_number=current_revision+1
    review_entry={'reviewer_id':user['id'],'reviewed_at':now(),'action':body.action,'reason':body.reason,'asset_id':asset_id,
        'assigned_technician_id':order.get('assigned_user_id'),'output_version_no':asset.get('version_no'),
        'revision_number':revision_number if body.action=='request_revision' else item.get('quality_review',{}).get('revision_number',current_revision)}
    if body.action=='request_revision':
        review_entry['checklist']=body.checklist
        review_entry['additional_charge_tokens']=0
        review_entry['billing_status']='no_additional_charge'
        items=[{**i,'state':'revision_requested','review_asset_id':None,'revision_count':revision_number,
            'quality_review_history':i.get('quality_review_history',[])+[{**i.get('quality_review',{}),**review_entry}]}
            if i['id']==item_id else i for i in order['items']]
        next_status=order_status_after_items(items,order.get('status'))
        changed=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),'items.id':item_id,'items.state':'quality_review'},
            {'$set':{'items':items,'status':next_status,'updated_at':now()},'$inc':{'record_version':1},
             **order_status_history_push(order['status'],next_status,user,body.reason,body.reason,evidence={'item_id':item_id,'asset_id':asset_id,
                 'revision_number':revision_number,'checklist':body.checklist})})
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','The item changed during review. Reload before deciding.')
        await create_file_order_status_notice(order,order['status'],next_status,order.get('record_version',1)+1,body.reason)
        await audit(user,'file_order.revision_requested','file_order',id,after={'item_id':item_id,'revision_number':revision_number,
            'reason':body.reason,'checklist':body.checklist,'additional_charge_tokens':0})
        await event('file_order.revision_requested',order['customer_id'],id)
        return {'ok':True,'item_id':item_id,'status':'revision_requested'}

    async def commit(session):
        current=await db.file_orders.find_one({'id':id},{'_id':0},session=session)
        current_item=next((i for i in current.get('items',[]) if i['id']==item_id),None)
        if not current_item:fail(404,'NOT_FOUND','Order item not found.')
        if current_item.get('state')=='fulfilled':return {'ok':True,'already_approved':True}
        if current_item.get('state')!='quality_review' or current_item.get('review_asset_id')!=asset_id:
            fail(409,'VERSION_CONFLICT','The proposed work changed during review.')
        clean=await db.file_assets.find_one({'id':asset_id,'order_id':id,'customer_id':current['customer_id'],'role':'output','status':'clean','is_deleted':False},{'_id':0,'id':1,'item_id':1,'version_no':1,'role':1,'category':1},session=session)
        if not clean or not is_return_file_asset(clean):fail(409,'CLEAN_OUTPUT_REQUIRED','Return-file clearance changed. Review the file again.')
        if not file_asset_matches_item(clean,item_id,len(current.get('items',[]))):
            fail(409,'OUTPUT_ITEM_MISMATCH','The output file belongs to a different service item.')
        price=current_item['token_price'];cid=current['customer_id']
        included_revision=is_included_customer_revision(current_item)
        capture=quality_approval_capture_plan(current_item,price)
        if capture is None:
            fail(409,'REVISION_BILLING_REVIEW_REQUIRED','The original token capture cannot be verified for this included revision.')
        if capture['additional_charge_tokens']:
            charge=capture['additional_charge_tokens']
            wallet=await db.wallets.update_one({'customer_id':cid,'reserved':{'$gte':charge}},
                {'$inc':{'reserved':-charge,'record_version':1}},session=session)
            if not wallet.matched_count:fail(409,'RESERVATION_MISMATCH','The wallet reservation does not match this order.')
            for kind in ('release','debit'):
                key_suffix=f':quote:{latest_customer_revision_request(current_item).get("id")}' if latest_customer_revision_request(current_item).get('status')=='accepted' else ''
                await db.wallet_entries.insert_one(document(customer_id=cid,type=kind,amount_tokens=charge,reference_id=id,item_id=item_id,
                    idempotency_key=f'capture:{kind}:{id}:{item_id}{key_suffix}',created_by=user['id']),session=session)
        captured_tokens=capture['captured_tokens'];refunded_tokens=capture['refunded_tokens']
        items=[{**i,'state':'fulfilled','captured_tokens':captured_tokens,'refunded_tokens':refunded_tokens,'delivery_asset_id':asset_id,'fulfilled_at':now(),
            'customer_revision_requests':completed_customer_revision_requests(i,asset_id,clean.get('version_no'),now()),
            'quality_review_history':i.get('quality_review_history',[])+[{**i.get('quality_review',{}),**review_entry}]}
            if i['id']==item_id else i for i in current['items']]
        next_status=order_status_after_items(items,current.get('status'))
        completed_at=now()
        saved=await db.file_orders.update_one({'id':id,'record_version':current.get('record_version',1)},
            {'$set':{'items':items,'status':next_status,'updated_at':completed_at,
                     **({'closed_at':completed_at} if next_status=='fulfilled' else {})},
             '$inc':{'record_version':1},
             **order_status_history_push(current['status'],next_status,user,body.reason,evidence={'item_id':item_id,'asset_id':asset_id})},session=session)
        if not saved.matched_count:fail(409,'VERSION_CONFLICT','The order changed during quality review.')
        await create_file_order_status_notice(current,current['status'],next_status,current.get('record_version',1)+1,'Quality review is complete. Your file is ready.',session=session)
        await audit(user,'file_order.quality_approved','file_order',id,after={'item_id':item_id,
            'tokens':capture['additional_charge_tokens'],'included_revision':included_revision,
            'additional_charge_tokens':capture['additional_charge_tokens'],'reason':body.reason},session=session)
        await event('file_order.item_delivered',cid,id,session)
        return {'ok':True,'item_id':item_id,'status':next_status}
    return await transaction(commit)

class Cancellation(Input):
    reason:str=Field(min_length=3,max_length=2000)

@router.post('/file-orders/{id}/cancel',response_model=Result)
async def cancel(id:str,body:Cancellation,user=Depends(current_user)):
    order=await order_detail(id,user)
    if staff(user):await require(user,'file.write')
    if order['status']=='draft':
        changed=await db.file_orders.update_one({'id':id,'status':'draft','record_version':order.get('record_version',1)},
            {'$set':{'status':'cancelled','cancel_reason':body.reason,'updated_at':now()},'$inc':{'record_version':1},
             **order_status_history_push('draft','cancelled',user,body.reason,body.reason if not staff(user) else '')})
        if not changed.modified_count:fail(409,'INVALID_STATE','Order state changed. Reload before cancelling.')
        await create_file_order_status_notice(order,'draft','cancelled',order.get('record_version',1)+1,body.reason if not staff(user) else '')
        await audit(user,'file_order.draft_cancelled','file_order',id);return {'ok':True}
    async def commit(session):
        current=await db.file_orders.find_one({'id':id},{'_id':0},session=session)
        if current['status']=='cancelled':return {'ok':True}
        remaining=[i for i in current['items'] if i.get('state') not in ('fulfilled','cancelled')]
        if not remaining:fail(409,'NOT_CANCELLABLE','Delivered items require the approved refund workflow.')
        cid=current['customer_id']
        ledger=await db.wallet_entries.aggregate([
            {'$match':{'customer_id':cid,'reference_id':id,'type':{'$in':['hold','release']}}},
            {'$group':{'_id':'$type','total':{'$sum':'$amount_tokens'}}}
        ],session=session).to_list(2)
        try:amount=outstanding_reserved_tokens(ledger)
        except ValueError:fail(409,'RESERVATION_LEDGER_MISMATCH','The order reservation history could not be reconciled. Contact support before cancelling.')
        if amount:
            result=await db.wallets.update_one({'customer_id':cid,'reserved':{'$gte':amount}},
                {'$inc':{'reserved':-amount,'available':amount,'record_version':1}},session=session)
            if not result.matched_count:fail(409,'RESERVATION_MISMATCH','The reservation could not be reconciled.')
            await db.wallet_entries.insert_one(document(customer_id=cid,type='release',amount_tokens=amount,
                reference_id=id,idempotency_key='cancel:'+id,created_by=user['id'],reason=body.reason),session=session)
        cancelled_at=now();remaining_ids={item['id'] for item in remaining}
        items=[cancel_file_order_item(item,cancelled_at,user['id'],body.reason)
            if item.get('id') in remaining_ids else item for item in current['items']]
        next_status='partially_fulfilled' if any(i.get('state')=='fulfilled' for i in items) else 'cancelled'
        changed=await db.file_orders.update_one({'id':id,'status':current['status'],'record_version':current.get('record_version',1)},
            {'$set':{'items':items,'status':next_status,'cancel_reason':body.reason,'updated_at':cancelled_at},'$inc':{'record_version':1},
             **order_status_history_push(current['status'],next_status,user,body.reason,body.reason if not staff(user) else '')},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','The order changed during cancellation. Reload and retry.')
        await create_file_order_status_notice(current,current['status'],next_status,current.get('record_version',1)+1,body.reason if not staff(user) else '',session=session)
        await audit(user,'file_order.cancelled','file_order',id,after={'released_tokens':amount,'reason':body.reason},session=session)
        return {'ok':True,'released_tokens':amount}
    return await transaction(commit)

class Refund(Input):
    item_id:str
    amount_tokens:int=Field(gt=0,le=100000)
    reason:str=Field(min_length=5,max_length=2000)

@router.post('/file-orders/{id}/refunds',response_model=Result)
async def request_refund(id:str,body:Refund,user=Depends(current_user)):
    order=await order_detail(id,user)
    item=next((i for i in order['items'] if i['id']==body.item_id),None)
    if not item or item.get('state')!='fulfilled':fail(409,'NOT_FULFILLED','Only delivered items can be refunded.')
    if latest_customer_revision_request(item).get('status') in ('pending','approved','awaiting_quote','quote_issued'):
        fail(409,'REVISION_REQUEST_OPEN','This item has an open revision request. Resolve it before requesting a refund.')
    available=item.get('captured_tokens',0)-item.get('refunded_tokens',0)
    pending=await db.refund_requests.find({'order_id':id,'item_id':body.item_id,
        'status':{'$in':['pending','pending_approval']}},{'_id':0,'amount_tokens':1}).to_list(1000)
    pending_amount=pending_refund_total(pending)
    if body.amount_tokens>available-pending_amount:fail(409,'REFUND_EXCEEDED','The refund and pending requests exceed the unrefunded token balance.')
    row=document(**body.model_dump(),order_id=id,customer_id=order['customer_id'],status='pending',created_by=user['id'])
    locked=await db.file_orders.update_one({'id':id,'record_version':order.get('record_version',1),
        'items':{'$elemMatch':{'id':body.item_id,'state':'fulfilled'}}},
        {'$set':{'updated_at':row['created_at']},'$inc':{'record_version':1}})
    if not locked.modified_count:fail(409,'VERSION_CONFLICT','The item changed while the refund was being requested. Reload and retry.')
    await db.refund_requests.insert_one(row.copy());await audit(user,'wallet.refund_requested','refund',row['id']);return row

@router.get('/finance/refunds',response_model=list[Result])
async def refunds(user=Depends(current_user)):return await scoped_rows(user,'refund_requests','finance.read')

class RefundDecision(Input):
    action:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=2000)

@router.post('/finance/refunds/{id}/decision',response_model=Result)
async def decide_refund(id:str,body:RefundDecision,user=Depends(current_user)):
    await require(user,'finance.approve')
    rows=await scoped_rows(user,'refund_requests','finance.read',{'id':id},1)
    if not rows:fail(404,'NOT_FOUND','Refund not found.')
    refund=rows[0]
    if refund['created_by']==user['id']:fail(403,'SELF_APPROVAL','A different Finance reviewer must decide this request.')
    if not user['_session'].get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required.')
    if body.action=='reject':
        r=await db.refund_requests.update_one({'id':id,'status':'pending'},{'$set':{'status':'rejected','decision_reason':body.reason,'reviewed_by':user['id']}})
        if not r.modified_count:fail(409,'INVALID_STATE','This request is no longer pending.')
        await audit(user,'wallet.refund_rejected','refund',id);return {'ok':True}
    async def commit(session):
        r=await db.refund_requests.find_one({'id':id},{'_id':0},session=session)
        if r['status']=='approved':return {'ok':True,'already_approved':True}
        if r['status']!='pending':fail(409,'INVALID_STATE','Request is not pending.')
        order=await db.file_orders.find_one({'id':r['order_id'],'customer_id':r['customer_id']},{'_id':0},session=session)
        item=next((i for i in order['items'] if i['id']==r['item_id']),None)
        if not item or r['amount_tokens']>item.get('captured_tokens',0)-item.get('refunded_tokens',0):fail(409,'REFUND_EXCEEDED','The item has insufficient refundable tokens.')
        amount=r['amount_tokens'];cid=r['customer_id']
        await db.wallets.update_one({'customer_id':cid},{'$inc':{'available':amount,'record_version':1}},session=session)
        await db.wallet_entries.insert_one(document(customer_id=cid,type='refund',amount_tokens=amount,reference_id=r['order_id'],item_id=r['item_id'],idempotency_key='refund:'+id,created_by=user['id'],reason=body.reason),session=session)
        items=[{**i,'refunded_tokens':i.get('refunded_tokens',0)+amount} if i['id']==r['item_id'] else i for i in order['items']]
        order_updated=await db.file_orders.update_one({'id':order['id'],'record_version':order.get('record_version',1)},
            {'$set':{'items':items,'updated_at':now()},'$inc':{'record_version':1}},session=session)
        if not order_updated.matched_count:fail(409,'VERSION_CONFLICT','The order changed while the refund was being approved.')
        await db.refund_requests.update_one({'id':id},{'$set':{'status':'approved','reviewed_by':user['id'],'decision_reason':body.reason,'reviewed_at':now()}},session=session)
        await audit(user,'wallet.refund_approved','refund',id,after={'tokens':amount,'reason':body.reason},session=session)
        return {'ok':True,'refunded_tokens':amount}
    return await transaction(commit)
