"""Portal vehicle history and workshop job cards. No implicit tool or service entitlement."""
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field
from auth import current_user
from feature_storage import ensure_available
from core import Input, Result, audit, customer_record, db, document, fail, now, rate_limit, staff
from customer360_policy import allowed
from customer360_records import effective_status, query_for

router = APIRouter(prefix='/garage/{cid}')


def check_portal(user, cid):
    if (staff(user) or cid not in user.get('customer_ids', []) or user.get('account_type')=='individual'
            or (user.get('account_type')=='business' and user.get('business_approval_state')!='approved')):
        fail(403,'GARAGE_ACCESS','An active linked workshop account is required.')


async def linked(user, cid, vehicle_id, write=False):
    check_portal(user, cid)
    await customer_record(user, cid, 'tools.read')
    if write:
        await customer_record(user, cid, 'tools.write')
    if not await db.vehicles.find_one({'id':vehicle_id,'customer_id':cid},{'_id':1}):
        fail(404,'NOT_FOUND','Vehicle unavailable.')


class Job(Input):
    title: str = Field(min_length=2,max_length=150)
    branch: str = Field(default='',max_length=80)
    technician: str = Field(default='',max_length=80)
    due: date | None = None
    work: str = Field(default='',max_length=1500)
    mileage_km: int | None = Field(default=None,ge=0,le=2000000)
    status: Literal['planned','working','waiting','completed','cancelled']='planned'
    record_version: int = Field(default=1,ge=1)


FIELDS={'_id':0,'id':1,'title':1,'due':1,'technician':1,'branch':1,'work':1,
        'status':1,'mileage_km':1,'record_version':1,'updated_at':1,'vehicle_id':1}


@router.get('/overview',response_model=Result)
async def overview(cid:str, response:Response, user=Depends(current_user),
                   page:Annotated[int,Query(ge=1,le=100000)]=1,
                   branch:Annotated[str,Query(max_length=80)]='',
                   state:Literal['','planned','working','waiting']='',
                   due:Literal['','overdue','today','unscheduled']=''):
    check_portal(user,cid)
    response.headers['Cache-Control']='private, no-store'
    await customer_record(user,cid,'tools.read')
    write=await allowed(user,cid,'tools.write')
    ensure_available('workshop_jobs')
    today=datetime.now(ZoneInfo('Asia/Nicosia')).date().isoformat()
    query={}
    if branch:
        query['branch']=branch
    if state:
        query['status']=state
    if due=='overdue':
        query['due']={'$type':'string','$gt':'','$lt':today}
    elif due=='today':
        query['due']=today
    elif due=='unscheduled':
        query['due']={'$in':[None,'']}
    # Filter inside the customer boundary, before pagination. Keep branch choices
    # stable across pages. Dated jobs come first, even with many undated cards.
    size=30
    pipeline=[
        {'$match':{'customer_id':cid,'status':{'$in':['planned','working','waiting']}}},
        {'$project':FIELDS},
        {'$facet':{
            'branches':[{'$match':{'branch':{'$type':'string','$ne':''}}},
                        {'$group':{'_id':'$branch'}},{'$sort':{'_id':1}}],
            'count':[{'$match':query},{'$count':'value'}],
            'jobs':[{'$match':query},
                    {'$set':{'undated':{'$in':[{'$ifNull':['$due','']},['']]}}},
                    {'$sort':{'undated':1,'due':1,'id':1}},
                    {'$skip':(page-1)*size},{'$limit':size},{'$unset':'undated'}],
        }},
    ]
    result=(await db.workshop_jobs.aggregate(pipeline).to_list(1))[0]
    return {'can_write':write,'open_jobs':result['jobs'], 'page':page,'page_size':size,
            'total':result['count'][0]['value'] if result['count'] else 0,'today':today,
            'branches':[entry['_id'] for entry in result['branches']]}


@router.get('/renewals',response_model=Result)
async def renewals(cid:str,response:Response,days:int=Query(30,ge=1,le=90),record:str='',user=Depends(current_user)):
    check_portal(user,cid)
    response.headers['Cache-Control']='private, no-store'
    await customer_record(user,cid,'licenses.read')
    today=datetime.now(timezone.utc)
    items=[]
    for kind,table in [('support-licenses','entitlements'),('updates','update_licenses'),('subscriptions','subscriptions')]:
        query={**query_for(cid,kind),'status':{'$in':['active','expired']},
            'ends_at':{'$gte':(today-timedelta(days=90)).date().isoformat(),
                       '$lt':(today+timedelta(days=days+1)).date().isoformat()}}
        if record:query['id']=record
        rows=await db[table].find(query,{'_id':0,'id':1,'name':1,'starts_at':1,'ends_at':1,'status':1,
                    'tool_id':1}).sort('ends_at',1).limit(201).to_list(201)
        for row in rows:
            state=effective_status(row)
            if state in ('active','expired'):
                items.append({**row,'kind':kind,'state':state})
    items.sort(key=lambda i:(i['state']=='expired',i['ends_at']))
    return {'items':items[:200],'truncated':len(items)>200}


@router.get('/vehicles/{vehicle_id}',response_model=Result)
async def history(cid:str,vehicle_id:str,response:Response,user=Depends(current_user)):
    await linked(user,cid,vehicle_id)
    response.headers['Cache-Control']='private, no-store'
    query={'customer_id':cid,'vehicle_id':vehicle_id}
    ensure_available('workshop_jobs')
    result={'jobs':await db.workshop_jobs.find(query,FIELDS).sort('updated_at',-1).limit(50).to_list(50)}
    if await allowed(user,cid,'support.read'):
        result['tickets']=await db.tickets.find(query,{'_id':0,'id':1,'ticket_no':1,'created_at':1,
            'status':1,'tool_id':1}).sort('created_at',-1).limit(30).to_list(30)
        ids=list({r['tool_id'] for r in result['tickets'] if r.get('tool_id')})
        result['tools']=await db.customer_tools.find({'customer_id':cid,'id':{'$in':ids}},
            {'_id':0,'id':1,'name':1,'brand':1}).to_list(30)
        if ids and await allowed(user,cid,'licenses.read'):
            result['licences']=await db.entitlements.find({**query_for(cid,'support-licenses'),'tool_id':{'$in':ids}},
                {'_id':0,'name':1,'tool_id':1,'ends_at':1}).sort('ends_at',-1).limit(50).to_list(50)
    if await allowed(user,cid,'file.read'):
        result['orders']=await db.file_orders.find(query,{'_id':0,'id':1,'order_no':1,'status':1,'created_at':1}).sort(
            'created_at',-1).limit(30).to_list(30)
    return result


@router.post('/vehicles/{vehicle_id}/jobs',response_model=Result)
async def create_job(cid:str,vehicle_id:str,body:Job,user=Depends(current_user)):
    await linked(user,cid,vehicle_id,True)
    ensure_available('workshop_jobs')
    await rate_limit('garage:'+user['id'],30,60)
    data=body.model_dump(mode='json',exclude={'record_version'})
    row=document(**data,customer_id=cid,vehicle_id=vehicle_id,created_by=user['id'])
    await db.workshop_jobs.insert_one(row.copy())
    await audit(user,'garage.job_created','workshop_job',row['id'],after={'customer_id':cid,'status':body.status})
    return {'id':row['id'],'record_version':1}


@router.put('/vehicles/{vehicle_id}/jobs/{job_id}',response_model=Result)
async def update_job(cid:str,vehicle_id:str,job_id:str,body:Job,user=Depends(current_user)):
    await linked(user,cid,vehicle_id,True)
    data=body.model_dump(mode='json',exclude={'record_version'})
    ensure_available('workshop_jobs')
    result=await db.workshop_jobs.update_one({'customer_id':cid,'vehicle_id':vehicle_id,'id':job_id,
        'record_version':body.record_version},{'$set':{**data,'updated_at':now(),'updated_by':user['id']},'$inc':{'record_version':1}})
    if not result.modified_count:
        fail(409,'VERSION_CONFLICT','Reopen the job before saving changes.')
    await audit(user,'garage.job_updated','workshop_job',job_id,after={'customer_id':cid,'status':body.status})
    return {'id':job_id,'record_version':body.record_version+1}

@router.get('/vehicles/{vehicle_id}/selection',response_model=Result)
async def selection(cid:str,vehicle_id:str,user=Depends(current_user)):
    await linked(user,cid,vehicle_id)
    await customer_record(user,cid,'file.write')
    row=await db.vehicles.find_one({'customer_id':cid,'id':vehicle_id},
        {'_id':0,'id':1,'make':1,'model':1,'year':1,'engine':1})
    if not row:
        fail(404,'NOT_FOUND','Vehicle unavailable.')
    return row
