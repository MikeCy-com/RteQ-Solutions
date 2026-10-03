from core import db,document
from content_data import initial_config

# V3 entity names retained, translated to MongoDB collections; no client database access.
DOMAIN_COLLECTIONS='organizations users roles permissions user_roles role_permissions user_permission_overrides customers customer_contacts customer_consents customer_status_history customer_relationship_history customer_notes customer_documents vehicles products brands customer_tools devices tool_devices entitlements entitlement_events tickets ticket_messages ticket_attachments remote_sessions remote_session_events service_categories file_services service_fields file_orders file_order_items file_assets wallets wallet_entries invoices invoice_lines payments payment_allocations credit_notes expenses conversations communications notifications notification_deliveries cms_pages blog_posts blog_categories seo_metadata redirects campaigns campaign_recipients marketing_consents audit_events trusted_devices security_events sessions auth_challenges outbox_events funding_requests knowledge_articles contact_enquiries'.split()

async def initialize():
    existing=await db.list_collection_names()
    for name in DOMAIN_COLLECTIONS:
        if name not in existing:await db.create_collection(name)
        await db[name].create_index('id',unique=True,sparse=True)
    await db.users.create_index('email',unique=True)
    await db.users.create_index('bootstrap_owner',unique=True,partialFilterExpression={'bootstrap_owner':True})
    await db.wallets.create_index('customer_id',unique=True)
    await db.wallet_entries.create_index('idempotency_key',unique=True,sparse=True)
    await db.cms_pages.create_index('slug',unique=True)
    await db.products.create_index('sku',unique=True)
    await db.sessions.create_index('token_hash',unique=True)
    await db.auth_challenges.create_index('token_hash',unique=True)
    await db.mfa_replays.create_index('key',unique=True)
    await db.rate_limits.create_index([('key',1),('bucket',1)],unique=True)
    await db.rate_limits.create_index('expires_at',expireAfterSeconds=0)
    await db.redirects.create_index('old_path',unique=True)
    for name in ('tickets','file_orders','vehicles','entitlements','communications','invoices','file_assets','wallet_entries','conversations'):
        await db[name].create_index([('customer_id',1),('created_at',-1)])
    for name in ('tickets','file_orders'):
        await db[name].create_index([('assigned_user_id',1),('status',1)])
    await db.customers.create_index([('owner_org_id',1),('status',1)])
    # Defense in depth beyond request schemas. Relationships remain server-enforced;
    # MongoDB validation is not presented as row-level security.
    validators = {
        'users': {'required':['id','email','password_hash','roles','status'], 'properties':{
            'id':{'bsonType':'string'},'email':{'bsonType':'string'},'password_hash':{'bsonType':'string'},
            'roles':{'bsonType':'array','minItems':1,'items':{'enum':['super_admin','admin','finance','technician','marketing','customer','dealer']}},
            'status':{'enum':['active','pending_mfa','invited','disabled','locked']}}},
        'customers': {'required':['id','business_name','owner_org_id','status'], 'properties':{
            'id':{'bsonType':'string'},'owner_org_id':{'bsonType':'string'},
            'status':{'enum':['lead','prospect','active','inactive','suspended','blocked','archived']}}},
        'wallets': {'required':['id','customer_id','available','reserved'], 'properties':{
            'available':{'bsonType':['int','long'],'minimum':0},'reserved':{'bsonType':['int','long'],'minimum':0},
            'customer_id':{'bsonType':'string'}}},
        'wallet_entries': {'required':['id','customer_id','type','amount_tokens','idempotency_key'], 'properties':{
            'amount_tokens':{'bsonType':['int','long'],'minimum':0},
            'type':{'enum':['credit','debit','hold','release','refund','adjustment']},'idempotency_key':{'bsonType':'string'}}},
        'sessions': {'required':['id','user_id','token_hash','csrf','expires_at','revoked'], 'properties':{
            'token_hash':{'bsonType':'string','minLength':64,'maxLength':64},'revoked':{'bsonType':'bool'}}},
        'audit_events': {'required':['id','created_at','action'], 'properties':{'action':{'bsonType':'string'}}},
        'file_assets': {'required':['id','customer_id','order_id','storage_path','sha256','status'], 'properties':{
            'sha256':{'bsonType':'string','minLength':64,'maxLength':64},'status':{'enum':['quarantined','clean','rejected']}}},
    }
    for name, schema in validators.items():
        await db.command({'collMod':name,'validator':{'$jsonSchema':{'bsonType':'object',**schema}},'validationLevel':'strict','validationAction':'error'})
    await db.settings.update_one({'id':'site'},{'$setOnInsert':initial_config()},upsert=True)
    await db.organizations.update_one({'id':'rteq'},{'$setOnInsert':document(id='rteq',name='RTEQ Solutions',type='rteq')},upsert=True)