"""Authoritative cumulative refund evidence and bounded return attribution.

Provider cumulative totals are not independent refunds. A monotonic order
snapshot is the budget for return allocations; finance documents remain drafts
until the tax/credit-note approval workflow is complete.
"""
from core import db, fail, now, document, audit, transaction, digest
from pydantic import Field
from core import Input

REFUND_STATES=('paid','partially_refunded','refunded')


def refund_values(order,provider,amount,reference):
    total=order.get('amount_total_minor')
    if (type(total) is not int or total<=0 or type(amount) is not int
            or not 0<amount<=total or order.get('payment_status') not in REFUND_STATES):
        fail(409,'REFUND_AMOUNT_UNVERIFIED','Provider refund exceeds the verified original payment or the payment is not settled.')
    return {'refunded_minor':amount,'payment_status':'refunded' if amount==total else 'partially_refunded',
        'refund_verified_source':'stripe_charge_api' if provider=='stripe' else 'revolut_merchant_api',
        'refund_verified_at':now(),'refund_review_status':'review_required',
        'refund_provider_reference':reference,'updated_at':now()}


async def record_shop_refund(order,provider,amount,reference):
    values=refund_values(order,provider,amount,reference)
    # Both refund observation and review state are written in one document.
    # Older events can neither regress the cumulative balance nor reopen a settled review.
    await db.checkout_orders.update_one({'id':order['id'],'provider':provider,
        'payment_status':{'$in':list(REFUND_STATES)},
        '$or':[{'refunded_minor':{'$exists':False}},{'refunded_minor':{'$lt':amount}},
               {'refunded_minor':amount,'refund_verified_source':{'$nin':['stripe_charge_api','revolut_merchant_api']}}]},
        {'$set':values})


def verified_stripe_refund_amount(charge,order,charge_id):
    if (charge.get('id')!=charge_id or charge.get('payment_intent')!=order.get('payment_intent')
            or charge.get('currency')!=order.get('currency')
            or type(charge.get('livemode')) is not bool or charge['livemode'] is not order.get('livemode')
            or charge.get('paid') is not True or charge.get('status')!='succeeded'
            or type(charge.get('amount')) is not int or charge['amount']!=order.get('amount_total_minor')):
        fail(409,'REFUND_ORDER_MISMATCH','Provider charge does not match the verified original order.')
    amount=charge.get('amount_refunded')
    refund_values(order,'stripe',amount,charge_id)
    return amount


class ReturnRefundAllocation(Input):
    revision:int=Field(strict=True,ge=1)
    amount_minor:int=Field(strict=True,gt=0,le=10000000000)
    reason:str=Field(min_length=5,max_length=1000)


async def allocate_return_refund(return_id,body,actor,scope):
    """Attribute part of a verified cumulative refund to one inspected return.

    The return closes only after explicit finance attribution. No provider
    refund is initiated here, and no inventory changes are made here.
    """
    async def commit(session):
        row=await db.shop_return_requests.find_one({'id':return_id},{'_id':0},session=session)
        if not row:
            fail(404,'NOT_FOUND','Return request not found.')
        order=await db.checkout_orders.find_one({'$and':[scope,{'id':row['order_id']}]},{'_id':0},session=session)
        if not order:
            fail(404,'NOT_FOUND','Return request not found.')
        existing=row.get('refund_allocation')
        if existing:
            if existing.get('amount_minor')!=body.amount_minor:
                fail(409,'REFUND_ALREADY_ALLOCATED','This return already has a different refund allocation.')
            return row
        if row.get('status')!='inspected' or row.get('revision')!=body.revision:
            fail(409,'VERSION_CONFLICT','Inspect and reload the return before allocating a refund.')
        if (order.get('livemode') is not True or order.get('verified_source')!='provider_api'
                or order.get('refund_verified_source') not in ('stripe_charge_api','revolut_merchant_api')
                or order.get('payment_status') not in ('partially_refunded','refunded')):
            fail(409,'REFUND_EVENT_UNVERIFIED','Only verified live provider refund evidence can be allocated.')
        if row.get('customer_id')!=(order.get('buyer_customer_id') or order.get('customer_id')):
            fail(409,'REFUND_ORDER_MISMATCH','Return customer does not match the order.')
        total=order.get('refunded_minor')
        allocated=order.get('return_refund_allocated_minor',0)
        if type(total) is not int or type(allocated) is not int or allocated<0 or body.amount_minor>total-allocated:
            fail(409,'REFUND_ALLOCATION_EXCEEDS_BALANCE','The amount exceeds the unallocated provider refund.')
        # Legacy event links used cumulative webhook amounts. Never guess their attribution.
        if await db.shop_return_requests.find_one({'order_id':order['id'],'refund_event_id':{'$type':'string'},
                'refund_allocation':{'$exists':False}},{'_id':0,'id':1},session=session):
            fail(409,'LEGACY_REFUND_REVIEW','Review historical refund links before allocating additional amounts.')
        stamp=now()
        receipt={'amount_minor':body.amount_minor,'currency':order['currency'].upper(),
                 'verified_cumulative_minor':total,'verified_source':order['refund_verified_source'],
                 'allocated_at':stamp,'allocated_by':actor['id'],'reason':body.reason}
        result=await db.checkout_orders.update_one({'id':order['id'],'refunded_minor':total,
            'payment_status':order['payment_status']},
            {'$inc':{'return_refund_allocated_minor':body.amount_minor,'refund_review_revision':1},
             '$set':{'refund_review_status':'review_required'}},session=session)
        if not result.modified_count:
            fail(409,'REFUND_ORDER_CHANGED','Refund balance changed. Reload the return.')
        updated=await db.shop_return_requests.update_one({'id':return_id,'status':'inspected','revision':body.revision},
            {'$set':{'status':'closed','refund_allocation':receipt,'closed_by':actor['id'],'updated_at':stamp},
             '$unset':{'active_order_id':''},'$inc':{'revision':1},
             '$push':{'status_history':{'status':'closed','actor_user_id':actor['id'],'occurred_at':stamp,
                 'reason':'Verified provider refund allocated; Finance credit review pending.'}}},session=session)
        if not updated.modified_count:
            fail(409,'VERSION_CONFLICT','Return changed during refund allocation.')
        await audit(actor,'shop.return_refund_allocated','shop_return_request',return_id,
            after={'order_id':order['id'],'amount_minor':body.amount_minor,'currency':receipt['currency']},session=session)
        return await db.shop_return_requests.find_one({'id':return_id},{'_id':0},session=session)
    return await transaction(commit)
