from core import db,document,PERMISSIONS
from content_data import initial_config
from id_index_migration import ensure_unique_sparse_id_index

# V3 entity names retained, translated to MongoDB collections; no client database access.
DOMAIN_COLLECTIONS='organizations users roles permissions user_roles role_permissions user_permission_overrides role_capability_policies customers customer_contacts customer_consents customer_status_history customer_relationship_history customer_notes customer_documents customer_migration_review dealer_contracts dealer_grants update_licenses subscriptions vehicles vehicle_makes vehicle_models vehicle_variants vehicle_control_units file_service_compatibility vehicle_catalog_history vehicle_catalog_imports products brands product_categories product_collections license_definitions price_rules dealer_price_tiers shop_presentations shop_presentation_history shop_settings shop_promotions shop_promotion_claims product_revisions shop_migration_snapshots shop_return_requests shop_shipments customer_tools devices tool_devices entitlements entitlement_events tickets ticket_messages ticket_attachments inbound_support_emails support_routing_policies support_sla_policies remote_sessions remote_session_events service_categories file_services service_fields file_orders file_order_messages file_order_items file_assets file_asset_sequences file_scan_jobs wallets wallet_entries loyalty_accounts loyalty_entries loyalty_programs loyalty_rewards invoices invoice_lines invoice_sequences payments payment_allocations credit_notes expenses refund_requests financial_exceptions payment_links conversations communications conversation_reads appointments notifications staff_notifications notification_deliveries mobile_push_devices mobile_push_jobs cron_runs cms_pages training blog_posts blog_categories seo_metadata redirects campaigns campaign_recipients marketing_consents campaign_sessions campaign_order_attributions audit_events trusted_devices security_events sessions auth_challenges outbox_events account_email_outbox funding_requests knowledge_articles ai_settings ai_provider_configs ai_runs ai_messages ai_conversations ai_knowledge_chunks ai_context_versions contact_enquiries vies_checks report_exports sales_opportunities sales_activities sales_tasks sales_quotes sales_quote_versions sales_orders sales_stage_settings sales_targets sales_order_attributions sales_social_posts partner_profiles sales_partner_quote_requests pos_terminals pos_shifts pos_cash_movements pos_carts pos_transactions pos_receipts inventory_accounts inventory_movements inventory_locations inventory_transfers inventory_receipts events partner_locations'.split()

async def initialize():
    existing=await db.list_collection_names()
    for name in DOMAIN_COLLECTIONS:
        if name not in existing:await db.create_collection(name)
        await ensure_unique_sparse_id_index(db[name])
    for name in ('operational_error_buckets','operational_alerts'):
        if name not in existing:await db.create_collection(name)
        await ensure_unique_sparse_id_index(db[name])
    await db.support_routing_policies.create_index('rule_key',unique=True,sparse=True,name='support_routing_rule_unique')
    await db.support_routing_policies.create_index([('category',1),('enabled',1)],name='support_routing_category_enabled')
    await db.users.create_index('email',unique=True)
    await db.users.create_index('email_verification.token_hash',unique=True,sparse=True)
    await db.users.create_index('password_reset.token_hash',unique=True,sparse=True)
    await db.account_email_outbox.create_index([('state',1),('next_attempt_at',1),('created_at',1)],name='account_email_worker_queue')
    await db.account_email_outbox.create_index('delivery_key',unique=True,sparse=True,name='account_email_outbox_idempotency')
    await db.account_email_outbox.create_index('purge_at',expireAfterSeconds=0,name='account_email_outbox_expiry')
    await db.operational_error_buckets.create_index('bucket_start',unique=True,name='operational_error_bucket_minute')
    await db.operational_error_buckets.create_index('purge_at',expireAfterSeconds=0,name='operational_error_bucket_expiry')
    await db.operational_alerts.create_index('alert_key',unique=True,name='operational_alert_key_unique')
    await db.operational_alerts.create_index([('status',1),('updated_at',-1)],name='operational_alerts_status_updated')
    await db.notification_deliveries.create_index('delivery_key',unique=True,sparse=True,name='notification_delivery_idempotency')
    await db.users.create_index('bootstrap_owner',unique=True,partialFilterExpression={'bootstrap_owner':True})
    await db.roles.create_index('key',unique=True,sparse=True,name='role_key_unique')
    await db.role_capability_policies.create_index('role',unique=True,name='role_capability_role_unique')
    await db.wallets.create_index('customer_id',unique=True)
    await db.wallet_entries.create_index('idempotency_key',unique=True,sparse=True)
    await db.wallet_entries.create_index([('customer_id',1),('reference_id',1),('type',1)],name='wallet_order_ledger')
    await db.loyalty_accounts.create_index('customer_id',unique=True,name='loyalty_account_customer_unique')
    await db.loyalty_entries.create_index('idempotency_key',unique=True,name='loyalty_entry_idempotency')
    await db.loyalty_entries.create_index([('customer_id',1),('created_at',-1),('id',-1)],name='loyalty_entry_customer_history')
    await db.loyalty_rewards.create_index([('status',1),('created_at',-1)],name='loyalty_rewards_status_created')
    await db.notifications.create_index('dedupe_key',unique=True,sparse=True)
    await db.mobile_push_devices.create_index('token_hash',unique=True,partialFilterExpression={'active':True},name='mobile_push_token_unique')
    await db.mobile_push_devices.create_index([('user_id',1),('installation_id',1)],unique=True,name='mobile_push_user_installation_unique')
    await db.mobile_push_jobs.create_index('dedupe_key',unique=True,name='mobile_push_job_dedupe')
    await db.mobile_push_jobs.create_index([('state',1),('available_at',1),('created_at',1)],name='mobile_push_worker_queue')
    await db.mobile_push_jobs.create_index([('state',1),('accepted_at',1)],name='mobile_push_receipt_queue')
    await db.staff_notifications.create_index('dedupe_key',unique=True,sparse=True)
    await db.staff_notifications.create_index([('recipient_user_id',1),('read_at',1),('created_at',-1)])
    await db.cms_pages.create_index('slug',unique=True)
    await db.products.create_index('sku',unique=True)
    await db.products.create_index([('product_type',1),('stock_tracking',1)])
    await db.products.create_index([('product_type',1),('variants.stock_tracking',1)])
    await db.vehicle_makes.create_index('slug_key',unique=True,sparse=True)
    await db.vehicle_models.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_models.create_index([('make_id',1),('status',1),('name',1)])
    await db.vehicle_variants.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_variants.create_index('provider_id_keys',unique=True,sparse=True,name='uniq_vehicle_variant_provider_id_key')
    await db.vehicle_variants.create_index([('model_id',1),('status',1),('name',1)])
    await db.vehicle_control_units.create_index('dedupe_key',unique=True,sparse=True)
    await db.vehicle_control_units.create_index([('variant_id',1),('status',1),('unit_type',1)])
    await db.file_service_compatibility.create_index('rule_key',unique=True,sparse=True)
    await db.file_service_compatibility.create_index([('service_id',1),('variant_id',1)])
    await db.vehicle_catalog_history.create_index([('entity_type',1),('entity_id',1),('created_at',-1)])
    await db.vehicle_catalog_imports.create_index('expires_at',expireAfterSeconds=0,name='vehicle_catalog_import_preview_expiry')
    await db.vehicle_catalog_imports.create_index([('created_by',1),('state',1),('created_at',-1)],name='vehicle_catalog_import_owner')
    await db.sessions.create_index('token_hash',unique=True)
    await db.sessions.create_index([('user_id',1),('trusted_device_id',1),('revoked',1)])
    await db.auth_challenges.create_index('token_hash',unique=True)
    await db.trusted_devices.create_index('token_hash',unique=True,partialFilterExpression={'token_hash':{'$type':'string'}})
    await db.trusted_devices.create_index([('user_id',1),('revoked',1),('expires_at',1)])
    await db.mfa_replays.create_index('key',unique=True)
    await db.rate_limits.create_index([('key',1),('bucket',1)],unique=True)
    await db.rate_limits.create_index('expires_at',expireAfterSeconds=0)
    await db.redirects.create_index('old_path',unique=True)
    for name in ('tickets','file_orders','vehicles','entitlements','communications','invoices','file_assets','wallet_entries','conversations'):
        await db[name].create_index([('customer_id',1),('created_at',-1)])
    await db.file_orders.create_index([('customer_id',1),('created_at',-1),('id',-1)])
    await db.file_orders.create_index([('customer_id',1),('updated_at',-1),('id',-1)])
    await db.file_orders.create_index([('assigned_user_id',1),('updated_at',-1),('id',-1)])
    for name in ('payments','payment_allocations','credit_notes','expenses','funding_requests','refund_requests'):
        await db[name].create_index([('customer_id',1),('created_at',-1),('id',-1)])
    await db.payment_allocations.create_index('request_key',unique=True,sparse=True)
    await db.payment_allocations.create_index('payment_link_id',unique=True,sparse=True,name='payment_allocation_payment_link_unique')
    await db.payment_allocations.create_index([('customer_id',1),('payment_id',1),('status',1)])
    await db.payment_allocations.create_index([('customer_id',1),('invoice_id',1),('status',1)])
    await db.communications.create_index([('conversation_id',1),('created_at',-1)])
    await db.conversation_reads.create_index([('conversation_id',1),('user_id',1)],unique=True)
    await db.appointments.create_index([('customer_id',1),('starts_at',1),('status',1)])
    await db.appointments.create_index([('assigned_technician_id',1),('status',1),('starts_at',1)])
    for name in ('tickets','file_orders'):
        await db[name].create_index([('assigned_user_id',1),('status',1)])
    await db.file_order_messages.create_index([('order_id',1),('created_at',1),('id',1)])
    await db.file_order_messages.create_index('request_key',unique=True,partialFilterExpression={'request_key':{'$type':'string'}},name='file_order_message_idempotency')
    await db.audit_events.create_index([('entity_id',1),('created_at',-1),('id',-1)])
    await db.audit_events.create_index([('action',1),('created_at',-1)],name='audit_action_created')
    await db.file_order_messages.create_index('reply_to_id',unique=True,partialFilterExpression={'reply_to_id':{'$type':'string'}})
    await db.file_asset_sequences.create_index([('order_id',1),('role',1),('item_id',1)],unique=True)
    await db.file_assets.create_index([('order_id',1),('created_at',1),('id',1)])
    await db.file_assets.create_index([('retention_review_status',1),('created_at',1)],name='file_asset_retention_review')
    await db.file_assets.create_index([('retention_review_status',1),('created_at',1),('id',1)],name='file_asset_retention_review_cursor')
    for collection in (db.file_assets,db.ticket_attachments):
        await collection.update_many({'retention_policy':{'$exists':False},'is_deleted':{'$ne':True}},{'$set':{'retention_policy':'retain_until_manual_review'}})
        await collection.update_many({'retention_review_status':{'$exists':False},'is_deleted':{'$ne':True}},{'$set':{'retention_review_status':'pending'}})
    await db.ticket_attachments.create_index([('retention_review_status',1),('created_at',1)],name='support_attachment_retention_review')
    await db.ticket_attachments.create_index([('retention_review_status',1),('created_at',1),('id',1)],name='support_attachment_retention_review_cursor')
    await db.customers.create_index([('owner_org_id',1),('status',1)])
    await db.customers.create_index([('created_at',-1),('id',-1)])
    for field in ('email','vat_number','phone_normalized','assigned_technician_id'):
        await db.customers.create_index(field)
    await db.customer_tools.create_index('serial_number')
    await db.customer_relationship_history.create_index([('customer_id',1),('created_at',-1),('id',-1)],name='customer_relationship_history_customer_created_id')
    # Add optimistic concurrency metadata to older relationship rows before
    # exposing the dealer administration workflow.
    await db.dealer_contracts.update_many({'record_version':{'$exists':False}},{'$set':{'record_version':1}})
    await db.dealer_grants.update_many({'record_version':{'$exists':False}},{'$set':{'record_version':1}})
    await db.dealer_contracts.create_index([('dealer_org_id',1),('status',1),('starts_at',1),('ends_at',1)],name='dealer_contract_effective_scope')
    await db.dealer_grants.create_index([('dealer_org_id',1),('active',1),('contract_id',1),('permissions',1),('ends_at',1),('customer_id',1)],name='dealer_grant_effective_scope')
    await db.dealer_grants.create_index([('customer_id',1),('dealer_org_id',1),('created_at',-1),('id',-1)],name='dealer_grant_customer_history')
    await db.customer_notes.create_index([('deleted_at',1),('reminder_at',1)])
    for field in ('serial_number','device_identifier','teamviewer_id'):
        await db.devices.create_index(field)
    await db.invoices.create_index('invoice_no',partialFilterExpression={'invoice_no':{'$type':'string'}})
    await db.invoice_sequences.create_index('series_id',unique=True)
    await db.invoice_sequences.update_one({'series_id':'INV-2026'},{'$setOnInsert':document(
        id='invoice-sequence-INV-2026',series_id='INV-2026',prefix='INV',year=2026,next_sequence=1,number_width=6,
        status='awaiting_approved_vat_rules')},upsert=True)
    await db.payment_links.create_index('request_key',unique=True,sparse=True,name='payment_link_request_idempotency')
    await db.payment_links.create_index([('provider',1),('provider_session_id',1)],unique=True,
        partialFilterExpression={'provider_session_id':{'$type':'string'}},name='payment_link_provider_session_unique')
    await db.payment_links.create_index('active_invoice_id',unique=True,sparse=True,name='payment_link_one_active_per_invoice')
    await db.payment_links.create_index([('invoice_id',1),('created_at',-1),('id',-1)],name='payment_link_invoice_history')
    await db.payments.create_index('payment_link_id',unique=True,sparse=True,name='payment_link_payment_unique')
    await db.financial_exceptions.create_index('provider_ref',sparse=True,name='financial_exception_provider_ref')
    await db.financial_exceptions.create_index('payment_link_id',unique=True,sparse=True,name='financial_exception_payment_link_unique')
    await db.expenses.create_index('request_key',unique=True,sparse=True)
    await db.expenses.create_index([('owner_org_id',1),('created_at',-1),('id',-1)])
    await db.credit_notes.create_index('request_key',unique=True,sparse=True)
    await db.credit_notes.create_index('credit_note_no',unique=True,partialFilterExpression={'credit_note_no':{'$type':'string'}})
    await db.tickets.create_index('ticket_no',partialFilterExpression={'ticket_no':{'$type':'string'}})
    await db.inbound_support_emails.create_index('provider_message_id',unique=True,name='inbound_support_provider_message_unique')
    await db.inbound_support_emails.create_index([('status',1),('created_at',-1),('id',-1)],name='inbound_support_review_queue')
    await db.inbound_support_emails.create_index([('matched_customer_id',1),('created_at',-1),('id',-1)],name='inbound_support_customer_history')
    await db.ticket_messages.create_index('request_key',unique=True,
        partialFilterExpression={'request_key':{'$type':'string'}},name='ticket_message_request_key_unique')
    # Defense in depth beyond request schemas. Relationships remain server-enforced;
    # MongoDB validation is not presented as row-level security.
    validators = {
        'users': {'required':['id','email','password_hash','roles','status'], 'properties':{
            'id':{'bsonType':'string'},'email':{'bsonType':'string'},'password_hash':{'bsonType':'string'},
            'roles':{'bsonType':'array','minItems':1,'maxItems':15,'items':{'bsonType':'string','pattern':'^[a-z][a-z0-9_]{1,49}$'}},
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
        'loyalty_accounts': {'required':['id','customer_id','balance_points','record_version'], 'properties':{
            'customer_id':{'bsonType':'string'},'balance_points':{'bsonType':['int','long'],'minimum':0},
            'record_version':{'bsonType':['int','long'],'minimum':1}}},
        'loyalty_entries': {'required':['id','customer_id','type','points_delta','idempotency_key'], 'properties':{
            'customer_id':{'bsonType':'string'},'type':{'enum':['earn','redeem','expiry','reversal','adjustment_credit','adjustment_debit']},
            'points_delta':{'bsonType':['int','long']},'idempotency_key':{'bsonType':'string'}}},
        'loyalty_programs': {'required':['id','earning','record_version'], 'properties':{
            'id':{'enum':['default']},'earning':{'bsonType':'object'},'tier_policy':{'bsonType':'object'},
            'record_version':{'bsonType':['int','long'],'minimum':1}}},
        'loyalty_rewards': {'required':['id','name_en','reward_type','points_cost','status','record_version'], 'properties':{
            'name_en':{'bsonType':'string','minLength':2,'maxLength':100},
            'reward_type':{'enum':['fixed_reward','points_discount']},
            'points_cost':{'bsonType':['int','long'],'minimum':1},
            'status':{'enum':['draft','archived']},'record_version':{'bsonType':['int','long'],'minimum':1}}},
        'sessions': {'required':['id','user_id','token_hash','csrf','expires_at','revoked'], 'properties':{
            'token_hash':{'bsonType':'string','minLength':64,'maxLength':64},'revoked':{'bsonType':'bool'}}},
        'audit_events': {'required':['id','created_at','action'], 'properties':{'action':{'bsonType':'string'}}},
        'file_assets': {'required':['id','customer_id','order_id','storage_path','sha256','status'], 'properties':{
            'sha256':{'bsonType':'string','minLength':64,'maxLength':64},'status':{'enum':['quarantined','clean','rejected']},
            'category':{'enum':['original','supporting_attachment','diagnostic_report','working_version','return_file']},
            'content_type':{'bsonType':'string'}}},
        'appointments': {'required':['id','customer_id','assigned_technician_id','starts_at','ends_at','timezone','duration_minutes','purpose','status','record_version'], 'properties':{
            'customer_id':{'bsonType':'string'},'assigned_technician_id':{'bsonType':'string'},'starts_at':{'bsonType':'string'},'ends_at':{'bsonType':'string'},
            'timezone':{'bsonType':'string'},'duration_minutes':{'bsonType':['int','long'],'minimum':15,'maximum':480},
            'purpose':{'bsonType':'string','minLength':3,'maxLength':200},'status':{'enum':['scheduled','completed','cancelled']},
            'record_version':{'bsonType':['int','long'],'minimum':1}}},
        'inventory_accounts': {'required':['id','stock_key','location_id','product_id','on_hand','reserved','revision'], 'properties':{
            'stock_key':{'bsonType':'string'},'location_id':{'bsonType':'string'},'product_id':{'bsonType':'string'},'on_hand':{'bsonType':['int','long'],'minimum':0},
            'reserved':{'bsonType':['int','long'],'minimum':0},'revision':{'bsonType':['int','long'],'minimum':1}}},
        'inventory_movements': {'required':['id','stock_key','location_id','product_id','quantity_delta','quantity_before','quantity_after','reason','actor_user_id'], 'properties':{
            'stock_key':{'bsonType':'string'},'location_id':{'bsonType':'string'},'product_id':{'bsonType':'string'},'quantity_delta':{'bsonType':['int','long']},
            'quantity_before':{'bsonType':['int','long'],'minimum':0},'quantity_after':{'bsonType':['int','long'],'minimum':0},
            'reason':{'bsonType':'string','minLength':5,'maxLength':500},'actor_user_id':{'bsonType':'string'}}},
        'inventory_locations': {'required':['id','code','name','status','is_default','revision','created_at','updated_at'], 'properties':{
            'id':{'bsonType':'string'},'code':{'bsonType':'string','pattern':'^[a-z0-9][a-z0-9-]{1,29}$'},
            'name':{'bsonType':'string','minLength':2,'maxLength':120},'status':{'enum':['active','inactive']},
            'is_default':{'bsonType':'bool'},'revision':{'bsonType':['int','long'],'minimum':1},
            'created_at':{'bsonType':'string'},'updated_at':{'bsonType':'string'}}},
        'inventory_transfers': {'required':['id','stock_key','product_id','quantity','source_location_id','destination_location_id','source_before','source_after','destination_before','destination_after','reason','actor_user_id','request_key','request_hash','created_at','updated_at'], 'properties':{
            'id':{'bsonType':'string'},'stock_key':{'bsonType':'string'},'product_id':{'bsonType':'string'},
            'quantity':{'bsonType':['int','long'],'minimum':1},'source_location_id':{'bsonType':'string'},
            'destination_location_id':{'bsonType':'string'},'source_before':{'bsonType':['int','long'],'minimum':0},
            'source_after':{'bsonType':['int','long'],'minimum':0},'destination_before':{'bsonType':['int','long'],'minimum':0},
            'destination_after':{'bsonType':['int','long'],'minimum':0},'reason':{'bsonType':'string','minLength':5,'maxLength':500},
            'actor_user_id':{'bsonType':'string'},'request_key':{'bsonType':'string'},'request_hash':{'bsonType':'string','minLength':64,'maxLength':64},
            'created_at':{'bsonType':'string'},'updated_at':{'bsonType':'string'}}},
        'inventory_receipts': {'required':['id','stock_key','product_id','location_id','quantity','quantity_before','quantity_after','reason','actor_user_id','request_key','request_hash','received_at','created_at','updated_at'], 'properties':{
            'id':{'bsonType':'string'},'stock_key':{'bsonType':'string'},'product_id':{'bsonType':'string'},'location_id':{'bsonType':'string'},
            'quantity':{'bsonType':['int','long'],'minimum':1},'quantity_before':{'bsonType':['int','long'],'minimum':0},
            'quantity_after':{'bsonType':['int','long'],'minimum':1},'reference':{'bsonType':['string','null'],'maxLength':120},
            'reason':{'bsonType':'string','minLength':5,'maxLength':500},'actor_user_id':{'bsonType':'string'},
            'request_key':{'bsonType':'string'},'request_hash':{'bsonType':'string','minLength':64,'maxLength':64},
            'received_at':{'bsonType':'string'},'created_at':{'bsonType':'string'},'updated_at':{'bsonType':'string'}}},
        'sales_order_attributions': {'required':['id','order_id','opportunity_id','owner_user_id','payment_month','status','revision','created_at','updated_at'], 'properties':{
            'id':{'bsonType':'string'},'order_id':{'bsonType':'string'},'opportunity_id':{'bsonType':'string'},
            'owner_user_id':{'bsonType':'string'},'payment_month':{'bsonType':'string','pattern':'^\\d{4}-(0[1-9]|1[0-2])$'},
            'status':{'enum':['active','removed']},'revision':{'bsonType':['int','long'],'minimum':1},
            'created_at':{'bsonType':'string'},'updated_at':{'bsonType':'string'}}},
        'sales_partner_quote_requests': {'required':['id','request_no','partner_profile_id','organization_id','requested_by_user_id','status','items','currency','subtotal_estimate_minor','note','response_note','revision','created_at','updated_at'], 'properties':{
            'id':{'bsonType':'string'},'request_no':{'bsonType':'string','pattern':'^PQR-\\d{4}-[A-F0-9]{8}$'},
            'partner_profile_id':{'bsonType':'string'},'organization_id':{'bsonType':'string'},'requested_by_user_id':{'bsonType':'string'},
            'status':{'enum':['submitted','reviewing','responded','declined','closed']},
            'items':{'bsonType':'array','minItems':1,'maxItems':100,'items':{'bsonType':'object','required':['product_id','title','quantity','unit_price_minor','line_total_minor','currency'],'properties':{
                'product_id':{'bsonType':'string'},'variant_id':{'bsonType':['string','null']},'title':{'bsonType':'string','maxLength':300},
                'sku':{'bsonType':'string','maxLength':100},'variant_name':{'bsonType':'string','maxLength':160},
                'quantity':{'bsonType':['int','long'],'minimum':1,'maximum':10000},'unit_price_minor':{'bsonType':['int','long'],'minimum':0},
                'line_total_minor':{'bsonType':['int','long'],'minimum':0},'currency':{'bsonType':'string','pattern':'^[A-Z]{3}$'}}}},
            'currency':{'bsonType':'string','pattern':'^[A-Z]{3}$'},'subtotal_estimate_minor':{'bsonType':['int','long'],'minimum':0},
            'note':{'bsonType':'string','maxLength':2000},'response_note':{'bsonType':'string','maxLength':2000},
            'revision':{'bsonType':['int','long'],'minimum':1},'created_at':{'bsonType':'string'},'updated_at':{'bsonType':'string'},
            'updated_by':{'bsonType':'string'}}},
        'campaign_sessions': {'required':['id','consented_at','consent_version','created_at','last_seen_at','expires_at','landing_path','last_path','page_view_count','page_paths'], 'properties':{
            'id':{'bsonType':'string','pattern':'^[0-9a-fA-F-]{36}$'},'consented_at':{'bsonType':'string'},
            'consent_version':{'enum':['v1','v2']},'created_at':{'bsonType':'string'},'last_seen_at':{'bsonType':'string'},
            'expires_at':{'bsonType':'date'},'landing_path':{'bsonType':'string','maxLength':300},'last_path':{'bsonType':'string','maxLength':300},
            'page_view_count':{'bsonType':['int','long'],'minimum':1},'page_paths':{'bsonType':'array','maxItems':100,'items':{'bsonType':'string','maxLength':300}},
            'event_counts':{'bsonType':'object','properties':{key:{'bsonType':['int','long'],'minimum':0} for key in ('share_copy','share_email','share_whatsapp','share_facebook','share_linkedin','share_native','add_to_cart','checkout_started')}},
            'utm_source':{'bsonType':'string','maxLength':32},'utm_medium':{'bsonType':'string','maxLength':32},
            'utm_campaign':{'bsonType':'string','maxLength':120},'utm_content':{'bsonType':'string','maxLength':100},
            'partner_id':{'bsonType':'string'}}},
        'campaign_order_attributions': {'required':['id','session_id','order_id','created_at','expires_at'], 'properties':{
            'id':{'bsonType':'string'},'session_id':{'bsonType':'string','pattern':'^[0-9a-fA-F-]{36}$'},
            'order_id':{'bsonType':'string'},'created_at':{'bsonType':'string'},'expires_at':{'bsonType':'date'}}},
    }
    for name, schema in validators.items():
        await db.command({'collMod':name,'validator':{'$jsonSchema':{'bsonType':'object',**schema}},'validationLevel':'strict','validationAction':'error'})
    await db.settings.update_one({'id':'site'},{'$setOnInsert':initial_config()},upsert=True)
    await db.settings.update_one({'id':'site'},{'$set':{
        'labels.en.loyalty':'Loyalty points','labels.el.loyalty':'Πόντοι επιβράβευσης',
        'labels.en.vehicle_database':'Vehicle database','labels.el.vehicle_database':'Βάση οχημάτων',
        'labels.en.request_file_service':'Request file service','labels.el.request_file_service':'Αίτημα υπηρεσίας αρχείων',
        'labels.en.new_service':'Add catalogue service','labels.el.new_service':'Προσθήκη υπηρεσίας στον κατάλογο',
        'labels.en.events':'Events','labels.el.events':'Εκδηλώσεις',
        'labels.en.partner_centres':'Partner centres','labels.el.partner_centres':'Κέντρα συνεργατών'}})
    from tuning_catalog import init_catalog
    await init_catalog()
    from profile_migration import migrate_profile
    await migrate_profile()
    from ai_migration import migrate_ai
    await migrate_ai()
    await db.organizations.update_one({'id':'rteq'},{'$setOnInsert':document(id='rteq',name='RTEQ Solutions',type='rteq')},upsert=True)
    from site_v2 import migrate_site
    await migrate_site()
    from site_v2 import migrate_static_pages
    await migrate_static_pages()
    from site_v2 import migrate_module_pages
    await migrate_module_pages()
    from editorial import COLLECTIONS
    for name in COLLECTIONS.values():
        await db[name].create_index('publication.slug',unique=True,partialFilterExpression={'publication.slug':{'$type':'string'}})
    await db.events.create_index('slug',unique=True,sparse=True,name='event_slug_unique')
    await db.partner_locations.create_index('slug',unique=True,name='partner_location_slug_unique')
    from blog_foundation import initialize_blog
    await initialize_blog()
    for name in ('site_drafts','media_assets','payment_settings','checkout_orders','remote_authorizations','refund_requests'):
        await ensure_unique_sparse_id_index(db[name])
    await db.payment_events.create_index([('provider',1),('event_id',1)],unique=True)
    await db.payment_events.create_index([('provider',1),('status',1),('next_attempt_at',1),('created_at',1)],name='payment_event_worker_queue')
    await db.report_exports.create_index([('user_id',1),('created_at',-1),('id',-1)],name='report_exports_by_user')
    await db.report_exports.create_index([('status',1),('created_at',1)],name='report_exports_worker_queue')
    await db.report_exports.create_index('expires_at',expireAfterSeconds=0,name='report_exports_expiry')
    await db.campaign_sessions.create_index([('created_at',-1),('expires_at',1)],name='campaign_sessions_by_age')
    await db.campaign_sessions.create_index([('utm_campaign',1),('created_at',-1)],name='campaign_sessions_by_campaign')
    await db.campaign_sessions.create_index([('partner_id',1),('created_at',-1),('expires_at',1)],name='campaign_sessions_by_partner')
    await db.campaign_sessions.create_index('expires_at',expireAfterSeconds=0,name='campaign_sessions_expiry')
    await db.campaign_order_attributions.create_index('order_id',unique=True,name='campaign_order_attributions_by_order')
    await db.campaign_order_attributions.create_index([('session_id',1),('expires_at',1)],name='campaign_order_attributions_by_session')
    await db.campaign_order_attributions.create_index('expires_at',expireAfterSeconds=0,name='campaign_order_attributions_expiry')
    await db.checkout_orders.create_index([('customer_id',1),('idempotency_key',1)],unique=True)
    await db.checkout_orders.create_index([('created_at',-1),('id',-1)])
    await db.checkout_orders.create_index([('payment_status',1),('created_at',-1),('id',-1)])
    await db.checkout_orders.create_index([('fulfilment_status',1),('created_at',-1),('id',-1)])
    await db.checkout_orders.create_index([('dealer_org_id',1),('created_at',-1),('id',-1)])
    await db.checkout_orders.create_index([('assigned_user_id',1),('created_at',-1),('id',-1)])
    await db.checkout_orders.create_index([('customer_id',1),('verified_source',1),('payment_status',1),('verified_at',-1)])
    await db.checkout_orders.create_index([('verified_source',1),('verified_at',1),('payment_status',1)])
    await db.checkout_orders.create_index([('verified_source',1),('payment_status',1),('created_at',1)])
    await db.checkout_orders.create_index([('promotion_id',1),('verified_source',1),('payment_status',1),('created_at',-1)],name='checkout_orders_promotion_performance')
    await db.sales_order_attributions.create_index('order_id',unique=True)
    await db.sales_order_attributions.create_index([('owner_user_id',1),('status',1),('payment_month',1)])
    await db.checkout_orders.create_index([('items.product_id',1),('created_at',-1),('id',-1)])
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
    await db.inventory_movements.create_index('request_key',unique=True,sparse=True)
    await db.inventory_movements.create_index([('stock_key',1),('created_at',-1)])
    await db.inventory_movements.create_index([('product_id',1),('variant_id',1),('created_at',-1)])
    await db.inventory_receipts.create_index('request_key',unique=True,sparse=True,name='inventory_receipts_idempotency')
    await db.inventory_receipts.create_index([('location_id',1),('received_at',-1),('id',-1)],name='inventory_receipts_by_location')
    await db.newsletter_subscriptions.create_index('email',unique=True)
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'remote_sessions'}},{'$push':{'admin_nav':{'$each':[{'id':'remote_sessions','label_key':'remote_sessions','path':'/workspace/remote','icon':'monitor','visible':True,'permission':'remote.manage'}],'$position':3}}})
    await db.settings.update_one({'id':'site','portal_nav.id':{'$ne':'remote_sessions'}},{'$push':{'portal_nav':{'$each':[{'id':'remote_sessions','label_key':'remote_sessions','path':'/portal/remote','icon':'monitor','visible':True,'permission':None},{'id':'devices','label_key':'devices','path':'/portal/devices','icon':'monitor','visible':True,'permission':None}],'$position':4}}})
    await db.settings.update_one({'id':'site','portal_nav.id':{'$ne':'shop_orders'}},{'$push':{'portal_nav':{'id':'shop_orders','label_key':'orders','path':'/portal/shop/orders','icon':'shopping','visible':True,'permission':None}}})
    await db.settings.update_one({'id':'site'},{'$pull':{'admin_nav':{'id':{'$in':['pos','dealer_access','reports','sales_quotes','sales_orders']}}}})
    await db.site_drafts.update_many({'data.admin_nav':{'$type':'array'}},{'$pull':{'data.admin_nav':{'id':{'$in':['pos','dealer_access','reports','sales_quotes','sales_orders']}}}})
    await db.settings.update_one({'id':'site'},{'$pull':{'admin_nav':{'id':'tuning_services'}}})
    await db.settings.update_one({'id':'site','admin_nav.id':'files'},{'$set':{'admin_nav.$.permission':None,'admin_nav.$.permissions':['file.read','tuning.orders.read']}})
    await db.settings.update_one({'id':'site'},{'$set':{
        'labels.en.pos':'Point of Sale','labels.el.pos':'Ταμείο',
        'labels.en.sales_access':'Sales access','labels.el.sales_access':'Πρόσβαση πωλήσεων',
        'labels.en.sales_manager':'Sales Manager','labels.el.sales_manager':'Υπεύθυνος Πωλήσεων',
        'labels.en.sales_rep':'Sales Representative','labels.el.sales_rep':'Εκπρόσωπος Πωλήσεων',
        'labels.en.none':'None','labels.el.none':'Καμία',
        'labels.en.module_access':'Module access','labels.el.module_access':'Πρόσβαση στις ενότητες',
        'labels.en.tuning_pricing_access':'Allow pricing management','labels.el.tuning_pricing_access':'Να επιτρέπεται η διαχείριση τιμών',
        'labels.en.no_tuning_role':'No Tuning File Services role','labels.el.no_tuning_role':'Χωρίς ρόλο στις υπηρεσίες αρχείων βελτίωσης',
        'labels.en.tuning_manager':'Tuning Manager','labels.el.tuning_manager':'Υπεύθυνος υπηρεσιών βελτίωσης',
        'labels.en.customer_support':'Customer Support','labels.el.customer_support':'Υποστήριξη πελατών',
        'labels.en.catalogue_manager':'Catalogue Manager','labels.el.catalogue_manager':'Υπεύθυνος καταλόγου',
        'labels.en.finance_manager':'Finance Manager','labels.el.finance_manager':'Υπεύθυνος οικονομικών',
        'labels.en.auditor_read_only':'Auditor / Read-only','labels.el.auditor_read_only':'Ελεγκτής / Μόνο για ανάγνωση',
        'labels.en.module_access':'Module access','labels.el.module_access':'Πρόσβαση στις ενότητες',
        'labels.en.tuning_services':'File Services','labels.el.tuning_services':'Υπηρεσίες αρχείων',
        'labels.en.tuning_orders_subtitle':'Vehicle fitment, technician work and quality review.','labels.el.tuning_orders_subtitle':'Συμβατότητα οχημάτων, εργασία τεχνικών και ποιοτικός έλεγχος.',
        'labels.en.tuning_support_privacy_note':'Support view hides vehicle details, technical notes, file records and wallet amounts.','labels.el.tuning_support_privacy_note':'Η προβολή υποστήριξης αποκρύπτει στοιχεία οχήματος, τεχνικές σημειώσεις, αρχεία και ποσά πορτοφολιού.',
        'labels.en.all_orders':'All orders','labels.el.all_orders':'Όλες οι παραγγελίες',
        'labels.en.assigned_technician':'Assigned technician','labels.el.assigned_technician':'Ανατεθειμένος τεχνικός',
        'labels.en.unassigned':'Unassigned','labels.el.unassigned':'Χωρίς ανάθεση',
        'labels.en.assign':'Assign','labels.el.assign':'Ανάθεση','labels.en.reassign':'Reassign','labels.el.reassign':'Επανανάθεση',
        'labels.en.assign_technician':'Assign technician','labels.el.assign_technician':'Ανάθεση τεχνικού',
        'labels.en.technician':'Technician','labels.el.technician':'Τεχνικός',
        'labels.en.assignment_reason':'Assignment reason','labels.el.assignment_reason':'Αιτία ανάθεσης',
        'labels.en.vehicle_fitment_pending':'Vehicle fitment pending review','labels.el.vehicle_fitment_pending':'Η συμβατότητα οχήματος εκκρεμεί',
        'labels.en.control_unit':'Control unit','labels.el.control_unit':'Μονάδα ελέγχου',
        'labels.en.not_provided':'Not provided','labels.el.not_provided':'Δεν έχει δοθεί',
        'labels.en.submit_for_quality_review':'Submit for quality review','labels.el.submit_for_quality_review':'Υποβολή για ποιοτικό έλεγχο',
        'labels.en.approve_delivery':'Approve delivery','labels.el.approve_delivery':'Έγκριση παράδοσης',
        'labels.en.quality_review_pending':'Waiting for an independent quality review.','labels.el.quality_review_pending':'Αναμονή ανεξάρτητου ποιοτικού ελέγχου.',
        'labels.en.upload_as':'Upload as','labels.el.upload_as':'Μεταφόρτωση ως',
        'labels.en.technician_output':'Technician output','labels.el.technician_output':'Αρχείο τεχνικού',
        'labels.en.customer_input':'Customer input','labels.el.customer_input':'Αρχείο πελάτη',
        'labels.en.upload_file':'Upload file','labels.el.upload_file':'Μεταφόρτωση αρχείου',
        'labels.en.download_file':'Download file','labels.el.download_file':'Λήψη αρχείου',
        'labels.en.clean_output_file':'Scanned output file','labels.el.clean_output_file':'Ελεγμένο αρχείο αποτελέσματος',
        'labels.en.review_reason':'Review notes','labels.el.review_reason':'Σημειώσεις ελέγχου',
        'labels.en.status.quality_review':'Quality review','labels.el.status.quality_review':'Ποιοτικός έλεγχος',
        'labels.en.status.revision_requested':'Revision requested','labels.el.status.revision_requested':'Ζητήθηκε αναθεώρηση',
        'labels.en.status.fulfilled':'Completed','labels.el.status.fulfilled':'Ολοκληρώθηκε',
        'labels.en.status.cancelled':'Cancelled','labels.el.status.cancelled':'Ακυρώθηκε',
        'labels.en.payments':'Payments','labels.el.payments':'Πληρωμές',
        'labels.en.allocations':'Payment allocations','labels.el.allocations':'Κατανομές πληρωμών',
        'labels.en.credit_notes':'Credit notes','labels.el.credit_notes':'Πιστωτικά σημειώματα',
        'labels.en.invoice':'Invoice','labels.el.invoice':'Τιμολόγιο',
        'labels.en.new_credit_note_draft':'New credit note draft','labels.el.new_credit_note_draft':'Νέο προσχέδιο πιστωτικού',
        'labels.en.edit_credit_note_draft':'Edit credit note draft','labels.el.edit_credit_note_draft':'Επεξεργασία προσχεδίου πιστωτικού',
        'labels.en.void_credit_note_draft':'Void credit note draft','labels.el.void_credit_note_draft':'Ακύρωση προσχεδίου πιστωτικού',
        'labels.en.confirm_void_credit_note':'Void draft','labels.el.confirm_void_credit_note':'Ακύρωση προσχεδίου',
        'labels.en.credit_note_draft_notice':'Credit note drafts do not issue a legal credit note or post a balance.','labels.el.credit_note_draft_notice':'Τα προσχέδια πιστωτικών δεν εκδίδουν νόμιμο πιστωτικό ούτε καταχωρίζουν υπόλοιπο.',
        'labels.en.expenses':'Expenses','labels.el.expenses':'Έξοδα',
        'labels.en.funding_requests':'Token funding requests','labels.el.funding_requests':'Αιτήματα φόρτισης μονάδων',
        'labels.en.refund_requests':'Refund requests','labels.el.refund_requests':'Αιτήματα επιστροφής',
        'labels.en.orders':'Shop orders','labels.el.orders':'Παραγγελίες καταστήματος',
        'labels.en.overdue_invoices':'Overdue invoices','labels.el.overdue_invoices':'Ληξιπρόθεσμα τιμολόγια',
        'labels.en.payments_to_verify':'Payments to verify','labels.el.payments_to_verify':'Πληρωμές προς επαλήθευση',
        'labels.en.credit_notes_to_review':'Credit notes to review','labels.el.credit_notes_to_review':'Πιστωτικά προς έλεγχο',
        'labels.en.funding_to_review':'Funding requests to review','labels.el.funding_to_review':'Αιτήματα φόρτισης προς έλεγχο',
        'labels.en.refunds_to_review':'Refunds to review','labels.el.refunds_to_review':'Επιστροφές προς έλεγχο',
        'labels.en.invoiced_minor':'Invoiced','labels.el.invoiced_minor':'Τιμολογημένο',
        'labels.en.paid_minor':'Allocated payments','labels.el.paid_minor':'Κατανεμημένες πληρωμές',
        'labels.en.outstanding_minor':'Outstanding','labels.el.outstanding_minor':'Υπόλοιπο',
        'labels.en.overdue_minor':'Overdue','labels.el.overdue_minor':'Ληξιπρόθεσμο',
        'labels.en.aging_current':'Current / not due','labels.el.aging_current':'Τρέχον / μη ληξιπρόθεσμο',
        'labels.en.aging_1_30':'1–30 days overdue','labels.el.aging_1_30':'1–30 ημέρες καθυστέρηση',
        'labels.en.aging_31_60':'31–60 days overdue','labels.el.aging_31_60':'31–60 ημέρες καθυστέρηση',
        'labels.en.aging_61_90':'61–90 days overdue','labels.el.aging_61_90':'61–90 ημέρες καθυστέρηση',
        'labels.en.aging_90_plus':'Over 90 days overdue','labels.el.aging_90_plus':'Πάνω από 90 ημέρες καθυστέρηση',
        'labels.en.start_date':'Start date','labels.el.start_date':'Ημερομηνία έναρξης',
        'labels.en.end_date':'End date','labels.el.end_date':'Ημερομηνία λήξης',
        'labels.en.new_expense_draft':'New expense draft','labels.el.new_expense_draft':'Νέο προσχέδιο εξόδου',
        'labels.en.edit_expense_draft':'Edit expense draft','labels.el.edit_expense_draft':'Επεξεργασία προσχεδίου εξόδου',
        'labels.en.void_expense_draft':'Void expense draft','labels.el.void_expense_draft':'Ακύρωση προσχεδίου εξόδου',
        'labels.en.confirm_void_expense':'Void draft','labels.el.confirm_void_expense':'Ακύρωση προσχεδίου',
        'labels.en.edit':'Edit','labels.el.edit':'Επεξεργασία',
        'labels.en.reason':'Reason','labels.el.reason':'Αιτιολογία',
        'labels.en.status.void':'Void','labels.el.status.void':'Ακυρωμένο',
        'labels.en.new_invoice_draft':'New invoice draft','labels.el.new_invoice_draft':'Νέο προσχέδιο τιμολογίου',
        'labels.en.edit_invoice_draft':'Edit invoice draft','labels.el.edit_invoice_draft':'Επεξεργασία προσχεδίου τιμολογίου',
        'labels.en.void_invoice_draft':'Void invoice draft','labels.el.void_invoice_draft':'Ακύρωση προσχεδίου τιμολογίου',
        'labels.en.confirm_void_invoice':'Void draft','labels.el.confirm_void_invoice':'Ακύρωση προσχεδίου',
        'labels.en.invoice_draft_notice':'This is an internal draft only. Tax is uncalculated and no invoice number, payment or ledger entry is issued.','labels.el.invoice_draft_notice':'Αυτό είναι μόνο εσωτερικό προσχέδιο. Ο φόρος δεν έχει υπολογιστεί και δεν εκδίδεται αριθμός τιμολογίου, πληρωμή ή λογιστική εγγραφή.',
        'labels.en.due_date':'Due date','labels.el.due_date':'Ημερομηνία λήξης',
        'labels.en.quantity':'Quantity','labels.el.quantity':'Ποσότητα',
        'labels.en.unit_price':'Unit price','labels.el.unit_price':'Τιμή μονάδας',
        'labels.en.discount':'Discount','labels.el.discount':'Έκπτωση',
        'labels.en.add_invoice_line':'Add invoice line','labels.el.add_invoice_line':'Προσθήκη γραμμής τιμολογίου',
        'labels.en.remove_invoice_line':'Remove line','labels.el.remove_invoice_line':'Αφαίρεση γραμμής',
        'labels.en.vendor_name':'Supplier','labels.el.vendor_name':'Προμηθευτής',
        'labels.en.expense_category':'Category','labels.el.expense_category':'Κατηγορία',
        'labels.en.expense_description':'Description','labels.el.expense_description':'Περιγραφή',
        'labels.en.expense_date':'Expense date','labels.el.expense_date':'Ημερομηνία εξόδου',
        'labels.en.unverified_amount':'Entered amount · tax treatment unverified','labels.el.unverified_amount':'Καταχωρισμένο ποσό · φορολογική μεταχείριση μη επαληθευμένη',
        'labels.en.expense_drafts_to_review':'Expenses to review','labels.el.expense_drafts_to_review':'Έξοδα προς έλεγχο',
        'labels.en.expense_drafts':'Expense drafts','labels.el.expense_drafts':'Προσχέδια εξόδων',
        'labels.en.submit_for_review':'Submit for review','labels.el.submit_for_review':'Υποβολή για έλεγχο',
        'labels.en.review_expense':'Review expense','labels.el.review_expense':'Έλεγχος εξόδου',
        'labels.en.expense_approval_notice':'Approval records Finance review only. It does not verify VAT or post the expense.','labels.el.expense_approval_notice':'Η έγκριση καταγράφει μόνο τον έλεγχο του οικονομικού τμήματος. Δεν επαληθεύει ΦΠΑ ούτε καταχωρίζει το έξοδο.',
        'labels.en.expenses_approved_unposted':'Finance-reviewed expenses (not posted)','labels.el.expenses_approved_unposted':'Έξοδα που ελέγχθηκαν από τα οικονομικά (χωρίς καταχώριση)',
        'labels.en.next_invoice_number':'Next invoice number','labels.el.next_invoice_number':'Επόμενος αριθμός τιμολογίου',
        'labels.en.invoice_numbering_gate':'The new series starts here. No legal number is assigned until the approved Cyprus VAT rules and invoice fields are configured.','labels.el.invoice_numbering_gate':'Η νέα σειρά ξεκινά εδώ. Δεν εκδίδεται νόμιμος αριθμός πριν οριστούν οι εγκεκριμένοι κανόνες ΦΠΑ Κύπρου και τα πεδία τιμολογίου.',
        'labels.en.status.pending_approval':'Pending review','labels.el.status.pending_approval':'Σε αναμονή ελέγχου',
        'labels.en.status.approved':'Approved','labels.el.status.approved':'Εγκρίθηκε',
        'labels.en.status.rejected':'Rejected','labels.el.status.rejected':'Απορρίφθηκε',
        'labels.en.review':'Review','labels.el.review':'Έλεγχος',
        'labels.en.review_note':'Review note','labels.el.review_note':'Σημείωση ελέγχου',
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
    from event_archive_migration import import_event_archive
    await import_event_archive()
    from training_archive_migration import import_training_drafts
    await import_training_drafts()
