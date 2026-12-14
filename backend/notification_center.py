"""Role-directed in-app event notifications. No customer text or secrets in alerts."""
from fastapi import APIRouter,Depends,HTTPException
from pydantic import Field,StrictBool
from pymongo.errors import DuplicateKeyError
from core import db,document,now,fail,require,staff,permissions,audit,Input,Result,customer_scope,rate_limit
from auth import current_user
from notification_policy import notification_preferences
from notification_access import (can_receive_staff_event,permitted_legacy_notification,
    staff_category_preferences,CATEGORIES,available_staff_categories,category_for_event)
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
 'pos':('sales_manager','sales_rep','finance_manager','accountant_read_only'),
 'sales':('sales_manager','sales_rep'),
 'finance':('finance_manager','finance','accountant_read_only'),
 'invoice':('finance_manager','finance','accountant_read_only'),
 'payment':('finance_manager','finance','accountant_read_only'),
 'payments':('finance_manager','finance','accountant_read_only'),
 'refund':('finance_manager','finance','accountant_read_only'),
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
 'operations':('admin','super_admin'),
 'marketing':('marketing',),
 'cms':('marketing','admin'),
 'events':('marketing','customer_support'),
 'event_registration':('admin','marketing'),
 'registration':('admin',),
 'event':('marketing','customer_support'),
 'audit':('auditor','super_admin'),
 'report':('auditor','finance_manager','super_admin'),
 'wallet':('finance_manager','finance','tuning_manager','super_admin'),
 'consent':('customer_support','marketing'),
 'tools':('customer_support',),
 'vehicles':('customer_support',),
 'appointment':('customer_support','technician'),
}
async def _queue_staff_email_notices(notification_id,recipient_ids,strict=False):
    if not recipient_ids:return
    import logging
    from auth import queue_staff_event_email
    for recipient_id in sorted(recipient_ids):
        try:
            await queue_staff_event_email(recipient_id,notification_id)
        except Exception as exc:
            logging.warning('staff_notification_email_queue_failed error_type=%s',
                            type(exc).__name__)
            if strict:raise


def roles_for_event(kind):
    prefix=kind.split('.',1)[0].replace('-','_')
    return EVENT_ROLES.get(prefix,('super_admin',))

async def notify(kind,entity_id=None,assigned_user_id=None,customer_id=None,summary=None,recipient_roles=None,source_event_id=None):
    """Persist one confidential notification per event with server-selected recipients."""
    role_names=set(recipient_roles or roles_for_event(kind))|{'super_admin','admin'}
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
    if kind.startswith('shop.return_'):
        # Return/inspection requests are handled by shop managers, not
        # broadcast to every individual salesperson on the commercial team.
        role_names.discard('sales_rep')
    if kind.startswith('sales.opportunity.') and entity_id:
        owner=await db.sales_opportunities.find_one(
            {'id':entity_id},{'_id':0,'owner_user_id':1})
        assigned_user_id=(owner or {}).get('owner_user_id') or assigned_user_id
        # Keep the sales-rep role in the validated recipient policy, but
        # never fan out an opportunity to all representatives. Non-owners are
        # filtered below unless they have manager/admin authority.
    if kind.startswith('website_chat') or kind.startswith('key_quote'):role_names.add('admin')
    recipient_projection={'_id':0,'id':1,'roles':1,'grants':1,'denials':1,
                          '_role_capability_overrides':1,'notification_preferences':1,
                          'staff_notification_categories':1,'status':1,'email':1,
                          'email_verified':1}
    # Include active custom roles with an authorized scope profile. Profiles
    # and capabilities are loaded from the live role policy, not trusted from
    # a user-supplied role label.
    query_roles=set(role_names)
    roles_collection=getattr(db,'roles',None)
    if roles_collection is not None:
        custom=await roles_collection.find(
            {'role_type':'custom','status':'active','scope_profile':{'$in':sorted(role_names)}},
            {'_id':0,'key':1}).limit(200).to_list(200)
        query_roles.update(row['key'] for row in custom if row.get('key'))
    users=await db.users.find({'status':'active','roles':{'$in':sorted(query_roles)}},
                              recipient_projection).limit(500).to_list(500)
    if assigned_user_id and assigned_user_id not in {candidate['id'] for candidate in users}:
        assigned=await db.users.find_one({'id':assigned_user_id,'status':'active'},
            recipient_projection)
        if assigned:
            users.append(assigned)
    ids=set()
    email_ids=set()
    from auth import attach_role_capability_overrides
    for recipient in users:
        try:
            # Built-in roles can also have reduced capabilities. Reload the
            # same live policy used at sign-in and before email delivery;
            # never trust overrides copied into an earlier user snapshot.
            recipient=await attach_role_capability_overrides(recipient,database=db)
        except HTTPException as exc:
            if exc.status_code not in (403,503):raise
            # Invalid/revoked policies do not authorize a recipient. Database
            # failures propagate to the existing outbox retry mechanism,
            # rather than recording a partially selected event as delivered.
            continue
        if kind.startswith('sales.opportunity.') and assigned_user_id:
            effective_roles=set(recipient.get('roles') or [])|set(recipient.get('_role_scope_profiles') or [])
            if (recipient['id']!=assigned_user_id and
                not effective_roles&{'sales_manager','admin','super_admin'}):
                continue
        assigned=assigned_user_id if recipient['id']==assigned_user_id else None
        if can_receive_staff_event(recipient,kind,role_names,assigned_user_id=assigned,
                                   require_session_mfa=False):
            ids.add(recipient['id'])
        if can_receive_staff_event(recipient,kind,role_names,assigned_user_id=assigned,
                                   require_session_mfa=False,channel='email'):
            ids.add(recipient['id'])
            email_ids.add(recipient['id'])
    if not ids:return None
    alert=document(kind=kind,entity_id=entity_id,customer_id=customer_id,
        assigned_user_id=assigned_user_id,recipient_roles=sorted(role_names),
        recipient_user_ids=sorted(ids),read_by=[],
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
        resolved_id=saved['id'] if saved else alert['id']
        # Idempotent outbox keys allow the source consumer to safely retry when
        # queueing an optional email fails after the in-app record was saved.
        await _queue_staff_email_notices(resolved_id,email_ids,strict=True)
        return resolved_id
    await db.staff_event_notifications.insert_one(alert.copy())
    await _queue_staff_email_notices(alert['id'],email_ids)
    return alert['id']

async def staff_event_email_context(job):
    """Recheck opt-in and live access before releasing a queued generic email."""
    recipient=await db.users.find_one(
        {'id':job['user_id'],'status':'active','email_verified':True},
        {'_id':0,'id':1,'roles':1,'status':1,'name':1,'language':1,'email':1,
         'email_verified':1,'grants':1,'denials':1,'customer_ids':1,
         'organization_id':1,'_role_capability_overrides':1,
         'notification_preferences':1,'staff_notification_categories':1})
    if not recipient:return None
    from auth import attach_role_capability_overrides
    try:
        recipient=await attach_role_capability_overrides(recipient,database=db)
    except HTTPException as exc:
        if exc.status_code not in (403,503):raise
        return None
    # A transport/database failure must reach the email worker's retry path;
    # returning None would permanently cancel an otherwise valid queued email.
    notice=await db.staff_event_notifications.find_one(
        {'id':job['notification_id'],'recipient_user_ids':recipient['id']},
        {'_id':0})
    if not notice or recipient['id'] in (notice.get('read_by') or []):
        return None
    if not can_receive_staff_event(
        recipient,notice.get('kind',''),
        notice.get('recipient_roles') or roles_for_event(notice.get('kind','')),
        notice.get('assigned_user_id'),require_session_mfa=False,channel='email'):
        return None
    if not await _resource_currently_accessible(recipient,notice):
        return None
    return recipient


async def _resource_currently_accessible(user,row,cache=None):
    """Re-check resource scope, sharing lookups only within this one request."""
    cache=cache if cache is not None else {}
    kind=row.get('kind','')
    prefix=kind.split('.',1)[0].replace('-','_')
    entity_id=row.get('entity_id') or row.get('ticket_id')
    if prefix=='event_registration' and 'cms.write' not in permissions(user):return False
    if prefix=='registration' and not (set(user.get('roles') or [])&{'admin','super_admin'} and {'customer.read','customer.write','customer.settings.write'}.issubset(permissions(user))):return False
    if prefix in ('support','file','file_order','file_service','tuning','remote','remote_session'):
        assigned_only=bool(row.get('_require_assignment'))
        exempt={'super_admin','admin'} if assigned_only else {'super_admin','admin','tuning_manager','customer_support'}
        effective_roles=set(user.get('roles') or [])|set(user.get('_role_scope_profiles') or [])
        if entity_id and not effective_roles&exempt:
            key=('assignment',prefix,entity_id)
            if key not in cache:
                collection=(db.tickets if prefix=='support' else db.remote_sessions
                            if prefix in ('remote','remote_session') else db.file_orders)
                current=await collection.find_one(
                    {'id':entity_id},{'_id':0,'assigned_user_id':1,
                                      'assigned_technician_id':1,'technician_id':1})
                cache[key]=(current.get('assigned_user_id') or
                            current.get('assigned_technician_id') or current.get('technician_id')) if current else None
            if cache[key]!=user['id']:return False
    if kind.startswith('sales.opportunity.') and entity_id:
        effective_roles=set(user.get('roles') or [])|set(user.get('_role_scope_profiles') or [])
        if not effective_roles&{'sales_manager','admin','super_admin'}:
            owner_key=('sales_owner',entity_id)
            if owner_key not in cache:
                opportunity=await db.sales_opportunities.find_one(
                    {'id':entity_id},{'_id':0,'owner_user_id':1})
                cache[owner_key]=(opportunity or {}).get('owner_user_id')
            if cache[owner_key]!=user['id']:return False
    customer_id=row.get('customer_id')
    if customer_id:
        if category_for_event(kind)=='finance':
            scope_permission=('finance.read' if 'finance.read' in permissions(user)
                              else 'tuning.wallet.read' if prefix=='wallet' else 'finance.read')
        else:
            scope_permission='customer.read'
        if scope_permission not in permissions(user):return False
        scope_key=('scope',scope_permission)
        if scope_key not in cache:
            try:
                cache[scope_key]=await customer_scope(user,scope_permission)
            except HTTPException as exc:
                if exc.status_code!=403:raise
                # Cache only a verified permission denial for this request.
                # Lookup failures must reach the worker's retry path, not
                # become a permanent cancellation or a false empty inbox.
                cache[scope_key]=None
        if cache[scope_key] is None:return False
        customer_key=('customer',scope_permission,customer_id)
        if customer_key not in cache:
            exists=await db.customers.find_one(
                {'$and':[cache[scope_key],{'id':customer_id}]},{'_id':0,'id':1})
            cache[customer_key]=bool(exists)
        if not cache[customer_key]:return False
    return True


async def visible_staff_notifications(user):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    rows=await db.staff_event_notifications.find(
        {'recipient_user_ids':user['id']},
        {'_id':0,'recipient_user_ids':0}).sort('created_at',-1).limit(120).to_list(120)
    visible=[]
    resource_cache={}
    for row in rows:
        if not can_receive_staff_event(
            user,row.get('kind',''),row.get('recipient_roles') or roles_for_event(row.get('kind','')),
            row.get('assigned_user_id')):
            continue
        if await _resource_currently_accessible(user,row,resource_cache):
            visible.append({
                'id':row['id'],'kind':row.get('kind',''),
                'entity_id':row.get('entity_id'),'summary':row.get('summary',''),
                'created_at':row.get('created_at'),'unread':user['id'] not in (row.get('read_by') or []),
                'category':category_for_event(row.get('kind','')),
            })
    legacy=await db.staff_notifications.find(
        {'recipient_user_id':user['id']},
        {'_id':0,'id':1,'kind':1,'created_at':1,'read_at':1,'ticket_id':1,
         'note_id':1,'customer_id':1,'action_path':1}
    ).sort('created_at',-1).limit(80).to_list(80)
    for row in legacy:
        if not permitted_legacy_notification(user,row):
            continue
        if not await _resource_currently_accessible(
            user,{**row,'kind':'support.reply' if row.get('kind')=='support_customer_reply'
                  else row.get('kind',''),
                  '_require_assignment':row.get('kind')=='support_customer_reply'},resource_cache):
            continue
        kind=row.get('kind','staff.message')
        visible.append({
            'id':'staff:'+row['id'],'kind':kind,
            'entity_id':row.get('ticket_id') or row.get('note_id'),
            'summary':kind.replace('_',' ').capitalize()[:120],
            'created_at':row.get('created_at'),'unread':not bool(row.get('read_at')),
            'category':'critical' if kind=='operational_alert' else
                       'support' if kind=='support_customer_reply' else 'customers',
            'action_path':row.get('action_path') if kind=='operational_alert' else None,
        })
    visible.sort(key=lambda item:item.get('created_at') or '',reverse=True)
    return visible[:60]


@router.get('/staff/event-notifications',response_model=Result)
async def my_notifications(user=Depends(current_user)):
    rows=await visible_staff_notifications(user)
    return {'items':rows,'unread':sum(row['unread'] for row in rows)}


@router.post('/staff/event-notifications/read-all',response_model=Result)
async def mark_all_read(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    await rate_limit('staff-notification-bulk:'+user['id'],12,60)
    rows=await visible_staff_notifications(user)
    touched=0
    for row in rows:
        if not row.get('unread'):continue
        if row['id'].startswith('staff:'):
            result=await db.staff_notifications.update_one(
                {'id':row['id'][6:],'recipient_user_id':user['id']},
                {'$set':{'read_at':now()}})
        else:
            result=await db.staff_event_notifications.update_one(
                {'id':row['id'],'recipient_user_ids':user['id']},
                {'$addToSet':{'read_by':user['id']}})
        touched+=int(bool(result.matched_count))
    return {'ok':True,'marked':touched}


@router.post('/staff/event-notifications/{notification_id}/read',response_model=Result)
async def mark_read(notification_id:str,user=Depends(current_user)):
    rows=await visible_staff_notifications(user)
    if notification_id not in {row['id'] for row in rows}:
        fail(404,'NOT_FOUND','Notification not found or no longer available.')
    if notification_id.startswith('staff:'):
        result=await db.staff_notifications.update_one(
            {'id':notification_id[6:],'recipient_user_id':user['id']},
            {'$set':{'read_at':now()}})
    else:
        result=await db.staff_event_notifications.update_one(
            {'id':notification_id,'recipient_user_ids':user['id']},
            {'$addToSet':{'read_by':user['id']}})
    if not result.matched_count:fail(404,'NOT_FOUND','Notification not found.')
    return {'ok':True}


@router.get('/staff/event-notifications/preferences',response_model=Result)
async def get_staff_notification_preferences(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    available=available_staff_categories(user)
    return {'categories':{key:value for key,value in staff_category_preferences(user).items()
                          if key in available},
            'available_categories':available,
            'mandatory_categories':['critical'],
            'in_app_enabled':notification_preferences(user)['in_app']}


class StaffNotificationSettings(Input):
    categories:dict[str,StrictBool]=Field(min_length=1,max_length=10)


@router.patch('/staff/event-notifications/preferences',response_model=Result)
async def update_staff_notification_preferences(body:StaffNotificationSettings,
                                                user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    await rate_limit('staff-notification-preferences:'+user['id'],12,300)
    invalid=set(body.categories)-set(available_staff_categories(user))
    if invalid:fail(422,'INVALID_NOTIFICATION_CATEGORY','Unknown or mandatory category cannot be disabled.')
    values={**staff_category_preferences(user),**body.categories}
    result=await db.users.update_one(
        {'id':user['id'],'status':'active'},
        {'$set':{'staff_notification_categories':values,'updated_at':now()},
         '$inc':{'record_version':1}})
    if not result.matched_count:fail(409,'ACCOUNT_CHANGED','Refresh your account and try again.')
    await audit(user,'profile.staff_notification_categories_changed','user',user['id'],
                after={'changed_categories':sorted(body.categories)})
    available=available_staff_categories(user)
    return {'categories':{key:value for key,value in values.items() if key in available},
            'available_categories':available,'mandatory_categories':['critical']}


@router.get('/staff/event-notifications/{notification_id}')
async def notification_detail(notification_id:str,user=Depends(current_user)):
    rows=await visible_staff_notifications(user)
    row=next((item for item in rows if item.get('id')==notification_id),None)
    if not row:fail(404,'NOT_FOUND','Notification not found.')
    return {key:row.get(key) for key in ('id','kind','summary','entity_id','created_at','unread')}
