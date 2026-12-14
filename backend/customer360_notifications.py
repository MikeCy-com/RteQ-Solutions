"""Idempotent customer notices with optional transactional SMTP outbox delivery."""
from delivery_settings import smtp_delivery_ready as _smtp_delivery_ready
import os,hmac
from datetime import datetime,timezone
from fastapi import APIRouter,Request,BackgroundTasks,Depends
from pymongo.errors import DuplicateKeyError
from auth import current_user,queue_notification_email
from email_delivery import smtp_configured
from core import db,Result,document,now,fail,audit,customer_scope,staff,permissions,require
from customer360_policy import authorize
from notification_policy import notification_preferences,portal_notice_permission,portal_notice_customer_scope,portal_shipment_notice_filter,portal_notice_record_allowed

router=APIRouter()

async def create_staff_note_notification(note,kind,recipient_user_id,revision=None):
    reminder_at=note.get('reminder_at') if kind=='customer_note_reminder' else None
    version=revision if revision is not None else reminder_at
    key=f"{kind}:{note['id']}:{recipient_user_id}:{version}"
    notice=document(recipient_user_id=recipient_user_id,customer_id=note['customer_id'],note_id=note['id'],
        kind=kind,reminder_at=reminder_at,channel='in_app',status='available',read_at=None,dedupe_key=key)
    await db.staff_notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True)

def file_order_status_notice_document(order,previous_status,next_status,version,message='',channel='in_app'):
    key=f"file-order:{order.get('id')}:{version}"
    return document(customer_id=order.get('customer_id'),kind='file_order_status',title=order.get('order_no') or order.get('id'),
        order_id=order.get('id'),order_no=order.get('order_no'),from_status=previous_status,to_status=next_status,
        customer_message=(message or '')[:2000],channel=channel,status='available',dedupe_key=key,read_by=[])

async def queue_customer_notice_email(notice,customer,session=None):
    if not await _smtp_delivery_ready() or not customer.get('notification_email',True) or customer.get('portal_enabled') is False:return
    contact_ids=await db.customer_contacts.distinct('portal_user_id',{'customer_id':customer['id'],'portal_enabled':True,
        'transactional_email':{'$ne':False}},session=session)
    query={'status':'active','email_verified':True,'$or':[{'customer_ids':customer['id']},{'id':{'$in':contact_ids}}]}
    if notice.get('recipient_user_id'):
        query['id']=notice['recipient_user_id']
    users=await db.users.find(query,{'_id':0,'id':1,'roles':1,'email':1,'customer_ids':1,'organization_id':1,'grants':1,'denials':1,'_role_capability_overrides':1,'notification_preferences':1},session=session).limit(500).to_list(500)
    for recipient in users:
        if not recipient.get('roles') or not set(recipient['roles']).issubset({'customer','dealer'}):continue
        if not notification_preferences(recipient)['email']:continue
        if not recipient.get('email'):continue
        recipient_scope=await portal_notice_customer_scope(recipient,notice.get('kind'))
        if recipient_scope is None:continue
        accessible=await db.customers.find_one({'$and':[recipient_scope,{'id':customer['id']}]},{'_id':0,'id':1},session=session)
        if not accessible:continue
        if not await portal_notice_record_allowed(recipient,notice,database=db,session=session):continue
        await queue_notification_email(recipient['id'],customer['id'],notice['id'],session=session)

async def create_file_order_status_notice(order,previous_status,next_status,version,message='',session=None):
    """Create an idempotent in-app notice after a customer-visible order update."""
    customer_id=order.get('customer_id')
    if not customer_id:return
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},
        {'_id':0,'id':1,'portal_enabled':1,'notification_in_app':1,'notification_email':1},session=session)
    if not customer:return
    in_app=customer.get('notification_in_app',True)
    email=customer.get('notification_email',True)
    if not in_app and not email:return
    channel='in_app' if in_app else 'email'
    notice=file_order_status_notice_document(order,previous_status,next_status,version,message,channel)
    await db.notifications.update_one({'dedupe_key':notice['dedupe_key']},
        {'$setOnInsert':notice},upsert=True,session=session)
    saved=await db.notifications.find_one({'dedupe_key':notice['dedupe_key']},{'_id':0},session=session)
    if email:await queue_customer_notice_email(saved,customer,session)
    from mobile_push import queue_notice_push
    await queue_notice_push(saved,customer_id,session)


def support_ticket_reply_notice_document(ticket,message,channel='in_app'):
    key=f"support-ticket-reply:{ticket.get('id')}:{message.get('id')}"
    return document(customer_id=ticket.get('customer_id'),kind='support_ticket_reply',
        title=ticket.get('ticket_no') or ticket.get('id'),ticket_id=ticket.get('id'),
        ticket_no=ticket.get('ticket_no'),subject=ticket.get('subject',''),channel=channel,
        status='available',dedupe_key=key,read_by=[])


async def create_support_ticket_reply_notice(ticket,message):
    """Notify portal members after a public staff reply, respecting each delivery preference."""
    customer_id=ticket.get('customer_id')
    if not customer_id:return
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},
        {'_id':0,'id':1,'portal_enabled':1,'notification_in_app':1,'notification_email':1})
    if not customer or customer.get('portal_enabled') is False:return
    in_app=customer.get('notification_in_app',True)
    email=customer.get('notification_email',True)
    if not in_app and not email:return
    notice=support_ticket_reply_notice_document(ticket,message,'in_app' if in_app else 'email')
    await db.notifications.update_one({'dedupe_key':notice['dedupe_key']},
        {'$setOnInsert':notice},upsert=True)
    saved=await db.notifications.find_one({'dedupe_key':notice['dedupe_key']},{'_id':0})
    if email:await queue_customer_notice_email(saved,customer)
    from mobile_push import queue_notice_push
    await queue_notice_push(saved,customer_id)

async def create_shop_shipment_notice(order,shipment,revision,session=None):
    """Queue an idempotent customer notice for a carrier shipment update."""
    customer_id=order.get('buyer_customer_id') or order.get('customer_id')
    if not customer_id:return
    customer=await db.customers.find_one({'id':customer_id,'status':'active'},
        {'_id':0,'id':1,'portal_enabled':1,'notification_in_app':1,'notification_email':1},session=session)
    if not customer:return
    in_app=customer.get('notification_in_app',True)
    email=customer.get('notification_email',True)
    if not in_app and not email:return
    channel='in_app' if in_app else 'email'
    key=f"shop-shipment:{shipment['id']}:{revision}"
    notice=document(customer_id=customer_id,kind='shop_shipment_update',title=order.get('order_no') or order.get('id'),
        order_id=order.get('id'),order_no=order.get('order_no'),shipment_id=shipment['id'],
        shipment_no=shipment.get('shipment_no'),shipment_status=shipment.get('status'),
        carrier=shipment.get('carrier'),tracking_number=shipment.get('tracking_number'),
        tracking_url=shipment.get('tracking_url'),customer_message=(shipment.get('status_history') or [{}])[-1].get('customer_message','')[:500],
        channel=channel,status='available',dedupe_key=key,read_by=[])
    await db.notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True,session=session)
    saved=await db.notifications.find_one({'dedupe_key':key},{'_id':0},session=session)
    if email:await queue_customer_notice_email(saved,customer,session)
    from mobile_push import queue_notice_push
    await queue_notice_push(saved,customer_id,session)


def staff_support_reply_notice_document(ticket,message,recipient_user_id):
    """Build a staff-safe notice without copying customer message content."""
    key=f"support-customer-reply:{ticket.get('id')}:{message.get('id')}:{recipient_user_id}"
    return document(recipient_user_id=recipient_user_id,customer_id=ticket.get('customer_id'),
        kind='support_customer_reply',ticket_id=ticket.get('id'),message_id=message.get('id'),
        channel='in_app',status='available',read_at=None,dedupe_key=key)


async def create_staff_support_reply_notice(ticket,message):
    """Notify the current ticket assignee after a customer sends a public reply."""
    recipient=ticket.get('assigned_user_id')
    customer_id=ticket.get('customer_id')
    if not recipient or not customer_id:return
    await db.staff_notifications.update_one(
        {'dedupe_key':f"support-customer-reply:{ticket.get('id')}:{message.get('id')}:{recipient}"},
        {'$setOnInsert':staff_support_reply_notice_document(ticket,message,recipient)},upsert=True)

async def generate_expiry_alerts(run_id):
    try:
        today=datetime.now(timezone.utc).date()
        for collection in ('update_licenses','entitlements','subscriptions'):
            query={'status':'active','ends_at':{'$gt':now()},'migrated_to':{'$exists':False}}
            if collection=='entitlements':query['type']={'$in':['support','Support']}
            async for row in db[collection].find(query,{'_id':0}):
                try:remaining=(datetime.fromisoformat(row['ends_at'].replace('Z','+00:00')).date()-today).days
                except (ValueError,KeyError):continue
                if remaining not in row.get('alert_days',[30,14,7]):continue
                customer=await db.customers.find_one({'id':row['customer_id'],'status':'active'},
                    {'_id':0,'id':1,'portal_enabled':1,'notification_in_app':1,'notification_email':1})
                if not customer:continue
                in_app=customer.get('notification_in_app',True)
                email=customer.get('notification_email',True)
                if not in_app and not email:continue
                key=f"expiry:{collection}:{row['id']}:{row['ends_at']}:{remaining}"
                channel='in_app' if in_app else 'email'
                notice=document(customer_id=row['customer_id'],kind='license_expiry',title=row['name'],days_remaining=remaining,license_id=row['id'],license_domain=collection,expires_at=row['ends_at'],channel=channel,status='available',dedupe_key=key,read_by=[])
                await db.notifications.update_one({'dedupe_key':key},{'$setOnInsert':notice},upsert=True)
                saved=await db.notifications.find_one({'dedupe_key':key},{'_id':0})
                if email:await queue_customer_notice_email(saved,customer)
                from mobile_push import queue_notice_push
                await queue_notice_push(saved,row['customer_id'])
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
    try:await db.cron_runs.insert_one(document(id=run_id,kind='customer_note_reminders',state='queued'))
    except DuplicateKeyError:return {'accepted':True,'duplicate':True}
    background.add_task(generate_note_reminders,run_id)
    return {'accepted':True}

async def portal_notice_filter(user,customer_ids):
    # Every notification category is filtered by the matching live account permission.
    # Abandoned-cart reminders are private to the user who owns the saved cart.
    clauses=[]
    for kind in MOBILE_PORTAL_NOTIFICATION_KINDS:
        if kind == 'abandoned_cart':
            continue
        scope=await portal_notice_customer_scope(user,kind)
        if scope is None:
            continue
        visible_ids=await db.customers.distinct('id',{'$and':[scope,{'id':{'$in':customer_ids},'status':'active'}]})
        if visible_ids:
            clause={'kind':kind,'customer_id':{'$in':visible_ids}}
            if kind=='shop_shipment_update':
                clause.update(await portal_shipment_notice_filter(user,visible_ids,database=db))
            clauses.append(clause)
    if customer_ids:
        clauses.append({'kind':'abandoned_cart','customer_id':{'$in':customer_ids},
                        'recipient_user_id':user['id']})
    return {'customer_id':{'$in':customer_ids},'channel':'in_app',
            'kind':{'$in':MOBILE_PORTAL_NOTIFICATION_KINDS},'$or':clauses or [{'id':{'$in':[]}}]}


async def portal_notice_rows(user,customer_ids,limit,mobile=False):
    if not customer_ids:return []
    query=await portal_notice_filter(user,customer_ids)
    projection={'_id':0,**{key:1 for key in MOBILE_PORTAL_NOTIFICATION_FIELDS},'read_by':1}
    rows=await db.notifications.find(query,projection).sort('created_at',-1).limit(limit).to_list(limit)
    views=[mobile_portal_notification_view(row,user['id']) for row in rows]
    if not mobile:
        for view in views:
            view['read_by']=[user['id']] if view.pop('read') else []
    return views


@router.get('/customers/{cid}/360/notifications',response_model=list[Result])
async def notifications(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'message.read')
    if not staff(user):return await portal_notice_rows(user,[cid],200)
    return await db.notifications.find({'customer_id':cid,'channel':'in_app'},{'_id':0,'dedupe_key':0}).sort('created_at',-1).limit(200).to_list(200)


@router.get('/portal/notifications',response_model=list[Result])
async def portal_notifications(user=Depends(current_user)):
    if staff(user):fail(403,'PORTAL_ONLY','Portal notifications are available to customer accounts only.')
    if not notification_preferences(user)['in_app']:return []
    scope=await customer_scope(user,'message.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'status':'active'}]})
    return await portal_notice_rows(user,customer_ids,100)


@router.post('/portal/notifications/read-all',response_model=Result)
async def portal_mark_all_notifications_read(user=Depends(current_user)):
    if staff(user):fail(403,'PORTAL_ONLY','Portal notifications are available to customer accounts only.')
    if not notification_preferences(user)['in_app']:
        return {'ok':True,'marked':0}
    scope=await customer_scope(user,'message.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'status':'active'}]})
    if not customer_ids:return {'ok':True,'marked':0}
    query=await portal_notice_filter(user,customer_ids)
    query['read_by']={'$ne':user['id']}
    result=await db.notifications.update_many(query,{'$addToSet':{'read_by':user['id']}})
    return {'ok':True,'marked':result.modified_count}


@router.post('/customers/{cid}/360/notifications/{id}/read',response_model=Result)
async def mark_read(cid:str,id:str,user=Depends(current_user)):
    await authorize(user,cid,'message.read')
    query={'customer_id':cid,'channel':'in_app'} if staff(user) else await portal_notice_filter(user,[cid])
    result=await db.notifications.update_one({**query,'id':id},{'$addToSet':{'read_by':user['id']}})
    if not result.matched_count:fail(404,'NOT_FOUND','Notification not found.')
    return {'ok':True}


MOBILE_PORTAL_NOTIFICATION_KINDS=['file_order_status','file_order_question','license_expiry','shop_shipment_update','support_ticket_reply','abandoned_cart']
MOBILE_PORTAL_NOTIFICATION_FIELDS=('id','customer_id','kind','title','created_at','order_id','order_no',
    'from_status','to_status','customer_message','days_remaining','license_id','license_domain','expires_at',
    'shipment_id','shipment_no','shipment_status','carrier','tracking_number','tracking_url',
    'cart_item_count','cart_url',
    'ticket_id','ticket_no','subject')


def mobile_portal_notification_view(row,user_id):
    view={key:row[key] for key in MOBILE_PORTAL_NOTIFICATION_FIELDS if key in row}
    read_by=row.get('read_by')
    view['read']=user_id in read_by if isinstance(read_by,list) else False
    return view


@router.get('/mobile/notifications',response_model=list[Result])
async def mobile_portal_notifications(user=Depends(current_user)):
    if staff(user):fail(403,'PORTAL_ONLY','Mobile notifications are available to customer accounts only.')
    if not notification_preferences(user)['in_app']:return []
    scope=await customer_scope(user,'message.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'status':'active'}]})
    return await portal_notice_rows(user,customer_ids,100,mobile=True)


@router.post('/mobile/notifications/{id}/read',response_model=Result)
async def mobile_mark_notification_read(id:str,user=Depends(current_user)):
    if staff(user):fail(403,'PORTAL_ONLY','Mobile notifications are available to customer accounts only.')
    scope=await customer_scope(user,'message.read')
    customer_ids=await db.customers.distinct('id',{'$and':[scope,{'status':'active'}]})
    query=await portal_notice_filter(user,customer_ids)
    query['id']=id
    row=await db.notifications.find_one(query,{'_id':0,'id':1})
    if not row:fail(404,'NOT_FOUND','Notification not found.')
    await db.notifications.update_one(query,{'$addToSet':{'read_by':user['id']}})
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


@router.get('/staff/support-notifications',response_model=list[Result])
async def staff_support_notifications(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff notifications are available to staff accounts only.')
    await require(user,'support.read')
    scope=await customer_scope(user,'support.read')
    customer_ids=await db.customers.distinct('id',scope)
    if not customer_ids:return []
    rows=await db.staff_notifications.find({'recipient_user_id':user['id'],'customer_id':{'$in':customer_ids},
        'kind':'support_customer_reply','channel':'in_app'},
        {'_id':0,'id':1,'kind':1,'customer_id':1,'ticket_id':1,'message_id':1,'created_at':1,'read_at':1})\
        .sort('created_at',-1).limit(100).to_list(100)
    result=[]
    for row in rows:
        ticket=await db.tickets.find_one({'id':row['ticket_id'],'customer_id':row['customer_id'],
            'assigned_user_id':user['id']},{'_id':0,'id':1,'ticket_no':1,'subject':1})
        if not ticket:continue
        customer=await db.customers.find_one({'$and':[scope,{'id':row['customer_id']}]},
            {'_id':0,'business_name':1,'name':1})
        if not customer:continue
        result.append({**row,'ticket_no':ticket.get('ticket_no') or ticket['id'],
            'customer_name':customer.get('business_name') or customer.get('name') or 'Customer'})
    return result


@router.post('/staff/support-notifications/{id}/read',response_model=Result)
async def staff_support_notification_read(id:str,user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff notifications are available to staff accounts only.')
    await require(user,'support.read')
    row=await db.staff_notifications.find_one({'id':id,'recipient_user_id':user['id'],
        'kind':'support_customer_reply','channel':'in_app'},{'_id':0,'customer_id':1,'ticket_id':1})
    if not row:fail(404,'NOT_FOUND','Notification not found.')
    scope=await customer_scope(user,'support.read')
    if not await db.customers.find_one({'$and':[scope,{'id':row['customer_id']}]},{'_id':0,'id':1}):
        fail(404,'NOT_FOUND','Notification not found.')
    if not await db.tickets.find_one({'id':row['ticket_id'],'customer_id':row['customer_id'],
        'assigned_user_id':user['id']},{'_id':0,'id':1}):
        fail(404,'NOT_FOUND','Notification not found.')
    await db.staff_notifications.update_one({'id':id,'recipient_user_id':user['id'],
        'kind':'support_customer_reply'},{'$set':{'read_at':now()}})
    return {'ok':True}
