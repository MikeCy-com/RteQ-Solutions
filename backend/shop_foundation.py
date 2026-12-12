"""Additive Shop migration; existing catalogue IDs, published snapshots and URLs survive."""
import re
from core import db,document,now,PERMISSIONS
from shop_policy import SHOP_PERMISSIONS,PROFILES
from id_index_migration import ensure_unique_sparse_id_index
from inventory_migration import ensure_stock_location_index

async def initialize_shop():
    from shop_suppliers import initialize_suppliers
    await initialize_suppliers()
    PERMISSIONS['super_admin'].update(SHOP_PERMISSIONS)
    PERMISSIONS['admin'].update(PROFILES['shop_manager'])
    PERMISSIONS['finance'].update(PROFILES['finance'])
    PERMISSIONS['technician'].update(PROFILES['license_operator'])
    PERMISSIONS['marketing'].update(PROFILES['cms_editor'])
    PERMISSIONS['customer'].update({'shop.orders.view','shop.returns.create'})
    PERMISSIONS['dealer'].update({'shop.orders.view','shop.returns.create'})
    await db.inventory_locations.update_one({'id':'main'},{'$setOnInsert':document(
        id='main',code='main',name='Main shop',status='active',is_default=True,revision=1,
        created_by='system',updated_by='system')},upsert=True)
    await db.inventory_accounts.update_many({'location_id':{'$exists':False}},{'$set':{'location_id':'main'}})
    await db.inventory_movements.update_many({'location_id':{'$exists':False}},{'$set':{'location_id':'main'}})
    await db.pos_terminals.update_many({'inventory_location_id':{'$exists':False}},{'$set':{'inventory_location_id':'main'}})
    await ensure_stock_location_index(db.inventory_accounts)
    await db.inventory_locations.create_index('code',unique=True,name='inventory_location_code_unique')
    await db.inventory_transfers.create_index('request_key',unique=True,name='inventory_transfer_request_unique')
    await db.inventory_transfers.create_index([('source_location_id',1),('created_at',-1)],name='inventory_transfers_by_source')
    await db.inventory_transfers.create_index([('destination_location_id',1),('created_at',-1)],name='inventory_transfers_by_destination')
    await db.inventory_movements.create_index([('stock_key',1),('location_id',1),('created_at',-1)],name='inventory_movement_location_history')
    await db.migration_manifests.update_one({'id':'shop-foundation-v1'},{'$setOnInsert':{'id':'shop-foundation-v1','created_at':now(),'product_count':await db.products.count_documents({}),'brand_count':await db.brands.count_documents({})}},upsert=True)
    for name in ('product_categories','product_collections','license_definitions','price_rules','dealer_price_tiers','shop_presentations','shop_presentation_history','shop_settings','shop_promotions','shop_promotion_claims','product_revisions','shop_shipments'):
        await ensure_unique_sparse_id_index(db[name])
    await db.shop_promotions.create_index('code', unique=True, name='shop_promotions_coupon_code_unique')
    await db.shop_promotion_claims.create_index('order_id', unique=True, name='shop_promotion_claim_order_unique')
    await db.shop_promotion_claims.create_index([('promotion_id',1),('status',1),('customer_id',1)], name='shop_promotion_claim_usage')
    await db.shop_promotion_claims.create_index([('status',1),('expires_at',1)], name='shop_promotion_claim_expiry')
    await db.shop_shipments.create_index('idempotency_key',unique=True,sparse=True,name='shop_shipment_idempotency')
    await db.shop_shipments.create_index('shipment_no',unique=True,sparse=True,name='shop_shipment_number_unique')
    await db.shop_shipments.create_index([('order_id',1),('created_at',1),('id',1)],name='shop_shipments_by_order')
    await db.shop_return_requests.create_index('active_order_id', unique=True, sparse=True, name='shop_return_one_open_per_order')
    await db.shop_return_requests.create_index([('customer_id',1),('created_at',-1),('id',-1)])
    await db.shop_return_requests.create_index([('status',1),('updated_at',-1),('id',-1)])
    await db.shop_return_requests.create_index([('customer_id',1),('idempotency_key',1)], unique=True, sparse=True, name='shop_return_idempotency')
    await db.shop_return_requests.create_index('return_no', unique=True, sparse=True, name='shop_return_number_unique')
    await db.shop_return_requests.create_index('refund_event_id', unique=True, sparse=True, name='shop_return_refund_event_link')
    for name in ('product_categories','product_collections'):
        await db[name].create_index('slug',unique=True,sparse=True)
    async for product in db.products.find({'commerce_schema_version':{'$ne':1}},{'_id':0}):
        await db.shop_migration_snapshots.update_one({'id':product['id']},{'$setOnInsert':{'id':product['id'],'snapshot':product,'created_at':now()}},upsert=True)
        brand=await db.brands.find_one({'slug':product.get('brand','')},{'_id':0,'id':1})
        categories=[];slug=product.get('category','')
        if slug and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,99}',slug):
            category=await db.product_categories.find_one({'slug':slug},{'_id':0})
            if not category:
                category=document(slug=slug,title={'en':slug.replace('-',' ').title(),'el':slug.replace('-',' ')},description={},image='',parent_id=None,status='active',revision=1,order=0,migration_source='legacy_product_category',translation_review_required=True)
                await db.product_categories.insert_one(category.copy())
            categories=[category['id']]
        defaults={'product_type':'unclassified','brand_id':brand['id'] if brand else None,'category_ids':categories,'currency':'EUR','variants':[],
            'status':'published' if product.get('publication') else 'draft','channels':['website','dealer','staff'],'stock_tracking':False,'low_stock_threshold':2,
            'sku_keys':[product['sku']],'commerce_schema_version':1,'license_definition_ids':[],'fulfilment_mode':'manual'}
        await db.products.update_one({'id':product['id'],'commerce_schema_version':{'$ne':1}},{'$set':{k:product.get(k,v) for k,v in defaults.items()}})
    await db.products.create_index('sku_keys',unique=True,sparse=True)
    await db.products.create_index('slug',unique=True,sparse=True)
    # Keep all pre-existing barcode assignments searchable without letting old duplicate
    # catalog data prevent startup. Only globally unambiguous values enter the unique index;
    # POS still reports duplicates from the legacy source fields until staff resolve them.
    barcode_owners={}
    products=await db.products.find({},{'_id':0,'id':1,'barcode':1,'barcodes':1,'variants':1,'barcode_keys':1}).to_list(1000000)
    product_codes={}
    for product in products:
        codes=[]
        for raw in [product.get('barcode',''),*product.get('barcodes',[])]:
            code=str(raw or '').strip().casefold()
            if code and code not in codes:codes.append(code)
        for variant in product.get('variants',[]):
            if variant.get('status','active')=='archived':continue
            for raw in [variant.get('barcode',''),*variant.get('barcodes',[])]:
                code=str(raw or '').strip().casefold()
                if code and code not in codes:codes.append(code)
        product_codes[product['id']]=codes
        for code in codes:barcode_owners.setdefault(code,set()).add(product['id'])
    for product in products:
        keys=sorted(code for code in product_codes[product['id']] if len(barcode_owners[code])==1)
        if keys and product.get('barcode_keys')!=keys:
            await db.products.update_one({'id':product['id']},{'$set':{'barcode_keys':keys}})
        elif not keys and 'barcode_keys' in product:
            await db.products.update_one({'id':product['id'],'barcode_keys':product['barcode_keys']},{'$unset':{'barcode_keys':''}})
    await db.products.create_index('barcode_keys',unique=True,sparse=True)
    # The existing editorial migration owns the partial publication.slug index; retain its exact definition.
    await db.shop_settings.update_one({'id':'shop'},{'$setOnInsert':document(id='shop',revision=1,guest_checkout=False,currency='EUR',storefront_enabled=True,price_precedence=['customer','dealer','tier','quantity','promotion','retail'],shipping_methods=[],checkout_enabled=False) },upsert=True)
    await db.shop_presentations.update_one({'id':'catalogue'},{'$setOnInsert':document(id='catalogue',revision=1,workflow='draft',draft={'title':{'en':'Shop','el':'Κατάστημα'},'intro':{'en':'','el':''},'featured_product_ids':[],'collection_ids':[],'columns':3,'spacing':'comfortable','show_brand_directory':True},publication=None)},upsert=True)
    nav={'id':'shop','label_key':'shop_management','path':'/workspace/shop','icon':'cart','visible':True,'permission':'shop.view'}
    await db.settings.update_one({'id':'site','admin_nav.id':{'$ne':'shop'}},{'$push':{'admin_nav':{'$each':[nav],'$position':2}}})
    await db.site_drafts.update_many({'data.admin_nav.id':{'$ne':'shop'},'data.admin_nav':{'$type':'array'}},{'$push':{'data.admin_nav':{'$each':[nav],'$position':2}}})
    labels={'labels.en.shop_management':'Shop','labels.el.shop_management':'Κατάστημα','labels.en.shop_presentation':'Shop presentation','labels.el.shop_presentation':'Παρουσίαση καταστήματος'}
    await db.settings.update_one({'id':'site'},{'$set':labels})
    await db.site_drafts.update_many({'data.labels':{'$exists':True}},{'$set':{'data.'+k:v for k,v in labels.items()}})
    await db.schema_versions.update_one({'id':'shop-foundation-v1'},{'$setOnInsert':{'id':'shop-foundation-v1','applied_at':now()}},upsert=True)
