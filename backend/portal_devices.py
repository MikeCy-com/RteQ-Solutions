"""Portal account discovery and renewal windows use live per-account grants."""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from auth import current_user
from core import Result, customer_record, customer_scope, db, fail, staff
from customer360_records import query_for
from sensitive_data import mask_identifier

router = APIRouter(prefix='/portal')
LICENCES = {'support-licenses':'entitlements', 'updates':'update_licenses', 'subscriptions':'subscriptions'}


def portal_only(user):
    if staff(user) or not set(user.get('roles', [])) & {'customer','dealer'}:
        fail(403,'CUSTOMER_REQUIRED','Use a customer or dealer account.')


@router.get('/device-accounts',response_model=list[Result])
async def device_accounts(response:Response,user=Depends(current_user)):
    portal_only(user)
    response.headers['Cache-Control']='private, no-store'

    async def visible(permission):
        if permission in user.get('denials',[]):
            return set()
        scope=await customer_scope(user,permission)
        return set(await db.customers.distinct('id',scope))

    tools,licences,read,write=await asyncio.gather(*(visible(permission) for permission in
        ('tools.read','licenses.read','support.read','support.write')))
    if not tools and not licences:
        return []
    query={'id':{'$in':list(tools|licences)},'portal_enabled':{'$ne':False},
           'onboarding_state':{'$ne':'pending'},'status':{'$nin':['blocked','suspended','archived']}}
    fields={'_id':0,'id':1,'business_name':1,'name':1,'status':1,'support_enabled':1}
    rows=await db.customers.find(query,fields).sort([('business_name',1),('id',1)]).to_list(None)
    return [{'id':row['id'],'name':row.get('business_name') or row.get('name') or row['id'],
             'tools':row['id'] in tools,'licences':row['id'] in licences,
             'support':row['id'] in read and row['id'] in write and row.get('status')=='active'
                       and row.get('support_enabled') is not False} for row in rows]


def renewal_pipeline(cid,kind,start,stamp,end,record):
    query={**query_for(cid,kind),'ends_at':{'$gte':start,'$lt':end},'$or':[
        {'status':'active','starts_at':{'$lte':stamp}},
        {'status':'expired','ends_at':{'$lte':stamp}}]}
    if record:
        query['id']=record
    return [{'$match':query},{'$project':{'_id':0,'id':1,'name':1,'ends_at':1,'tool_id':1,
            'renewal_price_minor':1,'currency':1,'kind':{'$literal':kind},'expired':{'$lte':['$ends_at',stamp]}}}]


@router.get('/licence-renewals',response_model=Result)
async def licence_renewals(customer_id:str,response:Response,days:int=Query(30,ge=1,le=90),
        kind:Literal['','support-licenses','updates','subscriptions']='',
        record:str=Query('',max_length=128),skip:int=Query(0,ge=0),user=Depends(current_user)):
    portal_only(user)
    response.headers['Cache-Control']='private, no-store'
    await customer_record(user,customer_id,'licenses.read')
    if record and not kind:
        fail(422,'LICENCE_KIND_REQUIRED','Select the licence type.')
    today=datetime.now(timezone.utc)
    start=(today-timedelta(days=90)).date().isoformat()
    end=(today+timedelta(days=days+1)).date().isoformat()
    types=[kind] if kind else list(LICENCES)
    def pipeline(key):
        return renewal_pipeline(customer_id,key,start,today.isoformat(),end,record)
    stages=pipeline(types[0])
    for key in types[1:]:
        stages.append({'$unionWith':{'coll':LICENCES[key],'pipeline':pipeline(key)}})
    stages.extend([
        {'$set':{'upcoming':{'$cond':['$expired',None,'$ends_at']}}},
        {'$sort':{'expired':1,'upcoming':1,'ends_at':-1,'kind':1,'id':1}},
        {'$skip':skip},{'$limit':26}])
    rows=await db[LICENCES[types[0]]].aggregate(stages).to_list(26)
    items=rows[:25]
    ids=list({item['tool_id'] for item in items if item.get('tool_id')})
    devices={}
    if ids and 'tools.read' not in user.get('denials',[]):
        scope=await customer_scope(user,'tools.read')
        if await db.customers.find_one({'$and':[scope,{'id':customer_id}]},{'_id':0,'id':1}):
            tools=await db.customer_tools.find({'customer_id':customer_id,'id':{'$in':ids}},
                {'_id':0,'id':1,'name':1,'serial_number':1}).to_list(len(ids))
            devices={row['id']:row for row in tools}
    for item in items:
        item.pop('upcoming',None)
        amount=item.pop('renewal_price_minor',None)
        currency=item.pop('currency',None)
        if (type(amount) is int and 0<amount<=100000000 and isinstance(currency,str)
                and len(currency)==3 and currency.isascii() and currency.isalpha() and currency.isupper()):
            item['estimate']={'amount_minor':amount,'currency':currency}
        item['state']='expired' if item.pop('expired') else 'active'
        tid=item.pop('tool_id',None)
        item['device_bound']=bool(tid)
        if tid in devices:
            tool=devices[tid]
            item.update(tool_id=tid,tool_name=tool.get('name'),serial_hint=mask_identifier(tool.get('serial_number')))
    return {'items':items,'has_more':len(rows)>25}
