"""Additive Sales foundation; opportunities link to existing customer/product records."""
from core import db, now, PERMISSIONS

SALES_MANAGER = {'sales.view','sales.opportunities.view','sales.opportunities.create','sales.opportunities.edit',
    'sales.opportunities.assign','sales.opportunities.close','sales.activities.view','sales.activities.create'}


async def initialize_sales():
    PERMISSIONS['super_admin'].update(SALES_MANAGER)
    PERMISSIONS['admin'].update(SALES_MANAGER)
    PERMISSIONS['finance'].update({'sales.view'})
    await db.sales_opportunities.create_index([('owner_user_id', 1), ('stage', 1), ('updated_at', -1)])
    await db.sales_opportunities.create_index([('customer_id', 1), ('updated_at', -1)], sparse=True)
    await db.sales_activities.create_index([('opportunity_id', 1), ('created_at', -1)])
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'sales'}}, {'$push': {'admin_nav': {'id':'sales','label_key':'sales_management','path':'/workspace/sales','icon':'chart','visible':True,'permission':'sales.opportunities.view'}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'sales'},'data.admin_nav':{'$type':'array'}}, {'$push': {'data.admin_nav': {'id':'sales','label_key':'sales_management','path':'/workspace/sales','icon':'chart','visible':True,'permission':'sales.opportunities.view'}}})
    labels={'labels.en.sales_management':'Sales','labels.el.sales_management':'Πωλήσεις',
        'labels.en.sales_access':'Sales access','labels.el.sales_access':'Πρόσβαση πωλήσεων'}
    await db.settings.update_one({'id':'site'}, {'$set':labels})
    await db.site_drafts.update_many({'data.labels':{'$exists':True}}, {'$set':{'data.'+k:v for k,v in labels.items()}})
    await db.schema_versions.update_one({'id':'sales-foundation-v1'}, {'$setOnInsert':{'id':'sales-foundation-v1','applied_at':now()}}, upsert=True)
