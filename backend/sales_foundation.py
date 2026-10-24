"""Additive Sales foundation; opportunities link to existing customer/product records."""
from uuid import uuid4

from core import db, now, PERMISSIONS
from sales import DEFAULT_STAGE_DEFINITIONS

SALES_MANAGER = {'sales.view','sales.reports.view','sales.targets.view','sales.targets.manage','sales.opportunities.view','sales.opportunities.create','sales.opportunities.edit','sales.leads.convert',
    'sales.opportunities.assign','sales.opportunities.close','sales.activities.view','sales.activities.create',
    'sales.tasks.view','sales.tasks.create','sales.tasks.update',
    'sales.quotes.view','sales.quotes.create','sales.quotes.edit','sales.quotes.approve','sales.pipeline.manage'}
SALES_MANAGER.update({'sales.partners.view','sales.partners.manage'})


async def initialize_sales():
    PERMISSIONS['super_admin'].update(SALES_MANAGER)
    PERMISSIONS['admin'].update(SALES_MANAGER)
    PERMISSIONS['sales_manager'].update({'sales.partners.view','sales.partners.manage'})
    PERMISSIONS['dealer'].add('partner.portal')
    PERMISSIONS['finance'].update({'sales.view'})
    await db.sales_stage_settings.update_one({'id': 'sales_pipeline'}, {'$setOnInsert': {
        'id': 'sales_pipeline', 'revision': 1, 'stages': DEFAULT_STAGE_DEFINITIONS,
    }}, upsert=True)
    target_indexes = await db.sales_targets.index_information()
    for name, index in target_indexes.items():
        keys = index.get('key', [])
        if name == '_id_' or keys not in (
            [('period', 1), ('currency', 1)],
            [('period', 1), ('owner_user_id', 1), ('currency', 1)],
        ):
            continue
        expected = [('period', 1), ('owner_user_id', 1), ('currency', 1)]
        if keys != expected or not index.get('unique', False):
            await db.sales_targets.drop_index(name)
    await db.sales_targets.create_index([('period', 1), ('owner_user_id', 1), ('currency', 1)], unique=True)
    await db.sales_opportunities.create_index([('owner_user_id', 1), ('stage', 1), ('updated_at', -1)])
    await db.sales_opportunities.create_index([('customer_id', 1), ('updated_at', -1)], sparse=True)
    await db.sales_opportunities.create_index([('owner_user_id', 1), ('status', 1), ('closed_at', -1), ('id', 1)])
    await db.sales_opportunities.create_index([('status', 1), ('closed_at', -1), ('id', 1)])
    await db.sales_opportunities.create_index('source_enquiry_id',unique=True,partialFilterExpression={'source_enquiry_id':{'$type':'string'}})
    await db.sales_activities.create_index([('opportunity_id', 1), ('created_at', -1)])
    await db.sales_activities.create_index('source_enquiry_id',unique=True,partialFilterExpression={'source_enquiry_id':{'$type':'string'}})
    await db.sales_tasks.create_index([('owner_user_id', 1), ('status', 1), ('due_at_sort', 1), ('id', 1)])
    await db.sales_tasks.create_index([('opportunity_id', 1), ('status', 1), ('due_at_sort', 1)])
    await db.sales_tasks.create_index([('status', 1), ('due_at_sort', 1), ('owner_user_id', 1)])
    await db.sales_tasks.create_index([('created_at', 1), ('owner_user_id', 1)])
    await db.sales_tasks.create_index([('status', 1), ('completed_at', 1), ('owner_user_id', 1)])
    await db.sales_quotes.create_index([('owner_user_id', 1), ('status', 1), ('updated_at', -1)])
    await db.sales_quotes.create_index([('owner_user_id', 1), ('customer_response_status', 1), ('updated_at', -1)],
        name='sales_quote_owner_response_updated')
    await db.sales_quotes.create_index([('customer_response_status', 1), ('updated_at', -1)],
        name='sales_quote_response_updated')
    await db.sales_quotes.create_index([('quote_family_id', 1), ('version', 1)], unique=True)
    await db.sales_quotes.create_index('source_partner_request_id', unique=True,
        sparse=True, name='sales_quote_partner_request_unique')
    await db.sales_orders.create_index('source_quote_id', unique=True,
        partialFilterExpression={'source_quote_id': {'$type': 'string'}},
        name='sales_order_source_quote_unique')
    await db.sales_orders.create_index([('owner_user_id', 1), ('status', 1), ('created_at', -1)],
        name='sales_order_owner_status_created')
    await db.sales_orders.create_index([('customer_id', 1), ('created_at', -1)],
        sparse=True, name='sales_order_customer_created')
    await db.sales_quote_versions.create_index([('quote_id', 1), ('revision', 1)], unique=True)
    await db.sales_quote_versions.create_index([('quote_id', 1), ('created_at', 1)])
    await db.sales_social_posts.create_index([('created_by', 1), ('scheduled_at', 1), ('id', 1)])
    await db.sales_social_posts.create_index([('status', 1), ('scheduled_at', 1), ('id', 1)])
    await db.partner_profiles.create_index('organization_id', unique=True, name='partner_profile_by_organization')
    await db.partner_profiles.create_index([('status', 1), ('updated_at', -1), ('id', 1)], name='partner_profiles_by_status')
    while True:
        missing_referral_codes = await db.partner_profiles.find(
            {'referral_code': {'$exists': False}}, {'_id': 0, 'id': 1},
        ).limit(500).to_list(500)
        if not missing_referral_codes:
            break
        for profile in missing_referral_codes:
            await db.partner_profiles.update_one(
                {'id': profile['id'], 'referral_code': {'$exists': False}},
                {'$set': {'referral_code': uuid4().hex}},
            )
    await db.partner_profiles.create_index('referral_code', unique=True, sparse=True, name='partner_profile_by_referral_code')
    await db.sales_partner_quote_requests.create_index('request_no', unique=True, name='sales_partner_quote_request_by_number')
    await db.sales_partner_quote_requests.create_index([('organization_id', 1), ('created_at', -1), ('id', -1)], name='sales_partner_quote_requests_by_org')
    await db.sales_partner_quote_requests.create_index([('status', 1), ('created_at', -1), ('id', -1)], name='sales_partner_quote_requests_by_status')
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'sales'}}, {'$push': {'admin_nav': {'id':'sales','label_key':'sales_management','path':'/workspace/sales','icon':'chart','visible':True,'permission':'sales.opportunities.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'sales'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'sales','label_key':'sales_management','path':'/workspace/sales','icon':'chart','visible':True,'permission':'sales.opportunities.view'}}})
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'sales_quotes'}}, {'$push': {'admin_nav': {'id':'sales_quotes','label_key':'sales_quotes','path':'/workspace/sales/quotes','icon':'receipt','visible':True,'permission':'sales.quotes.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'sales_quotes'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'sales_quotes','label_key':'sales_quotes','path':'/workspace/sales/quotes','icon':'receipt','visible':True,'permission':'sales.quotes.view'}}})
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'sales_orders'}}, {'$push': {'admin_nav': {'id':'sales_orders','label_key':'sales_orders','path':'/workspace/sales/orders','icon':'receipt','visible':True,'permission':'sales.quotes.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'sales_orders'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'sales_orders','label_key':'sales_orders','path':'/workspace/sales/orders','icon':'receipt','visible':True,'permission':'sales.quotes.view'}}})
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'social_commerce'}}, {'$push': {'admin_nav': {'id':'social_commerce','label_key':'social_commerce','path':'/workspace/sales/social','icon':'globe','visible':True,'permission':'sales.social.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'social_commerce'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'social_commerce','label_key':'social_commerce','path':'/workspace/sales/social','icon':'globe','visible':True,'permission':'sales.social.view'}}})
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'sales_partners'}}, {'$push': {'admin_nav': {'id':'sales_partners','label_key':'sales_partners','path':'/workspace/sales/partners','icon':'users','visible':True,'permission':'sales.partners.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'sales_partners'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'sales_partners','label_key':'sales_partners','path':'/workspace/sales/partners','icon':'users','visible':True,'permission':'sales.partners.view'}}})
    labels={'labels.en.sales_management':'Sales','labels.el.sales_management':'Πωλήσεις',
        'labels.en.sales_quotes':'Sales quotes','labels.el.sales_quotes':'Προσφορές πωλήσεων',
        'labels.en.sales_orders':'Sales orders','labels.el.sales_orders':'Παραγγελίες πωλήσεων',
        'labels.en.social_commerce':'Social Commerce','labels.el.social_commerce':'Κοινωνικό εμπόριο',
        'labels.en.sales_partners':'Partners','labels.el.sales_partners':'Συνεργάτες',
        'labels.en.sales_access':'Sales access','labels.el.sales_access':'Πρόσβαση πωλήσεων'}
    await db.settings.update_one({'id':'site'}, {'$set':labels})
    await db.site_drafts.update_many({'data.labels':{'$exists':True}}, {'$set':{'data.'+k:v for k,v in labels.items()}})
    await db.schema_versions.update_one({'id':'sales-foundation-v1'}, {'$setOnInsert':{'id':'sales-foundation-v1','applied_at':now()}}, upsert=True)
    await db.schema_versions.update_one({'id':'sales-pipeline-config-v1'}, {'$setOnInsert':{'id':'sales-pipeline-config-v1','applied_at':now()}}, upsert=True)
    await db.schema_versions.update_one({'id':'sales-social-planning-v1'}, {'$setOnInsert':{'id':'sales-social-planning-v1','applied_at':now()}}, upsert=True)
