import os,io,csv,asyncio,logging,re
from delivery_settings import smtp_delivery_ready as _smtp_delivery_ready
from datetime import date,datetime,timezone,timedelta
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from pydantic import Field, field_validator
from typing import Literal
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from core import db,client,Input,Result,document,now,fail,audit,require,customer_scope,permissions,staff,customer_record,rate_limit,PERMISSIONS,ACCOUNTANT_READ_ONLY_PERMISSIONS,ROLE_CAPABILITY_LOCKED,CUSTOM_ROLE_SCOPE_PROFILES
from auth import current_user,safe_user
from operations import dashboard_appointments,unread_conversation_summary,_day_window,_user_zone
from role_admin_policy import roles_requiring_super_admin
from email_delivery import smtp_configured
from storage import scanner_configured
from operations_dashboard_policy import registration_review_query,shop_orders_to_prepare_query

router=APIRouter()

async def _operation_customer_ids(scope):
    return await db.customers.distinct('id',{'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})

@router.get('/capabilities',response_model=Result)
async def capabilities(user=Depends(current_user)):
    hello=await client.admin.command('hello')
    return {'transactions':bool(hello.get('setName') or hello.get('msg')=='isdbgrid'),'remote':False,'card_payments':False,
        'email':await _smtp_delivery_ready(),'ai':bool((await db.ai_settings.find_one({'id':'gateway'},{'_id':0,'enabled':1}) or {}).get('enabled')),'scanner':await asyncio.to_thread(scanner_configured),'private_storage':True,'release_approved':False}

@router.post('/operations/dashboard-visit',response_model=Result)
async def dashboard_visit(user=Depends(current_user)):
    """Snapshot *new, still actionable* work since this staff user's last visit.

    A visit is an explicit action, never triggered by the 30-second dashboard
    refresh. Persist only this user's last time; no copied customer records,
    message bodies or mutable counters.
    """
    if not staff(user):
        fail(403,'STAFF_ONLY','The back-office dashboard is for staff.')
    await require(user,'customer.read')
    checked_at=now()
    previous=await db.dashboard_visits.find_one({'_id':user['id']},
        {'_id':0,'last_opened_at':1})
    since=(previous or {}).get('last_opened_at')
    first_visit=not isinstance(since,str) or not since or since>=checked_at
    if first_visit:
        # A first visit creates the baseline but never invents a past window.
        await db.dashboard_visits.update_one({'_id':user['id']},
            {'$max':{'last_opened_at':checked_at}},upsert=True)
        return {'has_previous_visit':False,'since':None,'checked_at':checked_at,
                'support_new_open':None,'files_new_open':None,
                'revisions_new_open':None,'website_unread_new':None,
                'registrations_new_pending':None,'shop_orders_new_ready':None}
    grants=permissions(user)
    denied=set(user.get('denials',[]))
    roles=set(user.get('roles',[]))
    technician_only='technician' in roles and not roles&{'admin','super_admin'}
    async def new_scoped_count(permission,collection,filter):
        if permission not in grants or permission in denied:return None
        scope=await customer_scope(user,permission)
        customer_ids=await _operation_customer_ids(scope)
        if not customer_ids:return 0
        query={'customer_id':{'$in':customer_ids},**filter}
        if technician_only:query['assigned_user_id']=user['id']
        return await getattr(db,collection).count_documents(query)

    created={'$gt':since,'$lte':checked_at}
    support=await new_scoped_count('support.read','tickets',{
        'status':{'$nin':['resolved','closed']},'created_at':created})
    files=await new_scoped_count('file.read','file_orders',{
        'status':{'$in':['submitted','working','quality_review',
            'partially_fulfilled','on_hold','revision_requested']},
        '$or':[{'submitted_at':created},
               {'submitted_at':{'$in':[None,'']},'created_at':created}]})
    revisions=await new_scoped_count('file.read','file_orders',{
        'status':'revision_requested','updated_at':created})
    website=None
    if 'message.read' in grants and 'message.read' not in denied:
        website=await db.contact_enquiries.count_documents({
            'read_at':{'$exists':False},'created_at':created})
    registrations_new=None
    if staff(user) and bool(roles&{'admin','super_admin'}) and (
            {'customer.read','customer.write','customer.settings.write'} <= (grants-denied)):
        registrations_new=await db.customer_registration_requests.count_documents(registration_review_query(created))
    shop_new=None
    if staff(user) and 'shop.orders.view' in grants and 'shop.orders.view' not in denied:
        from shop_policy import order_scope
        order_vis=await order_scope(user,'shop.orders.view')
        shop_new=await db.checkout_orders.count_documents(shop_orders_to_prepare_query(order_vis,created))
    # Commit only after every authorised count succeeds. A temporary database
    # failure must not silently advance the checkpoint and lose missed work.
    # $max prevents concurrent dashboard visits moving the timestamp backwards.
    await db.dashboard_visits.update_one({'_id':user['id']},
        {'$max':{'last_opened_at':checked_at}},upsert=True)
    return {'has_previous_visit':True,'since':since,'checked_at':checked_at,
            'support_new_open':support,'files_new_open':files,
            'revisions_new_open':revisions,'website_unread_new':website,
            'registrations_new_pending':registrations_new,
            'shop_orders_new_ready':shop_new}


@router.get('/operations',response_model=Result)
async def operations(user=Depends(current_user)):
    if staff(user):await require(user,'customer.read')
    scope=await customer_scope(user);ids=await _operation_customer_ids(scope);current_time=now()
    roles=set(user.get('roles',[]));perms=permissions(user);denied=set(user.get('denials',[]))
    ticket_query={'customer_id':{'$in':[]},'status':{'$nin':['resolved','closed']}}
    recent_tickets=[];ticket_count=0;support_breakdown={'new':0,'unassigned':0,'waiting':0,'escalated':0}
    if 'support.read' not in denied and (not staff(user) or 'support.read' in perms):
        ticket_scope=await customer_scope(user,'support.read')
        ticket_ids=await _operation_customer_ids(ticket_scope)
        ticket_query['customer_id']={'$in':ticket_ids}
        if 'technician' in roles and not roles&{'admin','super_admin'}:ticket_query['assigned_user_id']=user['id']
        ticket_count=await db.tickets.count_documents(ticket_query)
        recent_tickets=await db.tickets.find(ticket_query,{
            '_id':0,'id':1,'ticket_no':1,'subject':1,'status':1,
            'priority':1,'created_at':1,'updated_at':1}).sort([('updated_at',-1),('created_at',-1)]).limit(5).to_list(5)
        support_base={'customer_id':{'$in':ticket_ids},'status':{'$nin':['resolved','closed']}}
        if 'technician' in roles and not roles&{'admin','super_admin'}:support_base['assigned_user_id']=user['id']
        support_breakdown['new']=await db.tickets.count_documents({**support_base,'status':'open'})
        support_breakdown['unassigned']=await db.tickets.count_documents({**support_base,'assigned_user_id':None})
        support_breakdown['waiting']=await db.tickets.count_documents({**support_base,'status':'waiting'})
        support_breakdown['escalated']=await db.tickets.count_documents({**support_base,'priority':'urgent'})
    order_query={'customer_id':{'$in':[]},'status':{'$in':['submitted','working','quality_review','partially_fulfilled','on_hold','revision_requested']}}
    recent_orders=[];order_count=0
    if 'file.read' not in denied and (not staff(user) or 'file.read' in perms):
        file_scope=await customer_scope(user,'file.read')
        file_ids=await _operation_customer_ids(file_scope)
        order_query['customer_id']={'$in':file_ids}
        if 'technician' in roles and not roles&{'admin','super_admin'}:order_query['assigned_user_id']=user['id']
        order_count=await db.file_orders.count_documents(order_query)
        recent_orders=await db.file_orders.find(order_query,{
            '_id':0,'id':1,'order_no':1,'vehicle':1,'status':1,
            'items.name':1,'created_at':1,'submitted_at':1,'updated_at':1
        }).sort([('updated_at',-1),('created_at',-1)]).limit(5).to_list(5)
    message_count=0;unread_conversations=[]
    if 'message.read' not in denied and ('message.read' in perms or roles&{'customer','dealer'}):
        message_scope=await customer_scope(user,'message.read')
        message_ids=await _operation_customer_ids(message_scope)
        summary=await unread_conversation_summary(user,message_ids)
        message_count=summary['count'];unread_conversations=summary['recent']
    wallet=None
    if 'customer' in roles and user.get('customer_ids'):
        wallet_scope=await customer_scope(user)
        wallet_ids=await _operation_customer_ids(wallet_scope)
        wallet=await db.wallets.find_one({'customer_id':{'$in':wallet_ids}},{'_id':0})
    activity=[]
    if 'audit.read' in perms:activity=await db.audit_events.find({},{'_id':0}).sort('created_at',-1).limit(8).to_list(8)
    license_ids=[]
    if 'licenses.read' not in denied and ('licenses.read' in perms or roles&{'customer','dealer'}):
        license_scope=await customer_scope(user,'licenses.read')
        license_ids=await _operation_customer_ids(license_scope)
    expiring=[];license_expiry_counts={'7_days':0,'30_days':0,'60_days':0,'90_days':0,'expired_today':0}
    if license_ids:
        visible_license_customers=set(ids).intersection(license_ids)
        customer_names={}
        if visible_license_customers:
            customer_rows=await db.customers.find({'id':{'$in':list(visible_license_customers)}},{'_id':0,'id':1,'business_name':1}).to_list(len(visible_license_customers))
            customer_names={row['id']:row.get('business_name','') for row in customer_rows}
        soon=(datetime.now(timezone.utc)+timedelta(days=30)).isoformat()
        for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}}),('subscriptions',{'migrated_to':{'$exists':False}})):
            query={'customer_id':{'$in':license_ids},'status':'active','starts_at':{'$lte':current_time},'ends_at':{'$gt':current_time,'$lte':soon},**extra}
            rows=await db[collection].find(query,{'_id':0,'id':1,'customer_id':1,'name':1,'type':1,'ends_at':1}).sort('ends_at',1).limit(5).to_list(5)
            for row in rows:expiring.append({'id':row['id'],'customer_id':row['customer_id'],'customer_name':customer_names.get(row['customer_id']),'customer_visible':row['customer_id'] in visible_license_customers,'name':row.get('name') or row.get('type') or 'License','ends_at':row['ends_at']})
        expiring.sort(key=lambda row:row['ends_at'])
        expiring=expiring[:5]
        for days in (7,30,60,90):
            deadline=(datetime.now(timezone.utc)+timedelta(days=days)).isoformat();count=0
            for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}}),('subscriptions',{'migrated_to':{'$exists':False}})):
                count+=await db[collection].count_documents({'customer_id':{'$in':license_ids},'status':'active','starts_at':{'$lte':current_time},'ends_at':{'$gt':current_time,'$lte':deadline},**extra})
            license_expiry_counts[f'{days}_days']=count
        today_start,tomorrow_start,_=_day_window(user);expired_today=0
        for collection,extra in (('update_licenses',{}),('entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}}),('subscriptions',{'migrated_to':{'$exists':False}})):
            expired_today+=await db[collection].count_documents({'customer_id':{'$in':license_ids},'status':{'$in':['active','expired']},'ends_at':{'$gte':today_start,'$lt':tomorrow_start,'$lte':current_time},**extra})
        license_expiry_counts['expired_today']=expired_today
    remote_requests=[];remote_count=0
    if staff(user) and 'remote.read' not in denied and 'remote.read' in perms:
        remote_scope=await customer_scope(user,'remote.read')
        remote_ids=await _operation_customer_ids(remote_scope)
        remote_query={'customer_id':{'$in':remote_ids},'$or':[{'state':{'$in':['awaiting_consent','ready','assigned']}},{'state':'authorized','expires_at':{'$gt':current_time}}]}
        if 'technician' in roles and not roles&{'admin','super_admin'}:remote_query['technician_id']=user['id']
        remote_count=await db.remote_authorizations.count_documents(remote_query)
        remote_requests=await db.remote_authorizations.find(remote_query,{'_id':0,'id':1,'customer_id':1,'ticket_no':1,'device_name':1,'state':1,'created_at':1,'technician_name':1}).sort('created_at',-1).limit(5).to_list(5)
        visible=set(ids).intersection(remote_ids)
        names=await db.customers.find({'id':{'$in':list(visible)}},{'_id':0,'id':1,'business_name':1}).to_list(len(visible)) if visible else []
        name_by_id={row['id']:row.get('business_name','') for row in names}
        for row in remote_requests:
            row['customer_visible']=row['customer_id'] in visible
            row['customer_name']=name_by_id.get(row['customer_id']) if row['customer_visible'] else None
    new_customer_count=0;new_customers=[]
    if staff(user) and 'customer.read' not in denied and 'customer.read' in perms:
        since=(datetime.now(timezone.utc)-timedelta(days=7)).isoformat()
        new_customer_query={'$and':[scope,{'onboarding_state':{'$ne':'pending'}},{'created_at':{'$gte':since}}]}
        new_customer_count=await db.customers.count_documents(new_customer_query)
        new_customers=await db.customers.find(new_customer_query,{'_id':0,'id':1,'business_name':1,'owner_org_id':1,'customer_type':1,'created_at':1}).sort('created_at',-1).limit(5).to_list(5)
        for row in new_customers:row['sales_channel']='direct' if row.get('owner_org_id')=='rteq' else 'dealer'
    website_enquiry_count=0;website_enquiries=[]
    if staff(user) and 'message.read' in perms:
        new_enquiry_query={'read_at':{'$exists':False}}
        website_enquiry_count=await db.contact_enquiries.count_documents(new_enquiry_query)
        website_enquiries=await db.contact_enquiries.find(new_enquiry_query,{'_id':0,'id':1,'name':1,'subject':1,'created_at':1}).sort('created_at',-1).limit(5).to_list(5)
    finance_exceptions={'overdue_invoices':0,'failed_payments':0,'credit_notes_awaiting_approval':0}
    if staff(user) and 'finance.read' not in denied and 'finance.read' in perms:
        finance_scope=await customer_scope(user,'finance.read')
        finance_ids=await _operation_customer_ids(finance_scope)
        local_day=datetime.now(_user_zone(user)).date().isoformat()
        finance_exceptions['overdue_invoices']=await db.invoices.count_documents({'customer_id':{'$in':finance_ids},'status':{'$in':['issued','partially_paid','overdue']},'due_date':{'$lt':local_day}})
        finance_exceptions['failed_payments']=await db.checkout_orders.count_documents({'customer_id':{'$in':finance_ids},'payment_status':'failed'})
        finance_exceptions['credit_notes_awaiting_approval']=await db.credit_notes.count_documents({'customer_id':{'$in':finance_ids},'status':'pending_approval'})
    workload=[]
    if staff(user) and ('support.read' in perms or 'file.read' in perms):
        counts={}
        if 'support.read' in perms:
            workload_scope=await customer_scope(user,'support.read');workload_ids=await _operation_customer_ids(workload_scope)
            work_query={'customer_id':{'$in':workload_ids},'status':{'$nin':['resolved','closed']},'assigned_user_id':{'$type':'string'}}
            if 'technician' in roles and not roles&{'admin','super_admin'}:work_query['assigned_user_id']=user['id']
            for row in await db.tickets.aggregate([{'$match':work_query},{'$group':{'_id':'$assigned_user_id','count':{'$sum':1}}}]).to_list(200):counts[row['_id']]={'tickets':row['count'],'file_orders':0}
        if 'file.read' in perms:
            workload_scope=await customer_scope(user,'file.read');workload_ids=await _operation_customer_ids(workload_scope)
            work_query={'customer_id':{'$in':workload_ids},'status':{'$in':['submitted','working','quality_review','partially_fulfilled','on_hold','revision_requested']},'assigned_user_id':{'$type':'string'}}
            if 'technician' in roles and not roles&{'admin','super_admin'}:work_query['assigned_user_id']=user['id']
            for row in await db.file_orders.aggregate([{'$match':work_query},{'$group':{'_id':'$assigned_user_id','count':{'$sum':1}}}]).to_list(200):counts.setdefault(row['_id'],{'tickets':0,'file_orders':0})['file_orders']=row['count']
        if counts:
            techs=await db.users.find({'id':{'$in':list(counts)}},{'_id':0,'id':1,'name':1}).to_list(len(counts))
            workload=[{'id':row['id'],'name':row.get('name',''),'tickets':counts[row['id']]['tickets'],'file_orders':counts[row['id']]['file_orders']} for row in techs]
            workload.sort(key=lambda row:(-(row['tickets']+row['file_orders']),row['name'].casefold()))
            workload=workload[:8]
    entitlement_count=0
    if license_ids:
        active_license_query={'customer_id':{'$in':license_ids},'status':'active','starts_at':{'$lte':current_time},'ends_at':{'$gt':current_time}}
        entitlement_count=await db.update_licenses.count_documents(active_license_query)
        entitlement_count+=await db.entitlements.count_documents({**active_license_query,'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}})
        entitlement_count+=await db.subscriptions.count_documents({**active_license_query,'migrated_to':{'$exists':False}})
    pending_registrations=0;recent_registrations=[]
    registration_reviewer=(staff(user) and bool(roles&{'admin','super_admin'}) and
        {'customer.read','customer.write','customer.settings.write'}.issubset(perms-denied))
    if registration_reviewer:
        review_query=registration_review_query()
        pending_registrations=await db.customer_registration_requests.count_documents(review_query)
        recent_registrations=await db.customer_registration_requests.find(review_query,{
            '_id':0,'id':1,'business_name':1,'name':1,'account_type':1,'created_at':1
        }).sort('created_at',-1).limit(5).to_list(5)
    shop_orders_ready=0;recent_shop_orders=[]
    if staff(user) and 'shop.orders.view' in perms and 'shop.orders.view' not in denied:
        from shop_policy import order_scope
        shop_scope=await order_scope(user,'shop.orders.view')
        ready=shop_orders_to_prepare_query(shop_scope)
        shop_orders_ready=await db.checkout_orders.count_documents(ready)
        recent_shop_orders=await db.checkout_orders.find(ready,{
            '_id':0,'id':1,'order_no':1,'customer_name':1,'created_at':1,
            'verified_at':1,'fulfilment_status':1,'status':1,'items.title':1,
            'shipping_address_verified':1
        }).sort('verified_at',-1).limit(5).to_list(5)
    active_customers=await db.customers.count_documents({'$and':[scope,{'status':'active','onboarding_state':{'$ne':'pending'},'portal_enabled':{'$ne':False}}]})
    appointment_data=await dashboard_appointments(user)
    return {'customers':active_customers,'tickets':ticket_count,'file_orders':order_count,'messages':message_count,
        'recent_tickets':recent_tickets,'recent_orders':recent_orders,'activity':activity,'expiring_licenses':expiring,
        'wallet':wallet or {'available':0,'reserved':0},'entitlements':entitlement_count,
        'support_breakdown':support_breakdown,'remote_requests':remote_requests,'remote_requests_count':remote_count,'license_expiry_counts':license_expiry_counts,
        'new_customers':new_customers,'new_customers_count':new_customer_count,'website_enquiries':website_enquiries,
        'website_enquiries_unread':website_enquiry_count,'unread_conversations':unread_conversations,
        'finance_exceptions':finance_exceptions,'technician_workload':workload,
        'pending_registrations':pending_registrations,'recent_registrations':recent_registrations,
        'shop_orders_ready':shop_orders_ready,'recent_shop_orders':recent_shop_orders,**appointment_data}

@router.get('/admin/audit',response_model=list[Result])
async def audit_events(user=Depends(current_user)):
    await require(user,'audit.read')
    return await db.audit_events.find({},{'_id':0}).sort('created_at',-1).limit(200).to_list(200)

@router.get('/admin/users',response_model=list[Result])
async def users(user=Depends(current_user)):
    await require(user,'users.write')
    rows=await db.users.find({},{'_id':0,'password_hash':0,'mfa_secret':0}).to_list(200)
    return [{**safe_user(u),'bootstrap_owner':bool(u.get('bootstrap_owner'))} for u in rows]

@router.get('/admin/role-capabilities',response_model=Result)
async def role_capabilities(user=Depends(current_user)):
    await require(user,'users.write')
    if 'super_admin' not in user.get('roles',[]):fail(403,'SUPER_ADMIN_REQUIRED','Only a Super Admin can inspect the role capability matrix.')
    saved=await db.role_capability_policies.find({},{'_id':0,'role':1,'permissions':1,'record_version':1}).to_list(100)
    policies={row['role']:row for row in saved}
    available_permissions=sorted(_permission_catalog())
    roles=[]
    effective_permissions={}
    for role,default in sorted(PERMISSIONS.items()):
        policy=policies.get(role) or {}
        raw_permissions=policy.get('permissions',sorted(default))
        if (not isinstance(raw_permissions,list)
                or any(not isinstance(permission,str) for permission in raw_permissions)):
            fail(503,'ROLE_POLICY_UNAVAILABLE','A role capability policy could not be verified.')
        selected=set(raw_permissions)
        if not selected.issubset(default):
            fail(503,'ROLE_POLICY_UNAVAILABLE','A role capability policy is outside its approved permission set.')
        effective_permissions[role]=set(selected)
        roles.append({'role':role,'default_permissions':sorted(default),
            'permissions':sorted(selected),'allowed_permissions':sorted(default),
            'record_version':policy.get('record_version',0),'editable':role not in ROLE_CAPABILITY_LOCKED,'custom':False})
    custom=await db.roles.find({'role_type':'custom','status':'active'},
        {'_id':0,'key':1,'name_en':1,'name_el':1,'description_en':1,'description_el':1,
         'permissions':1,'baseline_permissions':1,'record_version':1,'scope_profile':1}).sort('key',1).limit(100).to_list(100)
    catalog=set(available_permissions)
    for row in custom:
        selected=row.get('permissions')
        baseline=row.get('baseline_permissions',selected)
        profile=row.get('scope_profile')
        if (profile not in CUSTOM_ROLE_SCOPE_PROFILES or not isinstance(selected,list) or any(not isinstance(value,str) for value in selected)
                or not set(selected).issubset(catalog) or not isinstance(baseline,list)
                or any(not isinstance(value,str) for value in baseline) or not set(baseline).issubset(catalog)
                or not set(selected).issubset(effective_permissions[profile])):
            fail(503,'ROLE_POLICY_UNAVAILABLE','A custom role capability policy could not be verified.')
        roles.append({'role':row['key'],'default_permissions':sorted(set(baseline)&effective_permissions[profile]),'permissions':sorted(set(selected)),
            'allowed_permissions':sorted(effective_permissions[profile]),'record_version':row.get('record_version',0),
            'editable':True,'custom':True,'name_en':row.get('name_en',''),'name_el':row.get('name_el',''),
            'description_en':row.get('description_en',''),'description_el':row.get('description_el',''),
            'scope_profile':profile})
    return {'roles':roles,'available_permissions':available_permissions}


def _permission_catalog():
    return {permission for role_permissions in PERMISSIONS.values() for permission in role_permissions}


async def _effective_role_permissions(role):
    policy=await db.role_capability_policies.find_one({'role':role},{'_id':0,'permissions':1})
    selected=policy.get('permissions') if policy is not None else sorted(PERMISSIONS[role])
    if (not isinstance(selected,list) or any(not isinstance(value,str) for value in selected)
            or not set(selected).issubset(PERMISSIONS[role])):
        fail(503,'ROLE_POLICY_UNAVAILABLE','The selected data-scope role could not be verified.')
    return set(selected)


class RoleCapabilitiesChange(Input):
    record_version:int=Field(ge=0)
    permissions:list[str]=Field(default_factory=list,max_length=200)
    reason:str=Field(min_length=5,max_length=500)

    @field_validator('reason')
    @classmethod
    def normalize_reason(cls,value):
        value=value.strip()
        if len(value)<5:raise ValueError('Enter a reason of at least five characters.')
        return value


def _clean_custom_role_label(value):
    value=value.strip()
    if len(value)<2:raise ValueError('Enter a role name of at least two characters.')
    return value


def _clean_role_reason(value):
    value=value.strip()
    if len(value)<5:raise ValueError('Enter a reason of at least five characters.')
    return value


class CustomRoleCreate(Input):
    key:str=Field(min_length=8,max_length=50)
    scope_profile:str=Field(min_length=2,max_length=50)
    name_en:str=Field(min_length=2,max_length=100)
    name_el:str=Field(min_length=2,max_length=100)
    description_en:str=Field(default='',max_length=500)
    description_el:str=Field(default='',max_length=500)
    permissions:list[str]=Field(default_factory=list,max_length=200)
    reason:str=Field(min_length=5,max_length=500)

    @field_validator('key')
    @classmethod
    def validate_key(cls,value):
        value=value.strip().lower()
        if not re.fullmatch(r'custom_[a-z0-9](?:[a-z0-9_]{0,40})',value) or value.endswith('_'):
            raise ValueError('Use a unique key beginning with custom_, such as custom_workshop_manager.')
        return value

    @field_validator('scope_profile')
    @classmethod
    def validate_scope_profile(cls,value):
        if value not in CUSTOM_ROLE_SCOPE_PROFILES:raise ValueError('Choose a supported existing staff role as the data scope.')
        return value

    @field_validator('name_en','name_el')
    @classmethod
    def clean_names(cls,value):return _clean_custom_role_label(value)

    @field_validator('description_en','description_el')
    @classmethod
    def clean_descriptions(cls,value):return value.strip()

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):return _clean_role_reason(value)


class CustomRoleUpdate(Input):
    scope_profile:str=Field(min_length=2,max_length=50)
    name_en:str=Field(min_length=2,max_length=100)
    name_el:str=Field(min_length=2,max_length=100)
    description_en:str=Field(default='',max_length=500)
    description_el:str=Field(default='',max_length=500)
    permissions:list[str]=Field(default_factory=list,max_length=200)
    record_version:int=Field(ge=1)
    reason:str=Field(min_length=5,max_length=500)

    @field_validator('name_en','name_el')
    @classmethod
    def clean_names(cls,value):return _clean_custom_role_label(value)

    @field_validator('scope_profile')
    @classmethod
    def validate_scope_profile(cls,value):
        if value not in CUSTOM_ROLE_SCOPE_PROFILES:raise ValueError('Choose a supported existing staff role as the data scope.')
        return value

    @field_validator('description_en','description_el')
    @classmethod
    def clean_descriptions(cls,value):return value.strip()

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):return _clean_role_reason(value)


class RoleArchive(Input):
    record_version:int=Field(ge=1)
    reason:str=Field(min_length=5,max_length=500)

    @field_validator('reason')
    @classmethod
    def clean_reason(cls,value):return _clean_role_reason(value)


@router.get('/admin/roles',response_model=list[Result])
async def custom_roles(user=Depends(current_user)):
    await require(user,'users.write')
    if 'super_admin' not in user.get('roles',[]):fail(403,'SUPER_ADMIN_REQUIRED','Only a Super Admin can manage custom roles.')
    rows=await db.roles.find({'role_type':'custom','status':'active'},
        {'_id':0,'key':1,'scope_profile':1,'name_en':1,'name_el':1,'description_en':1,'description_el':1,'record_version':1}).sort('name_en',1).limit(100).to_list(100)
    return rows


@router.post('/admin/roles',response_model=Result)
async def create_custom_role(body:CustomRoleCreate,user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    selected=sorted(set(body.permissions))
    if len(selected)!=len(body.permissions):fail(422,'DUPLICATE_PERMISSION','Choose each capability only once.')
    if body.scope_profile not in CUSTOM_ROLE_SCOPE_PROFILES:fail(422,'UNKNOWN_SCOPE_PROFILE','Choose a supported existing staff role as the data scope.')
    approved_scope_permissions=await _effective_role_permissions(body.scope_profile)
    if set(selected)-approved_scope_permissions:fail(422,'ROLE_PERMISSION_NOT_ALLOWED','A custom role can use only the selected data-scope role’s currently approved capabilities.')
    existing=await db.roles.find_one({'key':body.key},{'_id':0,'key':1})
    if existing or body.key in PERMISSIONS:fail(409,'ROLE_KEY_EXISTS','This role key is already in use.')
    timestamp=now()
    row=document(id=body.key,key=body.key,role_type='custom',scope_profile=body.scope_profile,name_en=body.name_en,name_el=body.name_el,
        description_en=body.description_en,description_el=body.description_el,status='active',
        permissions=selected,baseline_permissions=selected.copy(),record_version=1,
        created_by=user['id'],updated_by=user['id'],reason=body.reason,created_at=timestamp,updated_at=timestamp)
    try:await db.roles.insert_one(row.copy())
    except DuplicateKeyError:fail(409,'ROLE_KEY_EXISTS','This role key is already in use.')
    await audit(user,'admin.custom_role_created','role',body.key,
        after={'name_en':body.name_en,'name_el':body.name_el,'scope_profile':body.scope_profile,'permissions':selected,'reason':body.reason})
    return {'key':body.key,'name_en':body.name_en,'name_el':body.name_el,'scope_profile':body.scope_profile,'permissions':selected,'record_version':1}


@router.put('/admin/roles/{role}',response_model=Result)
async def update_custom_role(role:str,body:CustomRoleUpdate,user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    existing=await db.roles.find_one({'key':role,'role_type':'custom','status':'active'},
        {'_id':0,'key':1,'name_en':1,'name_el':1,'description_en':1,'description_el':1,
         'permissions':1,'scope_profile':1,'record_version':1})
    if not existing:fail(404,'ROLE_NOT_FOUND','Custom role not found.')
    selected=sorted(set(body.permissions))
    if len(selected)!=len(body.permissions):fail(422,'DUPLICATE_PERMISSION','Choose each capability only once.')
    if body.scope_profile not in CUSTOM_ROLE_SCOPE_PROFILES:fail(422,'UNKNOWN_SCOPE_PROFILE','Choose a supported existing staff role as the data scope.')
    approved_scope_permissions=await _effective_role_permissions(body.scope_profile)
    if set(selected)-approved_scope_permissions:fail(422,'ROLE_PERMISSION_NOT_ALLOWED','A custom role can use only the selected data-scope role’s currently approved capabilities.')
    current_version=existing.get('record_version',0)
    if body.record_version!=current_version:fail(409,'VERSION_CONFLICT','Custom role changed. Reload before saving.')
    timestamp=now()
    result=await db.roles.update_one({'key':role,'role_type':'custom','status':'active','record_version':current_version},
        {'$set':{'name_en':body.name_en,'name_el':body.name_el,'scope_profile':body.scope_profile,'description_en':body.description_en,
            'description_el':body.description_el,'permissions':selected,'updated_at':timestamp,
            **({'baseline_permissions':selected.copy()} if existing['scope_profile']!=body.scope_profile else {}),
            'updated_by':user['id'],'reason':body.reason},'$inc':{'record_version':1}})
    if not result.matched_count:fail(409,'VERSION_CONFLICT','Custom role changed. Reload before saving.')
    user_ids=await db.users.distinct('id',{'roles':role})
    if user_ids:await db.sessions.update_many({'user_id':{'$in':user_ids},'revoked':{'$ne':True}},
        {'$set':{'revoked':True,'revoked_at':timestamp}})
    await audit(user,'admin.custom_role_changed','role',role,
        before={'name_en':existing.get('name_en',''),'name_el':existing.get('name_el',''),'scope_profile':existing.get('scope_profile'),
            'permissions':existing.get('permissions',[]),'record_version':current_version},
        after={'name_en':body.name_en,'name_el':body.name_el,'scope_profile':body.scope_profile,'permissions':selected,
            'record_version':current_version+1,'reason':body.reason,'revoked_user_count':len(user_ids)})
    return {'key':role,'name_en':body.name_en,'name_el':body.name_el,'scope_profile':body.scope_profile,'permissions':selected,
        'record_version':current_version+1,'revoked_user_count':len(user_ids)}


@router.delete('/admin/roles/{role}',response_model=Result)
async def archive_custom_role(role:str,body:RoleArchive,user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    existing=await db.roles.find_one({'key':role,'role_type':'custom','status':'active'},
        {'_id':0,'key':1,'name_en':1,'name_el':1,'record_version':1})
    if not existing:fail(404,'ROLE_NOT_FOUND','Custom role not found.')
    if body.record_version!=existing.get('record_version',0):fail(409,'VERSION_CONFLICT','Custom role changed. Reload before archiving.')
    if await db.users.count_documents({'roles':role}):fail(409,'ROLE_IN_USE','Remove this role from assigned users before archiving it.')
    timestamp=now()
    result=await db.roles.update_one({'key':role,'status':'active','record_version':body.record_version},
        {'$set':{'status':'archived','archived_at':timestamp,'archived_by':user['id'],
            'updated_at':timestamp,'reason':body.reason},'$inc':{'record_version':1}})
    if not result.matched_count:fail(409,'VERSION_CONFLICT','Custom role changed. Reload before archiving.')
    await audit(user,'admin.custom_role_archived','role',role,
        before={'status':'active','record_version':body.record_version},
        after={'status':'archived','reason':body.reason})
    return {'ok':True,'key':role,'status':'archived','record_version':body.record_version+1}


@router.put('/admin/role-capabilities/{role}',response_model=Result)
async def update_role_capabilities(role:str,body:RoleCapabilitiesChange,user=Depends(current_user)):
    if role not in PERMISSIONS:fail(404,'ROLE_NOT_FOUND','Role not found.')
    if role in ROLE_CAPABILITY_LOCKED:fail(403,'ROLE_LOCKED','This system role cannot be edited.')
    await _require_super_admin_permission_management(user)
    selected=sorted(set(body.permissions))
    if len(selected)!=len(body.permissions):fail(422,'DUPLICATE_PERMISSION','Choose each capability only once.')
    unknown=set(selected)-_permission_catalog()
    if unknown:fail(422,'UNKNOWN_PERMISSION','Select capabilities from the server-defined list.')
    if not set(selected).issubset(PERMISSIONS[role]):
        fail(422,'ROLE_PERMISSION_NOT_ALLOWED','This role can only use capabilities assigned to its approved role set.')
    dependent_roles=await db.roles.find({'role_type':'custom','status':'active','scope_profile':role},
        {'_id':0,'key':1,'permissions':1}).to_list(100)
    if any(not set(row.get('permissions',[])).issubset(selected) for row in dependent_roles):
        fail(409,'CUSTOM_ROLE_CAPABILITIES_DEPENDENCY','Reduce dependent custom-role capabilities before reducing this role.')
    existing=await db.role_capability_policies.find_one({'role':role},{'_id':0,'permissions':1,'record_version':1})
    current_version=(existing or {}).get('record_version',0)
    if not isinstance(current_version,int) or current_version<0:
        fail(503,'ROLE_POLICY_UNAVAILABLE','The saved role capability version could not be verified.')
    raw_current=(existing or {}).get('permissions',sorted(PERMISSIONS[role]))
    if not isinstance(raw_current,list) or any(not isinstance(permission,str) for permission in raw_current):
        fail(503,'ROLE_POLICY_UNAVAILABLE','The saved role capability policy could not be verified.')
    current_permissions=sorted(set(raw_current))
    if not set(current_permissions).issubset(PERMISSIONS[role]):
        fail(503,'ROLE_POLICY_UNAVAILABLE','The saved role capability policy is outside its approved permission set.')
    if body.record_version!=current_version:fail(409,'VERSION_CONFLICT','Role capabilities changed. Reload before saving.')
    if selected==current_permissions:return {'ok':True,'role':role,'permissions':selected,'record_version':current_version}
    timestamp=now()
    if existing:
        updated=await db.role_capability_policies.update_one({'role':role,'record_version':current_version},
            {'$set':{'permissions':selected,'updated_at':timestamp,'updated_by':user['id'],'reason':body.reason},'$inc':{'record_version':1}})
        if not updated.matched_count:fail(409,'VERSION_CONFLICT','Role capabilities changed. Reload before saving.')
        next_version=current_version+1
    else:
        try:
            await db.role_capability_policies.insert_one(document(role=role,permissions=selected,record_version=1,
                created_by=user['id'],updated_by=user['id'],reason=body.reason))
        except DuplicateKeyError:fail(409,'VERSION_CONFLICT','Role capabilities changed. Reload before saving.')
        next_version=1
    user_ids=await db.users.distinct('id',{'roles':role})
    if user_ids:
        await db.sessions.update_many({'user_id':{'$in':user_ids},'revoked':{'$ne':True}},
            {'$set':{'revoked':True,'revoked_at':timestamp}})
    await audit(user,'admin.role_capabilities_changed','role',role,
        before={'permissions':current_permissions,'record_version':current_version},
        after={'permissions':selected,'record_version':next_version,'reason':body.reason,'revoked_user_count':len(user_ids)})
    return {'ok':True,'role':role,'permissions':selected,'record_version':next_version,
        'revoked_user_count':len(user_ids)}


def _permission_override_rows(target):
    catalog = _permission_catalog()
    existing = set(target.get('grants', [])) | set(target.get('denials', []))
    target_roles = set(target.get('roles', []))
    external_only = bool(target_roles & {'customer', 'dealer'}) and not staff(target)
    if external_only:
        allowed = set(PERMISSIONS.get('customer', set())) | set(PERMISSIONS.get('dealer', set()))
    elif 'accountant_read_only' in target_roles:
        allowed = set(ACCOUNTANT_READ_ONLY_PERMISSIONS)
    else:
        allowed = catalog
    return [
        {
            'permission': permission,
            'roles': sorted(role for role, role_permissions in PERMISSIONS.items() if permission in role_permissions),
            'can_override': permission in allowed or permission in existing,
            'legacy': permission not in catalog,
        }
        for permission in sorted(catalog | existing)
    ]


async def _require_super_admin_permission_management(user):
    await require(user, 'users.write')
    if 'super_admin' not in user.get('roles', []):
        fail(403, 'SUPER_ADMIN_REQUIRED', 'Only a Super Admin can change direct user permissions.')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'A verified staff MFA session is required to change direct permissions.')


class EmergencySessionRevocation(Input):
    reason: str = Field(min_length=5, max_length=500)


@router.post('/admin/security/emergency-revoke-sessions', response_model=Result)
async def emergency_revoke_sessions(body: EmergencySessionRevocation, user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    timestamp = now()
    result = await db.sessions.update_many(
        {'revoked': {'$ne': True}, 'expires_at': {'$gt': timestamp}},
        {'$set': {'revoked': True, 'revoked_at': timestamp}},
    )
    revoked_sessions = int(getattr(result, 'modified_count', 0) or 0)
    await audit(user, 'security.emergency_sessions_revoked', 'session',
        after={'reason': body.reason, 'revoked_sessions': revoked_sessions,
            'scope': 'all_active_web_and_mobile_sessions'})
    return {'ok': True, 'revoked_sessions': revoked_sessions, 'current_session_revoked': True}


class PermissionOverridesChange(Input):
    security_version: int = Field(ge=0)
    grants: list[str] = Field(default_factory=list, max_length=200)
    denials: list[str] = Field(default_factory=list, max_length=200)
    reason: str = Field(min_length=5, max_length=500)


@router.get('/admin/users/{user_id}/permission-overrides', response_model=Result)
async def get_user_permission_overrides(user_id: str, user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    target = await db.users.find_one({'id': user_id}, {'_id': 0, 'id': 1, 'name': 1, 'roles': 1,
        'grants': 1, 'denials': 1, 'security_version': 1, 'bootstrap_owner': 1})
    if not target:
        fail(404, 'NOT_FOUND', 'User not found.')
    return {
        'user_id': target['id'], 'name': target.get('name', ''), 'roles': target.get('roles', []),
        'bootstrap_owner': bool(target.get('bootstrap_owner')),
        'security_version': target.get('security_version', 0),
        'grants': sorted(set(target.get('grants', []))),
        'denials': sorted(set(target.get('denials', []))),
        'effective_permissions': sorted(permissions(target)),
        'permission_catalog': _permission_override_rows(target),
    }


@router.put('/admin/users/{user_id}/permission-overrides', response_model=Result)
async def set_user_permission_overrides(user_id: str, body: PermissionOverridesChange, user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    if user_id == user['id']:
        fail(403, 'SELF_PERMISSION_CHANGE', 'You cannot change your own direct permissions.')
    target = await db.users.find_one({'id': user_id}, {'_id': 0})
    if not target:
        fail(404, 'NOT_FOUND', 'User not found.')
    if target.get('bootstrap_owner'):
        fail(403, 'OWNER_PROTECTED', 'The owner account permissions are protected.')
    current_version = int(target.get('security_version', 0))
    if body.security_version != current_version:
        fail(409, 'VERSION_CONFLICT', 'User access changed. Reload before saving.')

    grants = sorted(set(body.grants))
    denials = sorted(set(body.denials))
    if len(grants) != len(body.grants) or len(denials) != len(body.denials):
        fail(422, 'DUPLICATE_PERMISSION', 'Choose each direct permission only once.')
    if set(grants) & set(denials):
        fail(422, 'CONFLICTING_PERMISSION_OVERRIDE', 'A permission cannot be directly granted and denied at the same time.')
    catalog = _permission_catalog()
    target_roles = set(target.get('roles', []))
    external_only = bool(target_roles & {'customer', 'dealer'}) and not staff(target)
    if external_only:
        allowed = set(PERMISSIONS.get('customer', set())) | set(PERMISSIONS.get('dealer', set()))
    elif 'accountant_read_only' in target_roles:
        allowed = set(ACCOUNTANT_READ_ONLY_PERMISSIONS)
    else:
        allowed = catalog
    current_grants = set(target.get('grants', []))
    current_denials = set(target.get('denials', []))
    invalid_grants = set(grants) - allowed - current_grants
    invalid_denials = set(denials) - allowed - current_denials
    if invalid_grants or invalid_denials:
        fail(422, 'UNKNOWN_PERMISSION', 'Direct permissions must come from the server-defined permission catalog and match the user type.')

    if 'super_admin' in target_roles and target.get('status') == 'active':
        candidates = await db.users.find({'roles': 'super_admin', 'status': 'active'},
            {'_id': 0, 'id': 1, 'roles': 1, 'grants': 1, 'denials': 1}).to_list(1000)
        has_accessible_super_admin = False
        for candidate in candidates:
            if candidate['id'] == user_id:
                candidate = {**candidate, 'grants': grants, 'denials': denials}
            if 'users.write' in permissions(candidate):
                has_accessible_super_admin = True
                break
        if not has_accessible_super_admin:
            fail(409, 'LAST_SUPER_ADMIN_PERMISSION', 'At least one active Super Admin must retain People & access permission.')

    old_grants = sorted(set(target.get('grants', [])))
    old_denials = sorted(set(target.get('denials', [])))
    if grants == old_grants and denials == old_denials:
        return {'ok': True, 'grants': grants, 'denials': denials,
            'effective_permissions': sorted(permissions({**target, 'grants': grants, 'denials': denials})),
            'security_version': current_version}
    version_condition = {'security_version': current_version} if 'security_version' in target else {'security_version': {'$exists': False}}
    update = await db.users.update_one({'id': user_id, **version_condition}, {
        '$set': {'grants': grants, 'denials': denials, 'updated_at': now()},
        '$inc': {'security_version': 1},
    })
    if not update.matched_count:
        fail(409, 'VERSION_CONFLICT', 'User access changed. Reload before saving.')
    await db.sessions.update_many({'user_id': user_id}, {'$set': {'revoked': True}})
    await audit(user, 'admin.user_permission_overrides_changed', 'user', user_id,
        before={'grants': old_grants, 'denials': old_denials},
        after={'grants': grants, 'denials': denials, 'reason': body.reason})
    revised = {**target, 'grants': grants, 'denials': denials}
    return {'ok': True, 'grants': grants, 'denials': denials,
        'effective_permissions': sorted(permissions(revised)), 'security_version': current_version + 1}

class AccessChange(Input):
    status:Literal['active','disabled']

class RoleChange(Input):
    roles:list[str]=Field(min_length=1,max_length=15)

    @field_validator('roles')
    @classmethod
    def validate_roles(cls,value):
        if len(value)!=len(set(value)):raise ValueError('Choose each role only once.')
        if any(not re.fullmatch(r'[a-z][a-z0-9_]{1,49}',role) for role in value):
            raise ValueError('Role keys must use lowercase letters, numbers and underscores.')
        return value

class PermissionChange(Input):
    permission:Literal['tuning.pricing.manage']
    granted:bool
    security_version:int=Field(ge=0)
    reason:str=Field(min_length=5,max_length=500)

@router.patch('/admin/users/{user_id}',response_model=Result)
async def user_status(user_id:str,body:AccessChange,user=Depends(current_user)):
    await require(user,'users.write')
    if user_id==user['id']:fail(403,'SELF_DISABLE','You cannot disable your own account.')
    target=await db.users.find_one({'id':user_id},{'_id':0})
    if not target:fail(404,'NOT_FOUND','User not found.')
    if target.get('bootstrap_owner'):fail(403,'OWNER_PROTECTED','The owner account is protected.')
    await db.users.update_one({'id':user_id},{'$set':{'status':body.status},'$inc':{'security_version':1}})
    await db.sessions.update_many({'user_id':user_id},{'$set':{'revoked':True}})
    await audit(user,'admin.user_status_changed','user',user_id,after={'status':body.status})
    return {'ok':True}

@router.patch('/admin/users/{user_id}/roles',response_model=Result)
async def user_roles(user_id:str,body:RoleChange,user=Depends(current_user)):
    await require(user,'users.write')
    target=await db.users.find_one({'id':user_id},{'_id':0,'roles':1,'bootstrap_owner':1})
    if not target:fail(404,'NOT_FOUND','User not found.')
    if target.get('bootstrap_owner'):fail(403,'OWNER_PROTECTED','The owner account roles are protected.')
    roles=list(dict.fromkeys(body.roles))
    if set(roles)-set(PERMISSIONS):
        active_custom=await db.roles.find({'key':{'$in':[role for role in roles if role not in PERMISSIONS]},
            'role_type':'custom','status':'active'},{'_id':0,'key':1}).to_list(100)
        if {row['key'] for row in active_custom}!={role for role in roles if role not in PERMISSIONS}:
            fail(422,'UNKNOWN_ROLE','Select only active roles defined by RTEQ.')
    portal_roles=set(roles)&{'customer','dealer'}
    if portal_roles and set(roles)-{'customer','dealer'}:
        fail(422,'MIXED_ROLE_SCOPE','Customer and dealer portal roles cannot be combined with staff roles.')
    restricted=roles_requiring_super_admin(target.get('roles',[]),roles,user.get('roles',[]))
    if restricted:fail(403,'ROLE_ESCALATION','Only a Super Admin can grant or remove privileged roles.')
    if user_id==user['id'] and set(roles)!=set(target['roles']):fail(403,'SELF_ROLE_CHANGE','You cannot change your own roles.')
    if 'super_admin' in target.get('roles',[]) and 'super_admin' not in roles and await db.users.count_documents({'roles':'super_admin','status':'active'})<=1:
        fail(409,'LAST_SUPER_ADMIN','At least one active Super Admin must remain.')
    if set(roles)==set(target.get('roles',[])):return {'ok':True,'roles':target['roles']}
    await db.users.update_one({'id':user_id},{'$set':{'roles':roles,'updated_at':now()},'$inc':{'security_version':1}})
    await db.sessions.update_many({'user_id':user_id},{'$set':{'revoked':True}})
    await audit(user,'admin.user_roles_changed','user',user_id,before={'roles':target['roles']},after={'roles':roles})
    return {'ok':True,'roles':roles}

@router.patch('/admin/users/{user_id}/permissions',response_model=Result)
async def user_permission(user_id:str,body:PermissionChange,user=Depends(current_user)):
    await _require_super_admin_permission_management(user)
    if user_id==user['id']:fail(403,'SELF_PERMISSION_CHANGE','You cannot change your own module permissions.')
    target=await db.users.find_one({'id':user_id},{'_id':0,'id':1,'roles':1,'grants':1,'denials':1,'bootstrap_owner':1,'security_version':1})
    if not target:fail(404,'NOT_FOUND','User not found.')
    if target.get('bootstrap_owner'):fail(403,'OWNER_PROTECTED','The owner account permissions are protected.')
    if body.security_version!=target.get('security_version',0):fail(409,'VERSION_CONFLICT','User access changed. Reload before saving.')
    if 'catalogue_manager' not in target.get('roles',[]):fail(409,'ROLE_REQUIRED','Assign the Catalogue Manager role before changing its pricing access.')
    if body.permission in target.get('denials',[]):fail(409,'EXPLICIT_DENIAL','An explicit permission denial must be reviewed before granting this access.')
    grants=set(target.get('grants',[]))
    if body.granted:grants.add(body.permission)
    else:grants.discard(body.permission)
    updated=PermissionOverridesChange(security_version=body.security_version,grants=sorted(grants),
        denials=target.get('denials',[]),reason=body.reason)
    result=await set_user_permission_overrides(user_id,updated,user)
    return {'ok':True,'granted':body.permission in result['grants'],'security_version':result['security_version']}

@router.get('/admin/enquiries',response_model=list[Result])
async def enquiries(user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_REQUIRED','Website enquiries are available to staff only.')
    await require(user,'message.read')
    return await db.contact_enquiries.find({},{'_id':0}).sort('created_at',-1).to_list(200)

@router.post('/admin/enquiries/{enquiry_id}/read',response_model=Result)
async def mark_enquiry_read(enquiry_id:str,user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_REQUIRED','Website enquiries are available to staff only.')
    await require(user,'message.read')
    result=await db.contact_enquiries.update_one({'id':enquiry_id,'read_at':{'$exists':False}},{'$set':{'read_at':now(),'read_by':user['id']}})
    if not result.matched_count and not await db.contact_enquiries.find_one({'id':enquiry_id},{'_id':0,'id':1,'read_at':1}):fail(404,'NOT_FOUND','Website enquiry not found.')
    if result.modified_count:await audit(user,'message.website_enquiry_read','website_enquiry',enquiry_id)
    return await db.contact_enquiries.find_one({'id':enquiry_id},{'_id':0})

def _report_created_at_filter(from_date=None,to_date=None):
    if from_date and to_date and from_date>to_date:
        fail(422,'INVALID_REPORT_DATE_RANGE','The start date must be on or before the end date.')
    bounds={}
    if from_date:
        bounds['$gte']=datetime.combine(from_date,datetime.min.time(),tzinfo=timezone.utc).isoformat()
    if to_date:
        if to_date==date.max:
            fail(422,'INVALID_REPORT_DATE_RANGE','The end date must be before year 9999.')
        bounds['$lt']=datetime.combine(to_date+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc).isoformat()
    return {'created_at':bounds} if bounds else {}

def _report_customer_query(customer_ids,created_filter,customer_id=None):
    if customer_id:
        if customer_id not in customer_ids:
            fail(404,'NOT_FOUND','Customer not found.')
        query={'customer_id':customer_id}
    else:
        query={'customer_id':{'$in':customer_ids}}
    query.update(created_filter)
    return query

def _report_customer_record_query(scope,created_filter,customer_id=None):
    parts=[scope,created_filter]
    if customer_id:parts.append({'id':customer_id})
    return {'$and':parts}

class ReportExportRequest(Input):
    from_date:date|None=None
    to_date:date|None=None
    customer_id:str|None=Field(default=None,max_length=100)

REPORT_EXPORT_TTL=timedelta(hours=24)
REPORT_EXPORT_MAX_ROWS=10000
REPORT_EXPORT_MAX_BYTES=8*1024*1024
REPORT_EXPORT_MAX_ATTEMPTS=3

def _csv_safe_value(value):
    text=str(value or '')
    return "'"+text if text.startswith(('=','+','-','@')) else text

def _render_customer_csv(rows):
    output=io.StringIO();writer=csv.writer(output)
    writer.writerow(['Business','Email','Country','Status','Created at'])
    for row in rows:
        writer.writerow([_csv_safe_value(row.get(key,'')) for key in ('business_name','email','country_code','status','created_at')])
    return '\ufeff'+output.getvalue()

def _report_export_view(row):
    view={key:row.get(key) for key in ('id','status','filters','row_count','error_code','created_at','completed_at','expires_at') if key in row}
    if isinstance(view.get('filters'),dict):view['filters']={key:value for key,value in view['filters'].items() if key!='customer_id'}
    if 'expires_at' in view:view['expires_at']=_report_export_expiry(view['expires_at'])
    return view

def _report_export_expiry(value):
    if not isinstance(value,datetime):return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def _report_export_scope_matches(exported_ids,current_ids):
    return set(exported_ids).issubset(set(current_ids))

async def _authorized_report_export_query(user,filters):
    await require(user,'report.read')
    scope=await customer_scope(user,'report.read')
    customer_id=filters.get('customer_id')
    if customer_id and not await db.customers.find_one({'$and':[scope,{'id':customer_id}]},{'_id':0,'id':1}):
        fail(404,'NOT_FOUND','Customer not found.')
    created_filter=_report_created_at_filter(
        date.fromisoformat(filters['from']) if filters.get('from') else None,
        date.fromisoformat(filters['to']) if filters.get('to') else None,
    )
    return scope,created_filter,_report_customer_record_query(scope,created_filter,customer_id)

async def _report_export_scope_current(user,row):
    try:
        scope,_,_=await _authorized_report_export_query(user,row.get('filters') or {})
    except HTTPException as exc:
        if exc.status_code in (403,404):return False
        raise
    customer_ids=sorted(set(row.get('customer_ids') or []))
    if not customer_ids:return True
    accessible=await db.customers.distinct('id',{'$and':[scope,{'id':{'$in':customer_ids}}]})
    return _report_export_scope_matches(customer_ids,accessible)

async def _block_export_after_scope_change(user,row):
    if row.get('status')!='ready' or await _report_export_scope_current(user,row):return row
    await db.report_exports.update_one({'id':row['id'],'user_id':user['id'],'status':'ready'},
        {'$set':{'status':'failed','error_code':'EXPORT_SCOPE_CHANGED','updated_at':now()},'$unset':{'csv_content':'','customer_ids':''}})
    await audit(user,'report.export_blocked','report_export',row['id'],after={'reason':'scope_changed','customer_count':len(row.get('customer_ids') or [])})
    return {**row,'status':'failed','error_code':'EXPORT_SCOPE_CHANGED'}

async def _process_report_export(job):
    user=await db.users.find_one({'id':job['user_id'],'status':'active'},{'_id':0})
    if not user or 'report.read' not in permissions(user):
        fail(403,'EXPORT_ACCESS_REVOKED','Report access was revoked before this export could be prepared.')
    scope,created_filter,query=await _authorized_report_export_query(user,job['filters'])
    rows=await db.customers.find(query,{'_id':0,'id':1,'business_name':1,'email':1,'country_code':1,'status':1,'created_at':1}).sort([('created_at',1),('id',1)]).limit(REPORT_EXPORT_MAX_ROWS+1).to_list(REPORT_EXPORT_MAX_ROWS+1)
    if len(rows)>REPORT_EXPORT_MAX_ROWS:
        fail(413,'EXPORT_TOO_LARGE','Narrow the date range; a single export can contain at most 10,000 customers.')
    csv_content=_render_customer_csv(rows)
    if len(csv_content.encode('utf-8'))>REPORT_EXPORT_MAX_BYTES:
        fail(413,'EXPORT_TOO_LARGE','Narrow the date range; this export exceeds the 8 MB limit.')
    return user,csv_content,len(rows),sorted({row['id'] for row in rows})

async def report_export_worker():
    """Claim durable export jobs across replicas and retain results for 24 hours."""
    while True:
        try:
            stamp=datetime.now(timezone.utc)
            stale_before=stamp-timedelta(minutes=5)
            await db.report_exports.update_many(
                {'status':'processing','attempt_count':{'$gte':REPORT_EXPORT_MAX_ATTEMPTS},'processing_started_at':{'$lte':stale_before}},
                {'$set':{'status':'failed','error_code':'EXPORT_PROCESSING_FAILED','completed_at':now()},'$unset':{'processing_started_at':''}},
            )
            job=await db.report_exports.find_one_and_update(
                {'expires_at':{'$gt':stamp},'attempt_count':{'$lt':REPORT_EXPORT_MAX_ATTEMPTS},'$or':[
                    {'status':'queued','$or':[{'next_attempt_at':{'$lte':stamp}},{'next_attempt_at':{'$exists':False}}]},
                    {'status':'processing','processing_started_at':{'$lte':stale_before}},
                ]},
                {'$set':{'status':'processing','processing_started_at':stamp,'updated_at':now()},'$inc':{'attempt_count':1}},
                sort=[('created_at',1)],return_document=ReturnDocument.AFTER,projection={'_id':0},
            )
            if not job:
                await asyncio.sleep(1)
                continue
            try:
                user,csv_content,row_count,customer_ids=await _process_report_export(job)
                completed=await db.report_exports.update_one(
                    {'id':job['id'],'status':'processing','processing_started_at':job['processing_started_at']},
                    {'$set':{'status':'ready','csv_content':csv_content,'customer_ids':customer_ids,'row_count':row_count,'completed_at':now(),'updated_at':now()},'$unset':{'processing_started_at':'','next_attempt_at':'','error_code':''}},
                )
                if completed.matched_count:
                    await audit(user,'report.export_ready','report_export',job['id'],after={'row_count':row_count,'filters':job['filters'],'expires_at':job['expires_at'].isoformat()})
            except HTTPException as exc:
                detail=exc.detail if isinstance(exc.detail,dict) else {}
                await db.report_exports.update_one(
                    {'id':job['id'],'status':'processing','processing_started_at':job['processing_started_at']},
                    {'$set':{'status':'failed','error_code':detail.get('code','EXPORT_FAILED'),'completed_at':now(),'updated_at':now()},'$unset':{'processing_started_at':'','next_attempt_at':''}},
                )
            except asyncio.CancelledError:
                await db.report_exports.update_one({'id':job['id'],'status':'processing','processing_started_at':job['processing_started_at']},{'$set':{'status':'queued','updated_at':now()},'$unset':{'processing_started_at':''}})
                raise
            except Exception as exc:
                attempts=job.get('attempt_count',1)
                failed=attempts>=REPORT_EXPORT_MAX_ATTEMPTS
                retry_at=(datetime.now(timezone.utc)+timedelta(seconds=2**attempts)) if not failed else None
                update={'status':'failed' if failed else 'queued','updated_at':now()}
                if failed:update.update(error_code='EXPORT_PROCESSING_FAILED',completed_at=now())
                else:update['next_attempt_at']=retry_at
                await db.report_exports.update_one({'id':job['id'],'status':'processing','processing_started_at':job['processing_started_at']},{'$set':update,'$unset':{'processing_started_at':''}})
                logging.warning('report_export_failed job_id=%s error_type=%s',job['id'],type(exc).__name__)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('report_export_worker_failed error_type=%s',type(exc).__name__)
            await asyncio.sleep(2)

@router.get('/reports',response_model=Result)
async def reports(from_date:date|None=Query(default=None,alias='from'),to_date:date|None=Query(default=None,alias='to'),customer_id:str|None=Query(default=None,max_length=100),user=Depends(current_user)):
    created_filter=_report_created_at_filter(from_date,to_date)
    await require(user,'report.read');scope=await customer_scope(user,'report.read');ids=await db.customers.distinct('id',scope)
    query=_report_customer_query(ids,created_filter,customer_id)
    result={}
    for name in ('tickets','file_orders','invoices'):
        result[name]=await db[name].aggregate([{'$match':query},{'$group':{'_id':'$status','count':{'$sum':1}}},{'$project':{'_id':0,'status':'$_id','count':1}}]).to_list(30)
    result['customers']=await db.customers.count_documents(_report_customer_record_query(scope,created_filter,customer_id))
    result['filters']={'from':from_date.isoformat() if from_date else None,'to':to_date.isoformat() if to_date else None,'customer_id':customer_id}
    result['generated_at']=now()
    return result

@router.get('/reports/customer-options',response_model=Result)
async def report_customer_options(q:str=Query('',max_length=120),limit:int=Query(20,ge=1,le=100),user=Depends(current_user)):
    await require(user,'report.read');scope=await customer_scope(user,'report.read')
    parts=[scope,{'onboarding_state':{'$ne':'pending'}}]
    if q.strip():
        pattern=re.escape(q.strip())
        parts.append({'$or':[{'business_name':{'$regex':pattern,'$options':'i'}},{'email':{'$regex':pattern,'$options':'i'}}]})
    rows=await db.customers.find({'$and':parts},{'_id':0,'id':1,'business_name':1}).sort([('business_name',1),('id',1)]).limit(limit+1).to_list(limit+1)
    return {'items':[{'id':row['id'],'name':row.get('business_name','')} for row in rows[:limit]],'has_more':len(rows)>limit}

@router.post('/reports/exports',response_model=Result)
async def create_report_export(body:ReportExportRequest,user=Depends(current_user)):
    await require(user,'report.read')
    await rate_limit('report-export:'+user['id'],5,60)
    filters={'from':body.from_date.isoformat() if body.from_date else None,'to':body.to_date.isoformat() if body.to_date else None,'customer_id':body.customer_id}
    await _authorized_report_export_query(user,filters)
    active=await db.report_exports.count_documents({'user_id':user['id'],'status':{'$in':['queued','processing']},'expires_at':{'$gt':datetime.now(timezone.utc)}})
    if active>=3:fail(429,'EXPORT_QUEUE_FULL','Wait for a report export to finish before starting another.')
    row=document(user_id=user['id'],status='queued',filters=filters,attempt_count=0,row_count=None,csv_content=None,
        error_code=None,expires_at=datetime.now(timezone.utc)+REPORT_EXPORT_TTL)
    await db.report_exports.insert_one(row.copy())
    await audit(user,'report.export_queued','report_export',row['id'],after={'filters':filters,'expires_at':row['expires_at'].isoformat()})
    return _report_export_view(row)

@router.get('/reports/exports',response_model=list[Result])
async def list_report_exports(limit:int=Query(10,ge=1,le=50),user=Depends(current_user)):
    await require(user,'report.read')
    rows=await db.report_exports.find({'user_id':user['id'],'expires_at':{'$gt':datetime.now(timezone.utc)}},
        {'_id':0,'id':1,'status':1,'filters':1,'customer_ids':1,'row_count':1,'error_code':1,'created_at':1,'completed_at':1,'expires_at':1})\
        .sort([('created_at',-1),('id',-1)]).limit(limit).to_list(limit)
    return [_report_export_view(await _block_export_after_scope_change(user,row)) for row in rows]

@router.get('/reports/exports/{export_id}',response_model=Result)
async def report_export_status(export_id:str,user=Depends(current_user)):
    await require(user,'report.read')
    row=await db.report_exports.find_one({'id':export_id,'user_id':user['id']},{'_id':0,'id':1,'status':1,'filters':1,'customer_ids':1,'row_count':1,'error_code':1,'created_at':1,'completed_at':1,'expires_at':1})
    if not row or not _report_export_expiry(row.get('expires_at')) or _report_export_expiry(row['expires_at'])<=datetime.now(timezone.utc):
        fail(404,'NOT_FOUND','Report export not found.')
    return _report_export_view(await _block_export_after_scope_change(user,row))

@router.get('/reports/exports/{export_id}/download')
async def download_report_export(export_id:str,user=Depends(current_user)):
    await require(user,'report.read')
    await rate_limit('report-export-download:'+user['id'],10,60)
    row=await db.report_exports.find_one({'id':export_id,'user_id':user['id']},{'_id':0,'id':1,'status':1,'filters':1,'csv_content':1,'customer_ids':1,'expires_at':1})
    expiry=_report_export_expiry(row.get('expires_at')) if row else None
    if not row or not expiry or expiry<=datetime.now(timezone.utc):fail(404,'NOT_FOUND','Report export not found.')
    if row.get('status')!='ready' or not isinstance(row.get('csv_content'),str):fail(409,'EXPORT_NOT_READY','This report export is not ready to download.')
    checked=await _block_export_after_scope_change(user,row)
    if checked.get('status')!='ready':
        fail(403,'EXPORT_SCOPE_CHANGED','Your report access changed after this export was prepared. Create a new export.')
    await audit(user,'report.export_downloaded','report_export',export_id,after={'filters':row.get('filters')})
    return Response(row['csv_content'],media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=rteq-customers-export.csv','Cache-Control':'no-store'})

@router.get('/reports/customers.csv')
async def export_customers(from_date:date|None=Query(default=None,alias='from'),to_date:date|None=Query(default=None,alias='to'),customer_id:str|None=Query(default=None,max_length=100),user=Depends(current_user)):
    created_filter=_report_created_at_filter(from_date,to_date)
    await require(user,'report.read');scope=await customer_scope(user,'report.read')
    if customer_id and not await db.customers.find_one({'$and':[scope,{'id':customer_id}]},{'_id':0,'id':1}):
        fail(404,'NOT_FOUND','Customer not found.')
    query=_report_customer_record_query(scope,created_filter,customer_id)
    rows=await db.customers.find(query,{'_id':0,'business_name':1,'email':1,'country_code':1,'status':1,'created_at':1}).sort([('created_at',1),('id',1)]).to_list(10000)
    csv_content=_render_customer_csv(rows)
    await audit(user,'report.exported','customers',after={'count':len(rows),'from':from_date.isoformat() if from_date else None,'to':to_date.isoformat() if to_date else None,'customer_id':customer_id})
    return Response(csv_content,media_type='text/csv',headers={'Content-Disposition':'attachment; filename=rteq-customers.csv','Cache-Control':'no-store'})

class Draft(Input):
    title:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=3,max_length=20000)
    language:Literal['en','el']='en'
    status:Literal['draft','published']='draft'

class MarketingCampaignDraft(Input):
    title:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=3,max_length=20000)
    language:Literal['en','el']='en'
    channel:Literal['email','phone']='email'
    status:Literal['draft','published']='draft'
    audience_mode:Literal['all_consented','event','selected']='all_consented'
    audience_event_id:str|None=Field(default=None,max_length=100)
    audience_contact_ids:list[str]=Field(default_factory=list,max_length=100)

@router.get('/knowledge',response_model=list[Result])
async def knowledge(customer_id:str|None=None,user=Depends(current_user)):
    from ai_knowledge import list_readable
    return await list_readable(user,customer_id)

@router.post('/knowledge',response_model=Result)
async def create_article(body:Draft,user=Depends(current_user)):
    fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the single Knowledge Base editor and approval workflow.')
    await require(user,'knowledge.write')
    if body.status=='published' and not set(user['roles'])&{'admin','super_admin'}:fail(403,'APPROVAL_REQUIRED','Administrator approval is required for publication.')
    row=document(**body.model_dump(),content=body.body,category='general',tags=[],revision=1,ai_approval=None,created_by=user['id'],visibility='customer',approved_by=user['id'] if body.status=='published' else None)
    await db.knowledge_articles.insert_one(row.copy());await audit(user,'knowledge.article_created','knowledge_article',row['id'],after={'status':body.status});return row

@router.put('/knowledge/{article_id}',response_model=Result)
async def edit_article(article_id:str,body:Draft,user=Depends(current_user)):
    fail(410,'UNIFIED_KNOWLEDGE_REQUIRED','Use the single Knowledge Base editor and approval workflow.')
    await require(user,'knowledge.write')
    from ai_knowledge import authorize_scope
    old=await db.knowledge_articles.find_one({'id':article_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Article not found.')
    await authorize_scope(user,old.get('customer_id'),old.get('visibility','customer'))
    if body.status=='published' and not set(user['roles'])&{'admin','super_admin'}:fail(403,'APPROVAL_REQUIRED','Administrator approval is required.')
    result=await db.knowledge_articles.update_one({'id':article_id},{'$set':{**body.model_dump(),'content':body.body,'ai_approval':None,'updated_at':now(),'approved_by':user['id'] if body.status=='published' else None},'$inc':{'revision':1}})
    if not result.matched_count:fail(404,'NOT_FOUND','Article not found.')
    await audit(user,'knowledge.article_updated','knowledge_article',article_id,after={'status':body.status})
    from ai_events import emit
    await emit('knowledge.updated',old.get('customer_id'),article_id)
    return await db.knowledge_articles.find_one({'id':article_id},{'_id':0})

@router.get('/marketing',response_model=Result)
async def marketing(user=Depends(current_user)):
    await require(user,'marketing.write')
    from marketing_readiness import sample_email_counts, email_marketing_eligible, MAX_PREVIEW_CONTACTS
    sample=await db.crm_contacts.find({'marketing_consent':True,'marketing_unsubscribed_at':None},
        {'_id':0,'email':1,'email_key':1,'marketing_consent':1,'marketing_consent_at':1,
         'marketing_unsubscribe_token_hash':1,'marketing_unsubscribe_ciphertext':1,
         'marketing_consent_source':1,'marketing_unsubscribed_at':1,'marketing_opt_in_pending':1,
         'marketing_suppressed_at':1,'marketing_bounced_at':1,'marketing_complained_at':1}).limit(MAX_PREVIEW_CONTACTS+1).to_list(MAX_PREVIEW_CONTACTS+1)
    eligible,excluded=sample_email_counts(sample[:MAX_PREVIEW_CONTACTS])
    duplicate_verified_count=sum(1 for c in sample[:MAX_PREVIEW_CONTACTS] if email_marketing_eligible(c))-eligible
    twilio=await db.delivery_provider_settings.find_one({'id':'twilio'},{'_id':0,'validated':1})
    twilio_ready=bool(twilio and twilio.get('validated'))
    return {'eligible':eligible,'excluded':excluded,'duplicate_verified_count':duplicate_verified_count,'audience_preview_only':True,'audience_sample_complete':len(sample)<=MAX_PREVIEW_CONTACTS,'campaigns':[{**{key:value for key,value in row.items() if key!='audience_contact_ids'},'audience_contact_count':len(row.get('audience_contact_ids') or [])} for row in await db.campaigns.find({},{'_id':0}).to_list(200)],
        'channels':{'email':{'configured':await _smtp_delivery_ready()},'phone':{'provider':'Twilio','configured':bool(twilio_ready),'send_enabled':False}},
        'automations':[{'id':'cart_reminder','enabled':False,'state':'not_configured'},
            {'id':'order_status','enabled':False,'state':'not_configured'},
            {'id':'new_order_staff_alert','enabled':False,'state':'not_configured'},
            {'id':'remarketing','enabled':False,'state':'not_configured'}]}

@router.post('/marketing/campaigns',response_model=Result)
async def campaign(body:MarketingCampaignDraft,user=Depends(current_user)):
    await require(user,'marketing.write')
    if body.status!='draft':fail(409,'MARKETING_SEND_DISABLED','Campaign delivery remains disabled until consent, provider delivery, unsubscribe and operational approval checks are complete.')
    if body.audience_mode=='event':
        if not body.audience_event_id or body.audience_contact_ids:
            fail(422,'INVALID_CAMPAIGN_AUDIENCE','Select exactly one event audience.')
        if not await db.events.find_one({'id':body.audience_event_id},{'_id':0,'id':1}):
            fail(404,'EVENT_NOT_FOUND','Selected event was not found.')
    elif body.audience_mode=='selected':
        if not body.audience_contact_ids or body.audience_event_id:
            fail(422,'INVALID_CAMPAIGN_AUDIENCE','Select CRM contacts from the CRM workspace.')
        if len(set(body.audience_contact_ids))!=len(body.audience_contact_ids):
            fail(422,'INVALID_CAMPAIGN_AUDIENCE','Selected CRM contacts must be unique.')
        existing_ids = await db.crm_contacts.distinct('id', {'id': {'$in': body.audience_contact_ids}})
        if set(existing_ids) != set(body.audience_contact_ids):
            fail(404,'CRM_AUDIENCE_NOT_FOUND','One or more selected CRM contacts no longer exist.')
    elif body.audience_event_id or body.audience_contact_ids:
        fail(422,'INVALID_CAMPAIGN_AUDIENCE','The all-consented audience cannot include event or contact filters.')
    row=document(**body.model_dump(),created_by=user['id'],sender_org_id='rteq')
    await db.campaigns.insert_one(row.copy())
    await audit(user,'marketing.draft_created','campaign',row['id'],
                after={'audience_mode':body.audience_mode,
                       'audience_contact_count':len(body.audience_contact_ids)})
    return {**{key:value for key,value in row.items() if key!='audience_contact_ids'},
            'audience_contact_count':len(body.audience_contact_ids)}
