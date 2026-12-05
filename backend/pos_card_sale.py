"""Revolut terminal checkout: reserve stock before pushing payment, settle only after capture."""
from uuid import UUID
import os
from pydantic import Field
from core import Input,db,document,now,fail,audit,transaction,digest
from payment_gateway import gateway
from pos_cash_sale import CASH_GATES,_configuration,_cart_context,_priced_lines,_fingerprint
from datetime import datetime
from zoneinfo import ZoneInfo
import re

class CardStart(Input):
    revision:int=Field(strict=True,ge=1)
    request_id:UUID
    quote_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_total_minor:int=Field(strict=True,gt=0,le=10000000000)

async def _card_gate(session=None):
    row=await db.launch_approvals.find_one({'gate':'pos_revolut_checkout','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
    if not row:fail(503,'POS_CARD_GATED','Revolut terminal checkout requires approved operational certification.')

def public_sale(row):
    return {k:row.get(k) for k in ('id','cart_id','status','payment_status','amount_total_minor','currency',
        'provider_order_id','provider_intent_id','receipt_id','error_code','provider_phase')}

async def reserve_card(cart_id,body,user):
    key=digest('pos-card:'+cart_id+':'+user['id']+':'+str(body.request_id))
    fingerprint=digest(body.model_dump_json())
    async def commit(session):
        existing=await db.pos_transactions.find_one({'cart_id':cart_id,'cashier_user_id':user['id']},{'_id':0},session=session)
        if existing:
            if existing.get('request_key')!=key or existing.get('request_hash')!=fingerprint:
                fail(409,'POS_ALREADY_STARTED','Resolve the existing sale before starting another payment.')
            return existing
        await _card_gate(session)
        rules,issuer,evidence=await _configuration(session)
        cart,shift,terminal,location=await _cart_context(cart_id,user,body.revision,session)
        if terminal.get('payment_provider')!='revolut' or not terminal.get('revolut_terminal_id') or not terminal.get('revolut_location_id'):
            fail(409,'POS_TERMINAL_NOT_BOUND','Pair a Revolut Terminal before card checkout.')
        if await db.pos_transactions.find_one({'terminal_id':terminal['id'],'status':'pending_provider_payment'}, {'_id':0,'id':1},session=session):
            fail(409,'POS_CARD_PAYMENT_PENDING','Resolve the existing terminal payment first.')
        lines=await _priced_lines(cart,rules,session,lock=True)
        total=sum(x['total_minor'] for x in lines)
        if total!=body.expected_total_minor or body.quote_fingerprint!=_fingerprint(cart,lines,issuer,evidence):
            fail(409,'POS_QUOTE_CHANGED','Review the current price and tax quote.')
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        if not await db.invoice_sequences.find_one({'series_id':f'POS-{year}','status':'active','year':year},{'_id':0,'series_id':1},session=session):
            fail(503,'POS_RECEIPT_SERIES_REQUIRED','Approved active receipt series required.')
        sale=document(cart_id=cart_id,terminal_id=terminal['id'],terminal_name=terminal['name'],shift_id=shift['id'],
            cashier_user_id=user['id'],inventory_location_id=location['id'],customer_id=None,lines=lines,
            currency='EUR',payment_method='card',provider='revolut',provider_terminal_id=terminal['revolut_terminal_id'],
            provider_location_id=terminal['revolut_location_id'],subtotal_minor=sum(x['subtotal_minor'] for x in lines),
            tax_minor=sum(x['tax_minor'] for x in lines),amount_total_minor=total,tax_status='approved',
            issuer_snapshot=issuer,tax_evidence_reference=evidence,status='pending_provider_payment',
            payment_status='pending',provider_phase='ready',request_key=key,request_hash=fingerprint)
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

async def settle_card(sale,user,payment_id):
    async def commit(session):
        row=await db.pos_transactions.find_one({'id':sale['id'],'cashier_user_id':user['id']},{'_id':0},session=session)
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
            issuer_snapshot=row['issuer_snapshot'],terminal_id=row['terminal_id'],terminal_name=row['terminal_name'],
            shift_id=row['shift_id'],cashier_user_id=user['id'],currency='EUR',lines=row['lines'],
            subtotal_minor=row['subtotal_minor'],tax_minor=row['tax_minor'],amount_total_minor=row['amount_total_minor'],
            payment_method='card',provider='revolut',provider_payment_id=payment_id)
        changed=await db.pos_shifts.update_one({'id':row['shift_id'],'status':'open','cashier_user_id':user['id']},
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
        await db.pos_receipts.insert_one(receipt.copy(),session=session)
        await audit(user,'pos.card_sale_completed','pos_transaction',row['id'],after={'receipt_no':number,'total_minor':row['amount_total_minor']},session=session)
        return public_sale({**row,**values})
    return await transaction(commit)

async def check_card(sale_id,user):
    sale=await db.pos_transactions.find_one({'id':sale_id,'cashier_user_id':user['id'],'payment_method':'card'},{'_id':0})
    if not sale:fail(404,'POS_SALE_NOT_FOUND','Sale not found.')
    if sale['status']=='completed' or not sale.get('provider_intent_id'):
        return public_sale(sale)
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
            return await settle_card(sale,user,intent['payment_id'])
    # Do not release stock on ambiguous/failed intent alone; retain for verified cancellation review.
    return public_sale(sale)
