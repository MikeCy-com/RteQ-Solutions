"""Role-directed in-app event notifications. No customer text or secrets in alerts."""
from fastapi import APIRouter,Depends
from pymongo.errors import DuplicateKeyError
from core import db,document,now,fail,require,staff,permissions
from auth import current_user
router=APIRouter()

EVENT_ROLES={
 'website_chat':('customer_support','sales_manager','sales_rep'),
 'key_quote':('customer_support','sales_manager','sales_rep'),
 'support':('customer_support','technician'),
 'file':('tuning_manager','technician'),
 'file_order':('tuning_manager','customer_support','technician'),
 'file_service':('tuning_manager','technician'),
 'tuning':('tuning_manager','technician'),
 'shop':('shop_manager','sales_manager','sales_rep'),
 'checkout':('shop_manager','sales_manager'),
 'order':('shop_manager','sales_manager'),
 'catalogue':('catalogue_manager','catalog_manager','shop_manager'),
 'sales':('sales_manager','sales_rep'),
 'finance':('finance_manager','finance'),
 'invoice':('finance_manager','finance'),
 'payment':('finance_manager','finance'),
 'payments':('finance_manager','finance'),
 'refund':('finance_manager','finance'),
 'inventory':('shop_manager',),
 'customer':('customer_support',),
 'customer360':('customer_support',),
 'crm':('customer_support',),
 'licenses':('customer_support','license_operator'),
 'license':('customer_support','license_operator'),
 'remote':('customer_support','technician'),
 'remote_session':('customer_support','technician'),
 'loyalty':('sales_manager','customer_support'),
 'knowledge':('admin',),
 'ai':('admin',),
 'security':('super_admin',),
}
def roles_for_event(kind):
    prefix=kind.split('.',1)[0].replace('-','_')
    return EVENT_ROLES.get(prefix,('super_admin',))

async def notify(kind,entity_id=None,assigned_user_id=None,customer_id=None,summary=None,recipient_roles=None,source_event_id=None):
    """Persist one confidential notification per event with server-selected recipients."""
    role_names=set(recipient_roles or roles_for_event(kind))|{'super_admin'}
    prefix=kind.split('.',1)[0]
    if prefix in ('support','file','file_order','file_service','tuning','remote','remote_session'):
        if not assigned_user_id and entity_id:
            collection=(db.tickets if prefix=='support' else db.remote_sessions
                        if prefix in ('remote','remote_session') else db.file_orders)
            assigned=await collection.find_one({'id':entity_id},
                {'_id':0,'assigned_user_id':1,'assigned_technician_id':1,'technician_id':1})
            assigned_user_id=(assigned or {}).get('assigned_user_id') or (assigned or {}).get('assigned_technician_id') or (assigned or {}).get('technician_id')
        # Assigned technical events go to that technician, not to every technician.
        # Unassigned requests are routed to support/team managers.
        role_names.discard('technician')
    if kind.startswith('website_chat') or kind.startswith('key_quote'):role_names.add('admin')
    users=await db.users.find({'status':'active','roles':{'$in':list(role_names)}},{'_id':0,'id':1,'roles':1}).limit(500).to_list(500)
    ids={u['id'] for u in users if set(u.get('roles',[])) & role_names}
    if assigned_user_id:
        assigned=await db.users.find_one({'id':assigned_user_id,'status':'active'},
            {'_id':0,'id':1,'roles':1})
        if assigned and staff(assigned):ids.add(assigned_user_id)
    if not ids:return None
    alert=document(kind=kind,entity_id=entity_id,customer_id=customer_id,
        assigned_user_id=assigned_user_id,recipient_user_ids=sorted(ids),read_by=[],
        summary=(summary or kind.replace('.',' ').replace('_',' '))[:200],
        status='unread',channel='in_app')
    if source_event_id:
        alert['source_event_id']=source_event_id
        try:
            await db.staff_event_notifications.update_one({'source_event_id':source_event_id},
                {'$setOnInsert':alert.copy()},upsert=True)
        except DuplicateKeyError:
            pass  # Another dispatcher already persisted this source event.
        saved=await db.staff_event_notifications.find_one({'source_event_id':source_event_id},{'_id':0,'id':1})
        return saved['id'] if saved else alert['id']
    await db.staff_event_notifications.insert_one(alert.copy())
    return alert['id']

@router.get('/staff/event-notifications')
async def my_notifications(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    rows=await db.staff_event_notifications.find({'recipient_user_ids':user['id']},
        {'_id':0,'recipient_user_ids':0}).sort('created_at',-1).limit(60).to_list(60)
    for row in rows:row['unread']=user['id'] not in row.get('read_by',[])
    # Surface existing assigned support-reply and note-reminder alerts in the
    # same header feed instead of hiding them in a separate notification area.
    legacy=await db.staff_notifications.find({'recipient_user_id':user['id']},
        {'_id':0,'id':1,'kind':1,'created_at':1,'read_at':1,'ticket_id':1,'note_id':1,'customer_id':1}).sort('created_at',-1).limit(50).to_list(50)
    for notice in legacy:
        rows.append({'id':'staff:'+notice['id'],'kind':notice.get('kind','staff.message'),
            'entity_id':notice.get('ticket_id') or notice.get('note_id'),
            'customer_id':notice.get('customer_id'),
            'summary':notice.get('kind','Staff notification').replace('_',' ').capitalize(),
            'created_at':notice['created_at'],'unread':not bool(notice.get('read_at'))})
    rows.sort(key=lambda item:item.get('created_at') or '',reverse=True)
    rows=rows[:60]
    return {'items':rows,'unread':sum(row['unread'] for row in rows)}

@router.get('/staff/event-notifications/{notification_id}')
async def notification_detail(notification_id:str,user=Depends(current_user)):
    """Read only this user's event; used as safe detail fallback for rare kinds."""
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    if notification_id.startswith('staff:'):
        notice=await db.staff_notifications.find_one({
            'id':notification_id[6:],'recipient_user_id':user['id']},{
            '_id':0,'id':1,'kind':1,'created_at':1,'read_at':1,
            'ticket_id':1,'note_id':1,'customer_id':1})
        if not notice:fail(404,'NOT_FOUND','Notification not found.')
        return {'id':notification_id,'kind':notice.get('kind','staff.message'),
            'summary':notice.get('kind','Staff notification').replace('_',' ').capitalize(),
            'entity_id':notice.get('ticket_id') or notice.get('note_id'),
            'customer_id':notice.get('customer_id'),'created_at':notice.get('created_at'),
            'unread':not bool(notice.get('read_at'))}
    row=await db.staff_event_notifications.find_one({
        'id':notification_id,'recipient_user_ids':user['id']},{
        '_id':0,'id':1,'kind':1,'summary':1,'entity_id':1,
        'customer_id':1,'created_at':1,'read_by':1})
    if not row:fail(404,'NOT_FOUND','Notification not found.')
    row['unread']=user['id'] not in row.pop('read_by',[])
    return row

@router.post('/staff/event-notifications/{notification_id}/read')
async def mark_read(notification_id:str,user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    if notification_id.startswith('staff:'):
        result=await db.staff_notifications.update_one(
            {'id':notification_id[6:],'recipient_user_id':user['id']},
            {'$set':{'read_at':now()}})
    else:
        result=await db.staff_event_notifications.update_one({'id':notification_id,'recipient_user_ids':user['id']},
            {'$addToSet':{'read_by':user['id']}})
    if not result.matched_count:fail(404,'NOT_FOUND','Notification not found.')
    return {'ok':True}
