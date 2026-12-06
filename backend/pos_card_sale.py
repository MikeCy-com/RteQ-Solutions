"""Revolut terminal checkout: reserve stock before pushing payment, settle only after capture."""
from uuid import UUID
import os
from pydantic import Field
from core import Input,db,document,now,fail,audit,transaction,digest
from payment_gateway import gateway
from pos_cash_sale import CASH_GATES,_configuration,_cart_context,_priced_lines,_fingerprint,reserve_pos_coupon,settle_pos_coupon
from datetime import datetime
from zoneinfo import ZoneInfo
import re

class CardStart(Input):
    revision:int=Field(strict=True,ge=1)
    request_id:UUID
    quote_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_total_minor:int=Field(strict=True,gt=0,le=10000000000)

async def _card_gate(session=None, *, provider_id='revolut'):
    row=await db.launch_approvals.find_one({'gate':'pos_revolut_checkout' if provider_id=='revolut' else 'pos_stripe_terminal_checkout','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
    if not row:fail(503,'POS_CARD_GATED','Card checkout requires approved provider and operational certification.')

def public_sale(row):
    return {k:row.get(k) for k in ('id','cart_id','status','payment_status','amount_total_minor','currency',
        'provider','provider_order_id','provider_intent_id','receipt_id','error_code','provider_phase')}

async def reserve_card(cart_id,body,user, *, provider_id='revolut'):
    if provider_id not in ('stripe','revolut'):fail(422,'POS_PROVIDER_INVALID','Unsupported POS provider.')
    key=digest('pos-card:'+cart_id+':'+user['id']+':'+str(body.request_id))
    fingerprint=digest(body.model_dump_json())
    async def commit(session):
        existing=await db.pos_transactions.find_one({'cart_id':cart_id,'cashier_user_id':user['id']},{'_id':0},session=session)
        if existing:
            if existing.get('request_key')!=key or existing.get('request_hash')!=fingerprint or existing.get('provider')!=provider_id:
                fail(409,'POS_ALREADY_STARTED','Resolve the existing sale before starting another payment.')
            return existing
        await _card_gate(session,provider_id=provider_id)
        rules,issuer,evidence=await _configuration(session)
        cart,shift,terminal,location=await _cart_context(cart_id,user,body.revision,session)
        if terminal.get('payment_provider')!=provider_id:
            fail(409,'POS_TERMINAL_NOT_BOUND','Configure the chosen provider for this register.')
        if provider_id=='revolut' and (not terminal.get('revolut_terminal_id') or not terminal.get('revolut_location_id')):
            fail(409,'POS_TERMINAL_NOT_BOUND','Pair a Revolut Terminal before card checkout.')
        if provider_id=='stripe' and not terminal.get('stripe_location_id'):
            fail(409,'POS_TERMINAL_NOT_BOUND','Configure an approved Stripe Terminal location.')
        if await db.pos_transactions.find_one({'terminal_id':terminal['id'],'status':'pending_provider_payment'}, {'_id':0,'id':1},session=session):
            fail(409,'POS_CARD_PAYMENT_PENDING','Resolve the existing terminal payment first.')
        lines,promotion=await _priced_lines(cart,rules,session,lock=True)
        total=sum(x['total_minor'] for x in lines)
        if total!=body.expected_total_minor or body.quote_fingerprint!=_fingerprint(cart,lines,issuer,evidence,promotion):
            fail(409,'POS_QUOTE_CHANGED','Review the current price and tax quote.')
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        if not await db.invoice_sequences.find_one({'series_id':f'POS-{year}','status':'active','year':year},{'_id':0,'series_id':1},session=session):
            fail(503,'POS_RECEIPT_SERIES_REQUIRED','Approved active receipt series required.')
        sale=document(cart_id=cart_id,terminal_id=terminal['id'],terminal_name=terminal['name'],shift_id=shift['id'],
            cashier_user_id=user['id'],inventory_location_id=location['id'],customer_id=cart.get('customer_id'),
            customer_snapshot=cart.get('customer_snapshot'),dealer_org_id=cart.get('dealer_org_id'),lines=lines,
            currency='EUR',payment_method='card',provider=provider_id,provider_terminal_id=terminal.get('revolut_terminal_id') if provider_id=='revolut' else None,
            provider_location_id=terminal['revolut_location_id'] if provider_id=='revolut' else terminal['stripe_location_id'],subtotal_minor=sum(x['subtotal_minor'] for x in lines),
            tax_minor=sum(x['tax_minor'] for x in lines),amount_total_minor=total,tax_status='approved',
            issuer_snapshot=issuer,tax_evidence_reference=evidence,status='pending_provider_payment',
            payment_status='pending',provider_phase='ready',request_key=key,request_hash=fingerprint,
            promotion_snapshot=promotion,manual_discount=cart.get('manual_discount') if cart.get('manual_discount',{}).get('status')=='approved' else None,
            discount_minor=sum(x.get('discount_minor',0) for x in lines))
        await reserve_pos_coupon(sale,session)
        for line in sorted(lines,key=lambda x:x['stock_key']):
            account=await db.inventory_accounts.find_one({'stock_key':line['stock_key'],'location_id':location['id']},{'_id':0},session=session)
            if not account or account['on_hand']-account['reserved']<line['quantity']:
                fail(409,'POS_STOCK_UNAVAILABLE','Insufficient unreserved stock.')
            changed=await db.inventory_accounts.update_one({'id':account['id'],'revision':account['revision']},
                {'$inc':{'reserved':line['quantity'],'revision':1}},session=session)
            if not changed.modified_count:fail(409,'VERSION_CONFLICT','Stock changed.')
        changed=await db.pos_shifts.update_one({'id':shift['id'],'status':'open','revision':shift['revision']},
            {'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Shift changed.')
        changed=await db.pos_carts.update_one({'id':cart_id,'status':'draft','revision':body.revision},
            {'$set':{'status':'payment_pending','transaction_id':sale['id'],'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Sale draft changed.')
        await db.pos_transactions.insert_one(sale.copy(),session=session)
        await audit(user,'pos.card_reserved','pos_transaction',sale['id'],after={'total_minor':total},session=session)
        return sale
    return await transaction(commit)

async def start_card(cart_id,body,user):
    await _card_gate()
    provider=gateway('revolut')
    if not provider.is_live() or os.environ.get('REVOLUT_PARITY_LIVE_APPROVED')!='1':fail(503,'POS_CARD_LIVE_REQUIRED','Certified live merchant configuration is required for sale settlement.')
    sale=await reserve_card(cart_id,body,user)
    # Claim the provider operation once. A lost response must not trigger a second terminal push.
    changed=await db.pos_transactions.update_one({'id':sale['id'],'status':'pending_provider_payment','provider_phase':'ready'},
        {'$set':{'provider_phase':'creating_order','updated_at':now()}})
    if not changed.modified_count:
        return public_sale(await db.pos_transactions.find_one({'id':sale['id']},{'_id':0}))
    try:
        merchant=await provider.create_pos_merchant_order(sale,sale['provider_location_id'])
        if merchant.get('livemode') is not True:raise ValueError('Provider mode mismatch')
        ref=merchant['order_id']
        changed=await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':'creating_order'},
            {'$set':{'provider_order_id':ref,'provider_phase':'pushing_intent','updated_at':now()}})
        if not changed.modified_count:raise ValueError('Sale state changed')
        intent=await provider.push_pos_payment(ref,sale['provider_terminal_id'],sale['amount_total_minor'])
        if intent.get('order_id')!=ref or intent.get('terminal_id')!=sale['provider_terminal_id'] or intent.get('amount_minor')!=sale['amount_total_minor']:
            raise ValueError('Terminal intent mismatch')
        await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':'pushing_intent'},
            {'$set':{'provider_intent_id':intent['id'],'provider_phase':'awaiting_capture','updated_at':now()}})
    except Exception:
        await db.pos_transactions.update_one({'id':sale['id'],'provider_phase':{'$in':['creating_order','pushing_intent']}},
            {'$set':{'provider_phase':'review_required','error_code':'PROVIDER_ACCEPTANCE_UNCERTAIN','updated_at':now()}})
    return public_sale(await db.pos_transactions.find_one({'id':sale['id']},{'_id':0}))

def verify_order(sale,order):
    if (order.get('id')!=sale.get('provider_order_id') or order.get('livemode') is not True
            or order.get('provider_type')!='payment' or order.get('currency')!='eur'
            or order.get('amount_total')!=sale['amount_total_minor']
            or (order.get('metadata') or {}).get('rteq_pos_sale_id')!=sale['id']):
        fail(409,'POS_PROVIDER_MISMATCH','Provider order does not match the reserved sale.')

async def settle_card(sale,user,payment_id, *, manager=False):
    async def commit(session):
        row=await db.pos_transactions.find_one({'id':sale['id'],**({} if manager else {'cashier_user_id':user['id']})},{'_id':0},session=session)
        if not row:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
        if row.get('status')=='completed':
            return public_sale(row)
        if row.get('status')!='pending_provider_payment' or row.get('provider_intent_id')!=sale['provider_intent_id']:
            fail(409,'POS_PAYMENT_CHANGED','Sale changed.')
        if await db.pos_transactions.find_one({'id':{'$ne':row['id']},'provider_payment_id':payment_id},{'_id':0,'id':1},session=session):
            fail(409,'POS_PAYMENT_REUSED','Payment is already associated with another sale.')
        stamp=now()
        for line in sorted(row['lines'],key=lambda x:x['stock_key']):
            account=await db.inventory_accounts.find_one({'stock_key':line['stock_key'],'location_id':row['inventory_location_id']},{'_id':0},session=session)
            if not account or account['reserved']<line['quantity'] or account['on_hand']<account['reserved']:
                fail(409,'POS_RESERVATION_REVIEW','Reserved stock requires review.')
            changed=await db.inventory_accounts.update_one({'id':account['id'],'revision':account['revision']},
                {'$inc':{'reserved':-line['quantity'],'on_hand':-line['quantity'],'revision':1}},session=session)
            if not changed.modified_count:fail(409,'VERSION_CONFLICT','Stock changed.')
            await db.inventory_movements.insert_one(document(stock_key=line['stock_key'],location_id=row['inventory_location_id'],
                product_id=line['product_id'],variant_id=line.get('variant_id'),movement_type='pos_sale',
                quantity_delta=-line['quantity'],quantity_before=account['on_hand'],quantity_after=account['on_hand']-line['quantity'],
                reason='Verified POS card sale',actor_user_id=user['id'],pos_transaction_id=row['id'],
                request_key=digest(row['request_key']+':'+line['stock_key'])),session=session)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        series=await db.invoice_sequences.find_one({'series_id':f'POS-{year}','status':'active','year':year},{'_id':0},session=session)
        if not series:fail(503,'POS_RECEIPT_SERIES_REQUIRED','Receipt series unavailable.')
        seq,width,prefix=series.get('next_sequence'),series.get('number_width'),series.get('prefix')
        if type(seq) is not int or seq<1 or type(width) is not int or not 1<=width<=12 or not isinstance(prefix,str) or not re.fullmatch(r'[A-Z0-9]{1,12}',prefix):
            fail(409,'POS_RECEIPT_SERIES_INVALID','Receipt numbering requires review.')
        number=f'{prefix}-{year}-{seq:0{width}d}'
        if await db.pos_receipts.find_one({'receipt_no':number},{'_id':0,'id':1},session=session):
            fail(409,'POS_RECEIPT_SERIES_INVALID','Receipt number already exists.')
        changed=await db.invoice_sequences.update_one({'series_id':series['series_id'],'status':'active','next_sequence':seq},
            {'$inc':{'next_sequence':1}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Receipt series changed.')
        receipt=document(transaction_id=row['id'],cart_id=row['cart_id'],receipt_no=number,issued_at=stamp,
            issuer_snapshot=row['issuer_snapshot'],customer_id=row.get('customer_id'),customer_snapshot=row.get('customer_snapshot'),
            terminal_id=row['terminal_id'],terminal_name=row['terminal_name'],
            shift_id=row['shift_id'],cashier_user_id=row['cashier_user_id'],currency='EUR',lines=row['lines'],
            subtotal_minor=row['subtotal_minor'],tax_minor=row['tax_minor'],amount_total_minor=row['amount_total_minor'],
            payment_method='card',provider=row['provider'],provider_payment_id=payment_id)
        changed=await db.pos_shifts.update_one({'id':row['shift_id'],'status':'open','cashier_user_id':row['cashier_user_id']},
            {'$inc':{'card_sales_minor':row['amount_total_minor'],'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Shift requires review.')
        changed=await db.pos_carts.update_one({'id':row['cart_id'],'status':'payment_pending','transaction_id':row['id']},
            {'$set':{'status':'finalized','receipt_id':receipt['id'],'updated_at':stamp},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Sale draft changed.')
        values={'status':'completed','payment_status':'paid','provider_phase':'settled','provider_payment_id':payment_id,
            'receipt_id':receipt['id'],'paid_at':stamp,'accounting_status':'review_required'}
        changed=await db.pos_transactions.update_one({'id':row['id'],'status':'pending_provider_payment'},
            {'$set':values},session=session)
        if not changed.modified_count:fail(409,'POS_PAYMENT_CHANGED','Sale changed.')
        receipt.update(discount_minor=row.get('discount_minor',0),promotion_code=(row.get('promotion_snapshot') or {}).get('code'),
            discount_source='manual' if row.get('manual_discount') else 'coupon' if row.get('promotion_snapshot') else None)
        await settle_pos_coupon(row,'redeemed',session)
        await db.pos_receipts.insert_one(receipt.copy(),session=session)
        await audit(user,'pos.card_sale_completed','pos_transaction',row['id'],after={'receipt_no':number,'total_minor':row['amount_total_minor']},session=session)
        return public_sale({**row,**values})
    return await transaction(commit)

async def check_card(sale_id,user, *, manager=False):
    sale=await db.pos_transactions.find_one({'id':sale_id,**({} if manager else {'cashier_user_id':user['id']}),'payment_method':'card'},{'_id':0})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
    if sale['status']!='pending_provider_payment' or not sale.get('provider_intent_id'):
        return public_sale(sale)
    if sale.get('provider')=='stripe':
        from pos_stripe_terminal import verify_stripe_sale
        return await verify_stripe_sale(sale,user,manager=manager)
    provider=gateway('revolut')
    if not provider.is_live():fail(503,'POS_CARD_LIVE_REQUIRED','Provider mode changed.')
    intent=await provider.pos_intent_status(sale['provider_intent_id'])
    if (intent.get('id')!=sale['provider_intent_id'] or intent.get('order_id')!=sale['provider_order_id']
            or intent.get('terminal_id')!=sale['provider_terminal_id'] or intent.get('amount_minor')!=sale['amount_total_minor']
            or intent.get('currency')!='EUR'):
        fail(409,'POS_PROVIDER_MISMATCH','Terminal intent does not match the sale.')
    order=await provider.retrieve(sale['provider_order_id'])
    verify_order(sale,order)
    if intent.get('state')=='completed':
        payment=await provider.pos_payment_status(intent['payment_id'],sale['amount_total_minor'],'EUR')
        if payment.get('payment_id')!=intent['payment_id']:
            fail(409,'POS_PROVIDER_MISMATCH','Payment identity does not match the terminal intent.')
        if payment.get('verified') is True and payment.get('order_id')==sale['provider_order_id'] and order.get('provider_state')=='completed' and order.get('refunded_amount',0)==0:
            return await settle_card(sale,user,intent['payment_id'],manager=manager)
    # Do not release stock on ambiguous/failed intent alone; retain for verified cancellation review.
    return public_sale(sale)


class CardCancel(Input):
    reason:str=Field(min_length=5,max_length=500)


class CardRecover(Input):
    provider_order_id:UUID
    provider_intent_id:UUID
    reason:str=Field(min_length=5,max_length=500)


def verify_intent(sale,intent):
    if (intent.get('id')!=sale.get('provider_intent_id')
            or intent.get('order_id')!=sale.get('provider_order_id')
            or intent.get('terminal_id')!=sale.get('provider_terminal_id')
            or type(intent.get('amount_minor')) is not int
            or intent['amount_minor']!=sale['amount_total_minor']
            or intent.get('currency')!='EUR'):
        fail(409,'POS_PROVIDER_MISMATCH','Terminal intent does not match the reserved sale.')


async def _release_cancelled(sale,user,reason,evidence, *, manager=False):
    """Never use for an ambiguous external attempt. Preserve the cancelled cart."""
    async def commit(session):
        query={'id':sale['id'],'payment_method':'card',**({} if manager else {'cashier_user_id':user['id']})}
        row=await db.pos_transactions.find_one(query,{'_id':0},session=session)
        if not row:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
        if row['status']=='cancelled':return public_sale(row)
        if row['status']!='pending_provider_payment' or row.get('provider_phase') not in ('cancelling','ready'):
            fail(409,'POS_PAYMENT_CHANGED','Sale state changed.')
        if row.get('provider_order_id')!=sale.get('provider_order_id') or row.get('provider_intent_id')!=sale.get('provider_intent_id'):
            fail(409,'POS_PAYMENT_CHANGED','Provider references changed.')
        if evidence=='not_submitted':
            if row.get('provider_phase')!='ready' or row.get('provider_order_id') or row.get('provider_intent_id'):
                fail(409,'POS_PAYMENT_CHANGED','Provider submission may have started.')
        elif evidence not in ('provider_order_cancelled','stripe_intent_cancelled'):
            fail(409,'POS_CANCEL_UNVERIFIED','Cancellation evidence is required.')
        stamp=now()
        # Claim final state first in the same transaction, conflicting with capture settlement.
        values={'status':'cancelled','payment_status':'cancelled','provider_phase':'cancelled',
            'cancelled_at':stamp,'cancelled_by':user['id'],'cancellation_reason':reason,
            'cancellation_evidence':evidence,'updated_at':stamp}
        saved=await db.pos_transactions.update_one({**query,'status':'pending_provider_payment',
            'provider_phase':row['provider_phase']},{'$set':values,'$unset':{'error_code':''}},session=session)
        if not saved.modified_count:fail(409,'POS_PAYMENT_CHANGED','Sale state changed.')
        for line in sorted(row['lines'],key=lambda x:x['stock_key']):
            account=await db.inventory_accounts.find_one({'stock_key':line['stock_key'],
                'location_id':row['inventory_location_id']},{'_id':0},session=session)
            if not account or account['reserved']<line['quantity'] or account['on_hand']<account['reserved']:
                fail(409,'POS_RESERVATION_REVIEW','Reserved stock requires review.')
            changed=await db.inventory_accounts.update_one({'id':account['id'],'revision':account['revision']},
                {'$inc':{'reserved':-line['quantity'],'revision':1},'$set':{'updated_at':stamp,'updated_by':user['id']}},session=session)
            if not changed.modified_count:fail(409,'VERSION_CONFLICT','Stock changed.')
        changed=await db.pos_carts.update_one({'id':row['cart_id'],'status':'payment_pending','transaction_id':row['id']},
            {'$set':{'status':'abandoned','updated_at':stamp,'abandoned_at':stamp,'abandoned_by':user['id']},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Sale cart changed.')
        changed=await db.pos_shifts.update_one({'id':row['shift_id'],'status':'open','cashier_user_id':row['cashier_user_id']},
            {'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Shift requires review.')
        await settle_pos_coupon(row,'released',session)
        await audit(user,'pos.card_sale_cancelled','pos_transaction',row['id'],
            after={'reason':reason,'evidence':evidence,'amount_minor':row['amount_total_minor']},session=session)
        return public_sale({**row,**values,'error_code':None})
    return await transaction(commit)


async def cancel_card(sale_id,body,user, *, manager=False):
    scope={'id':sale_id,'payment_method':'card',**({} if manager else {'cashier_user_id':user['id']})}
    sale=await db.pos_transactions.find_one(scope,{'_id':0})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
    if sale['status']=='cancelled':return public_sale(sale)
    if sale['status']!='pending_provider_payment':fail(409,'POS_ALREADY_SETTLED','A captured sale cannot be cancelled.')
    if sale['provider_phase']=='ready' and not sale.get('provider_order_id') and not sale.get('provider_intent_id'):
        return await _release_cancelled(sale,user,body.reason,'not_submitted',manager=manager)
    if sale.get('provider')=='stripe':
        from pos_stripe_terminal import cancel_stripe_sale
        return await cancel_stripe_sale(sale,body,user,manager=manager)
    if not sale.get('provider_order_id') or not sale.get('provider_intent_id') or sale.get('provider_phase') not in ('awaiting_capture','review_required','cancelling'):
        fail(409,'POS_REFERENCE_REVIEW','Recover the exact provider order and intent before cancellation.')
    provider=gateway('revolut')
    if provider.is_live() is not True:fail(503,'POS_CARD_LIVE_REQUIRED','Provider mode changed.')
    # Never cancel a completed intent or authorised/paid order based on a UI state.
    intent=await provider.pos_intent_status(sale['provider_intent_id'])
    verify_intent(sale,intent)
    order=await provider.retrieve(sale['provider_order_id'])
    verify_order(sale,order)
    if intent.get('state')=='completed' or order.get('provider_state') in ('authorised','completed'):
        fail(409,'POS_PAYMENT_REVIEW','Verify or resolve the existing payment; it may already be authorised.')
    if intent.get('state')=='processing' or order.get('provider_state')=='processing':
        fail(409,'POS_CANCEL_UNVERIFIED','Terminal payment is processing; verify the final state before cancellation.')
    if intent.get('state') not in ('pending','failed','cancelled') or order.get('provider_state') not in ('pending','failed','cancelled'):
        fail(409,'POS_CANCEL_UNVERIFIED','Provider state requires review.')
    # A previous ambiguous cancellation can be verified, but never resubmitted blindly.
    if sale['provider_phase']=='cancelling':
        if intent['state'] not in ('failed','cancelled') or order['provider_state']!='cancelled':
            fail(409,'POS_CANCEL_REVIEW','Cancellation is uncertain; resolve it in the provider and verify again.')
    else:
        claimed=await db.pos_transactions.update_one({**scope,'status':'pending_provider_payment',
            'provider_phase':sale['provider_phase'],'provider_order_id':sale['provider_order_id'],
            'provider_intent_id':sale['provider_intent_id']},
            {'$set':{'provider_phase':'cancelling','cancel_requested_at':now(),'cancel_requested_by':user['id'],
                     'cancel_reason':body.reason}})
        if not claimed.modified_count:fail(409,'POS_PAYMENT_CHANGED','Sale changed; reload.')
        try:
            if intent['state']=='pending':
                await provider.cancel_pos_intent(sale['provider_intent_id'])
            intent=await provider.pos_intent_status(sale['provider_intent_id'])
            verify_intent(sale,intent)
            if intent['state'] not in ('failed','cancelled'):
                fail(409,'POS_CANCEL_UNVERIFIED','Terminal intent is not terminally unpaid.')
            order=await provider.retrieve(sale['provider_order_id'])
            verify_order(sale,order)
            if order['provider_state']=='pending':
                await provider.expire(sale['provider_order_id'])
            elif order['provider_state']!='cancelled':
                fail(409,'POS_CANCEL_UNVERIFIED','Provider order requires cancellation review.')
        except Exception:
            # Remain cancelling. Operator must verify, not issue another payment.
            await db.pos_transactions.update_one({**scope,'provider_phase':'cancelling'},
                {'$set':{'error_code':'CANCEL_ACCEPTANCE_UNCERTAIN'}})
            raise
    intent=await provider.pos_intent_status(sale['provider_intent_id'])
    verify_intent(sale,intent)
    order=await provider.retrieve(sale['provider_order_id'])
    verify_order(sale,order)
    if intent['state'] not in ('failed','cancelled') or order['provider_state']!='cancelled' or order.get('refunded_amount',0)!=0:
        fail(409,'POS_CANCEL_UNVERIFIED','A terminally cancelled unpaid order is required before releasing stock.')
    return await _release_cancelled(sale,user,body.reason,'provider_order_cancelled',manager=manager)


async def recover_card(sale_id,body,user):
    """Manager supplies references only; provider identity must prove both."""
    sale=await db.pos_transactions.find_one({'id':sale_id,'payment_method':'card',
        'status':'pending_provider_payment'},{'_id':0})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Pending sale not found.')
    if sale.get('provider')!='revolut':fail(409,'POS_PROVIDER_MISMATCH','Use the original provider recovery workflow.')
    if sale.get('provider_phase') not in ('creating_order','pushing_intent','review_required','awaiting_capture','cancelling'):
        fail(409,'POS_REFERENCE_REVIEW','Sale is not eligible for reference recovery.')
    # An external call might still be running. Never recover a live submission phase.
    if sale['provider_phase'] in ('creating_order','pushing_intent'):
        fail(409,'POS_REFERENCE_REVIEW','Submission is in progress or stranded; investigate without starting a second charge.')
    order_id,intent_id=str(body.provider_order_id),str(body.provider_intent_id)
    if sale.get('provider_order_id') not in (None,order_id) or sale.get('provider_intent_id') not in (None,intent_id):
        fail(409,'POS_PROVIDER_MISMATCH','Saved provider references cannot be replaced.')
    provider=gateway('revolut')
    if provider.is_live() is not True:fail(503,'POS_CARD_LIVE_REQUIRED','Provider mode changed.')
    candidate={**sale,'provider_order_id':order_id,'provider_intent_id':intent_id}
    verify_order(candidate,await provider.retrieve(order_id))
    verify_intent(candidate,await provider.pos_intent_status(intent_id))
    async def commit(session):
        row=await db.pos_transactions.find_one({'id':sale_id,'status':'pending_provider_payment'},{'_id':0},session=session)
        if not row or row.get('provider_phase')!=sale['provider_phase'] or row.get('provider_order_id')!=sale.get('provider_order_id') or row.get('provider_intent_id')!=sale.get('provider_intent_id'):
            fail(409,'POS_PAYMENT_CHANGED','Sale changed.')
        if await db.pos_transactions.find_one({'id':{'$ne':sale_id},'$or':[{'provider_order_id':order_id},{'provider_intent_id':intent_id}]},{'_id':0,'id':1},session=session):
            fail(409,'POS_PAYMENT_REUSED','References already belong to another sale.')
        values={'provider_order_id':order_id,'provider_intent_id':intent_id,
            'provider_phase':'cancelling' if row['provider_phase']=='cancelling' else 'awaiting_capture','updated_at':now()}
        changed=await db.pos_transactions.update_one({'id':sale_id,'status':'pending_provider_payment','provider_phase':row['provider_phase']},
            {'$set':values,'$unset':{'error_code':''}},session=session)
        if not changed.modified_count:fail(409,'POS_PAYMENT_CHANGED','Sale changed.')
        await audit(user,'pos.card_references_recovered','pos_transaction',sale_id,after={'reason':body.reason,'order_id':order_id,'intent_id':intent_id},session=session)
        return public_sale({**row,**values,'error_code':None})
    return await transaction(commit)
