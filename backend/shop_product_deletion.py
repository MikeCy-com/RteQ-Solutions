"""Irreversible Shop product deletion limited to records without operational references.

A sold tool, an issued licence, an inventory-tracked item or a linked bundle component
must be archived/withdrawn instead, preserving financial and customer audit history.
"""
from fastapi import APIRouter, Depends
from pydantic import Field

from auth import current_user
from core import db, client, Input, Result, audit, document, event, fail, now
from shop_policy import action

router=APIRouter(prefix='/shop')

# References include operational history even if a sales transaction is cancelled.
# Never delete a record whose key is required for reconciliation or customer support.
PRODUCT_REFERENCES={
    'checkout_orders':('items.product_id',),
    'sales_orders':('items.product_id','lines.product_id'),
    'sales_quotes':('items.product_id','lines.product_id'),
    'sales_quote_versions':('items.product_id','lines.product_id'),
    'pos_transactions':('items.product_id','lines.product_id'),
    'pos_receipts':('items.product_id','lines.product_id'),
    'invoices':('items.product_id','lines.product_id'),
    'invoice_lines':('product_id',),
    'credit_notes':('items.product_id','lines.product_id'),
    'shop_shipments':('items.product_id',),
    'shop_return_requests':('items.product_id','product_id'),
    'refund_requests':('items.product_id',),
    'inventory_accounts':('product_id',),
    'inventory_movements':('product_id',),
    'inventory_transfers':('items.product_id',),
    'inventory_receipts':('items.product_id',),
    'customer_tools':('product_id',),
    'devices':('product_id',),
    'tool_devices':('product_id',),
    'update_licenses':('product_id','tool_product_id'),
    'entitlements':('product_id','tool_product_id'),
    'subscriptions':('product_id',),
    'price_rules':('product_id',),
    'shop_supplier_products':('product_id','linked_product_id'),
    'shop_promotions':('product_ids',),
    'shop_presentation_history':('draft.featured_product_ids',),
    'shop_presentations':('draft.featured_product_ids',),
    'product_collections':('product_ids',),
    'products':('bundle_components.product_id','related_ids','cross_sell_ids','upsell_ids','eligible_tool_ids'),
    'license_definitions':('eligible_product_ids',),
}

class DeleteProductRequest(Input):
    revision:int=Field(ge=1)
    confirm_sku:str=Field(min_length=2,max_length=80)
    reason:str=Field(min_length=10,max_length=1000)

async def deletion_blockers(product_id,session=None):
    """Returns collection names, not customer-sensitive contents."""
    blocked=[]
    for collection,fields in PRODUCT_REFERENCES.items():
        clauses=[{field:product_id} for field in fields]
        query={'$or':clauses}
        if collection=='products':query['id']={'$ne':product_id}
        found=await db[collection].find_one(query,{'_id':0,'id':1},session=session)
        if found:blocked.append(collection)
    return blocked

@router.post('/products/{id}/delete',response_model=Result)
async def delete_product(id:str,body:DeleteProductRequest,user=Depends(current_user)):
    await action(user,'shop.products.delete')
    # Deletion requires a separate high-risk capability; edit rights alone are insufficient.
    old=await db.products.find_one({'id':id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Product was not found.')
    if old.get('sku')!=body.confirm_sku.strip().upper():
        fail(422,'SKU_CONFIRMATION','Type the exact SKU to confirm permanent deletion.')
    if old.get('revision')!=body.revision:
        fail(409,'VERSION_CONFLICT','Product changed. Refresh before deleting.')
    blockers=await deletion_blockers(id)
    if blockers:
        fail(409,'PRODUCT_REFERENCED','This product has orders, licences, inventory or catalogue links and cannot be permanently deleted. Archive it instead.')
    # Concurrency-safe revision check and repeat checks in a transaction. Operational
    # history is never physically removed, including audits and revision snapshots.
    async with await client.start_session() as session:
        async def remove(tx):
            current=await db.products.find_one({'id':id,'revision':body.revision},
                                               {'_id':0},session=tx)
            if not current:fail(409,'VERSION_CONFLICT','Product changed before deletion.')
            blocked=await deletion_blockers(id,session=tx)
            if blocked:fail(409,'PRODUCT_REFERENCED','Product references were added; archive instead.')
            deleted=await db.products.delete_one({'id':id,'revision':body.revision},session=tx)
            if not deleted.deleted_count:fail(409,'VERSION_CONFLICT','Product changed before deletion.')
            await db.product_revisions.insert_one(document(product_id=id,snapshot=current,
                actor_id=user['id'],action='delete',reason=body.reason),session=tx)
        await session.with_transaction(remove)
    await audit(user,'shop.product_deleted','product',id,
                before={'sku':old['sku'],'status':old.get('status')},
                after={'reason':body.reason})
    await event('catalogue.withdrawn',None,id)
    return {'ok':True,'id':id,'deleted':True}
