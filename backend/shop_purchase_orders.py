"""Purchase orders use canonical suppliers and immutable quoted costs.

Receiving updates the purchase order and existing inventory receipt/movement
inside the same transaction. This is not a supplier invoice or payable posting.
"""
from typing import Literal
from uuid import UUID
from pydantic import Field
from core import Input,db,document,now,fail,audit,digest,permissions
from shop_policy import action


class PurchaseLine(Input):
    supplier_product_id:str=Field(min_length=1,max_length=100)
    supplier_product_revision:int=Field(strict=True,ge=1)
    quantity:int=Field(strict=True,ge=1,le=1000000)


class PurchaseCreate(Input):
    request_id:UUID
    supplier_revision:int=Field(strict=True,ge=1)
    location_id:str=Field(min_length=1,max_length=100)
    lines:list[PurchaseLine]=Field(min_length=1,max_length=50)
    expected_date:str|None=Field(default=None,pattern=r'^\d{4}-\d{2}-\d{2}$')
    reason:str=Field(min_length=5,max_length=500)


class PurchaseDecision(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['submit','approve','cancel']
    reason:str=Field(min_length=5,max_length=500)


def po_view(row,user):
    output={k:v for k,v in row.items() if k not in ('_id','request_key','request_hash')}
    if 'shop.cost.view' not in permissions(user):
        output.pop('subtotal_minor',None)
        output.pop('currency',None)
        output['lines']=[{k:v for k,v in line.items() if k not in ('unit_cost_minor','line_total_minor','currency')} for line in row['lines']]
    return output


async def create_purchase(supplier_id,body,user):
    from shop_suppliers import _write,_supplier
    await action(user,'shop.suppliers.manage')
    await action(user,'shop.cost.view')
    key=digest('shop-po:'+user['id']+':'+str(body.request_id))
    payload=body.model_dump_json()
    fingerprint=digest(supplier_id+':'+payload)
    async def commit(session):
        previous=await db.shop_purchase_orders.find_one({'request_key':key},{'_id':0},session=session)
        if previous:
            if previous.get('request_hash')!=fingerprint:fail(409,'REQUEST_CONFLICT','Purchase request differs.')
            return po_view(previous,user)
        supplier=await _supplier(supplier_id,session,active=True)
        if supplier['supplier_profile']['revision']!=body.supplier_revision:
            fail(409,'SUPPLIER_CHANGED','Reload the supplier before ordering.')
        location=await db.inventory_locations.find_one({'id':body.location_id,'status':'active'},{'_id':0,'id':1,'name':1},session=session)
        if not location:fail(409,'INVENTORY_LOCATION_INACTIVE','Choose an active receiving location.')
        if body.expected_date:
            from datetime import date
            try:date.fromisoformat(body.expected_date)
            except ValueError:fail(422,'INVALID_DATE','Enter a valid expected delivery date.')
        seen=set();stock_seen=set();lines=[];currency=None
        for item in body.lines:
            if item.supplier_product_id in seen:fail(422,'DUPLICATE_PURCHASE_LINE','Select each supplier item only once.')
            seen.add(item.supplier_product_id)
            link=await db.shop_supplier_products.find_one({'id':item.supplier_product_id,'supplier_id':supplier_id,'status':'active',
                'revision':item.supplier_product_revision},{'_id':0},session=session)
            if not link:fail(409,'SUPPLIER_PRODUCT_CHANGED','Supplier item changed.')
            cost=link.get('quoted_cost_minor');code=link.get('cost_currency')
            if type(cost) is not int or cost<0 or not isinstance(code,str) or len(code)!=3:
                fail(409,'SUPPLIER_COST_REQUIRED','Set an explicit supplier quote before ordering.')
            if currency and code!=currency:fail(409,'PURCHASE_CURRENCY_MISMATCH','All purchase lines must use one currency.')
            currency=code
            if item.quantity<link.get('minimum_order_quantity',1):fail(422,'MINIMUM_ORDER_QUANTITY','Quantity is below supplier minimum.')
            product=await db.products.find_one({'id':link['product_id'],'status':{'$nin':['archived','discontinued']},
                'product_type':{'$in':['physical','accessory']}},{'_id':0},session=session)
            if not product:fail(409,'PRODUCT_CHANGED','Choose an eligible physical catalogue item.')
            variant_id=link.get('variant_id')
            variant=next((v for v in product.get('variants',[]) if v.get('id')==variant_id and v.get('status','active')=='active'),None) if variant_id else None
            if (variant_id and not variant) or not (variant if variant_id else product).get('stock_tracking'):
                fail(409,'STOCK_TRACKING_DISABLED','Purchase orders require tracked stock.')
            stock=(link['product_id'],variant_id)
            if stock in stock_seen:fail(422,'DUPLICATE_PURCHASE_LINE','Duplicate stock configuration.')
            stock_seen.add(stock)
            await db.products.update_one({'id':product['id']},{'$inc':{'supplier_catalogue_revision':1}},session=session)
            await db.shop_supplier_products.update_one({'id':link['id']},{'$inc':{'purchase_revision':1}},session=session)
            title=product.get('title') or {}
            lines.append({'id':link['id'],'product_id':product['id'],'variant_id':variant_id,
                'supplier_sku':link['supplier_sku'],'product_name':title.get('en') or title.get('el') or product['id'],
                'supplier_product_revision':link['revision'],'ordered_quantity':item.quantity,'received_quantity':0,
                'unit_cost_minor':cost,'line_total_minor':cost*item.quantity,'currency':code})
        await db.organizations.update_one({'id':supplier_id},{'$inc':{'supplier_profile.catalogue_revision':1}},session=session)
        total=sum(x['line_total_minor'] for x in lines)
        if total>1000000000000:fail(422,'PURCHASE_TOTAL_LIMIT','Purchase order total requires review.')
        row=document(supplier_id=supplier_id,supplier_name=supplier.get('name',''),supplier_revision=body.supplier_revision,
            supplier_code=supplier['supplier_profile']['code'],location_id=body.location_id,location_name=location.get('name',''),
            lines=lines,currency=currency,subtotal_minor=total,status='draft',revision=1,expected_date=body.expected_date,
            reason=body.reason,created_by=user['id'],request_key=key,request_hash=fingerprint)
        row['purchase_no']='PO-'+row['id'][:12].upper()
        await db.shop_purchase_orders.insert_one(row.copy(),session=session)
        await audit(user,'shop.purchase_created','shop_purchase_order',row['id'],after={'line_count':len(lines)},session=session)
        return po_view(row,user)
    async def replay():
        row=await db.shop_purchase_orders.find_one({'request_key':key},{'_id':0})
        if row and row.get('request_hash')==fingerprint:return po_view(row,user)
        return None
    return await _write(commit,replay)


async def decide_purchase(supplier_id,po_id,body,user):
    from shop_suppliers import _write,_supplier
    await action(user,'shop.suppliers.view' if body.decision=='approve' else 'shop.suppliers.manage')
    await action(user,'shop.cost.view')
    if body.decision=='approve':
        from core import require
        await require(user,'finance.approve')
        if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to approve purchases.')
    async def commit(session):
        row=await db.shop_purchase_orders.find_one({'id':po_id,'supplier_id':supplier_id},{'_id':0},session=session)
        if not row:fail(404,'PURCHASE_NOT_FOUND','Purchase order not found.')
        if row['revision']!=body.revision:fail(409,'VERSION_CONFLICT','Purchase order changed.')
        if body.decision=='submit' and row['status']=='draft':state='pending_approval'
        elif body.decision=='approve' and row['status']=='pending_approval':
            if row['created_by']==user['id'] or row.get('submitted_by')==user['id']:fail(403,'SELF_APPROVAL','A different approver must approve the order.')
            await _supplier(supplier_id,session,active=True)
            state='approved'
        elif body.decision=='cancel' and row['status'] in ('draft','pending_approval','approved','partially_received'):
            state='cancelled'
        else:fail(409,'PURCHASE_STATE_INVALID','This purchase order cannot transition.')
        values={'status':state,'updated_at':now(),'last_decision_reason':body.reason}
        if state=='pending_approval':values['submitted_by']=user['id']
        if state=='approved':values['approved_by']=user['id']
        changed=await db.shop_purchase_orders.update_one({'id':po_id,'revision':body.revision,'status':row['status']},
            {'$set':values,'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Purchase order changed.')
        await audit(user,'shop.purchase_'+state,'shop_purchase_order',po_id,after={'status':state,'reason':body.reason},session=session)
        return po_view({**row,**values,'revision':body.revision+1},user)
    return await _write(commit)


async def receive_purchase_line(body,user,session):
    """Called only inside the existing stock receipt transaction."""
    await action(user,'shop.suppliers.view')
    po=await db.shop_purchase_orders.find_one({'id':body.purchase_order_id},{'_id':0},session=session)
    if not po:fail(404,'PURCHASE_NOT_FOUND','Purchase order not found.')
    if po['status'] not in ('approved','partially_received') or po['revision']!=body.purchase_order_revision:
        fail(409,'PURCHASE_STATE_INVALID','Reload an approved purchase order.')
    line=next((x for x in po['lines'] if x['id']==body.purchase_line_id),None)
    if not line or line['product_id']!=body.product_id or line.get('variant_id')!=body.variant_id or po['location_id']!=body.location_id:
        fail(409,'PURCHASE_LINE_MISMATCH','Receipt must match the ordered product, variant and location.')
    if body.quantity>line['ordered_quantity']-line['received_quantity']:
        fail(409,'PURCHASE_OVER_RECEIPT','Receipt exceeds the outstanding quantity.')
    if body.supplier_product_id:fail(422,'PURCHASE_RECEIPT_SOURCE','Use the approved purchase snapshot, not a second supplier reference.')
    line['received_quantity']+=body.quantity
    state='received' if all(x['received_quantity']==x['ordered_quantity'] for x in po['lines']) else 'partially_received'
    changed=await db.shop_purchase_orders.update_one({'id':po['id'],'revision':po['revision'],'status':po['status']},
        {'$set':{'lines':po['lines'],'status':state,'updated_at':now()},'$inc':{'revision':1}},session=session)
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','Purchase order changed.')
    await audit(user,'shop.purchase_received','shop_purchase_order',po['id'],after={'line_id':line['id'],'quantity':body.quantity,'status':state},session=session)
    return {'purchase_order_id':po['id'],'purchase_no':po['purchase_no'],'purchase_line_id':line['id'],
        'organization_id':po['supplier_id'],'company_name':po['supplier_name'],'supplier_code':po['supplier_code'],
        'supplier_product_id':line['id'],'supplier_sku':line['supplier_sku'],
        'supplier_revision':po['supplier_revision'],'supplier_product_revision':line['supplier_product_revision']}
