"""Controlled fiscal review and issue of an already collected Shop order.

Tax amounts and treatment are reviewed against documented accountant evidence;
this module deliberately does not choose VAT rates or infer exemptions.
The existing invoice series must be explicitly activated and configured.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from pydantic import Field
from core import Input, db, document, fail, now, audit, transaction


class ShopTaxLine(Input):
    tax_minor: int = Field(strict=True, ge=0, le=10000000000)
    tax_treatment: str = Field(min_length=2, max_length=120)


class ShopInvoiceTaxReview(Input):
    revision: int = Field(strict=True, ge=1)
    lines: list[ShopTaxLine] = Field(min_length=1, max_length=100)
    evidence_reference: str = Field(min_length=5, max_length=500)


class ShopInvoiceIssue(Input):
    revision: int = Field(strict=True, ge=1)


def reviewed_lines(invoice, review):
    lines = invoice.get('lines') or []
    if len(lines) != len(review.lines):
        fail(422, 'TAX_LINES_MISMATCH', 'Review every immutable invoice line.')
    output = []
    for line, decision in zip(lines, review.lines):
        if decision.tax_treatment.lower() == 'pending_review':
            fail(422, 'TAX_TREATMENT_REQUIRED', 'Enter the approved tax treatment.')
        net = line.get('subtotal_minor')
        if type(net) is not int or net < 0:
            fail(409, 'FINANCE_ORDER_INVALID', 'Invoice line totals require review.')
        output.append({**line, 'tax_minor': decision.tax_minor,
            'tax_treatment': decision.tax_treatment, 'total_minor': net + decision.tax_minor})
    net = sum(line['subtotal_minor'] for line in output)
    tax = sum(line['tax_minor'] for line in output)
    evidence = invoice.get('provider_tax_evidence') or {}
    if (net != invoice.get('subtotal_minor') or net != evidence.get('net_minor')
            or net + tax != evidence.get('collected_minor')
            or tax != evidence.get('provider_tax_minor')):
        fail(409, 'TAX_TOTAL_MISMATCH', 'Reviewed invoice amounts must reconcile exactly to the collected payment.')
    return output, tax, net + tax


def buyer_snapshot(customer):
    name = customer.get('legal_name') or customer.get('business_name') or customer.get('full_name') or customer.get('name')
    fields = {'legal_name': name, 'address': customer.get('billing_address') or customer.get('address'),
        'city': customer.get('city'), 'postal_code': customer.get('postal_code'),
        'country_code': customer.get('country_code'), 'vat_number': customer.get('vat_number') or ''}
    for key in ('legal_name', 'address', 'city', 'postal_code', 'country_code'):
        if not isinstance(fields[key], str) or not fields[key].strip():
            fail(409, 'BILLING_DETAILS_REQUIRED', 'Complete the canonical customer billing details before reviewing tax.')
    if not re.fullmatch(r'[A-Z]{2}', fields['country_code']) or not isinstance(fields['vat_number'], str):
        fail(409, 'BILLING_DETAILS_REQUIRED', 'Review the customer billing details.')
    return {key: value.strip() for key, value in fields.items()}


async def _linked_invoice(invoice_id, customer_ids, session):
    invoice = await db.invoices.find_one({'id': invoice_id, 'customer_id': {'$in': customer_ids},
        'shop_order_id': {'$type': 'string'}}, {'_id': 0}, session=session)
    if not invoice:
        fail(404, 'INVOICE_NOT_FOUND', 'Shop invoice not found.')
    order = await db.checkout_orders.find_one({'id': invoice['shop_order_id'],
        'invoice_id': invoice_id, 'customer_id': invoice['customer_id'],
        'payment_status': 'paid', 'livemode': True, 'verified_source': 'provider_api'},
        {'_id': 0}, session=session)
    if not order:
        fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'The linked Shop order requires review.')
    payment = await db.payments.find_one({'id': order['payment_id'], 'shop_order_id': order['id'],
        'customer_id': invoice['customer_id'], 'status': 'confirmed'}, {'_id': 0}, session=session)
    if (not payment or payment.get('amount_minor') != order.get('amount_total_minor')
            or payment.get('currency') != invoice.get('currency')
            or payment.get('provider_session_id') != order.get('provider_session_id')
            or invoice.get('provider_tax_evidence') != order.get('payment_evidence')):
        fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'The linked payment evidence requires review.')
    return invoice, order, payment


async def review_shop_invoice(invoice_id, review, actor, customer_ids):
    async def commit(session):
        invoice, order, payment = await _linked_invoice(invoice_id, customer_ids, session)
        if invoice.get('status') != 'draft' or invoice.get('revision') != review.revision:
            fail(409, 'VERSION_CONFLICT', 'Invoice changed. Reload before reviewing tax.')
        lines, tax, total = reviewed_lines(invoice, review)
        if total != payment['amount_minor']:
            fail(409, 'TAX_TOTAL_MISMATCH', 'Invoice total differs from the collected payment.')
        customer = await db.customers.find_one({'id': invoice['customer_id']}, {'_id': 0}, session=session)
        if not customer:
            fail(409, 'BILLING_DETAILS_REQUIRED', 'Customer billing details are unavailable.')
        buyer = buyer_snapshot(customer)
        values = {'lines': lines, 'tax_minor': tax, 'amount_total_minor': total,
            'tax_status': 'approved', 'billing_snapshot': buyer,
            'tax_review': {'reviewed_by': actor['id'], 'reviewed_at': now(),
                'evidence_reference': review.evidence_reference}, 'updated_at': now()}
        # Serialize review against refunds and changes to the linked order.
        locked = await db.checkout_orders.update_one({'id': order['id'], 'payment_status': 'paid'},
            {'$inc': {'finance_review_revision': 1}}, session=session)
        if not locked.modified_count:
            fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'The order payment changed.')
        result = await db.invoices.update_one({'id': invoice_id, 'status': 'draft', 'revision': review.revision},
            {'$set': values, '$inc': {'revision': 1}}, session=session)
        if not result.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Invoice changed. Reload before reviewing tax.')
        await audit(actor, 'shop.invoice_tax_reviewed', 'invoice', invoice_id,
            after={'tax_minor': tax, 'amount_total_minor': total, 'revision': review.revision + 1}, session=session)
        return {'id': invoice_id, 'status': 'draft', 'tax_status': 'approved', 'revision': review.revision + 1}
    return await transaction(commit)


async def issue_shop_invoice(invoice_id, revision, actor, customer_ids):
    async def commit(session):
        invoice, order, payment = await _linked_invoice(invoice_id, customer_ids, session)
        if invoice.get('status') == 'paid' and invoice.get('invoice_no') and payment.get('invoice_id') == invoice_id:
            return {'id': invoice_id, 'invoice_no': invoice['invoice_no'], 'status': 'paid'}
        review = invoice.get('tax_review') or {}
        if invoice.get('status') != 'draft' or invoice.get('revision') != revision or invoice.get('tax_status') != 'approved':
            fail(409, 'TAX_REVIEW_REQUIRED', 'An approved current tax review is required.')
        if not review.get('reviewed_by') or review['reviewed_by'] == actor['id']:
            fail(403, 'SELF_APPROVAL', 'A different Finance approver must issue this invoice.')
        if invoice.get('amount_total_minor') != payment['amount_minor'] or payment.get('allocated_minor') != 0:
            fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'The collected payment or allocation has changed.')
        if await db.payment_allocations.find_one({'payment_id': payment['id']}, {'_id': 0, 'id': 1}, session=session):
            fail(409, 'SHOP_FINANCE_REVIEW_REQUIRED', 'Existing allocations require review.')
        # Explicitly approved fiscal series and issuer identity, never seeded as enabled.
        approval = await db.launch_approvals.find_one({'gate': 'shop_invoice_issuance', 'status': 'approved',
            'evidence_reference': {'$type': 'string', '$ne': ''}}, {'_id': 0}, session=session)
        year = datetime.now(ZoneInfo('Europe/Nicosia')).year
        series = await db.invoice_sequences.find_one({'series_id': f'INV-{year}', 'status': 'active', 'year': year},
            {'_id': 0}, session=session)
        issuer = (approval or {}).get('issuer_snapshot')
        if not isinstance(issuer, dict) or not all(isinstance(issuer.get(k), str) and issuer[k].strip()
                for k in ('legal_name', 'address', 'country_code', 'vat_number')) or not series:
            fail(503, 'INVOICE_ISSUANCE_GATED', 'Approved invoice configuration and an active fiscal series are required.')
        issuer = {k: issuer[k].strip() for k in ('legal_name', 'address', 'country_code', 'vat_number')}
        seq, prefix, width = series.get('next_sequence'), series.get('prefix'), series.get('number_width')
        if (type(seq) is not int or seq < 1 or type(width) is not int or not 1 <= width <= 12
                or not isinstance(prefix, str) or not re.fullmatch(r'[A-Z0-9]{1,12}', prefix)):
            fail(409, 'INVOICE_SERIES_INVALID', 'Invoice numbering configuration requires review.')
        number = f'{prefix}-{year}-{seq:0{width}d}'
        if await db.invoices.find_one({'invoice_no': number}, {'_id': 0, 'id': 1}, session=session):
            fail(409, 'INVOICE_SERIES_INVALID', 'The next invoice number is already in use.')
        locked = await db.invoice_sequences.update_one({'series_id': series['series_id'], 'status': 'active',
            'next_sequence': seq}, {'$inc': {'next_sequence': 1}}, session=session)
        if not locked.modified_count:
            fail(409, 'INVOICE_SERIES_CHANGED', 'Invoice numbering changed. Retry.')
        stamp = now()
        total = payment['amount_minor']
        allocation = document(customer_id=invoice['customer_id'], customer_name=invoice.get('customer_name', ''),
            payment_id=payment['id'], invoice_id=invoice_id, amount_minor=total, currency=invoice['currency'],
            status='confirmed', source='shop_invoice_issue', reference=number,
            request_key='shop-invoice-issue:' + invoice_id, created_by=actor['id'])
        updated = await db.invoices.update_one({'id': invoice_id, 'status': 'draft', 'revision': revision},
            {'$set': {'invoice_no': number, 'status': 'paid', 'paid_minor': total, 'issued_at': stamp,
                      'issued_by': actor['id'], 'issuer_snapshot': issuer, 'updated_at': stamp},
             '$inc': {'revision': 1}}, session=session)
        if not updated.modified_count:
            fail(409, 'VERSION_CONFLICT', 'Invoice changed during issue.')
        updated = await db.payments.update_one({'id': payment['id'], 'status': 'confirmed', 'allocated_minor': 0},
            {'$set': {'invoice_id': invoice_id, 'allocated_minor': total, 'updated_at': stamp},
             '$unset': {'review_reason': ''}, '$inc': {'record_version': 1}}, session=session)
        if not updated.modified_count:
            fail(409, 'PAYMENT_CHANGED', 'Payment changed during invoice issue.')
        updated = await db.checkout_orders.update_one({'id': order['id'], 'payment_status': 'paid',
            'invoice_id': invoice_id, 'payment_id': payment['id']},
            {'$set': {'finance_handoff.tax_status': 'approved', 'finance_handoff.issued_at': stamp},
             '$inc': {'finance_allocation_revision': 1}}, session=session)
        if not updated.modified_count:
            fail(409, 'PAYMENT_CHANGED', 'Order changed during invoice issue.')
        await db.payment_allocations.insert_one(allocation, session=session)
        from shop_invoice_email import queue_shop_invoice_email
        await queue_shop_invoice_email(invoice, session)
        await audit(actor, 'shop.invoice_issued', 'invoice', invoice_id,
            after={'invoice_no': number, 'allocation_id': allocation['id'], 'amount_minor': total}, session=session)
        return {'id': invoice_id, 'invoice_no': number, 'status': 'paid'}
    return await transaction(commit)
