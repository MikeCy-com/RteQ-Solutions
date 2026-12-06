"""Bridge verified Shop receipts into canonical Finance records.

Provider tax totals are evidence, not a local VAT determination. No fiscal
number, tax allocation, issued invoice or ledger allocation is created here.
"""
import re
from collections.abc import Mapping
from core import audit, db, document, fail, now, transaction


def provider_tax_evidence(provider, session, order):
    details = session.get('total_details') or {}
    automatic = session.get('automatic_tax') or {}
    if not isinstance(details, Mapping) or not isinstance(automatic, Mapping):
        fail(409, 'TAX_EVIDENCE_INVALID', 'Provider tax evidence requires review.')
    tax, total = details.get('amount_tax', 0), session.get('amount_total')
    net = order.get('checkout_subtotal_minor', order.get('subtotal_minor'))
    if (type(net) is not int or net <= 0 or type(tax) is not int or tax < 0
            or type(total) is not int or total != net + tax):
        fail(409, 'TAX_EVIDENCE_INVALID', 'Provider payment totals require review.')
    intent = session.get('payment_intent')
    if not isinstance(intent, str) or not intent or len(intent) > 200:
        fail(409, 'PAYMENT_REFERENCE_MISSING', 'Provider payment reference requires review.')
    if provider == 'stripe' and not re.fullmatch(r'pi_[A-Za-z0-9_]+', intent):
        fail(409, 'PAYMENT_REFERENCE_MISSING', 'Provider payment reference requires review.')
    if provider == 'revolut' and intent != session.get('id'):
        fail(409, 'PAYMENT_REFERENCE_MISSING', 'Provider payment reference requires review.')
    complete = (provider == 'stripe' and order.get('tax_mode') == 'calc_only'
                and automatic.get('enabled') is True and automatic.get('status') == 'complete'
                and 'amount_tax' in details)
    return {
        'provider': provider, 'session_id': session.get('id'), 'payment_intent': intent,
        'currency': order['currency'].upper(), 'net_minor': net,
        'provider_tax_minor': tax, 'collected_minor': total,
        'tax_mode': order.get('tax_mode'),
        'tax_evidence_status': 'provider_calculated' if complete else 'external_tax_review_required',
    }


def invoice_draft_lines(order):
    result = []
    items = order.get('items') or []
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        fail(409, 'FINANCE_ORDER_INVALID', 'Order lines require review.')
    for line in items:
        qty, price, discount = line.get('quantity'), line.get('price_minor'), line.get('discount_minor', 0)
        if (type(qty) is not int or not 1 <= qty <= 10000
                or type(price) is not int or not 0 <= price <= 100000000
                or type(discount) is not int or not 0 <= discount <= qty * price
                or str(line.get('currency', '')).upper() != order['currency'].upper()):
            fail(409, 'FINANCE_ORDER_INVALID', 'Order line pricing requires review.')
        description = line.get('title')
        if not isinstance(description, str) or not 2 <= len(description.strip()) <= 500:
            fail(409, 'FINANCE_ORDER_INVALID', 'Order line description requires review.')
        result.append({'description': description.strip(), 'quantity': qty,
            'unit_price_minor': price, 'discount_minor': discount,
            'subtotal_minor': qty * price - discount, 'tax_treatment': 'pending_review',
            'tax_minor': None, 'total_minor': None})
    shipping_minor = order.get('shipping_minor', 0)
    if type(shipping_minor) is not int or shipping_minor < 0:
        fail(409, 'FINANCE_ORDER_INVALID', 'Delivery charge requires review.')
    if shipping_minor:
        shipping = order.get('shipping_quote') or {}
        if shipping.get('shipping_minor') != shipping_minor or shipping.get('currency') != order['currency'].upper():
            fail(409, 'FINANCE_ORDER_INVALID', 'Delivery quote requires review.')
        result.append({'description': 'Delivery — ' + str(shipping.get('name_en') or shipping.get('code') or 'Shipping')[:150],
            'quantity': 1, 'unit_price_minor': shipping_minor, 'discount_minor': 0,
            'subtotal_minor': shipping_minor, 'tax_treatment': 'pending_review',
            'tax_minor': None, 'total_minor': None, 'line_type': 'shipping'})
    if sum(line['subtotal_minor'] for line in result) != order['payment_evidence']['net_minor']:
        fail(409, 'FINANCE_ORDER_INVALID', 'Invoice lines do not reconcile to verified payment.')
    return result


async def prepare_shop_finance(order_id):
    """Atomic and idempotent draft + unallocated receipt; existing finance gate applies."""
    async def commit(session):
        order = await db.checkout_orders.find_one({'id': order_id}, {'_id': 0}, session=session)
        if not order:
            fail(404, 'ORDER_NOT_FOUND', 'Order not found.')
        if order.get('payment_status') != 'paid' or order.get('verified_source') != 'provider_api':
            fail(409, 'PAYMENT_NOT_VERIFIED', 'Only a provider-verified paid order can enter Finance.')
        if order.get('livemode') is not True:
            fail(409, 'TEST_PAYMENT', 'Test payments must not create Finance records.')
        handoff = order.get('finance_handoff') or {}
        if handoff.get('state') == 'prepared':
            return {'state': 'prepared', 'invoice_id': order['invoice_id'], 'payment_id': order['payment_id']}
        if order.get('invoice_id') or order.get('payment_id'):
            fail(409, 'FINANCE_LINK_REVIEW', 'Existing Finance links require review before preparing this order.')
        evidence = order.get('payment_evidence')
        if not isinstance(evidence, Mapping) or (
            evidence.get('session_id') != order.get('provider_session_id')
            or evidence.get('provider') != order.get('provider')
            or evidence.get('payment_intent') != order.get('payment_intent')
            or evidence.get('currency') != order['currency'].upper()
            or evidence.get('collected_minor') != order.get('amount_total_minor')
            or evidence.get('provider_tax_minor') != order.get('tax_minor')
            or type(evidence.get('collected_minor')) is not int
            or evidence['collected_minor'] <= 0
            or not evidence.get('payment_intent')
            or not evidence.get('session_id')):
            fail(409, 'FINANCE_EVIDENCE_MISSING', 'Verified payment evidence requires review.')
        if await db.payments.find_one({'provider': order['provider'], '$or': [
            {'provider_session_id': evidence['session_id']}, {'payment_intent': evidence['payment_intent']}]},
            {'_id': 0, 'id': 1}, session=session):
            fail(409, 'FINANCE_LINK_REVIEW', 'This provider payment already exists in Finance.')
        if await db.invoices.find_one({'shop_order_id': order_id}, {'_id': 0, 'id': 1}, session=session):
            fail(409, 'FINANCE_LINK_REVIEW', 'An invoice already references this order.')
        customer = await db.customers.find_one({'id': order['customer_id']},
            {'_id': 0, 'id': 1, 'business_name': 1, 'full_name': 1}, session=session)
        if not customer:
            fail(409, 'FINANCE_CUSTOMER_MISSING', 'The order customer requires Finance review.')
        lines = invoice_draft_lines(order)
        actor = {'id': 'system:shop-finance', 'name': 'Shop Finance integration'}
        common = {'customer_id': customer['id'],
                  'customer_name': customer.get('business_name') or customer.get('full_name') or '',
                  'currency': evidence['currency'], 'shop_order_id': order_id, 'created_by': actor['id']}
        invoice = document(**common, lines=lines, status='draft', revision=1,
            subtotal_minor=evidence['net_minor'], amount_total_minor=None, invoice_no=None,
            tax_status='pending_review', due_date='', notes='Verified Shop payment; VAT and invoice issuance require Finance review.',
            provider_tax_evidence=dict(evidence))
        payment = document(**common, amount_minor=evidence['collected_minor'], allocated_minor=0,
            status='confirmed', payment_date=order.get('verified_at') or now(), method='online',
            reference='Shop order ' + order_id, verified_by=order['provider'],
            verified_at=order.get('verified_at') or now(), provider=order['provider'],
            provider_session_id=evidence['session_id'], payment_intent=evidence['payment_intent'],
            review_reason='SHOP_INVOICE_NOT_ISSUED')
        # Serialize through the order. The same transaction owns both canonical rows.
        result = await db.checkout_orders.update_one(
            {'id': order_id, 'payment_status': 'paid', 'finance_handoff.state': {'$ne': 'prepared'},
             'invoice_id': None, 'payment_id': None},
            {'$set': {'invoice_id': invoice['id'], 'payment_id': payment['id'],
                      'finance_handoff': {'state': 'prepared', 'prepared_at': now(),
                                          'tax_status': 'pending_review'}}}, session=session)
        if not result.modified_count:
            fail(409, 'FINANCE_LINK_REVIEW', 'Order Finance links changed.')
        await db.invoices.insert_one(invoice, session=session)
        await db.payments.insert_one(payment, session=session)
        await audit(actor, 'shop.finance_prepared', 'checkout_order', order_id,
            after={'invoice_id': invoice['id'], 'payment_id': payment['id'],
                   'amount_minor': evidence['collected_minor'], 'currency': evidence['currency']}, session=session)
        return {'state': 'prepared', 'invoice_id': invoice['id'], 'payment_id': payment['id']}
    return await transaction(commit)
