"""Shared infrastructure. Customer isolation is mandatory, not a UI convention."""
import os
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict

load_dotenv(Path(__file__).parent / '.env')
client = AsyncIOMotorClient(os.environ['MONGO_URL'])
db = client[os.environ['DB_NAME']]
ORIGIN = os.environ['APP_ORIGIN'].rstrip('/')
ALLOWED_ORIGINS = [ORIGIN] + [value.strip().rstrip('/') for value in os.environ.get('TRUSTED_PROXY_ORIGINS','').split(',') if value.strip()]

def now():
    return datetime.now(timezone.utc).isoformat()

def uid():
    return str(uuid4())

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def document(**values):
    return {'id': uid(), 'created_at': now(), 'updated_at': now(), 'record_version': 1, **values}

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Result(BaseModel):
    model_config = ConfigDict(extra='allow')

def fail(status, code, message):
    raise HTTPException(status, {'code': code, 'message': message})

async def audit(actor, action, entity_type='', entity_id='', before=None, after=None, session=None):
    # Never accept raw request bodies, credentials, session values or provider tokens here.
    await db.audit_events.insert_one(document(actor_user_id=actor.get('id') if actor else None,
        actor_name=actor.get('name', 'System') if actor else 'System', action=action,
        entity_type=entity_type, entity_id=entity_id, before=before, after=after), session=session)

async def event(kind, customer_id=None, entity_id=None, session=None):
    # The staff notification consumer runs only after the event's transaction
    # has committed. Each outbox row is leased, retried and deduplicated.
    row=document(kind=kind,customer_id=customer_id,entity_id=entity_id,state='pending',attempts=0,
        consumers={'staff':{'status':'pending','attempts':0}})
    await db.outbox_events.insert_one(row.copy(),session=session)
    if session is None:
        from outbox_worker import process_ai_event_once
        await process_ai_event_once(row['id'])

async def transaction(callback):
    hello = await client.admin.command('hello')
    if not hello.get('setName') and hello.get('msg') != 'isdbgrid':
        fail(503, 'TRANSACTIONS_REQUIRED', 'A transaction-capable database is required for this action.')
    approvals = await db.launch_approvals.distinct('gate', {'status': 'approved', 'evidence_reference': {'$type': 'string', '$ne': ''}})
    if not {'wallet_policy', 'tax_policy', 'lawful_catalog'}.issubset(set(approvals)):
        fail(503, 'FINANCE_APPROVAL_REQUIRED', 'Financial policy, tax and lawful catalogue approvals are required before posting.')
    async with await client.start_session() as session:
        return await session.with_transaction(callback)

async def rate_limit(key, limit=30, seconds=60):
    bucket = int(datetime.now(timezone.utc).timestamp()) // seconds
    row = await db.rate_limits.find_one_and_update({'key': digest(key), 'bucket': bucket},
        {'$inc': {'count': 1}, '$setOnInsert': {'expires_at': datetime.now(timezone.utc) + timedelta(seconds=seconds*2)}},
        upsert=True, return_document=True, projection={'_id': 0})
    if row['count'] > limit:
        fail(429, 'RATE_LIMITED', 'Too many attempts. Please wait and try again.')

PERMISSIONS = {
 'super_admin': {'customer.read','customer.write','support.read','support.write','file.read','file.write','catalog.write','tuning.catalog.read','tuning.catalog.manage','vehicles.sensitive.read','finance.read','finance.approve','cms.write','marketing.write','message.read','message.write','report.read','settings.write','users.write','audit.read','knowledge.write','pos.read','pos.sell','pos.manage','pos.report.read','payments.events.view','payments.events.retry','sales.social.view','sales.social.create','sales.social.manage'},
 'admin': {'customer.read','customer.write','support.read','support.write','file.read','file.write','catalog.write','tuning.catalog.read','tuning.catalog.manage','vehicles.sensitive.read','cms.write','message.read','message.write','report.read','knowledge.write','pos.read','pos.sell','pos.manage','pos.report.read','payments.events.view','payments.events.retry','sales.social.view','sales.social.create','sales.social.manage'},
 'finance': {'customer.read','finance.read','finance.approve','report.read','audit.read','pos.read','pos.report.read','payments.events.view'},
 'technician': {'customer.read','support.read','support.write','file.read','file.write','tuning.catalog.read','message.read','message.write'},
 'finance_manager': {'customer.read','finance.read','finance.write','finance.approve','report.read','audit.read','tuning.wallet.read','tuning.wallet.manage','tuning.wallet.approve','tuning.points.read','tuning.reports.read','tuning.audit.read','pos.read','pos.report.read','payments.events.view','payments.events.retry'},
 'tuning_manager': {'customer.read','tools.read','file.read','file.write','catalog.write','tuning.catalog.read','tuning.catalog.manage','vehicles.sensitive.read','tuning.orders.read','tuning.orders.manage','tuning.orders.assign','tuning.quality.review','tuning.technicians.manage','tuning.pricing.manage','tuning.points.read','tuning.points.manage','tuning.promotions.manage','tuning.reports.read','tuning.design.manage','tuning.audit.read','report.read','audit.read'},
 'customer_support': {'customer.read','tools.read','support.read','support.write','message.read','message.write','tuning.orders.read','tuning.audit.read'},
 'catalogue_manager': {'catalog.write','tuning.catalog.read','tuning.catalog.manage'},
 'auditor': {'customer.read','report.read','audit.read','tuning.points.read','tuning.reports.read','tuning.audit.read'},
 'accountant_read_only': {'finance.read','pos.read','pos.report.read'},
 'marketing': {'cms.write','marketing.write','knowledge.write','sales.social.view','sales.social.create','sales.social.manage'},
 'sales_manager': {'customer.read','sales.view','sales.reports.view','sales.targets.view','sales.targets.manage','sales.opportunities.view','sales.opportunities.create','sales.opportunities.edit','sales.opportunities.assign','sales.opportunities.close','sales.activities.view','sales.activities.create','sales.tasks.view','sales.tasks.create','sales.tasks.update','sales.quotes.view','sales.quotes.create','sales.quotes.edit','sales.quotes.approve','sales.pipeline.manage','sales.leads.convert','sales.social.view','sales.social.create','sales.social.manage','pos.read','pos.sell','pos.manage','pos.report.read'},
 'sales_rep': {'customer.read','sales.view','sales.targets.view','sales.opportunities.view','sales.opportunities.create','sales.opportunities.edit','sales.opportunities.close','sales.activities.view','sales.activities.create','sales.tasks.view','sales.tasks.create','sales.tasks.update','sales.quotes.view','sales.quotes.create','sales.quotes.edit','sales.social.view','sales.social.create','pos.read','pos.sell'},
 'customer': {'self.read','self.write'}, 'dealer': {'self.read','self.write','dealer.read'}
}
ACCOUNTANT_READ_ONLY_PERMISSIONS = frozenset({'finance.read', 'pos.read', 'pos.report.read'})
ROLE_CAPABILITY_LOCKED = frozenset({'super_admin','admin','customer','dealer','accountant_read_only'})
CUSTOM_ROLE_SCOPE_PROFILES = frozenset(set(PERMISSIONS) - ROLE_CAPABILITY_LOCKED)
for _role in ('super_admin','admin'):
    PERMISSIONS[_role].update({'operations.alerts.read','operations.alerts.manage'})
for _role in ('super_admin','admin','customer_support'):
    PERMISSIONS[_role].add('support.assign')
for _role in ('super_admin','admin'):
    PERMISSIONS[_role].update({'cms.publish','remote.manage','remote.start'})
    PERMISSIONS[_role].update({'sales.view','sales.reports.view','sales.targets.view','sales.targets.manage','sales.opportunities.view','sales.opportunities.create','sales.opportunities.edit','sales.opportunities.assign','sales.opportunities.close','sales.activities.view','sales.activities.create','sales.tasks.view','sales.tasks.create','sales.tasks.update','sales.quotes.view','sales.quotes.create','sales.quotes.edit','sales.quotes.approve','sales.pipeline.manage','sales.leads.convert','sales.social.view','sales.social.create','sales.social.manage'})
    PERMISSIONS[_role].update({'tuning.orders.read','tuning.orders.manage','tuning.orders.assign','tuning.quality.review','tuning.files.work','tuning.pricing.manage','tuning.technicians.manage','tuning.reports.read','tuning.design.manage','tuning.promotions.manage','tuning.audit.read'})
    PERMISSIONS[_role].update({'tuning.points.read','tuning.points.manage'})
PERMISSIONS['technician'].update({'remote.manage','remote.start'})
PERMISSIONS['technician'].update({'tuning.orders.read','tuning.orders.claim','tuning.files.work'})
PERMISSIONS['tuning_manager'].update({'tuning.files.work'})
for _role in PERMISSIONS:PERMISSIONS[_role].add('ai.use')
for _role in ('super_admin','admin'):
    PERMISSIONS[_role].update({'ai.verify','ai.knowledge.approve','ai.knowledge.internal'})
PERMISSIONS['super_admin'].add('ai.manage')
PERMISSIONS['technician'].add('ai.knowledge.internal')
CUSTOMER360_ADMIN={'tools.read','tools.write','licenses.read','licenses.write','remote.read','customer.documents.read','customer.documents.write','customer.notes.read','customer.notes.write','customer.consent.read','customer.consent.write','customer.activity.read','customer.settings.write'}
for _role in ('super_admin','admin'):PERMISSIONS[_role].update(CUSTOMER360_ADMIN)
for _role in ('super_admin','admin'):PERMISSIONS[_role].add('dealer.relationships.manage')
PERMISSIONS['super_admin'].add('finance.write')
PERMISSIONS['finance'].update({'finance.write','customer.documents.read','customer.activity.read'})
PERMISSIONS['technician'].update({'tools.read','licenses.read','remote.read','customer.notes.read','customer.notes.write'})

def permissions(user):
    role_overrides=user.get('_role_capability_overrides',{})
    grants=set()
    for role in user.get('roles',[]):
        grants.update(role_overrides[role] if role in role_overrides else PERMISSIONS.get(role,set()))
    effective = (grants | set(user.get('grants', []))) - set(user.get('denials', []))
    if 'accountant_read_only' in user.get('roles', []):
        return effective & ACCOUNTANT_READ_ONLY_PERMISSIONS
    return effective

async def require(user, permission):
    if permission not in permissions(user):
        await audit(user, 'access.denied', after={'permission': permission})
        fail(403, 'FORBIDDEN', 'You do not have permission for this action.')

def staff(user):
    return bool(set(user.get('roles', [])) - {'customer', 'dealer'})

async def customer_scope(user, permission='customer.read'):
    """Query predicate derived only from current server-side principal/relationships."""
    roles = set(user.get('roles', [])) | set(user.get('_role_scope_profiles', []))
    if permission in user.get('denials',[]):await require(user,permission)
    if roles & {'super_admin','admin'}:
        await require(user, permission)
        return {}
    if 'accountant_read_only' in roles and permission == 'finance.read':
        await require(user, permission)
        return {}
    if roles & {'finance','finance_manager'} and permission in {
        'customer.read','finance.read','finance.write','report.read','audit.read',
        'tuning.wallet.read','tuning.wallet.manage','tuning.wallet.approve','tuning.points.read','tuning.reports.read','tuning.audit.read'
    }:
        await require(user, permission)
        return {}
    if 'tuning_manager' in roles and permission in {
        'customer.read','tools.read','file.read','file.write','tuning.orders.read','tuning.orders.manage',
        'tuning.orders.assign','tuning.quality.review','tuning.files.work','tuning.technicians.manage',
        'tuning.points.read','tuning.points.manage','tuning.promotions.manage',
        'tuning.reports.read','tuning.design.manage','tuning.audit.read','report.read','audit.read'
    }:
        await require(user, permission)
        return {}
    if 'customer_support' in roles and permission in {
        'customer.read','tools.read','support.read','support.write','message.read','message.write',
        'tuning.orders.read','tuning.audit.read'
    }:
        await require(user, permission)
        return {}
    if roles & {'finance','finance_manager','sales_manager'}:
        await require(user, permission)
        return {}
    if 'auditor' in roles and permission in {'customer.read','tuning.points.read','report.read','audit.read','tuning.reports.read','tuning.audit.read'}:
        await require(user, permission)
        return {}
    if 'sales_rep' in roles:
        await require(user, permission)
        assigned = await db.sales_opportunities.distinct('customer_id', {'owner_user_id': user['id'], 'customer_id': {'$type': 'string'}})
        return {'id': {'$in': assigned}}
    if 'technician' in roles:
        await require(user, permission)
        tickets = await db.tickets.distinct('customer_id', {'assigned_user_id': user['id']})
        files = await db.file_orders.distinct('customer_id', {'assigned_user_id': user['id']})
        return {'id': {'$in': list(set(tickets + files))}}
    own_permission='self.write' if permission.endswith('.write') else 'self.read'
    ids = list(user.get('customer_ids', [])) if own_permission in permissions(user) else []
    if ids:
        enabled_ids=await db.customers.distinct('id',{'id':{'$in':ids},'portal_enabled':{'$ne':False},
            'onboarding_state':{'$ne':'pending'},'status':{'$nin':['blocked','suspended','archived']}})
        ids=[cid for cid in ids if cid in enabled_ids]
        # Query denials directly; a truncated contact list could omit a denial.
        restricted=set(await db.customer_contacts.distinct('customer_id',{
            'customer_id':{'$in':ids},'portal_user_id':user['id'],
            '$or':[{'portal_enabled':{'$ne':True}},{'portal_permissions':{'$ne':permission}}]}))
        ids=[cid for cid in ids if cid not in restricted]
    if 'dealer' in roles and 'dealer.read' in permissions(user) and user.get('organization_id'):
        contracts = await db.dealer_contracts.distinct('id', {'dealer_org_id': user.get('organization_id'),
            'status': 'active', 'starts_at': {'$lte': now()}, 'ends_at': {'$gt': now()}})
        grants = await db.dealer_grants.find({'dealer_org_id': user.get('organization_id'), 'active': True,
            'contract_id': {'$in': contracts}, 'permissions': permission,
            'ends_at': {'$gt': now()}}, {'_id': 0, 'customer_id': 1}).to_list(1000)
        delegated_ids=[g['customer_id'] for g in grants]
        if delegated_ids:
            ids += await db.customers.distinct('id',{'id':{'$in':delegated_ids},
                'portal_enabled':{'$ne':False},'onboarding_state':{'$ne':'pending'},
                'status':{'$nin':['blocked','suspended','archived']}})
    return {'id': {'$in': list(dict.fromkeys(ids))}}

async def customer_record(user, customer_id, permission='customer.read'):
    scope = await customer_scope(user, permission)
    record = await db.customers.find_one({'$and': [scope, {'id': customer_id,'onboarding_state':{'$ne':'pending'}}]}, {'_id': 0})
    if not record:
        await audit(user, 'access.denied', 'customer', customer_id)
        fail(404, 'NOT_FOUND', 'Record not found.')
    if not staff(user) and record.get('portal_enabled') is False:
        fail(403,'PORTAL_DISABLED','Portal access is disabled for this customer account.')
    return record

async def scoped_rows(user, collection, permission, extra=None, limit=200):
    if staff(user):
        await require(user, permission)
    scope = await customer_scope(user, permission)
    ids = await db.customers.distinct('id', {'$and':[scope,{'onboarding_state':{'$ne':'pending'}}]})
    query = {'customer_id': {'$in': ids}}
    if 'technician' in user['roles'] and not (set(user['roles']) & {'admin','super_admin','tuning_manager','customer_support'}):
        if collection in ('tickets', 'file_orders'):
            query['assigned_user_id'] = user['id']
    # Additional filters may narrow a principal's scope, never overwrite it.
    if extra:
        query = {'$and': [query, extra]} if set(query) & set(extra) else {**query, **extra}
    return await db[collection].find(query, {'_id': 0}).sort('created_at', -1).limit(limit).to_list(limit)
