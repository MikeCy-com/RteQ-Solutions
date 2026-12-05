"""Supplier bills matched to received PO quantities, not retail orders.

A matched supplier invoice creates a canonical Finance expense draft. No cash
movement, VAT recovery, supplier payment or inventory revaluation is implied.
"""
from datetime import date
from typing import Literal
from uuid import UUID
import unicodedata
from pydantic import Field
from core import Input,db,document,now,fail,audit,digest,require
from shop_policy import action


class SupplierBillLine(Input):
    purchase_line_id:str=Field(min_length=1,max_length=100)
    quantity:int=Field(strict=True,ge=1,le=1000000)
    tax_minor:int=Field(strict=True,ge=0,le=10000000000)


class SupplierBillCreate(Input):
    request_id:UUID
    purchase_order_id:str=Field(min_length=1,max_length=100)
    purchase_revision:int=Field(strict=True,ge=1)
    supplier_invoice_no:str=Field(min_length=1,max_length=120)
    invoice_date:date
    due_date:date|None=None
    lines:list[SupplierBillLine]=Field(min_length=1,max_length=50)
    freight_minor:int=Field(default=0,strict=True,ge=0,le=10000000000)
    freight_tax_minor:int=Field(default=0,strict=True,ge=0,le=10000000000)
    gross_minor:int=Field(strict=True,gt=0,le=1000000000000)
    evidence_reference:str=Field(min_length=5,max_length=500)


class SupplierBillDecision(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=500)


async def bill_access(user,write=False):
    await action(user,'shop.suppliers.view')
    await action(user,'shop.cost.view')
    await require(user,'finance.write' if write else 'finance.read')


def bill_view(row):
    return {k:v for k,v in row.items() if k not in ('_id','request_key','request_hash','invoice_identity')}


async def create_bill(supplier_id,body,user):
    from shop_suppliers import _write,_supplier
    await bill_access(user,True)
    invoice_no=unicodedata.normalize('NFKC',body.supplier_invoice_no).strip()
    if not invoice_no:fail(422,'SUPPLIER_INVOICE_REQUIRED','Enter the supplier invoice number.')
    if body.due_date and body.due_date<body.invoice_date:fail(422,'INVALID_DATE','Due date precedes invoice date.')
    key=digest('supplier-bill:'+user['id']+':'+str(body.request_id))
    fingerprint=digest(supplier_id+':'+body.model_dump_json())
    identity=digest(supplier_id+':'+invoice_no.casefold())
    async def commit(session):
        existing=await db.shop_supplier_invoices.find_one({'request_key':key},{'_id':0},session=session)
        if existing:
            if existing['request_hash']!=fingerprint:fail(409,'REQUEST_CONFLICT','Invoice request differs.')
            return bill_view(existing)
        if await db.shop_supplier_invoices.find_one({'invoice_identity':identity},{'_id':0,'id':1},session=session):
            fail(409,'SUPPLIER_INVOICE_DUPLICATE','This supplier invoice number already exists.')
        await _supplier(supplier_id,session)
        po=await db.shop_purchase_orders.find_one({'id':body.purchase_order_id,'supplier_id':supplier_id},{'_id':0},session=session)
        if not po or po['status'] not in ('partially_received','received','cancelled') or po['revision']!=body.purchase_revision:
            fail(409,'PURCHASE_STATE_INVALID','Reload the purchase order with received goods.')
        seen=set();lines=[]
        for item in body.lines:
            if item.purchase_line_id in seen:fail(422,'DUPLICATE_BILL_LINE','Select each purchase line only once.')
            seen.add(item.purchase_line_id)
            source=next((x for x in po['lines'] if x['id']==item.purchase_line_id),None)
            if not source:fail(409,'PURCHASE_LINE_MISMATCH','Invoice line does not match the purchase order.')
            used=source.get('billed_quantity',0)
            if type(used) is not int or used<0 or item.quantity>source['received_quantity']-used:
                fail(409,'INVOICE_EXCEEDS_RECEIPTS','Invoice quantity exceeds unbilled received goods.')
            cost=source.get('unit_cost_minor')
            if type(cost) is not int or cost<0 or source.get('currency')!=po['currency']:
                fail(409,'PURCHASE_COST_INVALID','Original purchase cost requires review.')
            net=item.quantity*cost
            lines.append({'purchase_line_id':source['id'],'product_id':source['product_id'],'variant_id':source.get('variant_id'),
                'description':source['product_name'],'quantity':item.quantity,'unit_cost_minor':cost,'subtotal_minor':net,
                'tax_minor':item.tax_minor,'total_minor':net+item.tax_minor})
            source['billed_quantity']=used+item.quantity
        if body.freight_minor==0 and body.freight_tax_minor:
            fail(422,'FREIGHT_TAX_INVALID','Freight VAT requires a freight amount.')
        net=sum(x['subtotal_minor'] for x in lines)+body.freight_minor
        tax=sum(x['tax_minor'] for x in lines)+body.freight_tax_minor
        if net+tax!=body.gross_minor:fail(409,'SUPPLIER_TOTAL_MISMATCH','Matched costs and VAT must equal the supplier invoice total.')
        bill=document(supplier_id=supplier_id,supplier_name=po['supplier_name'],purchase_order_id=po['id'],
            purchase_no=po['purchase_no'],supplier_invoice_no=invoice_no,invoice_identity=identity,
            invoice_date=body.invoice_date.isoformat(),due_date=body.due_date.isoformat() if body.due_date else None,
            currency=po['currency'],lines=lines,freight_minor=body.freight_minor,freight_tax_minor=body.freight_tax_minor,
            subtotal_minor=net,tax_minor=tax,gross_minor=body.gross_minor,paid_minor=0,status='pending_approval',
            tax_status='pending_review',revision=1,evidence_reference=body.evidence_reference,created_by=user['id'],
            request_key=key,request_hash=fingerprint)
        updated=await db.shop_purchase_orders.update_one({'id':po['id'],'revision':po['revision']},
            {'$set':{'lines':po['lines'],'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not updated.modified_count:fail(409,'VERSION_CONFLICT','Purchase order changed.')
        await db.shop_supplier_invoices.insert_one(bill.copy(),session=session)
        await audit(user,'shop.supplier_invoice_matched','shop_supplier_invoice',bill['id'],after={'purchase_order_id':po['id'],'quantity_matched':True},session=session)
        return bill_view(bill)
    async def replay():
        row=await db.shop_supplier_invoices.find_one({'request_key':key},{'_id':0})
        return bill_view(row) if row and row.get('request_hash')==fingerprint else None
    return await _write(commit,replay)


async def decide_bill(supplier_id,bill_id,body,user):
    from shop_suppliers import _write
    await bill_access(user)
    await require(user,'finance.approve')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to review supplier invoices.')
    async def commit(session):
        bill=await db.shop_supplier_invoices.find_one({'id':bill_id,'supplier_id':supplier_id},{'_id':0},session=session)
        if not bill:fail(404,'SUPPLIER_INVOICE_NOT_FOUND','Supplier invoice not found.')
        if bill['status']!='pending_approval' or bill['revision']!=body.revision:fail(409,'VERSION_CONFLICT','Invoice changed.')
        if bill['created_by']==user['id']:fail(403,'SELF_APPROVAL','A different Finance approver must review the invoice.')
        po=await db.shop_purchase_orders.find_one({'id':bill['purchase_order_id'],'supplier_id':supplier_id},{'_id':0},session=session)
        if not po:fail(409,'PURCHASE_NOT_FOUND','Original purchase order not found.')
        values={'status':'approved' if body.decision=='approve' else 'rejected','reviewed_by':user['id'],
            'reviewed_at':now(),'review_reason':body.reason,'updated_at':now()}
        if body.decision=='approve':
            gate=await db.launch_approvals.find_one({'gate':'shop_supplier_invoice_review','status':'approved',
                'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
            if not gate:fail(503,'SUPPLIER_INVOICE_GATED','Approved supplier accounting policy is required.')
            expense=document(owner_org_id='rteq',vendor_name=bill['supplier_name'],category='inventory_procurement',
                description='Matched supplier invoice '+bill['supplier_invoice_no'],reference=bill['purchase_no'],
                expense_date=bill['invoice_date'],currency=bill['currency'],amount_minor=bill['gross_minor'],
                status='draft',revision=1,tax_status='pending_review',amount_basis='supplier_invoice_gross',
                expense_no=None,created_by=user['id'],request_key=digest('supplier-expense:'+bill_id),
                shop_supplier_invoice_id=bill_id,supplier_id=supplier_id,purchase_order_id=po['id'])
            await db.expenses.insert_one(expense.copy(),session=session)
            values.update(expense_id=expense['id'],tax_status='reviewed_supplier_evidence')
        else:
            for line in bill['lines']:
                source=next((x for x in po['lines'] if x['id']==line['purchase_line_id']),None)
                if not source or source.get('billed_quantity',0)<line['quantity']:
                    fail(409,'PURCHASE_BILL_REVIEW','Purchase invoice quantities require review.')
                source['billed_quantity']-=line['quantity']
        result=await db.shop_purchase_orders.update_one({'id':po['id'],'revision':po['revision']},
            {'$set':{'lines':po['lines'],'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Purchase order changed.')
        result=await db.shop_supplier_invoices.update_one({'id':bill_id,'revision':body.revision,'status':'pending_approval'},
            {'$set':values,'$inc':{'revision':1}},session=session)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Invoice changed.')
        await audit(user,'shop.supplier_invoice_'+values['status'],'shop_supplier_invoice',bill_id,
            after={'status':values['status'],'reason':body.reason},session=session)
        return bill_view({**bill,**values,'revision':body.revision+1})
    return await _write(commit)


class SupplierPaymentRecord(Input):
    request_id:UUID
    revision:int=Field(strict=True,ge=1)
    amount_minor:int=Field(strict=True,gt=0,le=1000000000000)
    payment_date:date
    payment_reference:str=Field(min_length=5,max_length=200)
    evidence_reference:str=Field(min_length=5,max_length=500)


class SupplierPaymentDecision(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['confirm','reject']
    reason:str=Field(min_length=5,max_length=500)


async def record_supplier_payment(supplier_id,bill_id,body,user):
    """Record evidence of an already executed external payment; never initiate one."""
    from shop_suppliers import _write
    await bill_access(user,True)
    if body.payment_date>date.today():fail(422,'INVALID_DATE','Payment date must not be in the future.')
    key=digest('supplier-payment:'+user['id']+':'+str(body.request_id))
    fingerprint=digest(supplier_id+':'+bill_id+':'+body.model_dump_json())
    evidence_key=digest(unicodedata.normalize('NFKC',body.payment_reference).strip().casefold())
    async def commit(session):
        existing=await db.shop_supplier_payment_evidence.find_one({'request_key':key},{'_id':0},session=session)
        if existing:
            if existing['request_hash']!=fingerprint:fail(409,'REQUEST_CONFLICT','Payment evidence differs.')
            return bill_view(existing)
        if await db.shop_supplier_payment_evidence.find_one({'evidence_key':evidence_key},{'_id':0,'id':1},session=session):
            fail(409,'SUPPLIER_PAYMENT_DUPLICATE','This payment reference is already recorded.')
        bill=await db.shop_supplier_invoices.find_one({'id':bill_id,'supplier_id':supplier_id,'status':'approved',
            'revision':body.revision},{'_id':0},session=session)
        if not bill:fail(409,'VERSION_CONFLICT','Reload the approved supplier invoice.')
        reserved=bill.get('pending_payment_minor',0)
        if body.amount_minor>bill['gross_minor']-bill['paid_minor']-reserved:
            fail(409,'SUPPLIER_PAYMENT_EXCEEDS_BALANCE','Payment exceeds the unallocated supplier balance.')
        row=document(supplier_id=supplier_id,bill_id=bill_id,currency=bill['currency'],amount_minor=body.amount_minor,
            payment_date=body.payment_date.isoformat(),payment_reference=body.payment_reference.strip(),
            evidence_reference=body.evidence_reference,status='pending_approval',revision=1,created_by=user['id'],
            evidence_key=evidence_key,request_key=key,request_hash=fingerprint)
        await db.shop_supplier_payment_evidence.insert_one(row.copy(),session=session)
        result=await db.shop_supplier_invoices.update_one({'id':bill_id,'revision':body.revision,'status':'approved'},
            {'$inc':{'revision':1,'pending_payment_minor':body.amount_minor}},session=session)
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Supplier invoice changed.')
        await audit(user,'shop.supplier_payment_recorded','shop_supplier_payment_evidence',row['id'],after={'bill_id':bill_id},session=session)
        return bill_view(row)
    async def replay():
        row=await db.shop_supplier_payment_evidence.find_one({'request_key':key},{'_id':0})
        return bill_view(row) if row and row.get('request_hash')==fingerprint else None
    return await _write(commit,replay)


async def decide_supplier_payment(supplier_id,bill_id,payment_id,body,user):
    from shop_suppliers import _write
    await bill_access(user)
    await require(user,'finance.approve')
    if not user.get('_session',{}).get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required to review payment evidence.')
    async def commit(session):
        row=await db.shop_supplier_payment_evidence.find_one({'id':payment_id,'bill_id':bill_id,'supplier_id':supplier_id},{'_id':0},session=session)
        if not row:fail(404,'SUPPLIER_PAYMENT_NOT_FOUND','Payment evidence not found.')
        if row['status']!='pending_approval' or row['revision']!=body.revision:fail(409,'VERSION_CONFLICT','Payment evidence changed.')
        if row['created_by']==user['id']:fail(403,'SELF_APPROVAL','A different Finance approver must review the payment.')
        bill=await db.shop_supplier_invoices.find_one({'id':bill_id,'supplier_id':supplier_id,'status':'approved'},{'_id':0},session=session)
        amount=row['amount_minor']
        if not bill or row['currency']!=bill['currency'] or bill.get('pending_payment_minor',0)<amount or bill['paid_minor']+amount>bill['gross_minor']:
            fail(409,'SUPPLIER_PAYMENT_REVIEW','Supplier payment balance requires review.')
        if body.decision=='confirm':
            gate=await db.launch_approvals.find_one({'gate':'shop_supplier_payment_review','status':'approved',
                'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'gate':1},session=session)
            if not gate:fail(503,'SUPPLIER_PAYMENT_GATED','Approved supplier settlement policy is required.')
        inc={'revision':1,'pending_payment_minor':-amount}
        if body.decision=='confirm':inc['paid_minor']=amount
        changed=await db.shop_supplier_invoices.update_one({'id':bill_id,'revision':bill['revision'],'status':'approved'},
            {'$inc':inc,'$set':{'updated_at':now()}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Supplier invoice changed.')
        values={'status':'confirmed' if body.decision=='confirm' else 'rejected','reviewed_by':user['id'],
            'reviewed_at':now(),'review_reason':body.reason}
        changed=await db.shop_supplier_payment_evidence.update_one({'id':payment_id,'revision':body.revision,'status':'pending_approval'},
            {'$set':values,'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Payment evidence changed.')
        await audit(user,'shop.supplier_payment_'+values['status'],'shop_supplier_payment_evidence',payment_id,after={'bill_id':bill_id,'reason':body.reason},session=session)
        return bill_view({**row,**values,'revision':body.revision+1})
    return await _write(commit)
