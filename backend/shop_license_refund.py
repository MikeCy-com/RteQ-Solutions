"""Correct only the exact refunded grant; never revoke unrelated or renewed coverage."""
from pydantic import Field
from core import Input,db,fail,now,audit,event,transaction,digest
from shop_license_fulfilment import KINDS,_expiry
from datetime import datetime,timezone


class LicenceCorrection(Input):
    grant_key:str=Field(min_length=1,max_length=240)
    reason:str=Field(min_length=5,max_length=1000)
    activation_reference:str=Field(min_length=5,max_length=200)


async def correct_refunded_licence(order_id,body,actor,scope):
    async def commit(session):
        order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0},session=session)
        if not order:fail(404,'NOT_FOUND','Order not found.')
        # Only full-order refunds are unambiguous in this increment. A partial
        # refund may cover shipping, a different product or only part of a term.
        if (order.get('livemode') is not True or order.get('verified_source')!='provider_api'
                or order.get('payment_status')!='refunded'
                or order.get('refund_verified_source') not in ('stripe_charge_api','revolut_merchant_api')
                or type(order.get('amount_total_minor')) is not int or order['amount_total_minor']<=0
                or order.get('refunded_minor')!=order['amount_total_minor']):
            fail(409,'FULL_REFUND_REQUIRED','Partial or unverified refunds require separate coverage review.')
        if order.get('dealer_org_id') or order.get('beneficiary_customer_id') not in (None,order.get('customer_id')):
            fail(409,'LICENSE_BENEFICIARY_REVIEW','Dealer or beneficiary coverage requires review.')
        receipt=next((x for x in order.get('license_fulfilments',[]) if x.get('grant_key')==body.grant_key),None)
        grant=next((x for x in order.get('license_grants',[]) if x.get('key')==body.grant_key),None)
        if not receipt or not grant or grant.get('kind') not in KINDS or receipt.get('kind')!=grant['kind']:
            fail(404,'LICENSE_GRANT_NOT_FOUND','Fulfilled grant not found.')
        previous=next((x for x in order.get('license_refund_corrections',[]) if x.get('grant_key')==body.grant_key),None)
        if previous:return previous
        approval=await db.launch_approvals.find_one({'gate':'shop_license_refund_correction','status':'approved',
            'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
        if not approval:fail(503,'LICENSE_CORRECTION_GATED','Licence correction requires approved operational policy.')
        notes=await db.credit_notes.find({'shop_order_id':order_id,'invoice_id':order.get('invoice_id'),
            'customer_id':order['customer_id'],'status':'issued','tax_status':'approved',
            'id':{'$in':order.get('issued_credit_note_ids',[])}},{'_id':0,'amount_total_minor':1}).limit(101).to_list(101)
        amounts=[x.get('amount_total_minor') for x in notes]
        if len(notes)>100 or any(type(x) is not int or x<=0 for x in amounts) or sum(amounts)!=order['amount_total_minor']:
            fail(409,'CREDIT_REVIEW_REQUIRED','Issue and reconcile the full refund credit before correcting coverage.')
        collection=db[KINDS[grant['kind']]]
        version=receipt.get('issued_record_version')
        if type(version) is not int:
            fail(409,'LICENSE_HISTORY_REVIEW','Legacy fulfilment has no exact revision evidence.')
        row=await collection.find_one({'id':receipt['license_id'],'customer_id':order['customer_id'],
            'license_definition_id':grant['definition_id'],'tool_id':receipt.get('tool_id'),
            'record_version':version,'ends_at':receipt['ends_at'],'purchase_reference':order_id},
            {'_id':0},session=session)
        if not row or row.get('status') not in ('active','expired'):
            fail(409,'LICENSE_CHANGED','Coverage changed after this purchase. Review manually.')
        stamp=now()
        changes={'updated_at':stamp,'refund_correction_reference':body.activation_reference}
        unset={}
        if receipt.get('renew_license_id'):
            old=receipt.get('previous_coverage')
            if not isinstance(old,dict) or old.get('status') not in ('active','expired') or not old.get('ends_at'):
                fail(409,'LICENSE_HISTORY_REVIEW','Prior coverage snapshot is unavailable.')
            expiry=_expiry(old['ends_at'])
            changes.update(old)
            changes['status']='active' if old['status']=='active' and expiry>datetime.now(timezone.utc) else 'expired'
            if changes['status']=='active':
                changes['active_key']=digest(order['customer_id']+':'+str(row.get('tool_id'))+':'+row['license_type'].casefold()+':'+row['name'].casefold())
            else:unset['active_key']=''
            action='shop_refund_restore_prior_term'
        else:
            if row.get('shop_order_id')!=order_id:
                fail(409,'LICENSE_HISTORY_REVIEW','Original grant ownership requires review.')
            changes.update(status='cancelled',cancellation_details=body.reason)
            unset['active_key']=''
            action='shop_refund_cancel_grant'
        # Remote support authorizations require a separate, reviewed shutdown.
        if row.get('remote_eligible') is True:
            fail(409,'REMOTE_COVERAGE_REVIEW','Review remote access and active sessions before correcting this entitlement.')
        update={'$set':changes,'$inc':{'record_version':1},'$push':{'history':{
            'at':stamp,'actor_id':actor['id'],'actor_name':actor.get('name','Licence operator'),
            'action':action,'reason':body.reason,'order_id':order_id,'old_expiration':row['ends_at'],
            'new_expiration':changes.get('ends_at',row['ends_at'])}}}
        if unset:update['$unset']=unset
        saved=await collection.update_one({'id':row['id'],'customer_id':order['customer_id'],'record_version':version},update,session=session)
        if not saved.modified_count:fail(409,'LICENSE_CHANGED','Coverage changed.')
        result={'grant_key':grant['key'],'license_id':row['id'],'action':action,'status':changes['status'],
            'corrected_at':stamp,'corrected_by':actor['id']}
        locked=await db.checkout_orders.update_one({'id':order_id,'payment_status':'refunded',
            'license_refund_corrections.grant_key':{'$ne':grant['key']}},
            {'$push':{'license_refund_corrections':result},'$inc':{'fulfilment_revision':1}},session=session)
        if not locked.modified_count:fail(409,'LICENSE_ORDER_CHANGED','Order changed during coverage correction.')
        await audit(actor,'shop.license_refund_corrected','checkout_order',order_id,after=result,session=session)
        await event('licenses.updated',order['customer_id'],row['id'],session=session)
        return result
    return await transaction(commit)
