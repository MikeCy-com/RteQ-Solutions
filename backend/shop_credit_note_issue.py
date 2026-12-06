"""Review and issue credit notes against immutable issued Shop invoice lines."""
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from pydantic import Field
from core import Input, db, fail, now, audit, transaction


class CreditLine(Input):
    line_index:int=Field(strict=True,ge=0,lt=100)
    net_minor:int=Field(strict=True,ge=0,le=10000000000)
    tax_minor:int=Field(strict=True,ge=0,le=10000000000)


class CreditReview(Input):
    revision:int=Field(strict=True,ge=1)
    lines:list[CreditLine]=Field(min_length=1,max_length=100)
    evidence_reference:str=Field(min_length=5,max_length=500)


class CreditIssue(Input):
    revision:int=Field(strict=True,ge=1)


def credit_lines(invoice, decisions, previous, gross):
    original=invoice.get('lines') or []
    if not original or len(original)>100:
        fail(409,'CREDIT_INVOICE_LINES_REQUIRED','Original invoice line evidence is unavailable.')
    used={}
    for note in previous:
        lines=note.get('lines')
        if not isinstance(lines,list) or not lines:
            fail(409,'LEGACY_CREDIT_REVIEW','Previous credits require line-level reconciliation.')
        for line in lines:
            i=line.get('invoice_line_index')
            net,tax=line.get('subtotal_minor'),line.get('tax_minor')
            if type(i) is not int or not 0<=i<len(original) or any(type(v) is not int or v<0 for v in (net,tax)):
                fail(409,'LEGACY_CREDIT_REVIEW','Previous credit line evidence is invalid.')
            a,b=used.get(i,(0,0))
            used[i]=(a+net,b+tax)
    result=[]
    seen=set()
    for d in decisions:
        i=d.line_index
        if i in seen or i>=len(original) or d.net_minor+d.tax_minor<=0:
            fail(422,'CREDIT_LINE_INVALID','Select distinct original invoice lines with positive credit amounts.')
        seen.add(i)
        src=original[i]
        net,tax=src.get('subtotal_minor'),src.get('tax_minor')
        treatment=src.get('tax_treatment')
        if any(type(v) is not int or v<0 for v in (net,tax)) or not isinstance(treatment,str) or not treatment.strip() or treatment=='pending_review':
            fail(409,'CREDIT_INVOICE_LINES_REQUIRED','Original reviewed tax evidence is unavailable.')
        a,b=used.get(i,(0,0))
        if a+d.net_minor>net or b+d.tax_minor>tax:
            fail(409,'CREDIT_EXCEEDS_LINE','Credit exceeds remaining net or tax on the original invoice line.')
        result.append({'invoice_line_index':i,'description':src['description'],'quantity':1,
            'unit_price_minor':d.net_minor,'discount_minor':0,'subtotal_minor':d.net_minor,
            'tax_minor':d.tax_minor,'tax_treatment':treatment,'total_minor':d.net_minor+d.tax_minor})
    net=sum(x['subtotal_minor'] for x in result)
    tax=sum(x['tax_minor'] for x in result)
    if net+tax!=gross:
        fail(409,'CREDIT_TOTAL_MISMATCH','Reviewed net and VAT must equal the exact verified refund.')
    return result,net,tax


async def linked_credit(note_id,customer_ids,session):
    note=await db.credit_notes.find_one({'id':note_id,'customer_id':{'$in':customer_ids},
        'shop_refund_id':{'$type':'string'}},{'_id':0},session=session)
    if not note:fail(404,'CREDIT_NOTE_NOT_FOUND','Shop credit note not found.')
    order=await db.checkout_orders.find_one({'id':note['shop_order_id'],'customer_id':note['customer_id'],
        'invoice_id':note['invoice_id'],'livemode':True,'verified_source':'provider_api',
        'payment_status':{'$in':['partially_refunded','refunded']}},{'_id':0},session=session)
    if not order:fail(409,'REFUND_NOT_SETTLED','Verified refund order unavailable.')
    ops=[order.get('refund_operation') or {}]+order.get('refund_operation_history',[])
    op=next((x for x in ops if x.get('id')==note['shop_refund_id']),None)
    if not op or op.get('state')!='settled' or op.get('credit_note_id')!=note_id or op.get('amount_minor')!=note.get('amount_minor') or op.get('provider_refund_id')!=note.get('provider_refund_id'):
        fail(409,'REFUND_NOT_SETTLED','Credit note does not match the settled provider refund.')
    invoice=await db.invoices.find_one({'id':note['invoice_id'],'customer_id':note['customer_id'],
        'shop_order_id':order['id'],'tax_status':'approved','status':{'$in':['issued','paid','partially_paid','overdue']}},{'_id':0},session=session)
    if not invoice or not invoice.get('invoice_no') or invoice.get('currency')!=note.get('currency') or invoice['invoice_no']!=note.get('invoice_no'):
        fail(409,'INVOICE_NOT_ISSUED','Original issued invoice requires review.')
    return note,order,invoice


async def _previous(invoice,note_id,session):
    rows=await db.credit_notes.find({'invoice_id':invoice['id'],'id':{'$ne':note_id},
        'status':'issued'},{'_id':0,'lines':1}).limit(501).to_list(501)
    if len(rows)>500:fail(409,'LEGACY_CREDIT_REVIEW','Credit history requires review.')
    return rows


async def review_credit(note_id,body,actor,customer_ids):
    async def commit(session):
        note,order,invoice=await linked_credit(note_id,customer_ids,session)
        if note['status']!='draft' or note.get('revision')!=body.revision:
            fail(409,'VERSION_CONFLICT','Credit note changed.')
        lines,net,tax=credit_lines(invoice,body.lines,await _previous(invoice,note_id,session),note['amount_minor'])
        result=await db.credit_notes.update_one({'id':note_id,'status':'draft','revision':body.revision},
            {'$set':{'lines':lines,'subtotal_minor':net,'tax_minor':tax,'amount_total_minor':net+tax,
                'tax_status':'approved','tax_review':{'reviewed_by':actor['id'],'reviewed_at':now(),
                'evidence_reference':body.evidence_reference},'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Credit note changed.')
        await audit(actor,'shop.credit_tax_reviewed','credit_note',note_id,after={'net_minor':net,'tax_minor':tax},session=session)
        return {'id':note_id,'revision':body.revision+1,'tax_status':'approved'}
    return await transaction(commit)


async def issue_credit(note_id,body,actor,customer_ids):
    async def commit(session):
        note,order,invoice=await linked_credit(note_id,customer_ids,session)
        if note['status']=='issued' and note.get('credit_note_no'):
            return {'id':note_id,'credit_note_no':note['credit_note_no'],'status':'issued'}
        if note['status']!='draft' or note.get('revision')!=body.revision or note.get('tax_status')!='approved':
            fail(409,'TAX_REVIEW_REQUIRED','Review the current credit note before issuing.')
        reviewer=(note.get('tax_review') or {}).get('reviewed_by')
        if not reviewer or reviewer==actor['id']:fail(403,'SELF_APPROVAL','A different Finance approver must issue the credit note.')
        # Serialize all issues against the original invoice and verify prior line balances again.
        lock=await db.invoices.update_one({'id':invoice['id'],'status':invoice['status']},
            {'$inc':{'shop_credit_revision':1}},session=session)
        if not lock.modified_count:fail(409,'INVOICE_CHANGED','Original invoice changed.')
        decisions=[CreditLine(line_index=x['invoice_line_index'],net_minor=x['subtotal_minor'],tax_minor=x['tax_minor']) for x in note['lines']]
        lines,net,tax=credit_lines(invoice,decisions,await _previous(invoice,note_id,session),note['amount_minor'])
        if lines!=note['lines'] or net!=note['subtotal_minor'] or tax!=note['tax_minor']:
            fail(409,'CREDIT_TOTAL_MISMATCH','Reviewed credit evidence changed.')
        if not isinstance(invoice.get('billing_snapshot'),dict) or not isinstance(invoice.get('issuer_snapshot'),dict):
            fail(409,'BILLING_DETAILS_REQUIRED','Original invoice billing snapshot is unavailable.')
        approval=await db.launch_approvals.find_one({'gate':'shop_credit_note_issuance','status':'approved',
            'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        series=await db.invoice_sequences.find_one({'series_id':f'CN-{year}','status':'active','year':year},
            {'_id':0},session=session)
        if not approval or not series:fail(503,'CREDIT_ISSUANCE_GATED','Approved credit-note policy and active fiscal series are required.')
        seq,prefix,width=series.get('next_sequence'),series.get('prefix'),series.get('number_width')
        if type(seq) is not int or seq<1 or type(width) is not int or not 1<=width<=12 or not isinstance(prefix,str) or not re.fullmatch(r'[A-Z0-9]{1,12}',prefix):
            fail(409,'CREDIT_SERIES_INVALID','Credit note numbering requires review.')
        number=f'{prefix}-{year}-{seq:0{width}d}'
        if await db.credit_notes.find_one({'credit_note_no':number},{'_id':0,'id':1},session=session):
            fail(409,'CREDIT_SERIES_INVALID','Credit note number already exists.')
        lock=await db.invoice_sequences.update_one({'series_id':series['series_id'],'status':'active','next_sequence':seq},
            {'$inc':{'next_sequence':1}},session=session)
        if not lock.modified_count:fail(409,'CREDIT_SERIES_CHANGED','Credit note series changed.')
        stamp=now()
        saved=await db.credit_notes.update_one({'id':note_id,'status':'draft','revision':body.revision},
            {'$set':{'credit_note_no':number,'status':'issued','issued_at':stamp,'issued_by':actor['id'],
                'billing_snapshot':invoice['billing_snapshot'],'issuer_snapshot':invoice['issuer_snapshot'],
                'updated_at':stamp},'$inc':{'revision':1}},session=session)
        if not saved.modified_count:fail(409,'VERSION_CONFLICT','Credit note changed.')
        # Preserve original receipts and allocations. Credit issuance is not a second cash refund.
        lock=await db.checkout_orders.update_one({'id':order['id'],'payment_status':order['payment_status']},
            {'$inc':{'refund_review_revision':1},'$addToSet':{'issued_credit_note_ids':note_id}},session=session)
        if not lock.modified_count:fail(409,'REFUND_ORDER_CHANGED','Refund order changed.')
        from shop_invoice_email import queue_shop_invoice_email
        await queue_shop_invoice_email(note,session,credit=True)
        await audit(actor,'shop.credit_note_issued','credit_note',note_id,after={'credit_note_no':number,'amount_minor':net+tax},session=session)
        return {'id':note_id,'credit_note_no':number,'status':'issued'}
    return await transaction(commit)
