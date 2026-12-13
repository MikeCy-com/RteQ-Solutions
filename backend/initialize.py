from core import db,document,PERMISSIONS
from content_data import initial_config
from id_index_migration import ensure_document_id_index
from collection_validation import ensure_collection_validators
from audit_index_policy import restricted_database_mode,validate_audit_indexes

# V3 entity names retained, translated to MongoDB collections; no client database access.
DOMAIN_COLLECTIONS='dashboard_visits customer_registration_requests customer_portal_invites organizations users roles permissions user_roles role_permissions user_permission_overrides role_capability_policies customers customer_contacts customer_consents customer_status_history customer_relationship_history customer_notes customer_documents customer_migration_review dealer_contracts dealer_grants update_licenses subscriptions vehicles vehicle_makes vehicle_models vehicle_variants vehicle_control_units file_service_compatibility vehicle_catalog_history vehicle_catalog_imports products brands product_categories product_collections product_specifications license_definitions price_rules dealer_price_tiers shop_presentations shop_presentation_history shop_settings shop_promotions shop_promotion_claims product_revisions shop_migration_snapshots shop_return_requests shop_shipments customer_tools devices tool_devices entitlements entitlement_events tickets ticket_messages ticket_attachments inbound_support_emails support_routing_policies support_sla_policies remote_sessions remote_session_events service_categories file_services file_read_methods winols_search_jobs winols_agent_status service_fields file_orders file_order_messages file_order_items file_assets file_asset_sequences file_scan_jobs wallets wallet_entries loyalty_accounts loyalty_entries loyalty_programs loyalty_rewards invoices invoice_lines invoice_sequences payments payment_allocations credit_notes expenses refund_requests financial_exceptions payment_links conversations communications conversation_reads appointments notifications staff_notifications notification_deliveries mobile_push_devices mobile_push_jobs cron_runs cms_pages training blog_posts blog_categories seo_metadata redirects campaigns campaign_recipients marketing_consents campaign_sessions campaign_order_attributions audit_events trusted_devices security_events sessions auth_challenges outbox_events account_email_outbox funding_requests knowledge_articles ai_settings ai_provider_configs ai_runs ai_messages ai_conversations ai_knowledge_chunks ai_context_versions contact_enquiries vies_checks report_exports sales_opportunities sales_activities sales_tasks sales_quotes sales_quote_versions sales_orders sales_stage_settings sales_targets sales_order_attributions sales_social_posts partner_profiles sales_partner_quote_requests pos_terminals pos_shifts pos_cash_movements pos_carts pos_transactions pos_receipts pos_returns provider_settlement_evidence provider_payouts inventory_accounts inventory_movements inventory_locations inventory_transfers inventory_receipts shop_supplier_products shop_purchase_orders shop_supplier_invoices shop_supplier_payment_evidence events event_registrations event_seats event_automation_configs event_automation_jobs delivery_provider_settings crm_contacts crm_activities crm_appointment_requests partner_locations website_chats website_chat_messages website_chat_reads website_key_quotes website_chat_settings staff_event_notifications'.split()

async def initialize():
    restricted=restricted_database_mode()
    if restricted:
        status=await db.command('connectionStatus')
        roles=status.get('authInfo',{}).get('authenticatedUserRoles',[])
        if roles!=[{'role':'rteq_runtime_restricted','db':db.name}]:
            raise RuntimeError('Restricted database mode requires the exclusive reviewed runtime role.')
        validate_audit_indexes(await db.audit_events.index_information())
    existing=await db.list_collection_names()
    for name in DOMAIN_COLLECTIONS:
        if restricted and name=='audit_events':continue
        if name not in existing:await db.create_collection(name)
        await ensure_document_id_index(db[name])
    for name in ('operational_error_buckets','operational_alerts'):
        if name not in existing:await db.create_collection(name)
        await ensure_document_id_index(db[name])
    await db.winols_search_jobs.create_index('request_key',unique=True,name='winols_search_request_unique')
    await db.winols_search_jobs.create_index([('status',1),('created_at',1)],name='winols_search_queue')
    await db.winols_search_jobs.create_index([('order_id',1),('created_at',-1)],name='winols_search_by_order')
    await db.winols_search_jobs.create_index([('order_id',1),('status',1),('action_status',1),
        ('completed_at',-1)],name='winols_action_by_order')
    await db.winols_search_jobs.create_index([('match_verified',1),('order_id',1)],
        name='winols_verified_history')
    await db.file_read_methods.create_index('code',unique=True,name='file_read_method_code_unique')
    # Starter choices are ordinary persisted catalogue rows; subsequent staff edits,
    # deactivations and labels are never overwritten by initialization.
    for order,(code,name) in enumerate((
        ('alientech','Alientech'),('flex','FLEX'),('autotuner','AutoTuner'),
        ('pcmflash','PCM Flash'),('topdon','TOPDON'),('other-tool','Other tool')
    )):
        await db.file_read_methods.update_one({'code':code},
            {'$setOnInsert':document(code=code,name={'en':name,'el':name},
                sort_order=order*10,status='active',created_by='system')},upsert=True)
    await db.crm_contacts.create_index('email_key',unique=True,name='crm_contact_email_unique')
    await db.crm_contacts.create_index([('updated_at',-1)],name='crm_contact_recent')
    await db.crm_activities.create_index([('contact_id',1),('created_at',-1)],name='crm_contact_activity')
    await db.crm_activities.create_index([('source',1),('source_id',1)],unique=True,partialFilterExpression={'source_id':{'$type':'string'}},name='crm_activity_source_unique')
    await db.crm_appointment_requests.create_index([('contact_id',1),('created_at',-1)],name='crm_appointment_contact')
    await db.crm_appointment_requests.create_index([('status',1),('requested_at',1)],name='crm_appointment_status_requested')
    await db.crm_contacts.create_index('marketing_optin.token_hash',unique=True,
        partialFilterExpression={'marketing_optin.token_hash':{'$type':'string'}},
        name='crm_marketing_optin_token_unique')
    await db.crm_contacts.create_index('marketing_unsubscribe_token_hash',unique=True,
        partialFilterExpression={'marketing_unsubscribe_token_hash':{'$type':'string'}},
        name='crm_marketing_unsubscribe_token_unique')
    await db.event_registrations.create_index([('event_id',1),('email_key',1)],unique=True,name='event_email_unique')
    await db.event_registrations.create_index([('event_id',1),('session_id',1)],name='event_registration_session')
    await db.event_registrations.create_index(
        [('schedule_offer.delivery_status',1),('schedule_acceptance_status',1),
         ('schedule_offer.approved_at',1)],name='event_schedule_offer_recovery')
    await db.event_automation_configs.create_index('event_id',unique=True,name='event_automation_event_unique')
    await db.event_automation_jobs.create_index('delivery_key',unique=True,name='event_automation_delivery_unique')
    await db.event_automation_jobs.create_index([('status',1),('due_at',1)],name='event_automation_due')
    await db.website_chats.create_index('token_hash',unique=True,name='website_chat_token_hash_unique')
    await db.website_chats.create_index([('updated_at',-1),('id',-1)],name='website_chat_updated')
    await db.website_chats.create_index([('recipient_roles',1),('status',1),('updated_at',-1)],name='website_chat_role_queue')
    await db.website_chat_messages.create_index([('chat_id',1),('created_at',1),('id',1)],name='website_chat_message_history')
    await db.website_chat_reads.create_index([('chat_id',1),('user_id',1)],unique=True,name='website_chat_read_unique')
    await db.website_key_quotes.create_index('chat_id',unique=True,name='website_key_quote_one_per_chat')
    await db.staff_event_notifications.create_index([('recipient_user_ids',1),('created_at',-1)],name='staff_event_recipient_feed')
    await db.staff_event_notifications.create_index('source_event_id',unique=True,sparse=True,name='staff_event_source_idempotency')
    await db.outbox_events.create_index([('consumers.staff.status',1),('consumers.staff.retry_at',1),('created_at',1)],name='staff_notification_outbox_due')
    await db.staff_event_notifications.create_index([('kind',1),('entity_id',1),('created_at',-1)],name='staff_event_by_resource')
    await db.support_routing_policies.create_index('rule_key',unique=True,sparse=True,name='support_routing_rule_unique')
    await db.support_routing_policies.create_index([('category',1),('enabled',1)],name='support_routing_category_enabled')
    await db.customer_registration_requests.create_index('email',unique=True,partialFilterExpression={'status':{'$in':['pending','invited']}},name='open_registration_email_unique')
    await db.customer_registration_requests.create_index([('status',1),('created_at',-1)],name='registration_review_queue')
    await db.customer_registration_requests.create_index('purge_at',expireAfterSeconds=0,name='registration_request_retention')
    await db.customer_portal_invites.create_index('token_hash',unique=True,
        partialFilterExpression={'token_hash':{'$type':'string'}},name='invite_single_token')
    await db.customer_portal_invites.create_index([('customer_id',1),('contact_id',1)],
        unique=True,partialFilterExpression={'status':'pending'},name='invite_single_pending_contact')
    await db.customer_portal_invites.create_index([('customer_id',1),('created_at',-1)])
    await db.customer_portal_invites.create_index([('status',1),('expires_at',1)],
        name='invite_pending_expiry')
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
    await db.product_specifications.create_index('code',unique=True,name='shop_spec_code_unique')
    await db.product_categories.create_index([('parent_id',1),('order',1)],name='shop_category_parent_order')
    await db.products.create_index([('product_type',1),('stock_tracking',1)])
    await db.products.create_index([('product_type',1),('variants.stock_tracking',1)])
    from feature_storage import prepare_optional_storage
    await prepare_optional_storage(db, restricted)
    for name in ('tickets','file_orders'):
        await db[name].create_index([('customer_id',1),('vehicle_id',1),('created_at',-1)])
    for name in ('vehicle_models','vehicle_makes','vehicle_variants'):
        await db[name].create_index([('name',1),('id',1)])
    await db.vehicle_models.create_index([('make_id',1),('vehicle_types',1),('status',1),('name',1)])
    await db.ai_runs.create_index([('created_at',-1),('status',1)])
    await db.website_chat_messages.create_index([('role',1),('created_at',-1),('mode',1)])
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
    await db.customer_documents.create_index([('status',1),('created_at',1)],name='customer_document_scan_recovery')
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
    if not restricted:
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
    for field in ('email','vat_number','phone_normalized','secondary_phone_normalized','assigned_technician_id'):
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
    await db.tickets.create_index([('customer_id',1),('tool_id',1),('status',1),('created_at',-1),('id',-1)],
        name='support_device_requests')
    await db.tickets.create_index('ticket_no',partialFilterExpression={'ticket_no':{'$type':'string'}})
    await db.inbound_support_emails.create_index('provider_message_id',unique=True,name='inbound_support_provider_message_unique')
    await db.inbound_support_emails.create_index([('status',1),('created_at',-1),('id',-1)],name='inbound_support_review_queue')
    await db.inbound_support_emails.create_index([('matched_customer_id',1),('created_at',-1),('id',-1)],name='inbound_support_customer_history')
    await db.ticket_messages.create_index([('customer_id',1),('created_at',-1),('id',-1)],name='ticket_messages_customer_history')
    await db.ticket_messages.create_index('request_key',unique=True,
        partialFilterExpression={'request_key':{'$type':'string'}},name='ticket_message_request_key_unique')
    # Defense in depth beyond request schemas. Relationships remain server-enforced;
    # MongoDB validation is not presented as row-level security.
    await ensure_collection_validators(db)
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
    await db.events.create_index('reconciliation_pending.revision',sparse=True,name='event_reconciliation_pending')
    await db.partner_locations.create_index('slug',unique=True,name='partner_location_slug_unique')
    from blog_foundation import initialize_blog
    await initialize_blog()
    for name in ('site_drafts','media_assets','payment_settings','checkout_orders','remote_authorizations','refund_requests'):
        await ensure_document_id_index(db[name])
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
    if not restricted:
        await db.audit_events.create_index([('action',1),('entity_id',1)],unique=True,partialFilterExpression={'action':'pos.cash_movement_recorded'})
    await db.pos_carts.create_index('idempotency_key',unique=True)
    await db.pos_carts.create_index([('cashier_user_id',1),('status',1),('updated_at',-1)])
    await db.pos_transactions.create_index([('terminal_id',1),('created_at',-1)])
    await db.pos_transactions.create_index('cart_id',unique=True,partialFilterExpression={'cart_id':{'$type':'string'}})
    await db.pos_transactions.create_index('provider_payment_id',unique=True,partialFilterExpression={'provider_payment_id':{'$type':'string'}})
    await db.pos_transactions.create_index('terminal_id',unique=True,partialFilterExpression={'status':'pending_provider_payment'})
    await db.pos_receipts.create_index('receipt_no',unique=True,partialFilterExpression={'receipt_no':{'$type':'string'}})
    await db.pos_receipts.create_index([('transaction_id',1)],unique=True,sparse=True)
    await db.provider_payouts.create_index([('provider',1),('provider_payout_id',1)],unique=True)
    await db.provider_payouts.create_index('bank_transaction_key',unique=True,partialFilterExpression={'bank_transaction_key':{'$type':'string'}})
    await db.provider_payouts.create_index([('provider',1),('components.id',1)],unique=True,partialFilterExpression={'components.id':{'$type':'string'}})
    await db.provider_settlement_evidence.create_index([('channel',1),('source_id',1)],unique=True)
    await db.pos_returns.create_index('request_key',unique=True)
    await db.pos_returns.create_index([('provider',1),('provider_refund_id',1)],unique=True,partialFilterExpression={'provider_refund_id':{'$type':'string'}})
    await db.pos_returns.create_index([('receipt_id',1),('status',1)])
    await db.pos_returns.create_index([('shift_id',1),('created_at',-1)])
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
    label_updates = {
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
    }
    label_patches = {}
    for path, value in label_updates.items():
        _, language, key = path.split('.', 2)
        label_patches.setdefault(language, {})[key] = value
    await db.settings.update_one({'id': 'site'}, [{'$set': {
        f'labels.{language}': {'$mergeObjects': [
            {'$ifNull': [f'$labels.{language}', {}]}, {'$literal': patch}
        ]}
        for language, patch in label_patches.items()
    }}])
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
    # Seed the manager-supplied file-service list once. Every row is deliberately
    # inactive and awaits an MFA-verified administrator approval. Repeated names
    # at different credit prices are preserved as separate catalogue entries.
    if not await db.schema_versions.find_one({'id':'file-service-starter-catalog-20261213'}):
        starter_file_services = [
        {'id':'seeded-file-service-001','name':{'en':"DPF Disable",'el':"DPF Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':1},
        {'id':'seeded-file-service-002','name':{'en':"EGR Disable",'el':"EGR Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':2},
        {'id':'seeded-file-service-003','name':{'en':"AdBlue/SCR/NOx Disable",'el':"AdBlue/SCR/NOx Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':3},
        {'id':'seeded-file-service-004','name':{'en':"Intake Manifold Swirl Flaps Disable",'el':"Intake Manifold Swirl Flaps Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'engine','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':4},
        {'id':'seeded-file-service-005','name':{'en':"Cat/Lambda/NOx",'el':"Cat/Lambda/NOx"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':5},
        {'id':'seeded-file-service-006','name':{'en':"Speed Limiter/VMAX Disable",'el':"Speed Limiter/VMAX Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':6},
        {'id':'seeded-file-service-007','name':{'en':"Speed Limiter Enable",'el':"Speed Limiter Enable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':7},
        {'id':'seeded-file-service-008','name':{'en':"DTC Disable",'el':"DTC Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':8},
        {'id':'seeded-file-service-009','name':{'en':"Start-Stop Deactivation",'el':"Start-Stop Deactivation"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'engine','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':9},
        {'id':'seeded-file-service-010','name':{'en':"TVA Removal",'el':"TVA Removal"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'engine','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':10},
        {'id':'seeded-file-service-011','name':{'en':"Immo Off (Contact for ECU list)",'el':"Immo Off (Contact for ECU list)"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':11},
        {'id':'seeded-file-service-012','name':{'en':"Pops & Bangs/Flames (Petrol Only With Decat)",'el':"Pops & Bangs/Flames (Petrol Only With Decat)"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':12},
        {'id':'seeded-file-service-013','name':{'en':"Hardcut/Popcorn Limiter (Diesel Engines Only)",'el':"Hardcut/Popcorn Limiter (Diesel Engines Only)"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':13},
        {'id':'seeded-file-service-014','name':{'en':"Checksum Fix Correction",'el':"Checksum Fix Correction"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':14},
        {'id':'seeded-file-service-015','name':{'en':"Launch Control (Contact for ECU list)",'el':"Launch Control (Contact for ECU list)"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':15},
        {'id':'seeded-file-service-016','name':{'en':"OPF/GPF Disable",'el':"OPF/GPF Disable"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':16},
        {'id':'seeded-file-service-017','name':{'en':"SRS File",'el':"SRS File"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'safety','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':17},
        {'id':'seeded-file-service-018','name':{'en':"Technical Support",'el':"Technical Support"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':5,'category':'support','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':18},
        {'id':'seeded-file-service-019','name':{'en':"VAG Component Protection",'el':"VAG Component Protection"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':80,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':19},
        {'id':'seeded-file-service-020','name':{'en':"Key Programming",'el':"Key Programming"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':40,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':20},
        {'id':'seeded-file-service-021','name':{'en':"Saab PIN Code By VIN",'el':"Saab PIN Code By VIN"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':21},
        {'id':'seeded-file-service-022','name':{'en':"Mercedes Online SCN",'el':"Mercedes Online SCN"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':80,'category':'programming','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':22},
        {'id':'seeded-file-service-023','name':{'en':"Advanced Key Programming",'el':"Advanced Key Programming"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':60,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':23},
        {'id':'seeded-file-service-024','name':{'en':"VAG Online SVN / IMMO",'el':"VAG Online SVN / IMMO"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':120,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':24},
        {'id':'seeded-file-service-025','name':{'en':"Special IMMO OFF When MCU ID Needed",'el':"Special IMMO OFF When MCU ID Needed"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':60,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':25},
        {'id':'seeded-file-service-026','name':{'en':"ECU Remapping",'el':"ECU Remapping"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':150,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':26},
        {'id':'seeded-file-service-027','name':{'en':"Topdon Tuning",'el':"Topdon Tuning"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':250,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':27},
        {'id':'seeded-file-service-028','name':{'en':"Server SRS Clear Crash OBD",'el':"Server SRS Clear Crash OBD"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':80,'category':'safety','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':28},
        {'id':'seeded-file-service-029','name':{'en':"Remote Server Online Access",'el':"Remote Server Online Access"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':40,'category':'remote','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':29},
        {'id':'seeded-file-service-030','name':{'en':"Recalls",'el':"Recalls"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'support','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':30},
        {'id':'seeded-file-service-031','name':{'en':"Haynes Pro",'el':"Haynes Pro"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'support','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':31},
        {'id':'seeded-file-service-032','name':{'en':"Consulting Diagnosis",'el':"Consulting Diagnosis"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':32},
        {'id':'seeded-file-service-033','name':{'en':"Original Guided Diagnosis Access – Clone Tools",'el':"Original Guided Diagnosis Access – Clone Tools"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':33},
        {'id':'seeded-file-service-034','name':{'en':"Remote Server Online Access",'el':"Remote Server Online Access"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'remote','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':34},
        {'id':'seeded-file-service-035','name':{'en':"Remote Server Online Access",'el':"Remote Server Online Access"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':60,'category':'remote','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':35},
        {'id':'seeded-file-service-036','name':{'en':"Remote Server Online Access",'el':"Remote Server Online Access"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':80,'category':'remote','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':36},
        {'id':'seeded-file-service-037','name':{'en':"Remote Server Online Access",'el':"Remote Server Online Access"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':100,'category':'remote','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':37},
        {'id':'seeded-file-service-038','name':{'en':"Mileage Rehab",'el':"Mileage Rehab"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':40,'category':'vehicle_data','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':38},
        {'id':'seeded-file-service-039','name':{'en':"PIN Code By File",'el':"PIN Code By File"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':39},
        {'id':'seeded-file-service-040','name':{'en':"Speed Limit Off",'el':"Speed Limit Off"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':55,'category':'performance','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':40},
        {'id':'seeded-file-service-041','name':{'en':"SBC Reset Values",'el':"SBC Reset Values"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':40,'category':'safety','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':41},
        {'id':'seeded-file-service-042','name':{'en':"AdBlue SCR",'el':"AdBlue SCR"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':42},
        {'id':'seeded-file-service-043','name':{'en':"VAG IMMO Adapt",'el':"VAG IMMO Adapt"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':40,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':43},
        {'id':'seeded-file-service-044','name':{'en':"STAGE 1 MD1CP007 LAND ROVER",'el':"STAGE 1 MD1CP007 LAND ROVER"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':80,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':44},
        {'id':'seeded-file-service-045','name':{'en':"HD STAGE 1",'el':"HD STAGE 1"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':100,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':45},
        {'id':'seeded-file-service-046','name':{'en':"HD DPF",'el':"HD DPF"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':90,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':46},
        {'id':'seeded-file-service-047','name':{'en':"HD EGR",'el':"HD EGR"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':47},
        {'id':'seeded-file-service-048','name':{'en':"HD STAGE 1",'el':"HD STAGE 1"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':350,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':48},
        {'id':'seeded-file-service-049','name':{'en':"HD DPF",'el':"HD DPF"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':49},
        {'id':'seeded-file-service-050','name':{'en':"HD VMAX",'el':"HD VMAX"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':30,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':50},
        {'id':'seeded-file-service-051','name':{'en':"HD EGR",'el':"HD EGR"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':60,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':51},
        {'id':'seeded-file-service-052','name':{'en':"HD VMAX",'el':"HD VMAX"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':52},
        {'id':'seeded-file-service-053','name':{'en':"HD AdBlue SCR",'el':"HD AdBlue SCR"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':53},
        {'id':'seeded-file-service-054','name':{'en':"SCR AdBlue NOx",'el':"SCR AdBlue NOx"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'emissions','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':54},
        {'id':'seeded-file-service-055','name':{'en':"Diagnosis",'el':"Diagnosis"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':25,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':55},
        {'id':'seeded-file-service-056','name':{'en':"ECU Clone",'el':"ECU Clone"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'programming','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':56},
        {'id':'seeded-file-service-057','name':{'en':"TCU Stage 2",'el':"TCU Stage 2"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':100,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':57},
        {'id':'seeded-file-service-058','name':{'en':"Patch Tune File",'el':"Patch Tune File"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':20,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':58},
        {'id':'seeded-file-service-059','name':{'en':"MAF Off",'el':"MAF Off"},'description':{'en':'Available subject to administrator approval, vehicle compatibility and applicable law.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή, ελέγχου συμβατότητας οχήματος και της ισχύουσας νομοθεσίας.'},'token_price':0,'category':'engine','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_service_list','catalogue_source_order':59}
        ]
        for service in starter_file_services:
            await db.file_services.update_one({'id':service['id']},
                {'$setOnInsert':document(**service,created_by='catalogue_seed')},upsert=True)
        await db.schema_versions.update_one({'id':'file-service-starter-catalog-20261213'},
            {'$setOnInsert':{'id':'file-service-starter-catalog-20261213','applied_at':document()['created_at']}},
            upsert=True)
    # Additional tuning-type price list supplied in the manager screenshot.
    # Kept as a separate idempotent migration so existing installations that
    # already applied the original 59-option list receive these rows as well.
    if not await db.schema_versions.find_one({'id':'file-service-price-list-image-20261213'}):
        price_list_services = [
            {'id':'seeded-file-price-list-001','name':{'en':"ECU Stage 1",'el':"ECU Stage 1"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':120,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':1},
            {'id':'seeded-file-price-list-002','name':{'en':"(Solutions Only)",'el':"(Solutions Only)"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':60,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':2},
            {'id':'seeded-file-price-list-003','name':{'en':"Original (Ori) File Request",'el':"Original (Ori) File Request"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':35,'category':'file_request','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':3},
            {'id':'seeded-file-price-list-004','name':{'en':"ECU Stage2",'el':"ECU Stage2"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':160,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':4},
            {'id':'seeded-file-price-list-005','name':{'en':"SRS Crash Clear",'el':"SRS Crash Clear"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':20,'category':'safety','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':5},
            {'id':'seeded-file-price-list-006','name':{'en':"Technical Support 1 hour",'el':"Technical Support 1 hour"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':5,'category':'support','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':False,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':6},
            {'id':'seeded-file-price-list-007','name':{'en':"DTC Off",'el':"DTC Off"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':35,'category':'diagnostics','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':7},
            {'id':'seeded-file-price-list-008','name':{'en':"HD SOLUTIONS ONLY",'el':"HD SOLUTIONS ONLY"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':70,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':8},
            {'id':'seeded-file-price-list-009','name':{'en':"Millage Rehab file",'el':"Millage Rehab file"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':20,'category':'vehicle_data','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':9},
            {'id':'seeded-file-price-list-010','name':{'en':"PIN CODE By File",'el':"PIN CODE By File"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':20,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':10},
            {'id':'seeded-file-price-list-011','name':{'en':"Decrypt File",'el':"Decrypt File"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':20,'category':'file_access','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':11},
            {'id':'seeded-file-price-list-012','name':{'en':"DCU17CP42 REPAIR",'el':"DCU17CP42 REPAIR"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':60,'category':'repair','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':12},
            {'id':'seeded-file-price-list-013','name':{'en':"VAG ECU IMMO ADAPT",'el':"VAG ECU IMMO ADAPT"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':60,'category':'security','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':True,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':13},
            {'id':'seeded-file-price-list-014','name':{'en':"Super Cars Stage 2",'el':"Super Cars Stage 2"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':250,'category':'tuning','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':14},
            {'id':'seeded-file-price-list-015','name':{'en':"HD STAGE 1",'el':"HD STAGE 1"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':350,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':15},
            {'id':'seeded-file-price-list-016','name':{'en':"HD ADDBLUE SCR",'el':"HD ADDBLUE SCR"},'description':{'en':'Available subject to administrator approval and vehicle/ECU compatibility review.','el':'Διαθέσιμο κατόπιν έγκρισης διαχειριστή και ελέγχου συμβατότητας οχήματος/ECU.'},'token_price':220,'category':'heavy_duty','status':'inactive','approval_state':'pending_approval','approved_by':None,'approved_at':None,'legal_review_required':False,'requires_file':True,'fields':[],'technician_skills':[],'turnaround_target_hours':None,'catalogue_source':'manager_price_list_image','catalogue_source_order':16}
        ]
        for service in price_list_services:
            await db.file_services.update_one({'id':service['id']},
                {'$setOnInsert':document(**service,created_by='catalogue_seed')},upsert=True)
        await db.schema_versions.update_one({'id':'file-service-price-list-image-20261213'},
            {'$setOnInsert':{'id':'file-service-price-list-image-20261213','applied_at':document()['created_at']}},
            upsert=True)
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
