"""On-demand Super Admin report. Each section is isolated and time bounded."""
import asyncio
from datetime import datetime, timedelta, timezone
from time import perf_counter

from fastapi import APIRouter, Depends, Response
from auth import current_user
from core import db, fail, now, require
from operational_alerts import _authorize_read

router=APIRouter()


async def quality_access(user):
    if 'super_admin' not in user.get('roles',[]):
        fail(403,'SUPER_ADMIN_REQUIRED','Super Admin required.')
    await _authorize_read(user)
    for permission in ('audit.read','customer.read','tools.read','message.read','ai.manage','shop.products.view'):
        await require(user,permission)


async def groups(collection,keys,account):
    def normalized(field):
        return {'$toLower':{'$trim':{'input':{'$convert':{'input':'$'+field,'to':'string','onError':'','onNull':''}}}}}
    pipeline=[
        {'$project':{'customer':'$'+account,**{key:normalized(key) for key in keys}}},
        {'$match':{'customer':{'$type':'string'},**{key:{'$nin':['','-','n/a','unknown','none']} for key in keys}}},
        {'$group':{'_id':{key:'$'+key for key in keys},'count':{'$sum':1},
                   'first':{'$min':'$customer'},'last':{'$max':'$customer'}}},
        {'$match':{'count':{'$gt':1}}},{'$sort':{'count':-1,'first':1}},
        {'$facet':{'count':[{'$count':'n'}],'examples':[{'$limit':10},{'$project':{'_id':0}}]}}]
    rows=await db[collection].aggregate(pipeline,maxTimeMS=4000).to_list(1)
    result=rows[0]
    return {'groups':(result['count'] or [{'n':0}])[0]['n'],'examples':result['examples']}


async def staff_activity(since):
    return await db.audit_events.aggregate([
        {'$match':{'created_at':{'$gte':since},'actor_user_id':{'$type':'string'}}},
        {'$group':{'_id':'$actor_user_id','actions':{'$sum':1},'latest':{'$max':'$created_at'}}},
        {'$lookup':{'from':'users','localField':'_id','foreignField':'id','as':'actor'}},
        {'$unwind':'$actor'},{'$match':{'actor.roles.0':{'$exists':True},'actor.roles':{'$nin':['customer','dealer']}}},
        {'$sort':{'actions':-1,'_id':1}},{'$limit':20},
        {'$project':{'_id':0,'name':'$actor.name','actions':1,'latest':1}}
    ],maxTimeMS=4000).to_list(20)


async def answer_report(since):
    def count(value):
        return {'$sum':{'$cond':[value,1,0]}}
    flagged={'$or':[{'escalation':'unanswered'},{'accuracy':'incorrect'},{'feedback':'unhelpful'}]}
    result=await db.website_chat_messages.aggregate([
        {'$match':{'created_at':{'$gte':since},'role':{'$in':['assistant','agent']},
                   'mode':{'$in':['knowledge','guided','human','handoff']}}},
        {'$facet':{
            'scores':[{'$group':{'_id':'$role','helpful':count({'$eq':['$feedback','helpful']}),
                'unhelpful':count({'$eq':['$feedback','unhelpful']}),'correct':count({'$eq':['$accuracy','correct']}),
                'incorrect':count({'$eq':['$accuracy','incorrect']}),'unanswered':count({'$eq':['$escalation','unanswered']})}}],
            'gaps':[{'$match':flagged},{'$sort':{'created_at':-1,'id':-1}},{'$limit':20},
                {'$project':{'_id':0,'chat_id':1,'at':'$created_at','role':1,'feedback':1,'accuracy':1,
                             'escalation':1,'topic':1}}]
        }}],maxTimeMS=4000).to_list(1)
    scores={r.pop('_id'):r for r in result[0]['scores']}
    gaps=[]
    for row in result[0]['gaps']:
        if not row.get('chat_id'):continue
        reason='unanswered' if row.get('escalation')=='unanswered' else (
            'incorrect' if row.get('accuracy')=='incorrect' else 'unhelpful')
        topic=row.get('topic')
        gaps.append({'chat':row['chat_id'],'at':row['at'],'reason':reason,
                     'topic':topic if topic in ('hours','location','product','key_quote') else 'general'})
    return {'scores':scores,'gaps':gaps}


async def catalogue():
    def blank(key):
        return {'$eq':[{'$trim':{'input':{'$convert':{'input':'$publication.'+key,
                      'to':'string','onError':'','onNull':''}}}},'']}
    def missing(keys):
        return {'$sum':{'$cond':[{'$or':[blank(key) for key in keys]},1,0]}}
    rows=await db.products.aggregate([
        {'$match':{'publication':{'$type':'object'},'status':{'$ne':'archived'}}},
        {'$group':{'_id':None,'published':{'$sum':1},'image':missing(['image']),'slug':missing(['slug']),
            **{lang:missing([key+'.'+lang for key in ('title','description','seo_title','seo_description','alt')])
               for lang in ('en','el')}}},{'$project':{'_id':0}}],maxTimeMS=4000).to_list(1)
    return rows[0] if rows else dict(published=0,en=0,el=0,image=0,slug=0)


@router.get('/admin/quality-report')
async def report(response:Response,user=Depends(current_user)):
    await quality_access(user)
    response.headers['Cache-Control']='private, no-store'
    since=(datetime.now(timezone.utc)-timedelta(days=30)).isoformat()

    async def probe():
        await db.customers.find_one({'id':'__quality_index_probe__'},{'_id':0,'id':1},max_time_ms=2000)
        return True

    async def section(name,operation):
        start=perf_counter()
        try:
            value=await asyncio.wait_for(operation,timeout=5)
        except Exception:
            return name,{'unavailable':True}
        return name,{'value':value,'ms':round((perf_counter()-start)*1000,1)}

    tasks={'lookup':probe(),'staff':staff_activity(since),'answers':answer_report(since),
           'emails':groups('customers',['email'],'id'),'devices':groups('customer_tools',['brand','serial_number'],'customer_id'),
           'catalogue':catalogue()}
    sections=await asyncio.gather(*(section(name,operation) for name,operation in tasks.items()))
    return {'checked_at':now(),'sections':dict(sections)}
