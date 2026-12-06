"""Durable invoice delivery using the existing account email outbox.

Only a unique, explicitly designated and verified billing contact may receive
the fiscal PDF. SMTP acceptance cannot be exactly-once: an uncertain send is
held for staff review and is never automatically repeated.
"""
import re
from html import escape
from core import db, document, now, digest, customer_scope
from notification_policy import notification_email_eligible
from shop_invoice_pdf import render_shop_invoice, ISSUED_STATES
from email_delivery import public_app_url, send_invoice_email


def _recipient_eligible(user, customer_id, contact):
    return bool(user and contact and contact.get('billing') is True
        and contact.get('portal_enabled') is True
        and contact.get('transactional_email') is not False
        and 'finance.read' in (contact.get('portal_permissions') or [])
        and customer_id in (user.get('customer_ids') or [])
        and 'finance.read' not in (user.get('denials') or [])
        and isinstance(user.get('email'), str)
        and user['email'].strip().casefold() == str(contact.get('email', '')).strip().casefold()
        and notification_email_eligible(user, customer_id, [customer_id]))


async def queue_shop_invoice_email(invoice, session, *, credit=False):
    """Called inside issuance; never perform SMTP or render a PDF in a transaction."""
    customer_id = invoice['customer_id']
    customer = await db.customers.find_one({'id': customer_id, 'status': 'active',
        'portal_enabled': {'$ne': False}, 'notification_email': {'$ne': False},
        'onboarding_state': {'$ne': 'pending'}}, {'_id': 0, 'id': 1}, session=session)
    candidates = []
    if customer:
        contacts = await db.customer_contacts.find({'customer_id': customer_id, 'billing': True,
            'portal_enabled': True, 'transactional_email': {'$ne': False},
            'portal_permissions': 'finance.read', 'portal_user_id': {'$type': 'string'}},
            {'_id': 0}, session=session).limit(2).to_list(2)
        if len(contacts) == 1:
            contact = contacts[0]
            user = await db.users.find_one({'id': contact['portal_user_id']}, {'_id': 0}, session=session)
            if _recipient_eligible(user, customer_id, contact):
                candidates.append((contact, user))
    key = ('shop-credit-note:' if credit else 'shop-invoice:') + invoice['id']
    job = document(kind='shop_credit_note' if credit else 'shop_invoice', delivery_key=key,
        **({'credit_note_id':invoice['id']} if credit else {'invoice_id':invoice['id']}),
        customer_id=customer_id, state='dead', attempts=0,
        last_error='BILLING_RECIPIENT_REVIEW_REQUIRED')
    if candidates:
        contact, user = candidates[0]
        job.update(state='pending', next_attempt_at=now(), user_id=user['id'],
            contact_id=contact['id'], recipient_fingerprint=digest(user['email'].strip().casefold()))
        job.pop('last_error', None)
    # The delivery key is retained indefinitely, including after a successful send.
    await db.account_email_outbox.update_one({'delivery_key': key},
        {'$setOnInsert': job}, upsert=True, session=session)


async def invoice_email_context(job):
    credit=job.get('kind')=='shop_credit_note'
    collection=db.credit_notes if credit else db.invoices
    invoice = await collection.find_one({'id': job['credit_note_id' if credit else 'invoice_id'], 'customer_id': job['customer_id'],
        'status': 'issued' if credit else {'$in': ISSUED_STATES}, 'shop_order_id': {'$type': 'string'},
        'tax_status': 'approved', **({'shop_refund_id':{'$type':'string'}} if credit else {})}, {'_id': 0})
    if not invoice:
        return None
    customer = await db.customers.find_one({'id': job['customer_id'], 'status': 'active',
        'portal_enabled': {'$ne': False}, 'notification_email': {'$ne': False},
        'onboarding_state': {'$ne': 'pending'}}, {'_id': 0, 'id': 1})
    if not customer:
        return None
    contact = await db.customer_contacts.find_one({'id': job.get('contact_id'),
        'customer_id': job['customer_id'], 'portal_user_id': job.get('user_id')}, {'_id': 0})
    user = await db.users.find_one({'id': job.get('user_id')}, {'_id': 0})
    if not _recipient_eligible(user, job['customer_id'], contact):
        return None
    if digest(user['email'].strip().casefold()) != job.get('recipient_fingerprint'):
        return None
    scope = await customer_scope(user, 'finance.read')
    if not await db.customers.find_one({'$and': [scope, {'id': job['customer_id']}]}, {'_id': 0, 'id': 1}):
        return None
    # Recheck uniqueness: a changed billing designation cannot redirect a PDF.
    contacts = await db.customer_contacts.find({'customer_id': job['customer_id'], 'billing': True,
        'portal_enabled': True, 'transactional_email': {'$ne': False}, 'portal_permissions': 'finance.read',
        'portal_user_id': {'$type': 'string'}}, {'_id': 0, 'id': 1}).limit(2).to_list(2)
    if len(contacts) != 1 or contacts[0]['id'] != contact['id']:
        return None
    return invoice, user


def invoice_email_content(language, link, *, credit=False):
    if credit:
        subject='Το πιστωτικό σημείωμα RTEQ είναι διαθέσιμο' if language=='el' else 'Your RTEQ credit note is available'
        body='Το πιστωτικό σας επισυνάπτεται. Μπορείτε επίσης να το κατεβάσετε από την ασφαλή πύλη πελατών RTEQ.' if language=='el' else 'Your credit note is attached. You can also download it from the secure RTEQ customer portal.'
    elif language == 'el':
        subject = 'Το τιμολόγιο RTEQ είναι διαθέσιμο'
        body = 'Το τιμολόγιό σας επισυνάπτεται. Μπορείτε επίσης να το κατεβάσετε από την ασφαλή πύλη πελατών RTEQ.'
    else:
        subject = 'Your RTEQ invoice is available'
        body = 'Your invoice is attached. You can also download it from the secure RTEQ customer portal.'
    return subject, body + '\n\n' + link, '<p>' + escape(body) + '</p><p><a href="' + escape(link, quote=True) + '">RTEQ portal</a></p>'


async def deliver_shop_invoice_email(job):
    context = await invoice_email_context(job)
    if not context:
        return False
    invoice, user = context
    credit=job.get('kind')=='shop_credit_note'
    number_field='credit_note_no' if credit else 'invoice_no'
    number = invoice.get(number_field, '')
    if not re.fullmatch(r'[A-Z0-9]{1,12}-[0-9]{4}-[0-9]{1,20}', number):
        return False
    language = 'el' if user.get('language') == 'el' else 'en'
    # Render before attempting delivery; always use the issued snapshot.
    pdf = render_shop_invoice(invoice, language, credit=True) if credit else render_shop_invoice(invoice, language)
    link = public_app_url() + '/portal'
    subject, plain, html = invoice_email_content(language, link, credit=credit)
    # Check live authorization again after rendering and before SMTP.
    refreshed = await invoice_email_context(job)
    if not refreshed or refreshed[0].get(number_field) != number:
        return False
    await send_invoice_email(refreshed[1]['email'], subject, plain, html, pdf, number + '.pdf')
    return True
