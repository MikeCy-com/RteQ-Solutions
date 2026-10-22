"""Idempotent customer in-app notifications. No invented email delivery."""
import os,hmac
from datetime import datetime,timezone
from fastapi import APIRouter,Request,BackgroundTasks,Depends
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,Result,document,now,fail,audit,customer_scope,staff,permissions,require
from customer360_policy import authorize

router=APIRouter()

async def create_staff_note_notification(note,kind,recipient_user_id,revision=None):
    reminder_at=note.get('reminder_at') if kind=='customer_note_reminder' else None
    version=revision if revision is not None else reminder_at
    key=f"{kind}:{note['id']}:{recipient_user_id}:{version}"
    notice=document(recipient_user_id=recipient_user_id,customer_id=note['customer_id'],note_id=note['id'],
        kind=kind,reminder_at=reminder_at,channel='in_app',status='available',read_at=None,dedupe_key=key)
    await db.staff_notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True)

def file_order_status_notice_document(order,previous_status,next_status,version,message=''):
    key=f"file-order:{order.get('id')}:{version}"
    return document(customer_id=order.get('customer_id'),kind='file_order_status',title=order.get('order_no') or order.get('id'),
        order_id=order.get('id'),order_no=order.get('order_no'),from_status=previous_status,to_status=next_status,
        customer_message=(message or '')[:2000],channel='in_app',status='available',dedupe_key=key,read_by=[])

async def create_file_order_status_notice(order,previous_status,next_status,version,message='',session=None):
    """Create an idempotent in-app notice after a customer-visible order update."""
    customer_id=order.get('customer_id')
    if not customer_id:return
    customer=await db.customers.find_one(
        {'id':customer_id,'status':'active','notification_in_app':{'$ne':False}},
        {'_id':0,'id':1},session=session)
    if not customer:return
    notice=file_order_status_notice_document(order,previous_status,next_status,version,message)
    await db.notifications.update_one({'dedupe_key':notice['dedupe_key']},{'$setOnInsert':notice},upsert=True,session=session)

async def generate_expiry_alerts(run_id):
    try:
        await db.notifications.create_index('dedupe_key',unique=True,sparse=True)
        today=datetime.now(timezone.utc).date()
        for collection in ('update_licenses','entitlements','subscriptions'):
            query={'status':'active','ends_at':{'$gt':now()},'migrated_to':{'$exists':False}}
            if collection=='entitlements':query['type']={'$in':['support','Support']}
            async for row in db[collection].find(query,{'_id':0}):
                try:remaining=(datetime.fromisoformat(row['ends_at'].replace('Z','+00:00')).date()-today).days
                except (ValueError,KeyError):continue
                if remaining not in row.get('alert_days',[30,14,7]):continue
                customer=await db.customers.find_one({'id':row['customer_id'],'status':'active','notification_in_app':{'$ne':False}},{'_id':0,'id':1})
                if not customer:continue
                key=f"expiry:{collection}:{row['id']}:{row['ends_at']}:{remaining}"
                notice=document(customer_id=row['customer_id'],kind='license_expiry',title=row['name'],days_remaining=remaining,license_id=row['id'],license_domain=collection,expires_at=row['ends_at'],channel='in_app',status='available',dedupe_key=key)
                await db.notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True)
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'completed','completed_at':now()}})
    except Exception:
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'failed','error':'Notification generation failed; inspect application logs.','updated_at':now()}})

async def generate_note_reminders(run_id):
    try:
        async for note in db.customer_notes.find({'deleted_at':{'$exists':False},'reminder_at':{'$lte':now()},'created_by':{'$type':'string'}},{'_id':0}):
            recipient=await db.users.find_one({'id':note['created_by'],'status':'active'},{'_id':0,'id':1,'roles':1,'grants':1,'denials':1})
            if not recipient or not staff(recipient) or 'customer.notes.read' not in permissions(recipient):continue
            scope=await customer_scope(recipient,'customer.notes.read')
            if not await db.customers.find_one({'$and':[scope,{'id':note['customer_id']}]},{'_id':0,'id':1}):continue
            await create_staff_note_notification(note,'customer_note_reminder',recipient['id'])
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'completed','completed_at':now()}})
    except Exception:
        await db.cron_runs.update_one({'id':run_id},{'$set':{'state':'failed','error':'Private note reminder generation failed; inspect application logs.','updated_at':now()}})

@router.post('/cron/customer-expiry',response_model=Result)
async def expiry_cron(request:Request,background:BackgroundTasks):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected=os.environ['WEBHOOK_CRON_SECRET'];auth=request.headers.get('authorization','')
    if not auth.startswith('Bearer ') or not hmac.compare_digest(auth[7:],expected):fail(401,'AUTH_REQUIRED','Invalid scheduled request.')
    try:body=await request.json()
    except Exception:fail(400,'INVALID_BODY','Invalid request body.')
    if not isinstance(body,dict) or body.get('event')!='schedule.triggered' or not isinstance(body.get('run_id'),str) or not body['run_id'] or body.get('data') is not None:fail(400,'INVALID_BODY','Invalid schedule envelope.')
    run_id=request.headers.get('x-webhook-id') or body['run_id']
    if len(run_id)>200:fail(400,'INVALID_BODY','Invalid run identifier.')
    await db.cron_runs.create_index('id',unique=True)
    try:await db.cron_runs.insert_one(document(id=run_id,kind='customer_expiry',state='queued'))
    except DuplicateKeyError:return {'accepted':True,'duplicate':True}
    background.add_task(generate_expiry_alerts,run_id)
    return {'accepted':True}

@router.post('/cron/customer-note-reminders',response_model=Result)
async def note_reminder_cron(request:Request,background:BackgroundTasks):
    expected=os.environ['WEBHOOK_CRON_SECRET'];auth=request.headers.get('authorization','')
    if not auth.startswith('Bearer ') or not hmac.compare_digest(auth[7:],expected):fail(401,'AUTH_REQUIRED','Invalid scheduled request.')
    try:body=await request.json()
    except Exception:fail(400,'INVALID_BODY','Invalid request body.')
    if not isinstance(body,dict) or body.get('event')!='schedule.triggered' or not isinstance(body.get('run_id'),str) or not body['run_id'] or body.get('data') is not None:fail(400,'INVALID_BODY','Invalid schedule envelope.')
    run_id=request.headers.get('x-webhook-id') or body['run_id']
    if len(run_id)>200:fail(400,'INVALID_BODY','Invalid run identifier.')
    await db.cron_runs.create_index('id',unique=True)
    try:await db.cron_runs.insert_one(document(id=run_id,kind='customer_note_reminders',state='queued'))
    except DuplicateKeyError:return {'accepted':True,'duplicate':True}
    background.add_task(generate_note_reminders,run_id)
    return {'accepted':True}

@router.get('/customers/{cid}/360/notifications',response_model=list[Result])
async def notifications(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'message.read')
    return await db.notifications.find({'customer_id':cid,'channel':'in_app'},{'_id':0,'dedupe_key':0}).sort('created_at',-1).limit(200).to_list(200)

@router.get('/portal/notifications',response_model=list[Result])
async def portal_notifications(user=Depends(current_user)):
    if staff(user):fail(403,'PORTAL_ONLY','Portal notifications are available to customer accounts only.')
    scope=await customer_scope(user,'message.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'status':'active'}]})
    if not customer_ids:return []
    return await db.notifications.find({'customer_id':{'$in':customer_ids},'channel':'in_app','kind':{'$in':['file_order_status','file_order_question','license_expiry']}},
        {'_id':0,'dedupe_key':0}).sort('created_at',-1).limit(100).to_list(100)

@router.post('/customers/{cid}/360/notifications/{id}/read',response_model=Result)
async def mark_read(cid:str,id:str,user=Depends(current_user)):
    await authorize(user,cid,'message.read')
    result=await db.notifications.update_one({'id':id,'customer_id':cid,'channel':'in_app'},{'$addToSet':{'read_by':user['id']}})
    if not result.matched_count:fail(404,'NOT_FOUND','Notification not found.')
    return {'ok':True}

@router.get('/staff/notifications',response_model=list[Result])
async def staff_note_notifications(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff notifications are available to staff accounts only.')
    await require(user,'customer.notes.read')
    scope=await customer_scope(user,'customer.notes.read')
    customer_ids=await db.customers.distinct('id',scope)
    if not customer_ids:return []
    rows=await db.staff_notifications.find({'recipient_user_id':user['id'],'customer_id':{'$in':customer_ids},'channel':'in_app'},
        {'_id':0,'id':1,'kind':1,'customer_id':1,'note_id':1,'reminder_at':1,'created_at':1,'read_at':1}).sort('created_at',-1).limit(100).to_list(100)
    result=[]
    for row in rows:
        note=await db.customer_notes.find_one({'id':row['note_id'],'customer_id':row['customer_id'],'deleted_at':{'$exists':False}},
            {'_id':0,'mention_user_id':1,'reminder_at':1})
        if not note:continue
        if row['kind']=='customer_note_mention' and note.get('mention_user_id')!=user['id']:continue
        if row['kind']=='customer_note_reminder' and note.get('reminder_at')!=row.get('reminder_at'):continue
        customer=await db.customers.find_one({'$and':[scope,{'id':row['customer_id']}]},{'_id':0,'business_name':1,'name':1})
        if not customer:continue
        result.append({**row,'customer_name':customer.get('business_name') or customer.get('name') or 'Customer'})
    return result

@router.post('/staff/notifications/{id}/read',response_model=Result)
async def staff_note_notification_read(id:str,user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff notifications are available to staff accounts only.')
    await require(user,'customer.notes.read')
    row=await db.staff_notifications.find_one({'id':id,'recipient_user_id':user['id'],'channel':'in_app'},{'_id':0,'customer_id':1,'note_id':1})
    if not row:fail(404,'NOT_FOUND','Notification not found.')
    scope=await customer_scope(user,'customer.notes.read')
    if not await db.customers.find_one({'$and':[scope,{'id':row['customer_id']}]},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Notification not found.')
    if not await db.customer_notes.find_one({'id':row['note_id'],'customer_id':row['customer_id'],'deleted_at':{'$exists':False}},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Notification not found.')
    await db.staff_notifications.update_one({'id':id,'recipient_user_id':user['id']},{'$set':{'read_at':now()}})
    return {'ok':True}
