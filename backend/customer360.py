from datetime import datetime,timezone,timedelta
from fastapi import APIRouter,Depends,Query
from auth import current_user
from core import db,Result,now,fail,staff,permissions,customer_record,customer_scope
from customer360_policy import authorize,allowed,DOMAINS,customer_view,technical_view
from customer360_records import effective_status
from customer360_finance import wallet_totals,accounting_totals
from customer360_communications import router as communications_router

router=APIRouter(prefix='/customers/{cid}/360')
router.include_router(communications_router)
COLLECTIONS={'files':('file_orders','file.read'),'support':('tickets','support.read'),
 'remote':('remote_authorizations','remote.read'),'communications':('conversations','message.read'),
 'consent':('customer_consents','customer.consent.read'),'migration':('customer_migration_review','customer.settings.write')}

@router.get('',response_model=Result)
async def overview(cid:str,user=Depends(current_user)):
    c=await customer_record(user,cid)
    domains=[name for name,perm in DOMAINS.items() if await allowed(user,cid,perm)]
    summary={};by_currency={}
    if 'tools' in domains:summary['tools']=await db.customer_tools.count_documents({'customer_id':cid})
    if 'licenses' in domains:
        soon=(datetime.now(timezone.utc)+timedelta(days=30)).isoformat();expiring=0
        for name,col,extra in [('active_updates','update_licenses',{}),('active_support','entitlements',{'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}})]:
            base={'customer_id':cid,'status':'active','starts_at':{'$lte':now()},'ends_at':{'$gt':now()},**extra}
            summary[name]=await db[col].count_documents(base)
            expiring+=await db[col].count_documents({**base,'ends_at':{'$gt':now(),'$lte':soon}})
        summary['expiring_soon']=expiring
    if 'support' in domains:
        q={'customer_id':cid,'status':{'$nin':['resolved','closed']}}
        if staff(user) and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:q['assigned_user_id']=user['id']
        summary['open_tickets']=await db.tickets.count_documents(q)
    if 'files' in domains:
        q={'customer_id':cid,'status':{'$nin':['fulfilled','cancelled']}}
        if staff(user) and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:q['assigned_user_id']=user['id']
        summary['pending_files']=await db.file_orders.count_documents(q)
    if 'remote' in domains:
        q={'customer_id':cid,'state':{'$nin':['revoked','completed','cancelled','expired']}}
        if staff(user) and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:q['technician_id']=user['id']
        summary['remote_sessions']=await db.remote_authorizations.count_documents(q)
    if 'accounting' in domains:
        summary['wallet_tokens']=(await wallet_totals(cid))['available'];by_currency=await accounting_totals(cid)
    if 'communications' in domains:summary['communications']=await db.conversations.count_documents({'customer_id':cid})
    fields=('business_name','name','email','phone','country_code','city','address','postal_code')
    completeness=round(sum(bool(c.get(k)) for k in fields)/len(fields)*100)
    contact=await db.customer_contacts.find_one({'id':c.get('primary_contact_id'),'customer_id':cid},{'_id':0,'name':1,'email':1,'phone':1})
    manager=await db.users.find_one({'id':c.get('account_manager_id')},{'_id':0,'name':1})
    return {'customer':customer_view(c,user),'domains':domains,'summary':summary,'accounting':by_currency,
        'completeness':completeness,'primary_contact':contact or {'name':c.get('name'),'email':c.get('email')},
        'account_manager':(manager or {}).get('name'),'last_activity':await last_activity(cid,user),
        'gates':{'financial_posting':False,'teamviewer_verified':False,'email_delivery':False}}

async def activity_rows(cid,user,limit=100,skip=0):
    # Resolve only records in domains this actor may read, then expose a fixed non-secret audit projection.
    ids=[cid];mapping={'tools':'customer_tools','licenses':'entitlements','files':'file_orders','support':'tickets','remote':'remote_authorizations','communications':'conversations','documents':'customer_documents','notes':'customer_notes','consent':'customer_consents','accounting':'invoices'}
    for domain,col in mapping.items():
        if await allowed(user,cid,DOMAINS[domain]):
            q={'customer_id':cid}
            if col in ('tickets','file_orders') and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:q['assigned_user_id']=user['id']
            if col=='remote_authorizations' and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:q['technician_id']=user['id']
            ids+=await db[col].distinct('id',q)
    if await allowed(user,cid,'licenses.read'):
        for col in ('update_licenses','subscriptions'):ids+=await db[col].distinct('id',{'customer_id':cid})
    if await allowed(user,cid,'finance.read'):
        for col in ('funding_requests','payments','wallet_entries','credit_notes'):ids+=await db[col].distinct('id',{'customer_id':cid})
    q={'entity_id':{'$in':ids},'action':{'$ne':'access.denied'}}
    return await db.audit_events.find(q,{'_id':0,'id':1,'action':1,'entity_id':1,'entity_type':1,'actor_name':1,'actor_user_id':1,'created_at':1}).sort('created_at',-1).skip(skip).limit(limit).to_list(limit)

async def last_activity(cid,user):
    rows=await activity_rows(cid,user,1)
    return rows[0]['created_at'] if rows else None

@router.get('/activity',response_model=list[Result])
async def activity(cid:str,skip:int=Query(0,ge=0),user=Depends(current_user)):
    await authorize(user,cid,'customer.activity.read');return await activity_rows(cid,user,100,skip)

@router.get('/linked/{domain}',response_model=list[Result])
async def linked(cid:str,domain:str,skip:int=Query(0,ge=0),user=Depends(current_user)):
    if domain not in COLLECTIONS:fail(404,'NOT_FOUND','Customer section not found.')
    collection,permission=COLLECTIONS[domain];await authorize(user,cid,permission)
    q={'customer_id':cid}
    if staff(user) and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:
        if domain in ('files','support'):q['assigned_user_id']=user['id']
        if domain=='remote':q['technician_id']=user['id']
    rows=await db[collection].find(q,{'_id':0}).sort('created_at',-1).skip(skip).limit(200).to_list(200)
    if domain=='migration':
        for row in rows:
            if row['kind']=='device':row['source']=await db.devices.find_one({'id':row['source_id'],'customer_id':cid},{'_id':0,'id':1,'name':1,'platform':1,'teamviewer_id':1,'migrated_tool_id':1})
            elif row['kind']=='license':row['source']=await db.entitlements.find_one({'id':row['source_id'],'customer_id':cid},{'_id':0,'id':1,'name':1,'type':1,'status':1,'license_type':1,'tool_id':1,'starts_at':1,'ends_at':1,'migrated_to':1})
    return rows

@router.get('/options',response_model=Result)
async def options(cid:str,user=Depends(current_user)):
    await customer_record(user,cid)
    products=[];people=[];orgs=[];members=[];note_staff=[];tool_choices=[]
    tool_access=await allowed(user,cid,'tools.read')
    license_access=await allowed(user,cid,'licenses.read')
    if tool_access:
        products=await db.products.find({},{'_id':0,'id':1,'title':1,'brand':1,'sku':1}).to_list(1000)
    # The licence writer must be able to select the owned purchased tool even
    # when a role cannot open the full technical Tools domain. Return only
    # minimal customer-scoped identifiers, never private remote endpoints.
    if tool_access or license_access:
        tool_choices=await db.customer_tools.find({'customer_id':cid},
            {'_id':0,'id':1,'name':1,'serial_number':1,'status':1}).sort('name',1).limit(1000).to_list(1000)
    if staff(user) and 'customer.settings.write' in permissions(user):
        people=await db.users.find({'status':'active','roles':{'$in':['super_admin','admin','technician']}},{'_id':0,'id':1,'name':1,'roles':1}).to_list(200)
        orgs=await db.organizations.find({'type':{'$in':['rteq','dealer','reseller']}},{'_id':0,'id':1,'name':1}).to_list(200)
        members=await db.users.find({'customer_ids':cid,'roles':{'$in':['customer','dealer']}},{'_id':0,'id':1,'name':1,'email':1}).to_list(200)
    if staff(user) and 'customer.notes.write' in permissions(user):
        await customer_record(user,cid,'customer.notes.write')
        candidates=await db.users.find({'status':'active','roles':{'$nin':['customer','dealer']}},{'_id':0,'id':1,'name':1,'roles':1,'grants':1,'denials':1}).to_list(500)
        for person in candidates:
            if 'customer.notes.read' not in permissions(person):continue
            scope=await customer_scope(person,'customer.notes.read')
            if await db.customers.find_one({'$and':[scope,{'id':cid}]},{'_id':0,'id':1}):
                note_staff.append({'id':person['id'],'name':person.get('name','Staff')})
    return {'products':products,'tools':tool_choices,'staff':people,'note_staff':note_staff,'organizations':orgs,'members':members}

@router.get('/endpoints',response_model=list[Result])
async def endpoints(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'remote.read')
    rows=[]
    async for tool in db.customer_tools.find({'customer_id':cid,'status':{'$nin':['retired','transferred']}},{'_id':0}):
        rows.extend([{**e,'tool_id':tool['id'],'tool_name':tool['name'],'name':tool['name']+' · '+e['name']} for e in tool.get('remote_endpoints',[]) if e.get('enabled',True)])
    return rows
