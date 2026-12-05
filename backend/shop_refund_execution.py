"""Shop refund commands. A provider request is not a settlement.

One open operation per order. An ambiguous external attempt is never
automatically resubmitted. Exact provider identity and metadata are required
before closing an operation or preparing fiscal documents.
"""
from core import Input, db, document, now, fail, audit, transaction
from pydantic import Field
from typing import Literal
from uuid import UUID
from payment_gateway import gateway
from shop_refund_reconciliation import REFUND_STATES, refund_values


class RefundCreate(Input):
    request_id: UUID
    amount_minor: int = Field(strict=True, gt=0, le=10000000000)
    reason: str = Field(min_length=5, max_length=1000)


class RefundApproval(Input):
    request_id: UUID
    decision: Literal['approve','reject']
    reason: str = Field(min_length=5, max_length=1000)


class RefundExecute(Input):
    request_id: UUID


class RefundVerify(RefundExecute):
    provider_refund_id: str | None = Field(default=None, max_length=200)


async def _order(order_id, scope, session=None):
    row=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0},session=session)
    if not row:
        fail(404,'NOT_FOUND','Order not found.')
    return row


def _remaining(order):
    total=order.get('amount_total_minor')
    refunded=order.get('refunded_minor',0)
    if (order.get('livemode') is not True or order.get('verified_source')!='provider_api'
            or order.get('provider') not in ('stripe','revolut') or not order.get('provider_session_id')
            or order.get('payment_status') not in REFUND_STATES
            or type(total) is not int or type(refunded) is not int or not 0<=refunded<=total):
        fail(409,'REFUND_ORDER_UNVERIFIED','Only verified live payment orders can be refunded.')
    return total-refunded


async def _approval(session=None):
    row=await db.launch_approvals.find_one({'gate':'shop_refund_execution','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
    if not row:
        fail(503,'REFUND_EXECUTION_GATED','Live refund execution requires approved operational policy.')


def _operation(order, request_id):
    op=order.get('refund_operation') or {}
    if op.get('id')!=str(request_id):
        fail(404,'REFUND_REQUEST_NOT_FOUND','Refund operation not found.')
    return op


async def create_refund(order_id,body,actor,scope):
    async def commit(session):
        order=await _order(order_id,scope,session)
        op=order.get('refund_operation') or {}
        request_id=str(body.request_id)
        for previous in [op]+order.get('refund_operation_history',[]):
            if previous.get('id')==request_id:
                if previous.get('amount_minor')!=body.amount_minor or previous.get('reason')!=body.reason:
                    fail(409,'REFUND_REQUEST_CONFLICT','Request identifier has already been used.')
                return previous
        if op and op.get('state') not in ('settled','rejected','failed'):
            fail(409,'REFUND_OPERATION_OPEN','Resolve the existing refund operation first.')
        if body.amount_minor>_remaining(order):
            fail(409,'REFUND_AMOUNT_EXCEEDS_BALANCE','Refund exceeds the remaining payment.')
        if len(order.get('refund_operation_history',[]))>=100:
            fail(409,'REFUND_HISTORY_REVIEW','Refund history requires manual review.')
        new={'id':request_id,'state':'requested','amount_minor':body.amount_minor,'currency':order['currency'].upper(),
            'reason':body.reason,'requested_by':actor['id'],'requested_at':now()}
        update={'$set':{'refund_operation':new},'$inc':{'refund_execution_revision':1}}
        if op:
            update['$push']={'refund_operation_history':op}
        result=await db.checkout_orders.update_one({'id':order_id},update,session=session)
        if not result.modified_count:
            fail(409,'REFUND_ORDER_CHANGED','Order changed.')
        await audit(actor,'shop.refund_requested','checkout_order',order_id,after={'request_id':request_id,'amount_minor':body.amount_minor},session=session)
        return new
    return await transaction(commit)


async def approve_refund(order_id,body,actor,scope):
    async def commit(session):
        order=await _order(order_id,scope,session)
        op=_operation(order,body.request_id)
        if op['state']!='requested':
            fail(409,'REFUND_STATE_CHANGED','Only a pending request can be reviewed.')
        if op['requested_by']==actor['id']:
            fail(403,'SELF_APPROVAL','A different Finance approver must review the refund.')
        if body.decision=='approve':
            await _approval(session)
            if op['amount_minor']>_remaining(order):
                fail(409,'REFUND_AMOUNT_EXCEEDS_BALANCE','Refund exceeds the remaining payment.')
        values={'state':'approved' if body.decision=='approve' else 'rejected',
            'reviewed_by':actor['id'],'reviewed_at':now(),'review_reason':body.reason}
        result=await db.checkout_orders.update_one({'id':order_id,'refund_operation.id':op['id'],'refund_operation.state':'requested'},
            {'$set':{'refund_operation.'+k:v for k,v in values.items()},'$inc':{'refund_execution_revision':1}},session=session)
        if not result.modified_count:
            fail(409,'REFUND_STATE_CHANGED','Refund request changed.')
        await audit(actor,'shop.refund_reviewed','checkout_order',order_id,after={'request_id':op['id'],'state':values['state']},session=session)
        return {**op,**values}
    return await transaction(commit)


def verify_original(order, original):
    if (original.get('id')!=order['provider_session_id'] or original.get('client_reference_id')!=order['id']
            or (original.get('metadata') or {}).get('customer_id')!=order['customer_id']
            or original.get('payment_intent')!=order['payment_intent']
            or original.get('livemode') is not True or original.get('payment_status')!='paid'
            or original.get('currency')!=order['currency'] or original.get('amount_total')!=order['amount_total_minor']):
        fail(409,'REFUND_ORDER_MISMATCH','Original provider payment does not match the order.')


async def execute_refund(order_id,body,actor,scope):
    order=await _order(order_id,scope)
    op=_operation(order,body.request_id)
    if op['state'] in ('processing','settled','review_required','submitting'):
        return op
    if op['state']!='approved' or op.get('reviewed_by')!=actor['id']:
        fail(403,'REFUND_APPROVER_REQUIRED','Only the independent refund approver can submit this request.')
    await _approval()
    if op['amount_minor']>_remaining(order):
        fail(409,'REFUND_AMOUNT_EXCEEDS_BALANCE','Refund exceeds the remaining payment.')
    provider=gateway(order['provider'])
    if provider.is_live() is not True:
        fail(409,'REFUND_MODE_MISMATCH','Provider is not configured in live mode.')
    original=await provider.retrieve(order['provider_session_id'])
    verify_original(order,original)
    if order['provider']=='revolut':
        actual=original.get('refunded_amount')
        if type(actual) is not int or actual!=order.get('refunded_minor',0):
            fail(409,'REFUND_BALANCE_CHANGED','Reconcile provider refund balance before executing.')
    # The durable claim is committed BEFORE the external side effect.
    result=await db.checkout_orders.update_one({'$and':[scope,{'id':order_id,'refund_operation.id':op['id'],
        'refund_operation.state':'approved','payment_status':order['payment_status'],
        'refund_execution_revision':order['refund_execution_revision']}]},
        {'$set':{'refund_operation.state':'submitting','refund_operation.submitted_at':now()},
         '$inc':{'refund_execution_revision':1}})
    if not result.modified_count:
        fail(409,'REFUND_STATE_CHANGED','Refund operation changed.')
    try:
        submitted=await provider.refund_order(order['provider_session_id'],op['amount_minor'],op['currency'],op['id'])
        ref=submitted.get('provider_refund_id')
        if not isinstance(ref,str) or not ref:
            raise ValueError('Missing provider reference')
    except Exception:
        await db.checkout_orders.update_one({'id':order_id,'refund_operation.id':op['id'],'refund_operation.state':'submitting'},
            {'$set':{'refund_operation.state':'review_required','refund_operation.error_code':'PROVIDER_ACCEPTANCE_UNCERTAIN'}})
        return {**op,'state':'review_required','error_code':'PROVIDER_ACCEPTANCE_UNCERTAIN'}
    await db.checkout_orders.update_one({'id':order_id,'refund_operation.id':op['id'],'refund_operation.state':'submitting'},
        {'$set':{'refund_operation.state':'processing','refund_operation.provider_refund_id':ref}})
    return {**op,'state':'processing','provider_refund_id':ref}


def verified_refund_state(provider,order,op,ref,evidence):
    if (evidence.get('id')!=ref or (evidence.get('metadata') or {}).get('rteq_refund_id')!=op['id']
            or evidence.get('currency')!=order['currency']):
        fail(409,'REFUND_ORDER_MISMATCH','Provider refund identity does not match the approved request.')
    if provider=='stripe':
        if evidence.get('payment_intent')!=order['payment_intent'] or type(evidence.get('amount')) is not int or evidence['amount']!=op['amount_minor']:
            fail(409,'REFUND_ORDER_MISMATCH','Provider refund differs from the original payment or approved amount.')
        state=evidence.get('status')
        return 'settled' if state=='succeeded' else 'failed' if state in ('failed','canceled') else 'processing'
    if (evidence.get('provider_type')!='refund' or evidence.get('related_order_id')!=order['provider_session_id']
            or evidence.get('livemode') is not True or type(evidence.get('amount_total')) is not int
            or evidence['amount_total']!=op['amount_minor']):
        fail(409,'REFUND_ORDER_MISMATCH','Provider refund differs from the original payment or approved amount.')
    state=evidence.get('provider_state')
    return 'settled' if state=='completed' else 'failed' if state in ('failed','cancelled') else 'processing'


async def verify_refund(order_id,body,actor,scope):
    order=await _order(order_id,scope)
    op=_operation(order,body.request_id)
    if op['state'] in ('settled','failed'):
        return op
    if op['state'] not in ('submitting','processing','review_required'):
        fail(409,'REFUND_STATE_CHANGED','Submit the approved refund before verification.')
    ref=op.get('provider_refund_id') or body.provider_refund_id
    if not ref or (body.provider_refund_id and body.provider_refund_id!=ref):
        fail(409,'REFUND_REFERENCE_REQUIRED','Enter the exact provider refund reference.')
    provider=gateway(order['provider'])
    if provider.is_live() is not True:
        fail(409,'REFUND_MODE_MISMATCH','Provider mode changed.')
    original=await provider.retrieve(order['provider_session_id'])
    verify_original(order,original)
    evidence=await (provider.retrieve_refund(ref) if order['provider']=='stripe' else provider.retrieve(ref))
    state=verified_refund_state(order['provider'],order,op,ref,evidence)
    # Verify cumulative settled refunds independently. Never add amounts on replay.
    cumulative=None
    if state=='settled':
        if order['provider']=='revolut':
            original=await provider.retrieve(order['provider_session_id'])
            verify_original(order,original)
            cumulative=original.get('refunded_amount')
        else:
            charge_id=evidence.get('charge')
            from shop_refund_reconciliation import verified_stripe_refund_amount
            charge=await provider.retrieve_refunded_charge(charge_id)
            cumulative=verified_stripe_refund_amount(charge,order,charge_id)
        if type(cumulative) is not int or cumulative<op['amount_minor']:
            fail(409,'REFUND_PENDING','Provider cumulative settlement is not confirmed.')
        refund_values(order,order['provider'],cumulative,ref)
    async def commit(session):
        current=await _order(order_id,scope,session)
        saved=_operation(current,body.request_id)
        if saved['state'] in ('settled','failed'):
            return saved
        if saved.get('provider_refund_id') not in (None,ref):
            fail(409,'REFUND_REFERENCE_REQUIRED','Provider reference changed.')
        values={'refund_operation.state':state,'refund_operation.provider_refund_id':ref,
            'refund_operation.verified_at':now()}
        if state=='settled':
            if cumulative<current.get('refunded_minor',0):
                fail(409,'REFUND_BALANCE_CHANGED','Provider cumulative balance requires refresh.')
            values.update(refund_values(current,current['provider'],cumulative,ref))
            values['refund_operation.credit_status']='review_required'
        result=await db.checkout_orders.update_one({'id':order_id,'refund_operation.id':op['id'],
            'refund_operation.state':{'$in':['submitting','processing','review_required']}},
            {'$set':values,'$inc':{'refund_execution_revision':1}},session=session)
        if not result.modified_count:
            fail(409,'REFUND_STATE_CHANGED','Refund operation changed.')
        await audit(actor,'shop.refund_verified','checkout_order',order_id,after={'request_id':op['id'],'state':state},session=session)
        return {**saved,'state':state,'provider_refund_id':ref}
    return await transaction(commit)
