"""Scoped read models for the Finance and Accounting workspace.

Posting remains in the existing gated financial commands. This module adds a
single, audited read surface with stable pagination and safe field projection.
"""
import base64
import csv
import hashlib
import hmac
import io
import json
import os
import re
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Header, Response
from pydantic import Field
from pymongo.errors import DuplicateKeyError
from business_notification_events import emit_business_notice

from auth import current_user
from core import db, Input, Result, document, fail, require, customer_scope, audit, now, digest, permissions, transaction, rate_limit
from customer360_models import InvoiceDraft
from shop_invoice_issue import ShopInvoiceTaxReview, ShopInvoiceIssue, review_shop_invoice, issue_shop_invoice
from shop_invoice_pdf import invoice_pdf_response, credit_note_pdf_response
from shop_credit_note_issue import CreditReview, CreditIssue, linked_credit, review_credit, issue_credit

router = APIRouter()

ACCOUNTING_EXPORT_MAX_ROWS = 10000
ACCOUNTING_EXPORT_MAX_BYTES = 8 * 1024 * 1024

RECORDS = {
    'invoices': ('invoices', ('id', 'invoice_no', 'customer_id', 'customer_name', 'currency', 'subtotal_minor', 'amount_total_minor', 'total_minor', 'paid_minor', 'status', 'due_date', 'lines', 'notes', 'tax_status', 'revision', 'voided_at', 'voided_by', 'void_reason', 'created_at', 'issued_at', 'shop_order_id', 'tax_minor')),
    'payments': ('payments', ('id', 'customer_id', 'customer_name', 'amount_minor', 'allocated_minor', 'currency', 'status', 'payment_date', 'method', 'reference', 'invoice_id', 'created_at', 'verified_at', 'verified_by', 'reviewed_by', 'verification_reference', 'verification_reason', 'rejected_at', 'provider', 'provider_session_id', 'payment_link_id', 'verified_source')),
    'allocations': ('payment_allocations', ('id', 'customer_id', 'customer_name', 'amount_minor', 'currency', 'status', 'reference', 'invoice_id', 'payment_id', 'created_at')),
    'credit_notes': ('credit_notes', ('id', 'credit_note_no', 'invoice_id', 'invoice_no', 'customer_id', 'customer_name', 'amount_minor', 'subtotal_minor', 'amount_total_minor', 'currency', 'status', 'reason', 'tax_status', 'revision', 'voided_at', 'void_reason', 'created_at', 'issued_at', 'shop_refund_id', 'tax_minor', 'lines')),
    'expenses': ('expenses', ('id', 'expense_no', 'customer_id', 'vendor_name', 'category', 'description', 'amount_minor', 'currency', 'status', 'reference', 'expense_date', 'notes', 'tax_status', 'amount_basis', 'revision', 'submitted_at', 'reviewed_at', 'review_reason', 'voided_at', 'voided_by', 'void_reason', 'created_at', 'shop_supplier_invoice_id', 'supplier_id', 'purchase_order_id')),
    'funding_requests': ('funding_requests', ('id', 'customer_id', 'customer_name', 'amount_minor', 'amount_tokens', 'currency', 'method', 'reference', 'status', 'payment_status', 'transaction_date', 'created_at')),
    'refund_requests': ('refund_requests', ('id', 'customer_id', 'customer_name', 'amount_minor', 'amount_tokens', 'currency', 'reference', 'reason', 'status', 'created_at')),
}


def _cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(), b'rteq-accounting-cursor-v1', hashlib.sha256).digest()


def _cursor_context(kind, status, search, start_date, end_date, limit, user_id):
    raw = json.dumps([kind, status, search, start_date, end_date, limit, user_id], separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _encode_cursor(row, context, user_id):
    payload = json.dumps({'v': 1, 'user_id': user_id, 'context': context, 'created_at': row.get('created_at', ''), 'id': row['id']}, separators=(',', ':')).encode()
    signature = hmac.new(_cursor_key(), payload, hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload + b'.' + signature).decode().rstrip('=')


def _decode_cursor(token, context, user_id):
    try:
        raw = base64.urlsafe_b64decode(token + '=' * (-len(token) % 4))
        payload, signature = raw.rsplit(b'.', 1)
        data = json.loads(payload)
        expected = hmac.new(_cursor_key(), payload, hashlib.sha256).hexdigest().encode()
    except Exception:
        fail(400, 'INVALID_CURSOR', 'This accounting cursor is invalid. Restart the list.')
    if (not hmac.compare_digest(signature, expected) or data.get('v') != 1 or data.get('user_id') != user_id
            or data.get('context') != context or not isinstance(data.get('created_at'), str) or not isinstance(data.get('id'), str)):
        fail(400, 'INVALID_CURSOR', 'This accounting cursor does not match the current list. Restart the list.')
    return data


def _after_cursor(created_at, row_id):
    return {'$or': [{'created_at': {'$lt': created_at}}, {'created_at': created_at, 'id': {'$lt': row_id}}]}


def _date(value, field):
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
    except ValueError:
        fail(422, 'INVALID_DATE', f'Enter a valid {field} date.')


async def _customer_ids(user):
    await require(user, 'finance.read')
    scope = await customer_scope(user, 'finance.read')
    return await db.customers.distinct('id', scope)


class ExpenseDraft(Input):
    vendor_name: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=3, max_length=500)
    amount_minor: int = Field(gt=0, le=10000000000)
    currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    expense_date: str = Field(min_length=10, max_length=10)
    reference: str = Field(default='', max_length=160)
    notes: str = Field(default='', max_length=2000)


class ExpenseDraftUpdate(ExpenseDraft):
    revision: int = Field(ge=1)


class ExpenseDraftVoid(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)


class ExpenseSubmission(Input):
    revision: int = Field(ge=1)


class ExpenseDecision(Input):
    action: str = Field(pattern=r'^(approve|reject)$')
    reason: str = Field(min_length=5, max_length=500)


class AccountingInvoiceDraft(InvoiceDraft):
    customer_id: str = Field(min_length=1, max_length=100)


class AccountingInvoiceDraftUpdate(InvoiceDraft):
    revision: int = Field(ge=1)


class AccountingInvoiceDraftVoid(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)


class AccountingCreditNoteDraft(Input):
    customer_id: str = Field(min_length=1, max_length=100)
    invoice_id: str = Field(min_length=1, max_length=100)
    amount_minor: int = Field(gt=0, le=10000000000)
    currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    reason: str = Field(min_length=5, max_length=1000)
    reference: str = Field(default='', max_length=160)
    notes: str = Field(default='', max_length=2000)


class AccountingCreditNoteDraftUpdate(Input):
    amount_minor: int = Field(gt=0, le=10000000000)
    reason: str = Field(min_length=5, max_length=1000)
    reference: str = Field(default='', max_length=160)
    notes: str = Field(default='', max_length=2000)
    revision: int = Field(ge=1)


class AccountingCreditNoteDraftVoid(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)


class PaymentDecision(Input):
    action: str = Field(pattern=r'^(confirm|reject)$')
    reason: str = Field(min_length=5, max_length=500)


class PaymentAllocationRequest(Input):
    invoice_id: str = Field(min_length=1, max_length=100)
    amount_minor: int = Field(gt=0, le=10000000000)
    reference: str = Field(min_length=5, max_length=500)


def _invoice_payment_balance(total_minor, allocation_paid_minor, invoice_paid_minor, credited_minor):
    paid_minor = max(allocation_paid_minor or 0, invoice_paid_minor or 0)
    credited_minor = credited_minor or 0
    return max(0, total_minor - paid_minor - credited_minor), paid_minor


def _payment_unallocated_balance(total_minor, allocation_total_minor, cached_allocated_minor):
    allocated_minor = max(allocation_total_minor or 0, cached_allocated_minor or 0)
    return max(0, total_minor - allocated_minor), allocated_minor


def _format_invoice_number(prefix, year, sequence, width=6):
    if not isinstance(sequence, int) or sequence < 1 or not isinstance(year, int) or year < 2000:
        raise ValueError('Invoice series values must use a positive sequence and a valid year.')
    return f'{prefix}-{year}-{sequence:0{width}d}'


async def _invoice_numbering_state():
    row = await db.invoice_sequences.find_one({'series_id': 'INV-2026'}, {'_id': 0})
    sequence = row.get('next_sequence', 1) if row else 1
    prefix = row.get('prefix', 'INV') if row else 'INV'
    year = row.get('year', 2026) if row else 2026
    width = row.get('number_width', 6) if row else 6
    return {'series_id': 'INV-2026', 'next_invoice_number': _format_invoice_number(prefix, year, sequence, width),
        'issue_enabled': False, 'status': 'awaiting_approved_vat_rules',
        'blockers': ['accountant_approved_cyprus_vat', 'approved_invoice_fields_and_terms', 'transactional_invoice_issuance']}


async def _editable_expense(user, expense_id):
    await require(user, 'finance.write')
    row = await db.expenses.find_one({'id': expense_id, 'owner_org_id': 'rteq'}, {'_id': 0})
    if not row or row.get('status') not in ('draft', 'rejected'):
        fail(404, 'EXPENSE_DRAFT_NOT_FOUND', 'Expense draft not found.')
    if row.get('shop_supplier_invoice_id'):
        fail(409,'SUPPLIER_ACCOUNTING_REVIEW','Inventory procurement requires approved accounting classification before posting.')
    if row.get('created_by') != user['id'] and 'finance.approve' not in permissions(user):
        fail(404, 'EXPENSE_DRAFT_NOT_FOUND', 'Expense draft not found.')
    return row


async def _editable_invoice(user, invoice_id):
    await require(user, 'finance.write')
    row = await db.invoices.find_one({'id': invoice_id}, {'_id': 0})
    if not row or row.get('status') != 'draft':
        fail(404, 'INVOICE_DRAFT_NOT_FOUND', 'Invoice draft not found.')
    customer_ids = await _customer_ids(user)
    if row.get('customer_id') not in set(customer_ids):
        fail(404, 'INVOICE_DRAFT_NOT_FOUND', 'Invoice draft not found.')
    if row.get('created_by') != user['id'] and 'finance.approve' not in permissions(user):
        fail(404, 'INVOICE_DRAFT_NOT_FOUND', 'Invoice draft not found.')
    if row.get('shop_order_id'):
        fail(409, 'SHOP_INVOICE_IMMUTABLE', 'Use the dedicated Shop invoice tax review workflow.')
    return row


async def _editable_credit_note(user, credit_note_id):
    await require(user, 'finance.write')
    row = await db.credit_notes.find_one({'id': credit_note_id, 'status': 'draft'}, {'_id': 0})
    if not row:
        fail(404, 'CREDIT_NOTE_DRAFT_NOT_FOUND', 'Credit note draft not found.')
    customer_ids = await _customer_ids(user)
    if row.get('customer_id') not in set(customer_ids):
        fail(404, 'CREDIT_NOTE_DRAFT_NOT_FOUND', 'Credit note draft not found.')
    if row.get('created_by') != user['id'] and 'finance.approve' not in permissions(user):
        fail(404, 'CREDIT_NOTE_DRAFT_NOT_FOUND', 'Credit note draft not found.')
    if row.get('shop_refund_id'):
        fail(409,'SHOP_CREDIT_NOTE_IMMUTABLE','Use the dedicated Shop credit note review workflow.')
    return row


def _expense_revision_filter(expense_id, revision, status='draft'):
    query = {'id': expense_id, 'owner_org_id': 'rteq', 'status': status}
    query['$or'] = [{'revision': revision}, {'revision': {'$exists': False}}] if revision == 1 else [{'revision': revision}]
    return query


def _invoice_revision_filter(invoice_id, revision):
    query = {'id': invoice_id, 'status': 'draft'}
    query['$or'] = [{'revision': revision}, {'revision': {'$exists': False}}] if revision == 1 else [{'revision': revision}]
    return query


def _credit_note_revision_filter(credit_note_id, revision):
    query = {'id': credit_note_id, 'status': 'draft'}
    query['$or'] = [{'revision': revision}, {'revision': {'$exists': False}}] if revision == 1 else [{'revision': revision}]
    return query


def _credit_note_payload(body):
    payload = body.model_dump(exclude={'customer_id', 'invoice_id', 'revision', 'amount_minor', 'currency'})
    payload['reason'] = payload['reason'].strip()
    payload['reference'] = payload.get('reference', '').strip()
    payload['notes'] = payload.get('notes', '').strip()
    if len(payload['reason']) < 5:
        fail(422, 'REASON_REQUIRED', 'Enter a credit note reason of at least five characters.')
    return payload


async def _validate_credit_note_amount(invoice, amount_minor, exclude_draft_id=None):
    if invoice.get('status') not in ('issued', 'paid', 'partially_paid', 'overdue'):
        fail(409, 'INVOICE_NOT_ISSUED', 'A credit note can only reference an issued invoice.')
    invoice_total = invoice.get('amount_total_minor') or invoice.get('total_minor')
    if not isinstance(invoice_total, int) or invoice_total <= 0:
        fail(409, 'INVOICE_TOTAL_UNAVAILABLE', 'The invoice total must be verified before creating a credit note.')
    parts = [{'invoice_id': invoice['id'], 'customer_id': invoice['customer_id'], 'status': 'issued'}]
    if exclude_draft_id:
        parts.append({'id': {'$ne': exclude_draft_id}})
    issued = await db.credit_notes.find({'$and': parts}, {'_id': 0, 'amount_total_minor': 1, 'amount_minor': 1}).to_list(500)
    previously_credited = sum(row.get('amount_total_minor') or row.get('amount_minor') or 0 for row in issued)
    if amount_minor > invoice_total - previously_credited:
        fail(422, 'CREDIT_EXCEEDS_INVOICE', 'The credit note amount exceeds the remaining invoice value.')
    return invoice_total


def _expense_payload(body):
    payload = body.model_dump(exclude={'revision'})
    for field, minimum in (('vendor_name', 2), ('category', 2), ('description', 3)):
        payload[field] = payload[field].strip()
        if len(payload[field]) < minimum:
            fail(422, 'INVALID_EXPENSE', 'Enter a supplier, category and description.')
    payload['reference'] = payload.get('reference', '').strip()
    payload['notes'] = payload.get('notes', '').strip()
    return payload


def _invoice_lines(rows):
    lines = []
    for line in rows:
        item = line.model_dump()
        subtotal = item['quantity'] * item['unit_price_minor'] - item['discount_minor']
        if subtotal < 0:
            fail(422, 'INVALID_DISCOUNT', 'Line discount exceeds the line amount.')
        lines.append({**item, 'subtotal_minor': subtotal, 'tax_minor': None, 'total_minor': None})
    return lines


@router.post('/finance/accounting/expenses/drafts', response_model=Result)
async def create_expense_draft(body: ExpenseDraft, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    await require(user, 'finance.write')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')
    _date(body.expense_date, 'expense')
    payload = _expense_payload(body)
    request_key = digest(user['id'] + ':expense:' + key)
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    old = await db.expenses.find_one({'request_key': request_key}, {'_id': 0})
    if old:
        if old.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different expense details.')
        return {k: v for k, v in old.items() if k not in ('request_key', 'request_hash')}
    row = document(**payload, owner_org_id='rteq', status='draft', revision=1, tax_status='pending_review', amount_basis='unverified',
        expense_no=None, created_by=user['id'], request_key=request_key, request_hash=request_hash)
    try:
        await db.expenses.insert_one(row.copy())
    except DuplicateKeyError:
        old = await db.expenses.find_one({'request_key': request_key}, {'_id': 0})
        if not old or old.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different expense details.')
        return {k: v for k, v in old.items() if k not in ('request_key', 'request_hash')}
    await audit(user, 'finance.expense_draft_created', 'expense', row['id'], after={'currency': row['currency'], 'amount_minor': row['amount_minor']})
    await emit_business_notice('finance.expense_draft_created',None,row['id'])
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.post('/finance/accounting/invoices/drafts', response_model=Result)
async def create_accounting_invoice_draft(body: AccountingInvoiceDraft, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    await require(user, 'finance.write')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')
    customer_ids = await _customer_ids(user)
    if body.customer_id not in set(customer_ids):
        fail(404, 'CUSTOMER_NOT_FOUND', 'Customer not found.')
    customer = await db.customers.find_one({'id': body.customer_id}, {'_id': 0, 'id': 1, 'business_name': 1, 'full_name': 1})
    if not customer:
        fail(404, 'CUSTOMER_NOT_FOUND', 'Customer not found.')
    if body.due_date:
        try:
            datetime.fromisoformat(body.due_date)
        except ValueError:
            fail(422, 'INVALID_DATE', 'Enter a valid due date.')
    data = body.model_dump()
    request_key = digest(user['id'] + ':accounting-invoice:' + key)
    request_hash = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    old = await db.invoices.find_one({'request_key': request_key}, {'_id': 0})
    if old:
        if old.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different invoice details.')
        return {k: v for k, v in old.items() if k not in ('request_key', 'request_hash')}
    lines = _invoice_lines(body.lines)
    data.pop('customer_id')
    data.pop('lines')
    row = document(**data, lines=lines, customer_id=body.customer_id,
        customer_name=customer.get('business_name') or customer.get('full_name') or '',
        status='draft', revision=1, tax_status='pending_review', subtotal_minor=sum(item['subtotal_minor'] for item in lines),
        amount_total_minor=None, invoice_no=None, created_by=user['id'], request_key=request_key, request_hash=request_hash)
    try:
        await db.invoices.insert_one(row.copy())
    except DuplicateKeyError:
        old = await db.invoices.find_one({'request_key': request_key}, {'_id': 0})
        if not old or old.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different invoice details.')
        return {k: v for k, v in old.items() if k not in ('request_key', 'request_hash')}
    await audit(user, 'finance.invoice_draft_created', 'invoice', row['id'], after={
        'customer_id': body.customer_id, 'line_count': len(lines), 'subtotal_minor': row['subtotal_minor'],
    })
    await emit_business_notice('invoice.draft_created',body.customer_id,row['id'])
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.get('/finance/accounting/invoices/{invoice_id}/pdf')
async def shop_invoice_pdf(invoice_id: str, language: Literal['en','el']='en', user=Depends(current_user)):
    customer_ids = await _customer_ids(user)
    await rate_limit('invoice-pdf:' + user['id'], 30, 60)
    row = await db.invoices.find_one({'id': invoice_id, 'customer_id': {'$in': customer_ids}}, {'_id': 0})
    if not row:
        fail(404, 'INVOICE_DOCUMENT_NOT_FOUND', 'Issued invoice document not found.')
    return invoice_pdf_response(row, language)


@router.post('/finance/accounting/invoices/{invoice_id}/shop-tax-review', response_model=Result)
async def shop_invoice_tax_review(invoice_id: str, body: ShopInvoiceTaxReview, user=Depends(current_user)):
    await require(user, 'finance.approve')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to review invoice tax.')
    await rate_limit('shop-invoice-review:' + user['id'], 20, 60)
    return await review_shop_invoice(invoice_id, body, user, await _customer_ids(user))


@router.post('/finance/accounting/invoices/{invoice_id}/shop-issue', response_model=Result)
async def shop_invoice_issue(invoice_id: str, body: ShopInvoiceIssue, user=Depends(current_user)):
    await require(user, 'finance.approve')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to issue invoices.')
    await rate_limit('shop-invoice-issue:' + user['id'], 20, 60)
    return await issue_shop_invoice(invoice_id, body.revision, user, await _customer_ids(user))


@router.put('/finance/accounting/invoices/{invoice_id}/draft', response_model=Result)
async def update_accounting_invoice_draft(invoice_id: str, body: AccountingInvoiceDraftUpdate, user=Depends(current_user)):
    old = await _editable_invoice(user, invoice_id)
    if body.due_date:
        try:
            datetime.fromisoformat(body.due_date)
        except ValueError:
            fail(422, 'INVALID_DATE', 'Enter a valid due date.')
    lines = _invoice_lines(body.lines)
    changes = body.model_dump(exclude={'revision', 'lines'})
    subtotal = sum(item['subtotal_minor'] for item in lines)
    changes.update({'lines': lines, 'subtotal_minor': subtotal, 'updated_at': now(), 'updated_by': user['id'],
                    'revision': body.revision + 1, 'tax_status': 'pending_review', 'amount_total_minor': None, 'total_minor': None})
    result = await db.invoices.update_one(_invoice_revision_filter(invoice_id, body.revision), {'$set': changes})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Invoice draft changed. Reload it before editing.')
    await audit(user, 'finance.invoice_draft_updated', 'invoice', invoice_id,
                before={'revision': old.get('revision', 1), 'subtotal_minor': old.get('subtotal_minor')},
                after={'revision': body.revision + 1, 'line_count': len(lines), 'subtotal_minor': subtotal})
    row = await db.invoices.find_one({'id': invoice_id}, {'_id': 0})
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.post('/finance/accounting/invoices/{invoice_id}/void', response_model=Result)
async def void_accounting_invoice_draft(invoice_id: str, body: AccountingInvoiceDraftVoid, user=Depends(current_user)):
    old = await _editable_invoice(user, invoice_id)
    reason = body.reason.strip()
    if len(reason) < 5:
        fail(422, 'REASON_REQUIRED', 'Enter a reason of at least five characters.')
    result = await db.invoices.update_one(_invoice_revision_filter(invoice_id, body.revision), {'$set': {
        'status': 'void', 'void_reason': reason, 'voided_at': now(), 'voided_by': user['id'],
        'updated_at': now(), 'updated_by': user['id'], 'revision': body.revision + 1,
    }})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Invoice draft changed. Reload it before voiding.')
    await audit(user, 'finance.invoice_draft_voided', 'invoice', invoice_id,
                before={'status': old['status'], 'revision': old.get('revision', 1)},
                after={'status': 'void', 'reason': reason})
    return {'id': invoice_id, 'status': 'void', 'revision': body.revision + 1}


@router.post('/finance/accounting/credit-notes/drafts', response_model=Result)
async def create_credit_note_draft(body: AccountingCreditNoteDraft, key: str | None = Header(default=None, alias='Idempotency-Key'), user=Depends(current_user)):
    await require(user, 'finance.write')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')
    customer_ids = await _customer_ids(user)
    if body.customer_id not in set(customer_ids):
        fail(404, 'CUSTOMER_NOT_FOUND', 'Customer not found.')
    invoice = await db.invoices.find_one({'id': body.invoice_id, 'customer_id': body.customer_id}, {'_id': 0})
    if not invoice:
        fail(404, 'INVOICE_NOT_FOUND', 'Invoice not found for this customer.')
    if body.currency != invoice.get('currency', 'EUR'):
        fail(422, 'CURRENCY_MISMATCH', 'The credit note currency must match its invoice.')
    if invoice.get('shop_order_id'):
        fail(409,'SHOP_CREDIT_NOTE_REQUIRED','Prepare a credit note from the verified Shop refund.')
    await _validate_credit_note_amount(invoice, body.amount_minor)
    payload = _credit_note_payload(body)
    request_key = digest(user['id'] + ':credit-note:' + key)
    request_hash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()
    existing = await db.credit_notes.find_one({'request_key': request_key}, {'_id': 0})
    if existing:
        if existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different credit note details.')
        return {k: v for k, v in existing.items() if k not in ('request_key', 'request_hash')}
    customer = await db.customers.find_one({'id': body.customer_id}, {'_id': 0, 'id': 1, 'business_name': 1, 'full_name': 1})
    row = document(**payload, amount_minor=body.amount_minor, currency=body.currency,
        customer_id=body.customer_id, customer_name=(customer or {}).get('business_name') or (customer or {}).get('full_name') or '',
        invoice_id=invoice['id'], invoice_no=invoice.get('invoice_no'), status='draft', revision=1,
        subtotal_minor=body.amount_minor, tax_minor=None, amount_total_minor=None, credit_note_no=None,
        tax_status='pending_review', amount_basis='unverified', created_by=user['id'],
        request_key=request_key, request_hash=request_hash)
    try:
        await db.credit_notes.insert_one(row.copy())
    except DuplicateKeyError:
        existing = await db.credit_notes.find_one({'request_key': request_key}, {'_id': 0})
        if not existing or existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different credit note details.')
        return {k: v for k, v in existing.items() if k not in ('request_key', 'request_hash')}
    await audit(user, 'finance.credit_note_draft_created', 'credit_note', row['id'], after={
        'customer_id': body.customer_id, 'invoice_id': invoice['id'], 'amount_minor': body.amount_minor,
    })
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.get('/finance/accounting/credit-notes/{note_id}/shop-review')
async def shop_credit_review_details(note_id:str,user=Depends(current_user)):
    await require(user,'finance.approve')
    note,order,invoice=await linked_credit(note_id,await _customer_ids(user),None)
    return {'id':note_id,'revision':note['revision'],'amount_minor':note['amount_minor'],'currency':note['currency'],
        'lines':[{k:line.get(k) for k in ('description','subtotal_minor','tax_minor','tax_treatment')} for line in invoice.get('lines',[])],
        'reviewed_lines':note.get('lines',[])}


@router.post('/finance/accounting/credit-notes/{note_id}/shop-tax-review',response_model=Result)
async def shop_credit_review(note_id:str,body:CreditReview,user=Depends(current_user)):
    await require(user,'finance.approve')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to review credit tax.')
    await rate_limit('shop-credit-review:'+user['id'],20,60)
    return await review_credit(note_id,body,user,await _customer_ids(user))


@router.post('/finance/accounting/credit-notes/{note_id}/shop-issue',response_model=Result)
async def shop_credit_issue(note_id:str,body:CreditIssue,user=Depends(current_user)):
    await require(user,'finance.approve')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','MFA is required to issue credit notes.')
    await rate_limit('shop-credit-issue:'+user['id'],20,60)
    return await issue_credit(note_id,body,user,await _customer_ids(user))


@router.get('/finance/accounting/credit-notes/{note_id}/pdf')
async def shop_credit_pdf(note_id:str,language:Literal['en','el']='en',user=Depends(current_user)):
    await rate_limit('credit-pdf:'+user['id'],30,60)
    row=await db.credit_notes.find_one({'id':note_id,'customer_id':{'$in':await _customer_ids(user)}},{'_id':0})
    if not row:fail(404,'CREDIT_NOTE_NOT_FOUND','Credit note not found.')
    return credit_note_pdf_response(row,language)


@router.put('/finance/accounting/credit-notes/{credit_note_id}/draft', response_model=Result)
async def update_credit_note_draft(credit_note_id: str, body: AccountingCreditNoteDraftUpdate, user=Depends(current_user)):
    old = await _editable_credit_note(user, credit_note_id)
    invoice = await db.invoices.find_one({'id': old['invoice_id'], 'customer_id': old['customer_id']}, {'_id': 0})
    if not invoice:
        fail(409, 'INVOICE_NOT_FOUND', 'The referenced invoice is no longer available.')
    await _validate_credit_note_amount(invoice, body.amount_minor, exclude_draft_id=credit_note_id)
    changes = _credit_note_payload(body)
    changes.update({'amount_minor': body.amount_minor, 'subtotal_minor': body.amount_minor,
        'tax_minor': None, 'amount_total_minor': None, 'tax_status': 'pending_review',
        'amount_basis': 'unverified', 'updated_at': now(), 'updated_by': user['id'], 'revision': body.revision + 1})
    result = await db.credit_notes.update_one(_credit_note_revision_filter(credit_note_id, body.revision), {'$set': changes})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Credit note draft changed. Reload it before editing.')
    await audit(user, 'finance.credit_note_draft_updated', 'credit_note', credit_note_id,
        before={'revision': old.get('revision', 1), 'amount_minor': old.get('amount_minor')},
        after={'revision': body.revision + 1, 'amount_minor': body.amount_minor})
    row = await db.credit_notes.find_one({'id': credit_note_id}, {'_id': 0})
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.post('/finance/accounting/credit-notes/{credit_note_id}/void', response_model=Result)
async def void_credit_note_draft(credit_note_id: str, body: AccountingCreditNoteDraftVoid, user=Depends(current_user)):
    old = await _editable_credit_note(user, credit_note_id)
    reason = body.reason.strip()
    if len(reason) < 5:
        fail(422, 'REASON_REQUIRED', 'Enter a reason of at least five characters.')
    result = await db.credit_notes.update_one(_credit_note_revision_filter(credit_note_id, body.revision), {'$set': {
        'status': 'void', 'void_reason': reason, 'voided_at': now(), 'voided_by': user['id'],
        'updated_at': now(), 'updated_by': user['id'], 'revision': body.revision + 1,
    }})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Credit note draft changed. Reload it before voiding.')
    await audit(user, 'finance.credit_note_draft_voided', 'credit_note', credit_note_id,
        before={'status': old['status'], 'revision': old.get('revision', 1)}, after={'reason': reason})
    return {'id': credit_note_id, 'status': 'void', 'revision': body.revision + 1}


@router.post('/finance/accounting/payments/{payment_id}/decision', response_model=Result)
async def decide_manual_payment(payment_id: str, body: PaymentDecision, user=Depends(current_user)):
    await require(user, 'finance.approve')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required for payment verification.')
    customer_ids = await _customer_ids(user)
    payment = await db.payments.find_one({'id': payment_id, 'customer_id': {'$in': customer_ids}}, {'_id': 0})
    if not payment:
        fail(404, 'PAYMENT_NOT_FOUND', 'Payment record not found.')
    if payment.get('created_by') == user['id']:
        fail(403, 'SELF_APPROVAL', 'A different Finance approver must review this payment.')
    if payment.get('status') != 'pending_verification':
        if body.action == 'confirm' and payment.get('status') == 'confirmed':
            return {'id': payment_id, 'status': 'confirmed', 'already_verified': True}
        fail(409, 'PAYMENT_NOT_PENDING', 'This payment is no longer awaiting verification.')
    if body.action == 'reject':
        result = await db.payments.update_one({'id': payment_id, 'status': 'pending_verification'}, {'$set': {
            'status': 'rejected', 'verification_reason': body.reason.strip(), 'reviewed_by': user['id'],
            'rejected_at': now(), 'updated_at': now(),
        }})
        if not result.modified_count:
            fail(409, 'PAYMENT_NOT_PENDING', 'This payment is no longer awaiting verification.')
        await audit(user, 'finance.payment_rejected', 'payment', payment_id,
            before={'status': 'pending_verification'}, after={'reason': body.reason.strip()})
        return {'id': payment_id, 'status': 'rejected'}
    if payment.get('method') in ('card', 'online'):
        fail(409, 'PROVIDER_CONFIRMATION_REQUIRED', 'Card and online payments must be confirmed by the configured payment provider.')
    evidence = body.reason.strip()

    async def commit(session):
        current = await db.payments.find_one({'id': payment_id, 'customer_id': {'$in': customer_ids}}, {'_id': 0}, session=session)
        if not current:
            fail(404, 'PAYMENT_NOT_FOUND', 'Payment record not found.')
        if current.get('status') == 'confirmed':
            return {'id': payment_id, 'status': 'confirmed', 'already_verified': True}
        if current.get('status') != 'pending_verification' or current.get('created_by') == user['id']:
            fail(409, 'PAYMENT_NOT_PENDING', 'This payment is no longer eligible for verification.')
        if current.get('method') in ('card', 'online'):
            fail(409, 'PROVIDER_CONFIRMATION_REQUIRED', 'Card and online payments must be confirmed by the configured payment provider.')
        allocation = None
        invoice = None
        if current.get('invoice_id'):
            invoice = await db.invoices.find_one({'id': current['invoice_id'], 'customer_id': current['customer_id']}, {'_id': 0}, session=session)
            if not invoice or invoice.get('status') not in ('issued', 'partially_paid', 'overdue'):
                fail(409, 'INVOICE_NOT_PAYABLE', 'The linked invoice is not an issued invoice that can receive payment.')
            if current.get('currency', 'EUR') != invoice.get('currency', 'EUR'):
                fail(409, 'CURRENCY_MISMATCH', 'The payment currency does not match the linked invoice.')
            total = invoice.get('amount_total_minor') or invoice.get('total_minor')
            if not isinstance(total, int) or total <= 0:
                fail(409, 'INVOICE_TOTAL_UNAVAILABLE', 'The invoice total must be verified before allocating this payment.')
            allocations = await db.payment_allocations.aggregate([
                {'$match': {'invoice_id': invoice['id'], 'customer_id': invoice['customer_id'], 'status': {'$in': ['confirmed', 'posted']}}},
                {'$group': {'_id': None, 'total': {'$sum': '$amount_minor'}}},
            ], session=session).to_list(1)
            allocation_paid = allocations[0]['total'] if allocations else 0
            credits = await db.credit_notes.aggregate([
                {'$match': {'invoice_id': invoice['id'], 'customer_id': invoice['customer_id'], 'status': 'issued'}},
                {'$group': {'_id': None, 'total': {'$sum': '$amount_total_minor'}}},
            ], session=session).to_list(1)
            credited = credits[0]['total'] if credits else 0
            outstanding, paid = _invoice_payment_balance(total, allocation_paid, invoice.get('paid_minor', 0), credited)
            if current['amount_minor'] > outstanding:
                fail(409, 'PAYMENT_EXCEEDS_BALANCE', 'The payment exceeds the invoice balance. Remove the invoice link or review the invoice first.')
            paid_after = paid + current['amount_minor']
            remaining_after_credits = max(0, total - credited)
            invoice_status = 'paid' if paid_after >= remaining_after_credits else 'partially_paid'
            invoice_revision = invoice.get('revision') or 1
            invoice_filter = _invoice_revision_filter(invoice['id'], invoice_revision)
            invoice_filter['status'] = invoice['status']
            update = await db.invoices.update_one(invoice_filter, {'$set': {
                'paid_minor': paid_after, 'status': invoice_status, 'updated_at': now(),
                'updated_by': user['id'], 'revision': invoice_revision + 1,
            }}, session=session)
            if not update.modified_count:
                fail(409, 'INVOICE_CHANGED', 'The invoice changed during payment review. Reload and retry.')
            allocation = document(customer_id=current['customer_id'], customer_name=current.get('customer_name', ''),
                payment_id=payment_id, invoice_id=invoice['id'], amount_minor=current['amount_minor'],
                currency=current.get('currency', 'EUR'), status='confirmed', reference=evidence,
                source='manual_finance_verification', created_by=user['id'])
            await db.payment_allocations.insert_one(allocation.copy(), session=session)
        changes = {
            'status': 'confirmed', 'verification_reference': evidence, 'verified_by': user['id'], 'verified_at': now(),
            'allocated_minor': allocation['amount_minor'] if allocation else current.get('allocated_minor', 0),
            'updated_at': now(),
        }
        if allocation:
            changes['allocation_id'] = allocation['id']
        result = await db.payments.update_one({'id': payment_id, 'status': 'pending_verification'},
            {'$set': changes, '$inc': {'record_version': 1}}, session=session)
        if not result.modified_count:
            fail(409, 'PAYMENT_NOT_PENDING', 'This payment is no longer awaiting verification.')
        await audit(user, 'finance.payment_verified', 'payment', payment_id,
            before={'status': 'pending_verification'}, after={'invoice_id': invoice['id'] if invoice else None,
                'amount_minor': current['amount_minor'], 'evidence_reference': evidence}, session=session)
        return {'id': payment_id, 'status': 'confirmed', 'allocation_id': allocation['id'] if allocation else None}

    return await transaction(commit)


@router.post('/finance/accounting/payments/{payment_id}/allocations', response_model=Result)
async def allocate_verified_payment(payment_id: str, body: PaymentAllocationRequest, user=Depends(current_user),
                                    key: str | None = Header(default=None, alias='Idempotency-Key')):
    await require(user, 'finance.approve')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to allocate a payment.')
    if not key or not 8 <= len(key) <= 120:
        fail(422, 'IDEMPOTENCY_REQUIRED', 'A valid request identifier is required.')
    customer_ids = await _customer_ids(user)
    customer_id_scope = set(customer_ids)
    request_key = digest(user['id'] + ':payment-allocation:' + key)
    request_hash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()

    def public_result(row, already=False):
        return {'id': row['id'], 'payment_id': row['payment_id'], 'invoice_id': row['invoice_id'],
            'amount_minor': row['amount_minor'], 'currency': row['currency'], 'status': row['status'],
            'already_allocated': already}

    existing = await db.payment_allocations.find_one({'request_key': request_key}, {'_id': 0})
    if existing:
        if existing.get('customer_id') not in customer_id_scope:
            fail(404, 'ALLOCATION_NOT_FOUND', 'Payment allocation not found.')
        if existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different allocation details.')
        return public_result(existing, True)

    async def commit(session):
        prior = await db.payment_allocations.find_one({'request_key': request_key}, {'_id': 0}, session=session)
        if prior:
            if prior.get('customer_id') not in customer_id_scope:
                fail(404, 'ALLOCATION_NOT_FOUND', 'Payment allocation not found.')
            if prior.get('request_hash') != request_hash:
                fail(409, 'REQUEST_CONFLICT', 'This request identifier was used for different allocation details.')
            return public_result(prior, True)
        payment = await db.payments.find_one({'id': payment_id, 'customer_id': {'$in': customer_ids}}, {'_id': 0}, session=session)
        if not payment:
            fail(404, 'PAYMENT_NOT_FOUND', 'Payment record not found.')
        if payment.get('created_by') == user['id']:
            fail(403, 'SELF_APPROVAL', 'A different Finance approver must allocate this payment.')
        if payment.get('status') not in ('confirmed', 'posted'):
            fail(409, 'PAYMENT_NOT_VERIFIED', 'Only a confirmed payment can be allocated.')
        payment_total = payment.get('amount_minor')
        if not isinstance(payment_total, int) or payment_total <= 0:
            fail(409, 'PAYMENT_TOTAL_UNAVAILABLE', 'The payment amount must be verified before allocating it.')
        invoice = await db.invoices.find_one({'id': body.invoice_id, 'customer_id': payment['customer_id']}, {'_id': 0}, session=session)
        if not invoice or invoice.get('status') not in ('issued', 'partially_paid', 'overdue'):
            fail(409, 'INVOICE_NOT_PAYABLE', 'Select an issued invoice belonging to this customer.')
        if payment.get('currency', 'EUR') != invoice.get('currency', 'EUR'):
            fail(409, 'CURRENCY_MISMATCH', 'The payment currency must match the invoice.')
        if payment.get('shop_order_id'):
            # Shop collections are held for the exact order's approved fiscal
            # invoice. Do not divert a Shop receipt to unrelated balances.
            order = await db.checkout_orders.find_one({'id': payment['shop_order_id'],
                'payment_id': payment_id, 'invoice_id': invoice['id'], 'payment_status': 'paid',
                'livemode': True, 'verified_source': 'provider_api'},
                {'_id': 0, 'id': 1}, session=session)
            if (not order or invoice.get('shop_order_id') != payment['shop_order_id']
                    or invoice.get('tax_status') not in ('approved', 'verified')
                    or invoice.get('amount_total_minor') != payment_total):
                # A changed fiscal total or unresolved tax status requires Finance review.
                fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'Allocate this Shop receipt only to its reviewed issued invoice.')
            locked_order = await db.checkout_orders.update_one(
                {'id': order['id'], 'payment_status': 'paid', 'payment_id': payment_id, 'invoice_id': invoice['id']},
                {'$inc': {'finance_allocation_revision': 1}}, session=session)
            if not locked_order.modified_count:
                fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'Shop payment changed during allocation.')
        total_allocations = await db.payment_allocations.aggregate([
            {'$match': {'payment_id': payment_id, 'customer_id': payment['customer_id'], 'status': {'$in': ['confirmed', 'posted']}}},
            {'$group': {'_id': None, 'total': {'$sum': '$amount_minor'}}},
        ], session=session).to_list(1)
        allocated_total = total_allocations[0]['total'] if total_allocations else 0
        payment_remaining, allocated_before = _payment_unallocated_balance(
            payment_total, allocated_total, payment.get('allocated_minor', 0))
        if body.amount_minor > payment_remaining:
            fail(409, 'ALLOCATION_EXCEEDS_PAYMENT', 'The allocation exceeds the unallocated payment balance.')
        invoice_total = invoice.get('amount_total_minor') or invoice.get('total_minor')
        if not isinstance(invoice_total, int) or invoice_total <= 0:
            fail(409, 'INVOICE_TOTAL_UNAVAILABLE', 'The invoice total must be verified before allocating this payment.')
        invoice_allocations = await db.payment_allocations.aggregate([
            {'$match': {'invoice_id': invoice['id'], 'customer_id': invoice['customer_id'], 'status': {'$in': ['confirmed', 'posted']}}},
            {'$group': {'_id': None, 'total': {'$sum': '$amount_minor'}}},
        ], session=session).to_list(1)
        credits = await db.credit_notes.aggregate([
            {'$match': {'invoice_id': invoice['id'], 'customer_id': invoice['customer_id'], 'status': 'issued'}},
            {'$group': {'_id': None, 'total': {'$sum': '$amount_total_minor'}}},
        ], session=session).to_list(1)
        credited = credits[0]['total'] if credits else 0
        invoice_remaining, invoice_paid = _invoice_payment_balance(invoice_total,
            invoice_allocations[0]['total'] if invoice_allocations else 0, invoice.get('paid_minor', 0), credited)
        if body.amount_minor > invoice_remaining:
            fail(409, 'ALLOCATION_EXCEEDS_INVOICE', 'The allocation exceeds the invoice balance.')

        invoice_revision = invoice.get('revision') or 1
        invoice_filter = _invoice_revision_filter(invoice['id'], invoice_revision)
        invoice_filter['status'] = invoice['status']
        paid_after = invoice_paid + body.amount_minor
        invoice_status = 'paid' if paid_after >= max(0, invoice_total - credited) else 'partially_paid'
        changed_invoice = await db.invoices.update_one(invoice_filter, {'$set': {
            'paid_minor': paid_after, 'status': invoice_status, 'updated_at': now(),
            'updated_by': user['id'], 'revision': invoice_revision + 1,
        }}, session=session)
        if not changed_invoice.modified_count:
            fail(409, 'INVOICE_CHANGED', 'The invoice changed during allocation. Reload and retry.')

        allocation = document(customer_id=payment['customer_id'], customer_name=payment.get('customer_name', ''),
            payment_id=payment_id, invoice_id=invoice['id'], amount_minor=body.amount_minor,
            currency=payment.get('currency', 'EUR'), status='confirmed', reference=body.reference,
            source='finance_allocation', request_key=request_key, request_hash=request_hash, created_by=user['id'])
        await db.payment_allocations.insert_one(allocation.copy(), session=session)
        payment_version = payment.get('record_version')
        payment_filter = {'id': payment_id, 'customer_id': payment['customer_id'], 'status': payment['status']}
        payment_filter['record_version'] = payment_version if payment_version is not None else {'$exists': False}
        changed_payment = await db.payments.update_one(payment_filter, {'$set': {
            'allocated_minor': allocated_before + body.amount_minor, 'updated_at': now(),
        }, '$inc': {'record_version': 1}}, session=session)
        if not changed_payment.modified_count:
            fail(409, 'PAYMENT_CHANGED', 'The payment changed during allocation. Reload and retry.')
        await audit(user, 'finance.payment_allocated', 'payment_allocation', allocation['id'],
            after={'payment_id': payment_id, 'invoice_id': invoice['id'], 'amount_minor': body.amount_minor,
                'reference': body.reference}, session=session)
        return public_result(allocation)

    try:
        return await transaction(commit)
    except DuplicateKeyError:
        existing = await db.payment_allocations.find_one({'request_key': request_key}, {'_id': 0})
        if not existing or existing.get('customer_id') not in customer_id_scope or existing.get('request_hash') != request_hash:
            fail(409, 'REQUEST_CONFLICT', 'This request identifier could not be applied to the allocation.')
        return public_result(existing, True)


@router.put('/finance/accounting/expenses/{expense_id}/draft', response_model=Result)
async def update_expense_draft(expense_id: str, body: ExpenseDraftUpdate, user=Depends(current_user)):
    old = await _editable_expense(user, expense_id)
    _date(body.expense_date, 'expense')
    changes = _expense_payload(body)
    changes.update({'status': 'draft', 'updated_at': now(), 'updated_by': user['id'], 'revision': body.revision + 1,
                    'tax_status': 'pending_review', 'amount_basis': 'unverified'})
    result = await db.expenses.update_one(_expense_revision_filter(expense_id, body.revision, old['status']), {'$set': changes,
        '$unset': {'submitted_at': '', 'submitted_by': '', 'reviewed_at': '', 'reviewed_by': '', 'review_reason': ''}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Expense draft changed. Reload it before editing.')
    await audit(user, 'finance.expense_draft_updated', 'expense', expense_id,
                before={'revision': old.get('revision', 1), 'amount_minor': old.get('amount_minor')},
                after={'revision': body.revision + 1, 'amount_minor': body.amount_minor})
    row = await db.expenses.find_one({'id': expense_id}, {'_id': 0})
    return {k: v for k, v in row.items() if k not in ('request_key', 'request_hash')}


@router.post('/finance/accounting/expenses/{expense_id}/submit', response_model=Result)
async def submit_expense_for_review(expense_id: str, body: ExpenseSubmission, user=Depends(current_user)):
    old = await _editable_expense(user, expense_id)
    if old.get('status') != 'draft':
        fail(409, 'EXPENSE_NOT_DRAFT', 'Only an editable expense draft can be submitted for review.')
    submitted_at = now()
    result = await db.expenses.update_one(_expense_revision_filter(expense_id, body.revision), {'$set': {
        'status': 'pending_approval', 'submitted_at': submitted_at, 'submitted_by': user['id'],
        'updated_at': submitted_at, 'updated_by': user['id'], 'revision': body.revision + 1,
    }})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Expense draft changed. Reload it before submitting.')
    await audit(user, 'finance.expense_submitted', 'expense', expense_id,
        before={'status': old['status'], 'revision': body.revision},
        after={'status': 'pending_approval', 'revision': body.revision + 1})
    return {'id': expense_id, 'status': 'pending_approval', 'revision': body.revision + 1}


@router.post('/finance/accounting/expenses/{expense_id}/decision', response_model=Result)
async def decide_expense(expense_id: str, body: ExpenseDecision, user=Depends(current_user)):
    await require(user, 'finance.approve')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'MFA is required to review an expense.')
    reason = body.reason.strip()
    if len(reason) < 5:
        fail(422, 'REASON_REQUIRED', 'Enter a review note of at least five characters.')
    row = await db.expenses.find_one({'id': expense_id, 'owner_org_id': 'rteq'}, {'_id': 0})
    if not row:
        fail(404, 'EXPENSE_NOT_FOUND', 'Expense record not found.')
    if row.get('created_by') == user['id'] or row.get('submitted_by') == user['id']:
        fail(403, 'SELF_APPROVAL', 'A different Finance approver must review this expense.')
    if row.get('status') != 'pending_approval':
        fail(409, 'EXPENSE_NOT_PENDING', 'This expense is no longer awaiting review.')
    revision = row.get('revision') or 1
    reviewed_at = now()
    status = 'approved' if body.action == 'approve' else 'rejected'
    result = await db.expenses.update_one({
        'id': expense_id, 'owner_org_id': 'rteq', 'status': 'pending_approval', 'revision': revision,
        'created_by': {'$ne': user['id']}, 'submitted_by': {'$ne': user['id']},
    }, {'$set': {
        'status': status, 'review_reason': reason, 'reviewed_at': reviewed_at, 'reviewed_by': user['id'],
        'updated_at': reviewed_at, 'updated_by': user['id'], 'revision': revision + 1,
    }})
    if not result.modified_count:
        fail(409, 'EXPENSE_NOT_PENDING', 'This expense changed or is no longer awaiting review.')
    await audit(user, f'finance.expense_{status}', 'expense', expense_id,
        before={'status': 'pending_approval', 'revision': revision},
        after={'status': status, 'reason': reason, 'revision': revision + 1})
    return {'id': expense_id, 'status': status, 'revision': revision + 1}


@router.post('/finance/accounting/expenses/{expense_id}/void', response_model=Result)
async def void_expense_draft(expense_id: str, body: ExpenseDraftVoid, user=Depends(current_user)):
    old = await _editable_expense(user, expense_id)
    reason = body.reason.strip()
    if len(reason) < 5:
        fail(422, 'REASON_REQUIRED', 'Enter a reason of at least five characters.')
    result = await db.expenses.update_one(_expense_revision_filter(expense_id, body.revision, old['status']), {'$set': {
        'status': 'void', 'void_reason': reason, 'voided_at': now(), 'voided_by': user['id'],
        'updated_at': now(), 'updated_by': user['id'], 'revision': body.revision + 1,
    }})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Expense draft changed. Reload it before voiding.')
    await audit(user, 'finance.expense_draft_voided', 'expense', expense_id,
                before={'status': old['status'], 'revision': old.get('revision', 1)},
                after={'status': 'void', 'reason': reason})
    return {'id': expense_id, 'status': 'void', 'revision': body.revision + 1}


async def _approved_expense_totals(user):
    if 'finance.read' not in permissions(user):
        return []
    return await db.expenses.aggregate([
        {'$match': {'owner_org_id': 'rteq', 'status': 'approved'}},
        {'$group': {'_id': {'$ifNull': ['$currency', 'EUR']}, 'approved_total_minor': {'$sum': '$amount_minor'}, 'approved_count': {'$sum': 1}}},
        {'$project': {'_id': 0, 'currency': '$_id', 'approved_total_minor': 1, 'approved_count': 1}},
        {'$sort': {'currency': 1}},
    ]).to_list(100)


@router.get('/finance/accounting/summary', response_model=Result)
async def accounting_summary(user=Depends(current_user)):
    customer_ids = await _customer_ids(user)
    if not customer_ids:
        can_read_expenses = 'finance.read' in permissions(user)
        return {'currency_totals': [], 'expense_totals': await _approved_expense_totals(user), 'invoice_numbering': await _invoice_numbering_state(), 'exceptions': {'overdue_invoices': 0, 'failed_payments': 0, 'payments_to_verify': 0, 'credit_notes_to_review': 0, 'funding_to_review': 0, 'refunds_to_review': 0,
            'expense_drafts_to_review': await db.expenses.count_documents({'owner_org_id': 'rteq', 'status': 'pending_approval'}) if can_read_expenses else 0,
            'expense_drafts': await db.expenses.count_documents({'owner_org_id': 'rteq', 'status': 'draft'}) if can_read_expenses else 0}}
    today = now()[:10]
    today_date = datetime.strptime(today, '%Y-%m-%d').date()
    cutoff_30 = (today_date - timedelta(days=30)).isoformat()
    cutoff_60 = (today_date - timedelta(days=60)).isoformat()
    cutoff_90 = (today_date - timedelta(days=90)).isoformat()
    pipeline = [
        {'$match': {'customer_id': {'$in': customer_ids}, 'status': {'$in': ['issued', 'paid', 'partially_paid', 'overdue']}}},
        {'$lookup': {'from': 'payment_allocations', 'let': {'invoice': '$id', 'customer': '$customer_id'}, 'pipeline': [
            {'$match': {'$expr': {'$and': [{'$eq': ['$invoice_id', '$$invoice']}, {'$eq': ['$customer_id', '$$customer']}, {'$in': ['$status', ['posted', 'confirmed']]}]}}},
            {'$group': {'_id': None, 'total': {'$sum': '$amount_minor'}}}], 'as': 'allocations'}},
        {'$lookup': {'from': 'credit_notes', 'let': {'invoice': '$id', 'customer': '$customer_id'}, 'pipeline': [
            {'$match': {'$expr': {'$and': [{'$eq': ['$invoice_id', '$$invoice']}, {'$eq': ['$customer_id', '$$customer']}, {'$eq': ['$status', 'issued']}]}}},
            {'$group': {'_id': None, 'total': {'$sum': '$amount_total_minor'}}}], 'as': 'credits'}},
        {'$project': {
            'currency': {'$ifNull': ['$currency', 'EUR']},
            'amount': {'$ifNull': ['$amount_total_minor', {'$ifNull': ['$total_minor', 0]}]},
            'paid': {'$max': [{'$ifNull': [{'$arrayElemAt': ['$allocations.total', 0]}, 0]}, {'$ifNull': ['$paid_minor', 0]}]},
            'credit': {'$ifNull': [{'$arrayElemAt': ['$credits.total', 0]}, 0]},
            'due_date': 1}},
        {'$project': {'currency': 1, 'amount': 1, 'paid': 1, 'credit': 1,
            'outstanding': {'$max': [0, {'$subtract': ['$amount', {'$add': ['$paid', '$credit']}]}]}, 'due_date': 1}},
        {'$group': {'_id': '$currency', 'invoiced_minor': {'$sum': '$amount'}, 'paid_minor': {'$sum': '$paid'},
            'credit_notes_minor': {'$sum': '$credit'}, 'outstanding_minor': {'$sum': '$outstanding'},
            'overdue_minor': {'$sum': {'$cond': [{'$and': [{'$lt': ['$due_date', today]}, {'$gt': ['$outstanding', 0]}]}, '$outstanding', 0]}},
            'aging_current_minor': {'$sum': {'$cond': [{'$or': [{'$gte': ['$due_date', today]}, {'$eq': [{'$ifNull': ['$due_date', '']}, '']}]}, '$outstanding', 0]}},
            'aging_1_30_minor': {'$sum': {'$cond': [{'$and': [{'$lt': ['$due_date', today]}, {'$gte': ['$due_date', cutoff_30]}]}, '$outstanding', 0]}},
            'aging_31_60_minor': {'$sum': {'$cond': [{'$and': [{'$lt': ['$due_date', cutoff_30]}, {'$gte': ['$due_date', cutoff_60]}]}, '$outstanding', 0]}},
            'aging_61_90_minor': {'$sum': {'$cond': [{'$and': [{'$lt': ['$due_date', cutoff_60]}, {'$gte': ['$due_date', cutoff_90]}]}, '$outstanding', 0]}},
            'aging_90_plus_minor': {'$sum': {'$cond': [{'$lt': ['$due_date', cutoff_90]}, '$outstanding', 0]}}}},
        {'$project': {'_id': 0, 'currency': '$_id', 'invoiced_minor': 1, 'paid_minor': 1, 'credit_notes_minor': 1, 'outstanding_minor': 1,
            'overdue_minor': 1, 'aging_current_minor': 1, 'aging_1_30_minor': 1, 'aging_31_60_minor': 1, 'aging_61_90_minor': 1, 'aging_90_plus_minor': 1}},
        {'$sort': {'currency': 1}},
    ]
    totals = await db.invoices.aggregate(pipeline).to_list(100)
    exceptions = {
        'overdue_invoices': await db.invoices.count_documents({'customer_id': {'$in': customer_ids}, 'status': {'$in': ['issued', 'partially_paid', 'overdue']}, 'due_date': {'$lt': today}}),
        'failed_payments': await db.checkout_orders.count_documents({'customer_id': {'$in': customer_ids}, 'payment_status': 'failed'}),
        'payments_to_verify': await db.payments.count_documents({'customer_id': {'$in': customer_ids}, 'status': 'pending_verification'}),
        'credit_notes_to_review': await db.credit_notes.count_documents({'customer_id': {'$in': customer_ids}, 'status': 'pending_approval'}),
        'funding_to_review': await db.funding_requests.count_documents({'customer_id': {'$in': customer_ids}, 'status': {'$in': ['pending', 'awaiting_policy_review']}}),
        'refunds_to_review': await db.refund_requests.count_documents({'customer_id': {'$in': customer_ids}, 'status': {'$in': ['pending', 'pending_approval']}}),
        'expense_drafts_to_review': await db.expenses.count_documents({'owner_org_id': 'rteq', 'status': 'pending_approval'}) if 'finance.read' in permissions(user) else 0,
        'expense_drafts': await db.expenses.count_documents({'owner_org_id': 'rteq', 'status': 'draft'}) if 'finance.read' in permissions(user) else 0,
    }
    return {'currency_totals': totals, 'expense_totals': await _approved_expense_totals(user), 'invoice_numbering': await _invoice_numbering_state(), 'exceptions': exceptions, 'posting_enabled': False,
        'gate': 'Invoice issue, tax calculation and financial posting still require approved policy and transaction-capable infrastructure.'}


@router.get('/finance/accounting/payment-details/{record_id}', response_model=Result)
async def accounting_payment_details(
    record_id: str,
    source: Literal['manual', 'shop'] = Query('manual'),
    user=Depends(current_user),
):
    """Read-only detail for Finance payments, with scoped provider-event and audit context."""
    await require(user, 'finance.read')
    customer_ids = await _customer_ids(user)
    if source == 'manual':
        payment = await db.payments.find_one(
            {'id': record_id, 'customer_id': {'$in': customer_ids}},
            {'_id': 0, 'id': 1, 'customer_id': 1, 'customer_name': 1, 'amount_minor': 1,
             'allocated_minor': 1, 'currency': 1, 'status': 1, 'payment_date': 1, 'method': 1,
             'reference': 1, 'invoice_id': 1, 'created_at': 1, 'verified_at': 1, 'verified_by': 1,
             'verified_source': 1, 'provider': 1, 'provider_reference': 1, 'provider_payment_id': 1,
             'payment_intent': 1, 'provider_session_id': 1, 'payment_link_id': 1, 'review_reason': 1},
        )
        if not payment:
            fail(404, 'PAYMENT_NOT_FOUND', 'Payment record not found.')
        allocations = await db.payment_allocations.find(
            {'payment_id': record_id, 'customer_id': payment['customer_id']},
            {'_id': 0, 'id': 1, 'invoice_id': 1, 'amount_minor': 1, 'currency': 1,
             'status': 1, 'reference': 1, 'created_at': 1},
        ).sort([('created_at', 1), ('id', 1)]).limit(100).to_list(100)
        provider_id = payment.get('provider')
        provider_session_id = payment.get('provider_session_id')
        payment_intent = payment.get('payment_intent')
        audit_entity_ids = [record_id, *(row['id'] for row in allocations)]
        audit_entity_types = ['payment', 'payment_allocation', 'payment_event']
        view = {
            'id': payment['id'], 'customer_id': payment['customer_id'],
            'customer_name': payment.get('customer_name', ''), 'amount_minor': payment.get('amount_minor'),
            'currency': payment.get('currency', 'EUR'), 'status': payment.get('status'),
            'method': payment.get('method'), 'reference': payment.get('reference'),
            'invoice_id': payment.get('invoice_id'),
            'payment_date': payment.get('payment_date'), 'created_at': payment.get('created_at'),
            'verified_at': payment.get('verified_at'), 'verified_source': payment.get('verified_source'),
            'allocated_minor': payment.get('allocated_minor', 0),
            'payment_link_id': payment.get('payment_link_id'), 'review_reason': payment.get('review_reason'),
            'provider': provider_id, 'provider_reference': payment.get('provider_reference')
                or payment.get('provider_payment_id') or payment_intent or provider_session_id,
        }
    else:
        order = await db.checkout_orders.find_one(
            {'id': record_id, 'customer_id': {'$in': customer_ids}},
            {'_id': 0, 'id': 1, 'customer_id': 1, 'customer_name': 1, 'provider': 1,
             'provider_session_id': 1, 'payment_intent': 1, 'amount_total_minor': 1,
             'checkout_subtotal_minor': 1, 'subtotal_minor': 1, 'currency': 1,
             'payment_status': 1, 'status': 1, 'refunded_minor': 1, 'verified_at': 1,
             'verified_source': 1, 'livemode': 1, 'created_at': 1},
        )
        if not order:
            fail(404, 'PAYMENT_NOT_FOUND', 'Payment record not found.')
        provider_id = order.get('provider')
        provider_session_id = order.get('provider_session_id')
        payment_intent = order.get('payment_intent')
        allocations = []
        audit_entity_ids = [record_id]
        audit_entity_types = ['checkout_order', 'payment_event']
        view = {
            'id': order['id'], 'customer_id': order['customer_id'],
            'customer_name': order.get('customer_name', ''),
            'amount_minor': order.get('amount_total_minor') or order.get('checkout_subtotal_minor') or order.get('subtotal_minor'),
            'currency': order.get('currency', 'EUR'), 'status': order.get('payment_status'),
            'order_status': order.get('status'), 'method': provider_id,
            'reference': provider_session_id,
            'payment_date': order.get('verified_at'), 'created_at': order.get('created_at'),
            'verified_at': order.get('verified_at'), 'verified_source': order.get('verified_source'),
            'allocated_minor': 0, 'refunded_minor': order.get('refunded_minor', 0),
            'provider': provider_id,
            'provider_reference': payment_intent or provider_session_id,
            'livemode': order.get('livemode'),
        }

    event_clauses = []
    if provider_id in ('stripe','revolut'):
        if provider_session_id:
            event_clauses.append({'event_data.object_id': provider_session_id})
        if payment_intent:
            event_clauses.append({'event_data.payment_intent': payment_intent})
    events = []
    if event_clauses:
        events = await db.payment_events.find(
            {'provider': provider_id, '$or': event_clauses},
            {'_id': 0, 'event_id': 1, 'event_type': 1, 'status': 1, 'attempt_count': 1,
             'created_at': 1, 'processed_at': 1, 'failed_at': 1, 'last_error_code': 1,
             'manual_retry_required': 1},
        ).sort([('created_at', 1), ('event_id', 1)]).limit(50).to_list(50)
    audit_entity_ids.extend(row['event_id'] for row in events)
    audit_rows = await db.audit_events.find(
        {'entity_id': {'$in': list(dict.fromkeys(audit_entity_ids))},
         'entity_type': {'$in': audit_entity_types}},
        {'_id': 0, 'id': 1, 'entity_id': 1, 'action': 1, 'actor_user_id': 1,
         'actor_name': 1, 'created_at': 1},
    ).sort([('created_at', 1), ('id', 1)]).limit(100).to_list(100)
    return {
        'source': source,
        'payment': view,
        'allocations': allocations,
        'webhook_status': ('not_applicable' if source == 'manual' and provider_id not in ('stripe','revolut')
                           else events[-1].get('status', 'not_received') if events else 'not_received'),
        'webhook_events': events,
        'audit_trail': audit_rows,
    }


def provider_payment_label(provider_id):
    """Provider labels are distinct from card / Revolut Pay payment methods."""
    return {'stripe':'Stripe','revolut':'Revolut Business'}.get(provider_id)

async def annotate_verified_invoice_payments(invoices):
    """Read-only settled-payment attribution; never rewrite an issued invoice."""
    if not invoices:return invoices
    ids=[item['id'] for item in invoices]
    maximum=min(12500,len(ids)*50)
    records=await db.payment_links.find({
        'invoice_id':{'$in':ids},
        'provider':{'$in':['stripe','revolut']},
        'status':'paid','payment_status':'paid','verified_at':{'$type':'string'},
    },{'_id':0,'id':1,'invoice_id':1,'provider':1,'amount_minor':1,'currency':1,'verified_at':1}
    ).sort('verified_at',-1).limit(maximum).to_list(maximum)
    by_invoice={}
    seen=set()
    for record in records:
        if record.get('id') in seen:continue
        seen.add(record.get('id'))
        amount=record.get('amount_minor')
        if type(amount) is not int or amount<=0:continue
        item={'payment_link_id':record['id'],'provider':record['provider'],
              'provider_name':provider_payment_label(record['provider']),
              'amount_minor':amount,'currency':record.get('currency','EUR'),
              'verified_at':record.get('verified_at')}
        by_invoice.setdefault(record['invoice_id'],[]).append(item)
    for invoice in invoices:
        invoice['payment_methods']=by_invoice.get(invoice['id'],[])
    return invoices

@router.get('/finance/accounting/provider-collections', response_model=Result)
async def payment_provider_collections(
    start_date: str = Query('',max_length=10),
    end_date: str = Query('',max_length=10),
    user=Depends(current_user),
):
    """Finance-only verified collections, segmented by originating provider AND
    channel. Never mix invoice links and online Shop orders or treat authorisations
    as collected funds. POS is an explicitly separate, unreleased channel."""
    await require(user,'finance.read')
    customer_ids=await _customer_ids(user)
    end=_date(end_date,'end') or now()[:10]
    start=_date(start_date,'start') or (datetime.fromisoformat(end)-timedelta(days=29)).date().isoformat()
    if start>end or (datetime.fromisoformat(end)-datetime.fromisoformat(start)).days>366:
        fail(422,'INVALID_PERIOD','Choose a valid date range up to one year.')
    beginning=start+'T00:00:00'
    ending=end+'T23:59:59.999999'
    scope={'customer_id':{'$in':customer_ids},'provider':{'$in':['stripe','revolut']}}
    shop_pipeline=[
        {'$match':{**scope,'payment_status':{'$in':['paid','refunded','partially_refunded']},
                   'verified_source':'provider_api','created_at':{'$gte':beginning,'$lte':ending}}},
        {'$group':{'_id':{'provider':'$provider','currency':'$currency'},
                   'transactions':{'$sum':1},
                   'gross_verified_minor':{'$sum':{'$ifNull':['$amount_total_minor',{'$ifNull':['$checkout_subtotal_minor',0]}]}},
                   'refunded_minor':{'$sum':{'$ifNull':['$refunded_minor',0]}}}},
    ]
    invoice_pipeline=[
        {'$match':{**scope,'status':'paid','payment_status':'paid',
                   'verified_at':{'$gte':beginning,'$lte':ending}}},
        {'$group':{'_id':{'provider':'$provider','currency':'$currency'},
                   'transactions':{'$sum':1},
                   'gross_verified_minor':{'$sum':'$amount_minor'}}},
    ]
    shops=await db.checkout_orders.aggregate(shop_pipeline).to_list(100)
    invoices=await db.payment_links.aggregate(invoice_pipeline).to_list(100)
    result=[]
    for channel,rows in [('online_shop',shops),('issued_invoices',invoices)]:
        for record in rows:
            group=record.get('_id') or {}
            provider=group.get('provider')
            currency=str(group.get('currency') or 'EUR').upper()
            if provider not in ('stripe','revolut'):continue
            gross=record.get('gross_verified_minor',0)
            if type(gross) is not int or gross<0:continue
            refunded=record.get('refunded_minor',0) if channel=='online_shop' else 0
            if type(refunded) is not int or refunded<0:continue
            result.append({'provider':provider,'provider_name':provider_payment_label(provider),
                           'channel':channel,'currency':currency,
                           'transactions':record.get('transactions',0),
                           'gross_verified_minor':gross,'refunded_minor':refunded,
                           'net_collected_minor':gross-refunded if channel=='online_shop' else None})
    return {'period':{'start':start,'end':end},'rows':sorted(result,key=lambda r:(r['provider'],r['channel'],r['currency'])),
            'pos_sales_enabled':False,
            'definitions':{
             'online_shop':'Verified Shop order charges less confirmed provider refunds; not merchant settlements.',
             'issued_invoices':'Only payment links confirmed as paid by their original provider; invoice refund exceptions require manual Finance reconciliation.',
             'pos':'POS finalization and legal receipts remain disabled until tax, stock and Finance gates are approved.'}}

@router.get('/finance/accounting/{kind}', response_model=Result)
async def accounting_records(
    kind: str,
    status: str = Query('', max_length=40),
    q: str = Query('', max_length=100),
    start_date: str = Query('', max_length=10),
    end_date: str = Query('', max_length=10),
    limit: int = Query(100, ge=1, le=250),
    cursor: str | None = Query(None, max_length=1100),
    user=Depends(current_user),
):
    definition = RECORDS.get(kind)
    if not definition:
        fail(404, 'NOT_FOUND', 'Accounting record type not found.')
    if kind == 'expenses':
        await require(user, 'finance.read')
        customer_ids = None
    else:
        customer_ids = await _customer_ids(user)
    collection, fields = definition
    start = _date(start_date, 'start')
    end = _date(end_date, 'end')
    if start and end and start > end:
        fail(422, 'INVALID_DATE_RANGE', 'The start date must be on or before the end date.')
    q = q.strip()
    context = _cursor_context(kind, status, q, start, end, limit, user['id'])
    after = _decode_cursor(cursor, context, user['id']) if cursor else None
    if kind == 'expenses':
        expense_scope = {'owner_org_id': 'rteq'}
        if 'finance.read' not in permissions(user):
            expense_scope['created_by'] = user['id']
        parts = [expense_scope]
    else:
        parts = [{'customer_id': {'$in': customer_ids}}]
    if status:
        parts.append({'status': status})
    if q:
        pattern = re.escape(q)
        parts.append({'$or': [{'id': {'$regex': pattern, '$options': 'i'}}, {'customer_id': {'$regex': pattern, '$options': 'i'}},
            {'customer_name': {'$regex': pattern, '$options': 'i'}}, {'reference': {'$regex': pattern, '$options': 'i'}},
            {'invoice_no': {'$regex': pattern, '$options': 'i'}}, {'credit_note_no': {'$regex': pattern, '$options': 'i'}},
            {'expense_no': {'$regex': pattern, '$options': 'i'}}, {'vendor_name': {'$regex': pattern, '$options': 'i'}}]})
    if start or end:
        date_filter = {}
        if start: date_filter['$gte'] = start
        if end: date_filter['$lte'] = end + 'T23:59:59.999999'
        parts.append({'expense_date' if kind == 'expenses' else 'created_at': date_filter})
    if after:
        parts.append(_after_cursor(after['created_at'], after['id']))
    query = {'$and': parts}
    projection = {field: 1 for field in fields}
    projection['_id'] = 0
    rows = await db[collection].find(query, projection).sort([('created_at', -1), ('id', -1)]).limit(limit + 1).to_list(limit + 1)
    has_more = len(rows) > limit
    rows = rows[:limit]
    if kind == 'invoices' and rows:
        await annotate_verified_invoice_payments(rows)
        shop_rows = [row for row in rows if row.get('shop_order_id') and row.get('invoice_no')]
        if shop_rows:
            keys = ['shop-invoice:' + row['id'] for row in shop_rows]
            jobs = await db.account_email_outbox.find({'kind': 'shop_invoice', 'delivery_key': {'$in': keys}},
                {'_id': 0, 'invoice_id': 1, 'state': 1, 'sent_at': 1}).limit(len(keys)).to_list(len(keys))
            states = {job['invoice_id']: job for job in jobs}
            for row in shop_rows:
                job = states.get(row['id']) or {}
                row['invoice_email_status'] = job.get('state', 'not_queued')
                if job.get('sent_at'):
                    row['invoice_email_sent_at'] = job['sent_at']
    if kind == 'credit_notes' and rows:
        shop_rows=[row for row in rows if row.get('shop_refund_id') and row.get('credit_note_no')]
        if shop_rows:
            keys=['shop-credit-note:'+row['id'] for row in shop_rows]
            jobs=await db.account_email_outbox.find({'kind':'shop_credit_note','delivery_key':{'$in':keys}},
                {'_id':0,'credit_note_id':1,'state':1,'sent_at':1}).limit(len(keys)).to_list(len(keys))
            states={job['credit_note_id']:job for job in jobs}
            for row in shop_rows:
                row['credit_email_status']=(states.get(row['id']) or {}).get('state','not_queued')
    if kind == 'payments' and rows:
        payment_ids = [row['id'] for row in rows]
        allocation_totals = await db.payment_allocations.aggregate([
            {'$match': {'customer_id': {'$in': customer_ids}, 'payment_id': {'$in': payment_ids}, 'status': {'$in': ['confirmed', 'posted']}}},
            {'$group': {'_id': '$payment_id', 'total': {'$sum': '$amount_minor'}}},
        ]).to_list(len(payment_ids))
        allocated_by_payment = {row['_id']: row['total'] for row in allocation_totals}
        for row in rows:
            row['allocated_minor'] = max(row.get('allocated_minor', 0) or 0, allocated_by_payment.get(row['id'], 0))
    next_cursor = _encode_cursor(rows[-1], context, user['id']) if has_more and rows else None
    await audit(user, 'finance.accounting_list_viewed', collection, after={'kind': kind, 'count': len(rows), 'filtered': bool(status or q or start or end)})
    return {'items': rows, 'next_cursor': next_cursor}


def _accounting_csv_value(value):
    if value is None:
        text = ''
    elif isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    elif isinstance(value, datetime):
        text = value.isoformat()
    else:
        text = str(value)
    if isinstance(value, str) and text.lstrip()[:1] in ('=', '+', '-', '@'):
        return "'" + text
    return text


@router.get('/finance/accounting/{kind}/export')
async def export_accounting_records(
    kind: str,
    status: str = Query('', max_length=40),
    q: str = Query('', max_length=100),
    start_date: str = Query('', max_length=10),
    end_date: str = Query('', max_length=10),
    user=Depends(current_user),
):
    definition = RECORDS.get(kind)
    if not definition:
        fail(404, 'NOT_FOUND', 'Accounting record type not found.')
    await rate_limit('finance-accounting-export:' + user['id'], 5, 60)
    if kind == 'expenses':
        await require(user, 'finance.read')
        customer_ids = None
    else:
        customer_ids = await _customer_ids(user)
    collection, fields = definition
    start = _date(start_date, 'start')
    end = _date(end_date, 'end')
    if start and end and start > end:
        fail(422, 'INVALID_DATE_RANGE', 'The start date must be on or before the end date.')
    parts = []
    if kind == 'expenses':
        expense_scope = {'owner_org_id': 'rteq'}
        if 'finance.read' not in permissions(user):
            expense_scope['created_by'] = user['id']
        parts.append(expense_scope)
    else:
        parts.append({'customer_id': {'$in': customer_ids}})
    if status:
        parts.append({'status': status})
    search = q.strip()
    if search:
        pattern = re.escape(search)
        parts.append({'$or': [{'id': {'$regex': pattern, '$options': 'i'}}, {'customer_id': {'$regex': pattern, '$options': 'i'}},
            {'customer_name': {'$regex': pattern, '$options': 'i'}}, {'reference': {'$regex': pattern, '$options': 'i'}},
            {'invoice_no': {'$regex': pattern, '$options': 'i'}}, {'credit_note_no': {'$regex': pattern, '$options': 'i'}},
            {'expense_no': {'$regex': pattern, '$options': 'i'}}, {'vendor_name': {'$regex': pattern, '$options': 'i'}}]})
    if start or end:
        date_filter = {}
        if start:
            date_filter['$gte'] = start
        if end:
            date_filter['$lte'] = end + 'T23:59:59.999999'
        parts.append({'expense_date' if kind == 'expenses' else 'created_at': date_filter})
    projection = {field: 1 for field in fields}
    projection['_id'] = 0
    rows = await db[collection].find({'$and': parts}, projection).sort([('created_at', -1), ('id', -1)])\
        .limit(ACCOUNTING_EXPORT_MAX_ROWS + 1).to_list(ACCOUNTING_EXPORT_MAX_ROWS + 1)
    if len(rows) > ACCOUNTING_EXPORT_MAX_ROWS:
        fail(413, 'EXPORT_TOO_LARGE', 'Narrow the filters; a single Finance export can contain at most 10,000 records.')
    if kind == 'invoices' and rows:
        for start_index in range(0,len(rows),200):
            await annotate_verified_invoice_payments(rows[start_index:start_index+200])
    output = io.StringIO()
    writer = csv.writer(output)
    columns=fields+('verified_payment_methods',) if kind=='invoices' else fields
    writer.writerow(columns)
    for row in rows:
        data=[_accounting_csv_value(row.get(field)) for field in fields]
        if kind=='invoices':
            methods=[{'provider':item['provider'],'provider_name':item['provider_name'],
                'verified_amount_minor':item['amount_minor'],'currency':item['currency'],
                'verified_at':item['verified_at']} for item in row.get('payment_methods',[])]
            data.append(_accounting_csv_value(methods))
        writer.writerow(data)
    csv_content = '\ufeff' + output.getvalue()
    if len(csv_content.encode('utf-8')) > ACCOUNTING_EXPORT_MAX_BYTES:
        fail(413, 'EXPORT_TOO_LARGE', 'Narrow the filters; this Finance export exceeds the 8 MB limit.')
    filters = {'kind': kind, 'status': status or None, 'q': search or None, 'start_date': start, 'end_date': end}
    await audit(user, 'finance.accounting_export_downloaded', collection,
        after={'kind': kind, 'row_count': len(rows), 'filters': filters})
    filename = f"rteq-finance-{kind}-{now()[:10]}.csv"
    return Response(csv_content, media_type='text/csv; charset=utf-8', headers={
        'Content-Disposition': f'attachment; filename="{filename}"', 'Cache-Control': 'no-store',
    })
