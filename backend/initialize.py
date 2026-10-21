from core import db,document
from content_data import initial_config

# V3 entity names retained, translated to MongoDB collections; no client database access.
DOMAIN_COLLECTIONS='organizations users roles permissions user_roles role_permissions user_permission_overrides customers customer_contacts customer_consents customer_status_history customer_relationship_history customer_notes customer_documents vehicles vehicle_makes vehicle_models vehicle_variants vehicle_control_units file_service_compatibility vehicle_catalog_history products brands customer_tools devices tool_devices entitlements entitlement_events tickets ticket_messages ticket_attachments remote_sessions remote_session_events service_categories file_services service_fields file_orders file_order_items file_assets wallets wallet_entries invoices invoice_lines payments payment_allocations credit_notes expenses conversations communications conversation_reads appointments notifications notification_deliveries cms_pages blog_posts blog_categories seo_metadata redirects campaigns campaign_recipients marketing_consents audit_events trusted_devices security_events sessions auth_challenges outbox_events funding_requests knowledge_articles contact_enquiries sales_opportunities sales_activities sales_quotes sales_quote_versions pos_terminals pos_shifts pos_cash_movements pos_carts pos_transactions pos_receipts'.split()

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
    await db.vehicle_makes.create_index('slug_key',unique=True,sparse=True)
    await db.vehicle_models.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_models.create_index([('make_id',1),('status',1),('name',1)])
    await db.vehicle_variants.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_variants.create_index([('model_id',1),('status',1),('name',1)])
    await db.vehicle_control_units.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_control_units.create_index([('variant_id',1),('status',1),('unit_type',1)])
    await db.file_service_compatibility.create_index('rule_key',unique=True,sparse=True)
    await db.file_service_compatibility.create_index([('service_id',1),('variant_id',1)])
    await db.vehicle_catalog_history.create_index([('entity_type',1),('entity_id',1),('created_at',-1)])
    await db.sessions.create_index('token_hash',unique=True)
    await db.auth_challenges.create_index('token_hash',unique=True)
    await db.mfa_replays.create_index('key',unique=True)
    await db.rate_limits.create_index([('key',1),('bucket',1)],unique=True)
    await db.rate_limits.create_index('expires_at',expireAfterSeconds=0)
    await db.redirects.create_index('old_path',unique=True)
    for name in ('tickets','file_orders','vehicles','entitlements','communications','invoices','file_assets','wallet_entries','conversations'):
        await db[name].create_index([('customer_id',1),('created_at',-1)])
    await db.communications.create_index([('conversation_id',1),('created_at',-1)])
    await db.conversation_reads.create_index([('conversation_id',1),('user_id',1)],unique=True)
    await db.appointments.create_index([('customer_id',1),('starts_at',1),('status',1)])
    await db.appointments.create_index([('assigned_technician_id',1),('status',1),('starts_at',1)])
    for name in ('tickets','file_orders'):
        await db[name].create_index([('assigned_user_id',1),('status',1)])
    await db.customers.create_index([('owner_org_id',1),('status',1)])
    await db.customers.create_index([('created_at',-1),('id',-1)])
    for field in ('email','vat_number','phone_normalized','assigned_technician_id'):
        await db.customers.create_index(field)
    await db.customer_tools.create_index('serial_number')
    for field in ('serial_number','device_identifier','teamviewer_id'):
        await db.devices.create_index(field)
    await db.invoices.create_index('invoice_no',partialFilterExpression={'invoice_no':{'$type':'string'}})
    await db.tickets.create_index('ticket_no',partialFilterExpression={'ticket_no':{'$type':'string'}})
    # Defense in depth beyond request schemas. Relationships remain server-enforced;
    # MongoDB validation is not presented as row-level security.
    validators = {
        'users': {'required':['id','email','password_hash','roles','status'], 'properties':{
            'id':{'bsonType':'string'},'email':{'bsonType':'string'},'password_hash':{'bsonType':'string'},
            'roles':{'bsonType':'array','minItems':1,'items':{'enum':['super_admin','admin','finance','technician','marketing','sales_manager','sales_rep','customer','dealer']}},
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
        'appointments': {'required':['id','customer_id','assigned_technician_id','starts_at','ends_at','timezone','duration_minutes','purpose','status','record_version'], 'properties':{
            'customer_id':{'bsonType':'string'},'assigned_technician_id':{'bsonType':'string'},'starts_at':{'bsonType':'string'},'ends_at':{'bsonType':'string'},
            'timezone':{'bsonType':'string'},'duration_minutes':{'bsonType':['int','long'],'minimum':15,'maximum':480},
            'purpose':{'bsonType':'string','minLength':3,'maxLength':200},'status':{'enum':['scheduled','completed','cancelled']},
            'record_version':{'bsonType':['int','long'],'minimum':1}}},
    }
    for name, schema in validators.items():
        await db.command({'collMod':name,'validator':{'$jsonSchema':{'bsonType':'object',**schema}},'validationLevel':'strict','validationAction':'error'})
    await db.settings.update_one({'id':'site'},{'$setOnInsert':initial_config()},upsert=True)
    await db.settings.update_one({'id':'site'},{'$set':{'labels.en.vehicle_database':'Vehicle database','labels.el.vehicle_database':'Βάση οχημάτων'}})
    from tuning_catalog import init_catalog
    await init_catalog()
    from profile_migration import migrate_profile
    await migrate_profile()
    from ai_migration import migrate_ai
    await migrate_ai()
    await db.organizations.update_one({'id':'rteq'},{'$setOnInsert':document(id='rteq',name='RTEQ Solutions',type='rteq')},upsert=True)
    from site_v2 import migrate_site
    await migrate_site()
    from editorial import COLLECTIONS
    for name in COLLECTIONS.values():
        await db[name].create_index('publication.slug',unique=True,partialFilterExpression={'publication.slug':{'$type':'string'}})
    for name in ('site_drafts','media_assets','payment_settings','checkout_orders','remote_authorizations','refund_requests'):
        await db[name].create_index('id',unique=True)
    await db.payment_events.create_index([('provider',1),('event_id',1)],unique=True)
    await db.checkout_orders.create_index([('customer_id',1),('idempotency_key',1)],unique=True)
    await db.pos_terminals.create_index([('location_name_key',1),('name_key',1)],unique=True,partialFilterExpression={'status':'active'})
    await db.pos_shifts.create_index([('terminal_id',1)],unique=True,partialFilterExpression={'status':'open'})
    await db.pos_shifts.create_index([('cashier_user_id',1),('opened_at',-1)])
    await db.pos_cash_movements.create_index([('shift_id',1),('created_at',1)])
    await db.pos_cash_movements.create_index([('shift_id',1),('idempotency_key',1)],unique=True,partialFilterExpression={'idempotency_key':{'$type':'string'}})
    await db.audit_events.create_index([('action',1),('entity_id',1)],unique=True,partialFilterExpression={'action':'pos.cash_movement_recorded'})
    await db.pos_carts.create_index('idempotency_key',unique=True)
    await db.pos_carts.create_index([('cashier_user_id',1),('status',1),('updated_at',-1)])
    await db.pos_transactions.create_index([('terminal_id',1),('created_at',-1)])
    await db.pos_receipts.create_index([('transaction_id',1)],unique=True,sparse=True)
    await db.newsletter_subscriptions.create_index('email',unique=True)
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'remote_sessions'}},{'$push':{'admin_nav':{'$each':[{'id':'remote_sessions','label_key':'remote_sessions','path':'/workspace/remote','icon':'monitor','visible':True,'permission':'remote.manage'}],'$position':3}}})
    await db.settings.update_one({'id':'site','portal_nav.id':{'$ne':'remote_sessions'}},{'$push':{'portal_nav':{'$each':[{'id':'remote_sessions','label_key':'remote_sessions','path':'/portal/remote','icon':'monitor','visible':True,'permission':None},{'id':'devices','label_key':'devices','path':'/portal/devices','icon':'monitor','visible':True,'permission':None}],'$position':4}}})
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'pos'}},{'$push':{'admin_nav':{'id':'pos','label_key':'pos','path':'/workspace/pos','icon':'receipt','visible':True,'permission':'pos.read'}}})
    await db.settings.update_one({'id':'site'},{'$set':{
        'labels.en.pos':'Point of Sale','labels.el.pos':'Ταμείο',
        'labels.en.sales_access':'Sales access','labels.el.sales_access':'Πρόσβαση πωλήσεων',
        'labels.en.sales_manager':'Sales Manager','labels.el.sales_manager':'Υπεύθυνος Πωλήσεων',
        'labels.en.sales_rep':'Sales Representative','labels.el.sales_rep':'Εκπρόσωπος Πωλήσεων',
        'labels.en.none':'None','labels.el.none':'Καμία',
    }})
    if not await db.schema_versions.find_one({'id':'public-v2-taxonomy-metadata'}):
        from site_v2 import tr
        from core import now
        cat={'title':tr('Service overviews','Επισκόπηση υπηρεσιών'),'slug':'service-overviews','description':tr('Learn about RTEQ file services, tools and technical support.','Μάθετε για τις υπηρεσίες αρχείων, τα εργαλεία και την τεχνική υποστήριξη RTEQ.'),'body':tr('',''),'image':'','alt':tr('',''),'seo_title':tr('',''),'seo_description':tr('',''),'noindex':False,'category':'','source_url':'https://rteqsolutions.com/','price_minor':0,'sku':'','brand':'','purchase_mode':'enquiry','kind':'categories','order':0,'tags':[]}
        await db.content_categories.update_one({'slug':cat['slug']},{'$setOnInsert':document(**cat,workflow='published',revision=1,publication={**cat,'published_at':now()})},upsert=True)
        from seo import STATIC
        await db.settings.update_one({'id':'site'},{'$set':{'composition.seo.page_metadata':{path:{'title':tr('',''),'description':tr('',''),'noindex':path in ('/cart','/search')} for path in STATIC},'labels.en.devices':'Devices','labels.el.devices':'Συσκευές'}})
        await db.schema_versions.insert_one({'id':'public-v2-taxonomy-metadata','applied_at':now()})
    if not await db.schema_versions.find_one({'id':'public-v2-verified-product-draft'}):
        from site_v2 import tr
        p={'title':tr('TOPDON Phoenix Smart','TOPDON Phoenix Smart'),'slug':'topdon-phoenix-smart',
           'description':tr('Professional diagnostic tablet with a 10.1-inch HD touchscreen.','Επαγγελματικό διαγνωστικό tablet με οθόνη αφής HD 10,1 ιντσών.'),
           'body':tr('The Phoenix Smart is part of TOPDON’s diagnostic tool range. The manufacturer specifies a quad-core processor and a 10.1-inch HD touchscreen.\n\nContact RTEQ to confirm current availability, vehicle coverage, licensing and a quote for your workshop. No price or stock availability has been approved for this listing.',
                     'Το Phoenix Smart ανήκει στη σειρά διαγνωστικών εργαλείων TOPDON. Ο κατασκευαστής αναφέρει τετραπύρηνο επεξεργαστή και οθόνη αφής HD 10,1 ιντσών.\n\nΕπικοινωνήστε με την RTEQ για επιβεβαίωση διαθεσιμότητας, κάλυψης οχημάτων, αδειών και προσφοράς. Δεν έχει εγκριθεί τιμή ή διαθεσιμότητα αποθέματος για αυτή την καταχώριση.'),
           'image':'/brand/phoenix-smart.png','alt':tr('TOPDON Phoenix Smart diagnostic tablet','Διαγνωστικό tablet TOPDON Phoenix Smart'),
           'seo_title':tr('TOPDON Phoenix Smart diagnostic tool','Διαγνωστικό εργαλείο TOPDON Phoenix Smart'),'seo_description':tr('Explore the TOPDON Phoenix Smart and request a verified quote from RTEQ.','Δείτε το TOPDON Phoenix Smart και ζητήστε επαληθευμένη προσφορά από την RTEQ.'),
           'noindex':False,'category':'diagnostic-tools','source_url':'https://www.topdon.com/products/phoenix-smart',
           'price_minor':0,'sku':'TOPDON-PHOENIX-SMART','brand':'topdon','purchase_mode':'enquiry','kind':'products','order':0,'tags':['diagnostics','topdon']}
        await db.products.update_one({'sku':p['sku']},{'$setOnInsert':document(**p,workflow='draft',publication=None,revision=1,created_by='source_import')},upsert=True)
        await db.schema_versions.insert_one({'id':'public-v2-verified-product-draft','applied_at':document()['created_at']})
    from knowledge_migration import unify_knowledge
    await unify_knowledge()
    from customer360_migration import migrate_customer360
    await migrate_customer360()
    from shop_foundation import initialize_shop
    await initialize_shop()
    from sales_foundation import initialize_sales
    await initialize_sales()
