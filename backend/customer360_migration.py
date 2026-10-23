"""Additive, repeatable migration: retain legacy records and IDs, never guess tool ownership."""
from core import db,now,document,digest
from sensitive_data import migrate_vehicle_identifiers
from id_index_migration import ensure_unique_sparse_id_index

async def migrate_customer360():
    key='customer360-v1'
    if not await db.schema_versions.find_one({'id':key},{'_id':0,'id':1}):
        names=('customers','customer_tools','devices','tool_devices','entitlements','products','wallet_entries','invoices')
        manifest={name:await db[name].count_documents({}) for name in names}
        await db.migration_manifests.update_one({'id':key},{'$setOnInsert':{'id':key,'created_at':now(),'counts_before':manifest}},upsert=True)
        async for tool in db.customer_tools.find({},{'_id':0}):
            updates={}
            for k,v in {'remote_endpoints':[],'history':[],'status':'active','schema_version':1}.items():
                if k not in tool:updates[k]=v
            if updates:await db.customer_tools.update_one({'id':tool['id']},{'$set':updates})
        # Preserve sources. Only an explicit, unambiguous updates discriminator is copied and retired as a writer.
        async for license in db.entitlements.find({'type':{'$in':['updates','update']},'migrated_to':{'$exists':False}},{'_id':0}):
            await db.update_licenses.update_one({'id':license['id']},{'$setOnInsert':{**license,'type':'updates','legacy_source':'entitlements','schema_version':1}},upsert=True)
            await db.entitlements.update_one({'id':license['id']},{'$set':{'migrated_to':'update_licenses','legacy_read_only':True}})
        await db.schema_versions.update_one({'id':key},{'$setOnInsert':{'id':key,'applied_at':now()}},upsert=True)
    async for vehicle in db.vehicles.find({'$or':[{'vin':{'$exists':True}},{'license_plate':{'$exists':True}}]},
            {'_id':1,'id':1,'vin':1,'license_plate':1,'vin_encrypted':1,'license_plate_encrypted':1}):
        update=migrate_vehicle_identifiers(vehicle)
        if update:await db.vehicles.update_one({'_id':vehicle['_id']},update)
    for name in ('update_licenses','subscriptions','customer_notes','customer_documents','customer_migration_review'):
        await ensure_unique_sparse_id_index(db[name])
        await db[name].create_index([('customer_id',1),('created_at',-1)])
    for name in ('update_licenses','entitlements','subscriptions'):
        await db[name].create_index([('customer_id',1),('status',1),('ends_at',1)])
    await db.customer_tools.create_index('dedupe_key',unique=True,sparse=True)
    await db.customer_tools.create_index('remote_endpoints.teamviewer_id',unique=True,partialFilterExpression={'remote_endpoints.teamviewer_id':{'$type':'string'}})
    await db.customer_tools.create_index('remote_endpoints.id',unique=True,partialFilterExpression={'remote_endpoints.id':{'$type':'string'}})
    await db.customer_contacts.create_index([('customer_id',1),('email',1)],unique=True,partialFilterExpression={'email':{'$type':'string'}})
    await db.customer_contacts.create_index([('customer_id',1),('portal_user_id',1)],unique=True,partialFilterExpression={'portal_user_id':{'$type':'string'}})
    for name in ('update_licenses','entitlements','subscriptions'):
        await db[name].create_index('active_key',unique=True,sparse=True)
    await db.funding_requests.create_index('request_key',unique=True,sparse=True)
    await db.payments.create_index('request_key',unique=True,sparse=True)
    await db.invoices.create_index('request_key',unique=True,sparse=True)
    # Review queue is metadata only; original devices remain untouched for historical session references.
    async for device in db.devices.find({'migrated_tool_id':{'$exists':False}},{'_id':0}):
        await db.customer_migration_review.update_one({'id':'device:'+device['id']},{'$setOnInsert':document(id='device:'+device['id'],customer_id=device['customer_id'],source_id=device['id'],kind='device',state='pending',reason='Explicit tool mapping required')},upsert=True)
    async for license in db.entitlements.find({'type':{'$nin':['support','Support','update','updates']}},{'_id':0}):
        await db.customer_migration_review.update_one({'id':'license:'+license['id']},{'$setOnInsert':document(id='license:'+license['id'],customer_id=license['customer_id'],source_id=license['id'],kind='license',state='pending',reason='License classification requires review')},upsert=True)
    # Do not overwrite CMS drafts; remove only obsolete navigation items in both canonical/draft configs.
    for collection in ('settings','site_drafts'):
        await db[collection].update_many({'portal_nav':{'$type':'array'}},{'$pull':{'portal_nav':{'path':'/portal/devices'}}})
    await db.site_drafts.update_many({'data.portal_nav':{'$type':'array'}},{'$pull':{'data.portal_nav':{'path':'/portal/devices'}}})
    await db.settings.update_one({'id':'site'},{'$set':{'labels.en.tools':'Tools & Products','labels.el.tools':'Εργαλεία & Προϊόντα'}})
