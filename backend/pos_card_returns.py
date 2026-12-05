"""Original-provider card returns. External refund submission is never retried blindly."""
from pydantic import Field
from core import Input,db,now,fail,audit,transaction,digest
from payment_gateway import gateway
from pos_cash_returns import _policy,restock_return,view
from pos_card_sale import verify_order

class CardRefundCommand(Input):
    revision:int=Field(strict=True,ge=1)

class CardRefundVerify(CardRefundCommand):
    provider_refund_id:str|None=Field(default=None,min_length=1,max_length=200)

async def original_sale(row,session=None):
    kw={'session':session} if session is not None else {}
    sale=await db.pos_transactions.find_one({'id':row['transaction_id'],'receipt_id':row['receipt_id'],
        'payment_method':'card','payment_status':'paid','status':'completed'},{'_id':0},**kw)
    if not sale or sale.get('provider')!=row.get('provider') or sale.get('provider') not in ('stripe','revolut'):
        fail(409,'POS_RETURN_PROVIDER_REVIEW','The original paid card sale requires review.')
    return sale

async def original_balance(sale,provider, *, allow_pending=False):
    if provider.is_live() is not True:fail(409,'REFUND_MODE_MISMATCH','Original provider must be configured in live mode.')
    amount=sale['amount_total_minor']
    if sale['provider']=='revolut':
        order=await provider.retrieve(sale['provider_order_id'])
        verify_order(sale,order)
        payment=await provider.pos_payment_status(sale['provider_payment_id'],amount,'EUR')
        if (order.get('provider_state')!='completed' or payment.get('verified') is not True
                or payment.get('payment_id')!=sale['provider_payment_id'] or payment.get('order_id')!=sale['provider_order_id']):
            fail(409,'REFUND_ORDER_MISMATCH','Original Revolut card payment does not match the sale.')
        actual=order.get('refunded_amount')
    else:
        intent=await provider.retrieve_pos_payment_intent(sale['provider_intent_id'])
        if (intent.get('id')!=sale['provider_intent_id'] or intent.get('livemode') is not True
                or intent.get('status')!='succeeded' or intent.get('currency')!='eur'
                or intent.get('amount_received')!=amount or intent.get('latest_charge')!=sale['provider_payment_id']
                or (intent.get('metadata') or {}).get('rteq_pos_sale_id')!=sale['id']):
            fail(409,'REFUND_ORDER_MISMATCH','Original Stripe PaymentIntent does not match the sale.')
        charge=await provider.retrieve_payment_charge(sale['provider_intent_id'])
        if (charge.get('id')!=sale['provider_payment_id'] or charge.get('payment_intent')!=sale['provider_intent_id']
                or charge.get('livemode') is not True or charge.get('paid') is not True
                or charge.get('status')!='succeeded' or charge.get('amount')!=amount or charge.get('currency')!='eur'
                or (not allow_pending and charge.get('refunds_pending') is not False)):
            fail(409,'REFUND_ORDER_MISMATCH','Original Stripe charge or refund balance requires review.')
        actual=charge.get('amount_refunded')
    if type(actual) is not int or not 0<=actual<=amount:
        fail(409,'REFUND_AMOUNT_UNVERIFIED','Original provider refund balance requires review.')
    return actual

async def execute_card_refund(return_id,body,user):
    row=await db.pos_returns.find_one({'id':return_id,'payment_method':'card'},{'_id':0})
    if not row:fail(404,'POS_RETURN_NOT_FOUND','Card return not found.')
    if row['status'] in ('submitting','processing','review_required','completed'):return view(row)
    if row['status']!='approved' or row['revision']!=body.revision or row.get('reviewed_by')!=user['id']:
        fail(403,'REFUND_APPROVER_REQUIRED','Only the independent refund approver can submit this request.')
    sale=await original_sale(row)
    provider=gateway(sale['provider'])
    baseline=await original_balance(sale,provider)
    if baseline!=sale.get('refunded_minor',0) or baseline+row['amount_total_minor']>sale['amount_total_minor']:
        fail(409,'REFUND_BALANCE_CHANGED','Reconcile the original provider balance before refunding.')
    request_id=digest('pos-card-refund:'+return_id)
    async def claim(session):
        await _policy(session,'card')
        current=await original_sale(row,session)
        if current.get('refunded_minor',0)!=baseline:
            fail(409,'REFUND_BALANCE_CHANGED','Original sale changed.')
        shift=await db.pos_shifts.find_one({'id':row['shift_id'],'status':'open','cashier_user_id':row['cashier_user_id']},{'_id':0},session=session)
        if not shift:fail(409,'POS_SHIFT_CHANGED','Return shift must remain open before submission.')
        locked=await db.pos_shifts.update_one({'id':shift['id'],'status':'open','revision':shift['revision']},{'$inc':{'revision':1}},session=session)
        if not locked.modified_count:fail(409,'POS_SHIFT_CHANGED','Return shift changed.')
        changed=await db.pos_returns.update_one({'id':return_id,'status':'approved','revision':body.revision},
            {'$set':{'status':'submitting','provider_request_id':request_id,'baseline_refunded_minor':baseline,
                'submitted_at':now()},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Return changed.')
        await audit(user,'pos.card_refund_submitting','pos_return',return_id,after={'provider':sale['provider']},session=session)
    await transaction(claim)
    try:
        submitted=await (provider.refund_order(sale['provider_order_id'],row['amount_total_minor'],'EUR',request_id)
            if sale['provider']=='revolut' else provider.refund_pos_payment(sale['provider_intent_id'],row['amount_total_minor'],'EUR',request_id))
        ref=submitted.get('provider_refund_id')
        if not isinstance(ref,str) or not ref:raise ValueError('Missing refund reference')
    except Exception:
        await db.pos_returns.update_one({'id':return_id,'status':'submitting'},{'$set':{
            'status':'review_required','error_code':'PROVIDER_ACCEPTANCE_UNCERTAIN'},'$inc':{'revision':1}})
        return view(await db.pos_returns.find_one({'id':return_id},{'_id':0}))
    await db.pos_returns.update_one({'id':return_id,'status':'submitting'},{'$set':{
        'status':'processing','provider_refund_id':ref},'$inc':{'revision':1}})
    return view(await db.pos_returns.find_one({'id':return_id},{'_id':0}))

def verify_refund_evidence(row,sale,ref,evidence):
    if (evidence.get('id')!=ref or evidence.get('currency')!='eur'
            or (evidence.get('metadata') or {}).get('rteq_refund_id')!=row.get('provider_request_id')):
        fail(409,'REFUND_ORDER_MISMATCH','Refund identity or request metadata differs.')
    if sale['provider']=='stripe':
        if (evidence.get('payment_intent')!=sale['provider_intent_id'] or evidence.get('charge')!=sale['provider_payment_id']
                or type(evidence.get('amount')) is not int or evidence.get('amount')!=row['amount_total_minor']):
            fail(409,'REFUND_ORDER_MISMATCH','Stripe refund differs from the original charge.')
        state=evidence.get('status')
        return 'completed' if state=='succeeded' else 'failed' if state in ('failed','canceled') else 'processing'
    if (evidence.get('provider_type')!='refund' or evidence.get('related_order_id')!=sale['provider_order_id']
            or evidence.get('livemode') is not True or evidence.get('amount_total')!=row['amount_total_minor']):
        fail(409,'REFUND_ORDER_MISMATCH','Revolut refund differs from the original order.')
    state=evidence.get('provider_state')
    return 'completed' if state=='completed' else 'failed' if state in ('failed','cancelled') else 'processing'

async def verify_card_refund(return_id,body,user):
    row=await db.pos_returns.find_one({'id':return_id,'payment_method':'card'},{'_id':0})
    if not row:fail(404,'POS_RETURN_NOT_FOUND','Card return not found.')
    if row['status'] in ('completed','failed'):return view(row)
    if row['status'] not in ('submitting','processing','review_required') or row['revision']!=body.revision:
        fail(409,'POS_RETURN_CHANGED','Reload the submitted refund.')
    ref=row.get('provider_refund_id') or body.provider_refund_id
    if not ref or (body.provider_refund_id and body.provider_refund_id!=ref):
        fail(409,'REFUND_REFERENCE_REQUIRED','Enter the exact provider refund reference.')
    sale=await original_sale(row)
    provider=gateway(sale['provider'])
    if provider.is_live() is not True:fail(409,'REFUND_MODE_MISMATCH','Original provider mode changed.')
    evidence=await (provider.retrieve_refund(ref) if sale['provider']=='stripe' else provider.retrieve(ref))
    state=verify_refund_evidence(row,sale,ref,evidence)
    cumulative=await original_balance(sale,provider,allow_pending=True) if state=='completed' else None
    if state=='completed' and cumulative!=row['baseline_refunded_minor']+row['amount_total_minor']:
        fail(409,'REFUND_BALANCE_CHANGED','Provider cumulative refund requires reconciliation.')
    async def commit(session):
        current=await db.pos_returns.find_one({'id':return_id,'payment_method':'card'},{'_id':0},session=session)
        if current['status'] in ('completed','failed'):return view(current)
        if current['revision']!=body.revision or current.get('provider_refund_id') not in (None,ref):
            fail(409,'POS_RETURN_CHANGED','Refund state changed.')
        if await db.pos_returns.find_one({'id':{'$ne':return_id},'provider':sale['provider'],'provider_refund_id':ref},{'_id':1},session=session):
            fail(409,'REFUND_REFERENCE_REUSED','Refund reference already belongs to another return.')
        values={'status':state,'provider_refund_id':ref,'verified_at':now()}
        if state=='completed':
            original=await original_sale(current,session)
            if original.get('refunded_minor',0)!=current['baseline_refunded_minor']:
                fail(409,'REFUND_BALANCE_CHANGED','Original sale changed.')
            stamp=now()
            await restock_return(current,user,session,stamp)
            changed=await db.pos_transactions.update_one({'id':original['id'],'status':'completed'},
                {'$set':{'refunded_minor':cumulative},'$inc':{'return_revision':1}},session=session)
            if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Original sale changed.')
            changed=await db.pos_shifts.update_one({'id':current['shift_id'],'status':{'$in':['open','closed']},'cashier_user_id':current['cashier_user_id']},
                {'$inc':{'card_refunds_minor':current['amount_total_minor'],'revision':1}},session=session)
            if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Return shift requires review.')
            values.update(completed_at=stamp,accounting_status='review_required',fiscal_correction_status='review_required')
        changed=await db.pos_returns.update_one({'id':return_id,'revision':body.revision,'status':current['status']},
            {'$set':values,'$unset':{'error_code':''},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Return changed.')
        await audit(user,'pos.card_refund_'+state,'pos_return',return_id,after={'provider':sale['provider'],'reference':ref},session=session)
        return view({**current,**values,'revision':body.revision+1})
    return await transaction(commit)
