"""Receipt-bound cash returns with exact cumulative line allocation.

Request and independent review precede confirmation of physically returned cash.
No card refund, bank transfer, credit note or new sale is created here.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import UUID
from typing import Literal
import re
from pydantic import Field
from core import Input,db,document,now,fail,audit,transaction,digest,permissions
from shop_inventory import stock_key

class ReturnLine(Input):
    line_id:str=Field(min_length=1,max_length=100)
    quantity:int=Field(strict=True,ge=1,le=10000)
    disposition:Literal['restock','do_not_restock']
    condition_note:str=Field(min_length=5,max_length=500)

class CashReturnRequest(Input):
    request_id:UUID
    shift_id:str=Field(min_length=1,max_length=100)
    lines:list[ReturnLine]=Field(min_length=1,max_length=100)
    reason:str=Field(min_length=5,max_length=500)

class CashReturnReview(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=500)

class CashReturnConfirm(Input):
    revision:int=Field(strict=True,ge=1)
    confirmed_cash_minor:int=Field(strict=True,gt=0,le=10000000000)

def allocate_lines(receipt,requests,prior):
    """Cumulative proportional allocation ensures the last unit absorbs rounding."""
    used={}
    for row in prior:
        for line in row['lines']:
            key=line['line_id']
            used[key]=used.get(key,0)+line['quantity']
    by_id={x['id']:x for x in receipt['lines']}
    seen=set()
    result=[]
    for req in requests:
        if req.line_id in seen or req.line_id not in by_id:
            fail(422,'POS_RETURN_LINE_INVALID','Select distinct original receipt lines.')
        seen.add(req.line_id)
        line=by_id[req.line_id]
        qty=line['quantity']
        before=used.get(req.line_id,0)
        after=before+req.quantity
        if type(qty) is not int or qty<1 or before<0 or after>qty:
            fail(409,'POS_RETURN_QUANTITY','Return quantity exceeds the remaining purchased quantity.')
        if any(type(line.get(k)) is not int or line[k]<0 for k in ('subtotal_minor','tax_minor','total_minor')) or line['subtotal_minor']+line['tax_minor']!=line['total_minor']:
            fail(409,'POS_RETURN_RECEIPT_INVALID','Original receipt amounts require review.')
        net=line['subtotal_minor']*after//qty-line['subtotal_minor']*before//qty
        tax=line['tax_minor']*after//qty-line['tax_minor']*before//qty
        if net+tax<=0:fail(409,'POS_RETURN_AMOUNT_INVALID','Returned units have no refundable amount.')
        result.append({'line_id':req.line_id,'product_id':line['product_id'],'variant_id':line.get('variant_id'),
            'name':line['name'],'quantity':req.quantity,'disposition':req.disposition,
            'condition_note':req.condition_note,'subtotal_minor':net,'tax_minor':tax,'total_minor':net+tax})
    return result

async def _policy(session, method='cash'):
    gate=await db.launch_approvals.find_one({'gate':'pos_cash_returns' if method=='cash' else 'pos_card_returns','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0},session=session)
    if not gate:fail(503,'POS_RETURN_GATED','Approved cash return and fiscal correction policy required.')
    return gate

async def _shift(shift_id,user,session):
    row=await db.pos_shifts.find_one({'id':shift_id,'cashier_user_id':user['id'],'status':'open'},{'_id':0},session=session)
    if not row:fail(409,'POS_SHIFT_CHANGED','An open cashier shift is required.')
    return row

def view(row):
    return {k:v for k,v in row.items() if k not in ('_id','request_key','request_hash')}

async def request_cash_return(receipt_id,body,user, *, method='cash'):
    if method not in ('cash','card'):fail(422,'POS_RETURN_METHOD','Unsupported return method.')
    key=digest('pos-return:'+receipt_id+':'+user['id']+':'+str(body.request_id))
    fingerprint=digest(body.model_dump_json())
    async def commit(session):
        existing=await db.pos_returns.find_one({'request_key':key},{'_id':0},session=session)
        if existing:
            if existing['request_hash']!=fingerprint or existing.get('payment_method','cash')!=method:fail(409,'REQUEST_CONFLICT','Return request differs.')
            return view(existing)
        await _policy(session,method)
        shift=await _shift(body.shift_id,user,session)
        receipt=await db.pos_receipts.find_one({'id':receipt_id,'payment_method':method,'currency':'EUR'},{'_id':0},session=session)
        if not receipt or receipt['terminal_id']!=shift['terminal_id']:
            fail(404,'POS_RECEIPT_NOT_FOUND','Cash receipt not found on this terminal.')
        sale=await db.pos_transactions.find_one({'id':receipt['transaction_id'],'status':'completed',
            'payment_status':'paid','payment_method':method,'receipt_id':receipt_id},{'_id':0},session=session)
        if (not sale or sale['amount_total_minor']!=receipt['amount_total_minor']
                or (sale.get('terminal_id') and sale['terminal_id']!=receipt['terminal_id'])):
            fail(409,'POS_RETURN_RECEIPT_INVALID','Original paid sale requires review.')
        if method=='card' and (sale.get('provider') not in ('stripe','revolut') or not sale.get('provider_payment_id') or receipt.get('provider')!=sale.get('provider')):
            fail(409,'POS_RETURN_PROVIDER_REVIEW','The original card payment reference requires review.')
        if await db.pos_returns.find_one({'receipt_id':receipt_id,'status':{'$in':['requested','approved','submitting','processing','review_required']}},{'_id':0,'id':1},session=session):
            fail(409,'POS_RETURN_PENDING','Resolve the existing return first.')
        prior=await db.pos_returns.find({'receipt_id':receipt_id,'status':'completed'},{'_id':0,'lines':1}).limit(101).to_list(101)
        if len(prior)>100:fail(409,'POS_RETURN_HISTORY_REVIEW','Return history requires review.')
        lines=allocate_lines(receipt,body.lines,prior)
        gross=sum(x['total_minor'] for x in lines)
        if gross<=0 or gross+sale.get('refunded_minor',0)>sale['amount_total_minor']:
            fail(409,'POS_RETURN_AMOUNT_INVALID','Refund exceeds the original paid balance.')
        row=document(receipt_id=receipt_id,original_receipt_no=receipt['receipt_no'],transaction_id=sale['id'],
            terminal_id=shift['terminal_id'],shift_id=shift['id'],cashier_user_id=user['id'],
            customer_id=sale.get('customer_id'),inventory_location_id=sale['inventory_location_id'],
            lines=lines,currency='EUR',subtotal_minor=sum(x['subtotal_minor'] for x in lines),
            tax_minor=sum(x['tax_minor'] for x in lines),amount_total_minor=gross,
            status='requested',revision=1,reason=body.reason,request_key=key,request_hash=fingerprint,
            payment_method=method,provider=sale.get('provider') if method=='card' else None)
        # Serialize requests for a single paid receipt.
        changed=await db.pos_transactions.update_one({'id':sale['id'],'status':'completed'},
            {'$inc':{'return_revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Original sale changed.')
        changed=await db.pos_shifts.update_one({'id':shift['id'],'status':'open','revision':shift['revision']},
            {'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Shift changed.')
        await db.pos_returns.insert_one(row.copy(),session=session)
        await audit(user,'pos.'+method+'_return_requested','pos_return',row['id'],after={'receipt_id':receipt_id,'amount_minor':gross},session=session)
        return view(row)
    return await transaction(commit)

async def review_cash_return(return_id,body,user):
    async def commit(session):
        row=await db.pos_returns.find_one({'id':return_id,'status':'requested','revision':body.revision},{'_id':0},session=session)
        if not row:fail(409,'POS_RETURN_CHANGED','Return request changed.')
        if row['cashier_user_id']==user['id']:fail(403,'SELF_APPROVAL','A different manager must review the return.')
        if body.decision=='approve':
            await _policy(session,row.get('payment_method','cash'))
            if not await db.pos_shifts.find_one({'id':row['shift_id'],'status':'open','cashier_user_id':row['cashier_user_id']},{'_id':1},session=session):
                fail(409,'POS_SHIFT_CHANGED','The original return shift must remain open.')
        status='approved' if body.decision=='approve' else 'rejected'
        values={'status':status,'reviewed_by':user['id'],'reviewed_at':now(),'review_reason':body.reason}
        changed=await db.pos_returns.update_one({'id':return_id,'status':'requested','revision':body.revision},
            {'$set':values,'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Return request changed.')
        await audit(user,'pos.'+row.get('payment_method','cash')+'_return_'+status,'pos_return',return_id,after={'reason':body.reason},session=session)
        return view({**row,**values,'revision':body.revision+1})
    return await transaction(commit)

async def confirm_cash_return(return_id,body,user):
    async def commit(session):
        row=await db.pos_returns.find_one({'id':return_id,'cashier_user_id':user['id']},{'_id':0},session=session)
        if not row:fail(404,'POS_RETURN_NOT_FOUND','Return not found.')
        if row.get('payment_method','cash')!='cash':fail(409,'POS_RETURN_METHOD','Card refunds must return to the original provider.')
        if row['status']=='completed':
            if row['amount_total_minor']!=body.confirmed_cash_minor:fail(409,'POS_RETURN_CHANGED','Refund differs.')
            return view(row)
        if row['status']!='approved' or row['revision']!=body.revision or row['amount_total_minor']!=body.confirmed_cash_minor:
            fail(409,'POS_RETURN_APPROVAL_REQUIRED','Confirm the exact approved cash refund.')
        await _policy(session)
        shift=await _shift(row['shift_id'],user,session)
        sale=await db.pos_transactions.find_one({'id':row['transaction_id'],'status':'completed','payment_status':'paid',
            'payment_method':'cash','receipt_id':row['receipt_id']},{'_id':0},session=session)
        if not sale or sale.get('refunded_minor',0)+row['amount_total_minor']>sale['amount_total_minor']:
            fail(409,'POS_RETURN_AMOUNT_INVALID','Refund exceeds original paid balance.')
        terminal=await db.pos_terminals.find_one({'id':shift['terminal_id'],'status':'active',
            'inventory_location_id':row['inventory_location_id']},{'_id':0},session=session)
        if not terminal:fail(409,'POS_RETURN_LOCATION_CHANGED','Return to the original stock location or request review.')
        if not await db.inventory_locations.find_one({'id':row['inventory_location_id'],'status':'active'},{'_id':1},session=session):
            fail(409,'POS_RETURN_LOCATION_CHANGED','Original location is inactive.')
        amount=row['amount_total_minor']
        # The refund is a separate cash outflow, never a negative original sale.
        movements=await db.pos_cash_movements.aggregate([{'$match':{'shift_id':shift['id']}},
            {'$group':{'_id':'$direction','amount':{'$sum':'$amount_minor'}}}],session=session).to_list(10)
        flows={x['_id']:x['amount'] for x in movements}
        available=shift['opening_float_minor']+shift.get('cash_sales_minor',0)+flows.get('in',0)-flows.get('out',0)-shift.get('cash_refunds_minor',0)
        if available<amount:fail(409,'POS_CASH_INSUFFICIENT','Drawer balance does not cover the refund.')
        stamp=now()
        await restock_return(row,user,session,stamp)
        changed=await db.pos_shifts.update_one({'id':shift['id'],'status':'open','revision':shift['revision']},
            {'$inc':{'cash_refunds_minor':amount,'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Shift changed.')
        changed=await db.pos_transactions.update_one({'id':sale['id'],'status':'completed'},
            {'$inc':{'refunded_minor':amount,'return_revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Original sale changed.')
        values={'status':'completed','completed_at':stamp,'confirmed_by':user['id'],
            'accounting_status':'review_required','fiscal_correction_status':'review_required'}
        changed=await db.pos_returns.update_one({'id':return_id,'status':'approved','revision':body.revision},
            {'$set':values,'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_CHANGED','Return changed.')
        await audit(user,'pos.cash_return_completed','pos_return',return_id,after={'amount_minor':amount,'receipt_id':row['receipt_id']},session=session)
        return view({**row,**values,'revision':body.revision+1})
    return await transaction(commit)


async def restock_return(row,user,session,stamp):
    return_id=row['id']
    if any(line['disposition']=='restock' for line in row['lines']) and not await db.inventory_locations.find_one({'id':row['inventory_location_id'],'status':'active'},{'_id':1},session=session):
        fail(409,'POS_RETURN_LOCATION_CHANGED','Original inventory location is inactive.')
    for line in row['lines']:
        if line['disposition']!='restock':continue
        product=await db.products.find_one({'id':line['product_id'],'product_type':{'$in':['physical','accessory']}},{'_id':0},session=session)
        variant=next((x for x in (product or {}).get('variants',[]) if x.get('id')==line.get('variant_id')),None) if line.get('variant_id') else product
        if (not product or product.get('status') in ('archived','discontinued') or not variant
                or variant.get('status') in ('archived','discontinued') or variant.get('stock_tracking') is not True):
            fail(409,'POS_RETURN_STOCK_REVIEW','Returned stock configuration requires review.')
        changed=await db.products.update_one({'id':product['id'],'revision':product.get('revision')},
            {'$inc':{'inventory_revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_RETURN_STOCK_REVIEW','Product changed.')
        key=stock_key(line['product_id'],line.get('variant_id'))
        account=await db.inventory_accounts.find_one({'stock_key':key,'location_id':row['inventory_location_id']},{'_id':0},session=session)
        if not account:fail(409,'POS_RETURN_STOCK_REVIEW','Original inventory account missing.')
        changed=await db.inventory_accounts.update_one({'id':account['id'],'revision':account['revision']},
            {'$inc':{'on_hand':line['quantity'],'revision':1},'$set':{'updated_at':stamp}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Inventory changed.')
        await db.inventory_movements.insert_one(document(stock_key=key,location_id=row['inventory_location_id'],
            product_id=line['product_id'],variant_id=line.get('variant_id'),movement_type='pos_return',
            quantity_delta=line['quantity'],quantity_before=account['on_hand'],quantity_after=account['on_hand']+line['quantity'],
            reason='Approved POS return',actor_user_id=user['id'],pos_return_id=return_id,
            request_key=digest('pos-return:'+return_id+':'+line['line_id'])),session=session)
