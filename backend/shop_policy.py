"""Shop capability/row/field policy reuses the platform principal and customer relationships."""
from core import db,permissions,require,staff,customer_scope,customer_record,fail

from shop_order_licences import order_progress

SHOP_PERMISSIONS={
 'shop.view','shop.products.view','shop.products.create','shop.products.edit','shop.products.delete','shop.products.publish',
 'shop.pricing.view','shop.pricing.edit','shop.pricing.override','shop.cost.view','shop.inventory.view','shop.inventory.adjust',
 'shop.orders.view','shop.orders.place','shop.orders.manage','shop.orders.cancel','shop.orders.fulfil',
 'shop.returns.view','shop.returns.create','shop.returns.manage',
 'shop.refunds.view','shop.refunds.create','shop.refunds.approve','shop.licenses.view','shop.licenses.assign','shop.licenses.revoke',
 'shop.promotions.manage','shop.reports.view','shop.settings.manage','shop.permissions.manage','shop.audit.view','shop.presentation.edit',
 'shop.suppliers.view','shop.suppliers.manage',
}
PROFILES={
 'shop_manager':SHOP_PERMISSIONS-{'shop.permissions.manage','shop.refunds.approve','shop.pricing.override','shop.cost.view'},
 'catalog_manager':{'shop.view','shop.products.view','shop.products.create','shop.products.edit','shop.products.publish','shop.presentation.edit','shop.audit.view'},
 'sales_support':{'shop.view','shop.products.view','shop.pricing.view','shop.orders.view','shop.orders.place','shop.orders.manage','shop.returns.view','shop.licenses.view'},
 'license_operator':{'shop.view','shop.products.view','shop.orders.view','shop.licenses.view','shop.licenses.assign','licenses.read','licenses.write'},
 'finance':{'shop.view','shop.products.view','shop.pricing.view','shop.cost.view','shop.orders.view','shop.returns.view','shop.refunds.view','shop.refunds.create','shop.refunds.approve','shop.reports.view','shop.audit.view','shop.suppliers.view'},
 'cms_editor':{'shop.presentation.edit'},
 'auditor':{'shop.view','shop.products.view','shop.pricing.view','shop.inventory.view','shop.orders.view','shop.refunds.view','shop.licenses.view','shop.reports.view','shop.audit.view','shop.suppliers.view'},
}

async def action(user,permission):
    await require(user,permission)
    if permission not in ('shop.view','shop.products.view','shop.pricing.view','shop.orders.view','shop.licenses.view','shop.orders.place','shop.returns.create') and not staff(user):
        fail(403,'STAFF_REQUIRED','This Shop operation is restricted to authorized RTEQ staff.')

async def order_scope(user,permission='shop.orders.view'):
    await action(user,permission)
    if staff(user):
        if user.get('shop_scope')=='assigned' or ('technician' in user['roles'] and not set(user['roles'])&{'super_admin','admin','finance'}):
            ids=await db.fulfilment_tasks.distinct('order_id',{'assigned_user_id':user['id']})
            return {'$or':[{'assigned_user_id':user['id']},{'id':{'$in':ids}}]}
        return {}
    # Orders contain financial and delivery information. Require the live
    # customer/contact financial domain scope, not just stale membership IDs.
    domain='finance.write' if permission=='shop.returns.create' else 'finance.read'
    allowed=await customer_scope(user,domain)
    ids=await db.customers.distinct('id',{'$and':[allowed,
        {'id':{'$in':user.get('customer_ids',[])},'onboarding_state':{'$ne':'pending'},
         'portal_enabled':{'$ne':False},'status':{'$nin':['blocked','suspended','archived']}}]})
    if 'dealer' in user['roles']:
        org=user.get('organization_id')
        if not org:return {'id':{'$in':[]}}
        return {'dealer_org_id':org,'$or':[{'buyer_customer_id':{'$in':ids}},{'customer_id':{'$in':ids}}]}
    return {'customer_id':{'$in':ids},'dealer_org_id':None}

async def order_record(user,id,permission='shop.orders.view'):
    scope=await order_scope(user,permission)
    row=await db.checkout_orders.find_one({'$and':[scope,{'id':id}]},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Order not found.')
    return row

def product_projection(row,user=None,public=False):
    if public:
        p=row.get('publication')
        if not p:return None
        allowed=('title','slug','description','body','sections','image','gallery','alt','seo_title','seo_description','noindex','category','category_ids','brand','brand_id','brand_title','price_minor','list_price_minor','currency','purchase_mode','product_type','support_scope','support_duration_days','eligible_tool_ids','free_shipping','specifications','package_contents','warranty_terms','related_ids','bundle_components','variant_options','published_at','tax_category_id')
        out={'id':row['id'],**{k:p.get(k) for k in allowed},'path':'/products/'+p['slug'],'kind':'products','sku':p.get('sku'),'variants':[]}
        for v in p.get('variants',[]):
            if v.get('status','active')!='active':continue
            out['variants'].append({k:v.get(k) for k in ('id','sku','name','attributes','price_minor','status')})
        return out
    result=dict(row)
    result.pop('inventory_revision',None)
    result.pop('barcode_keys',None)
    if not user or 'shop.cost.view' not in permissions(user):
        result.pop('cost_price_minor',None)
        result['variants']=[{k:v for k,v in item.items() if k!='cost_price_minor'} for item in row.get('variants',[])]
        if result.get('publication'):
            result['publication']={k:v for k,v in result['publication'].items() if k not in ('cost_price_minor','internal_supplier_notes')}
            result['publication']['variants']=[{k:v for k,v in item.items() if k!='cost_price_minor'} for item in result['publication'].get('variants',[])]
        result.pop('internal_supplier_notes',None)
    if not user or 'shop.pricing.view' not in permissions(user):
        # Product visibility must not imply permission to inspect selling prices.
        result.pop('price_minor',None)
        result.pop('list_price_minor',None)
        result['variants']=[{k:v for k,v in item.items() if k not in ('price_minor','list_price_minor')}
                            for item in row.get('variants',[])]
        if result.get('publication'):
            result['publication']={k:v for k,v in result['publication'].items()
                                   if k not in ('price_minor','list_price_minor')}
            result['publication']['variants']=[
                {k:v for k,v in item.items() if k not in ('price_minor','list_price_minor')}
                for item in result['publication'].get('variants',[])
            ]
    result.pop('sku_keys',None)
    return result

def order_projection(row,user):
    allowed={'id','order_no','customer_id','buyer_customer_id','beneficiary_customer_id','dealer_org_id','created_at','updated_at','items','currency','payment_status','fulfilment_status','fulfilment_revision', 'verified_source','provider','verified_at','status','assigned_user_id','invoice_id','payment_id','shipment_ids','refund_review_status','license_fulfilment_status','license_fulfilments','customer_note','internal_note','note_revision','billing_address','shipping_address','shipping_address_verified','shipping_address_issue','promotion_id','promotion_code','promotion_name','promotion_snapshot'}
    financial={'subtotal_minor','discount_minor','tax_minor','shipping_minor','total_minor','amount_total_minor','refunded_minor'}
    out={k:v for k,v in row.items() if k in allowed|financial}
    if 'shop.pricing.view' not in permissions(user) and staff(user):
        for k in financial:out.pop(k,None)
        out['items']=[{k:v for k,v in i.items() if k not in ('price_minor','unit_price_minor','discount_minor','tax_minor','line_total_minor','pricing_trace')} for i in row.get('items',[])]
    if staff(user) and 'shop.refunds.view' not in permissions(user):
        out.pop('refund_review_status',None)
    if not staff(user):
        out.pop('refund_review_status',None)
    if 'shop.promotions.manage' not in permissions(user):
        out.pop('promotion_snapshot',None)
    if not staff(user) or 'shop.licenses.view' not in permissions(user):
        out.pop('license_fulfilments',None)
    if staff(user) and row.get('tool_registration_status'):
        out['tool_registration_status']=row['tool_registration_status']
        if {'shop.orders.fulfil','tools.read','tools.write'} <= set(permissions(user)):
            out['tool_registrations']=row.get('tool_registrations',[])
    progress=order_progress(row)
    if progress and (not staff(user) or 'shop.licenses.view' in permissions(user)):
        out['licence_progress']=progress
        if (staff(user) and 'shop.licenses.view' in permissions(user)
                and progress['state'] in ('pending','partial') and row.get('license_auto_review_required')):
            out['licence_review_required']=True
    if 'license_fulfilments' in out:
        out['license_fulfilments']=[{k:v for k,v in receipt.items() if k not in ('previous_coverage','issued_record_version')} for receipt in out['license_fulfilments']]
    if not staff(user):
        # Do not expose internal pricing decisions or cost metadata inside items.
        private_item_fields={'price_rule_id','price_source','pricing_trace','cost_price_minor','cost_minor','internal_supplier_notes'}
        out['items']=[{k:v for k,v in item.items() if k not in private_item_fields}
                      for item in row.get('items',[])]
        out.pop('internal_note',None);out.pop('note_revision',None)
        out.pop('fulfilment_revision',None);out.pop('verified_source',None)
        out.pop('shipping_address_verified',None);out.pop('shipping_address_issue',None)
    return out
