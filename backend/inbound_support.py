"""Customer-originated plain-text support mail intake and staff review."""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
import unicodedata

from fastapi import APIRouter, Depends, Header, Request
from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError

import support
from auth import current_user
from core import audit, customer_record, customer_scope, db, digest, document, fail, now, require

router = APIRouter()
webhook_router = APIRouter()
MAX_WEBHOOK_BYTES = 256 * 1024
EMAIL_RE = re.compile(r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$", re.I)


class InboundEmailPayload(support.Input):
    provider_message_id: str = Field(min_length=1, max_length=240)
    sender_email: str = Field(min_length=3, max_length=320)
    sender_name: str = Field(default='', max_length=160)
    subject: str = Field(min_length=1, max_length=300)
    text_body: str = Field(min_length=1, max_length=20000)
    received_at: str | None = Field(default=None, max_length=80)

    @field_validator('provider_message_id', 'sender_name', 'subject', 'text_body', mode='before')
    @classmethod
    def normalize_text(cls, value):
        if not isinstance(value, str):
            return value
        value = value.replace('\x00', '')
        value = ''.join(ch for ch in value if ch in '\n\r\t' or unicodedata.category(ch) != 'Cc')
        return value.strip()

    @field_validator('sender_email', mode='before')
    @classmethod
    def normalize_email(cls, value):
        if isinstance(value, str):
            value = value.strip().lower()
            if EMAIL_RE.fullmatch(value):
                return value
        raise ValueError('A valid sender email address is required.')

    @field_validator('received_at')
    @classmethod
    def normalize_received_at(cls, value):
        if value is None:
            return value
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError as exc:
            raise ValueError('received_at must be an ISO-8601 timestamp with a timezone.') from exc
        if parsed.tzinfo is None:
            raise ValueError('received_at must include a timezone.')
        return parsed.astimezone(timezone.utc).isoformat()


class CreateTicketFromEmail(support.Input):
    customer_id: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=3, max_length=200)
    category: Literal['technical', 'sales'] = 'technical'
    priority: Literal['normal', 'high', 'urgent'] = 'normal'


class LinkEmailToTicket(support.Input):
    ticket_id: str = Field(min_length=1, max_length=120)


class RejectInboundEmail(support.Input):
    reason: str = Field(min_length=5, max_length=1000)


def webhook_secret():
    secret = os.environ.get('INBOUND_SUPPORT_WEBHOOK_SECRET', '')
    return secret if len(secret) >= 32 else ''


@webhook_router.post('/webhooks/inbound-support', response_model=dict)
async def receive_inbound_email(request: Request, signature: str | None = Header(default=None, alias='X-RTEQ-Email-Signature')):
    secret = webhook_secret()
    if not secret:
        fail(503, 'INBOUND_EMAIL_NOT_CONFIGURED', 'Inbound support mail is unavailable until a webhook secret is configured.')
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        fail(415, 'INBOUND_EMAIL_CONTENT_TYPE', 'Inbound support messages must use application/json.')
    content_length = request.headers.get('content-length')
    if content_length:
        try:
            if int(content_length) > MAX_WEBHOOK_BYTES:
                fail(413, 'INBOUND_EMAIL_TOO_LARGE', 'Inbound support messages must be smaller than 256 KiB.')
        except ValueError:
            fail(400, 'INVALID_REQUEST', 'The inbound message request is invalid.')
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_WEBHOOK_BYTES:
            fail(413, 'INBOUND_EMAIL_TOO_LARGE', 'Inbound support messages must be smaller than 256 KiB.')
    raw = bytes(chunks)
    supplied = (signature or '').removeprefix('sha256=')
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not re.fullmatch(r'[a-f0-9]{64}', supplied) or not hmac.compare_digest(supplied, expected):
        fail(401, 'INVALID_WEBHOOK_SIGNATURE', 'The inbound message signature is invalid.')
    try:
        parsed = InboundEmailPayload.model_validate_json(raw)
    except Exception:
        fail(422, 'INVALID_INBOUND_EMAIL', 'Send a valid plain-text inbound support message.')

    canonical_payload = json.dumps(parsed.model_dump(mode='json'), sort_keys=True, separators=(',', ':')).encode()
    payload_hash = hashlib.sha256(canonical_payload).hexdigest()
    prior = await db.inbound_support_emails.find_one({'provider_message_id': parsed.provider_message_id}, {'_id': 0})
    if prior:
        if prior.get('payload_hash') != payload_hash:
            fail(409, 'INBOUND_MESSAGE_CONFLICT', 'This provider message identifier was already used for different content.')
        return {'accepted': True, 'duplicate': True, 'id': prior['id']}

    row = document(provider_message_id=parsed.provider_message_id, sender_email=parsed.sender_email,
        sender_name=parsed.sender_name, subject=parsed.subject, text_body=parsed.text_body,
        received_at=parsed.received_at or now(), payload_hash=payload_hash, status='pending_review',
        matched_customer_id=None, ticket_id=None, reviewed_by=None, reviewed_at=None)
    try:
        await db.inbound_support_emails.insert_one(row.copy())
    except DuplicateKeyError:
        prior = await db.inbound_support_emails.find_one({'provider_message_id': parsed.provider_message_id}, {'_id': 0})
        if not prior or prior.get('payload_hash') != payload_hash:
            fail(409, 'INBOUND_MESSAGE_CONFLICT', 'This provider message identifier was already used for different content.')
        return {'accepted': True, 'duplicate': True, 'id': prior['id']}
    return {'accepted': True, 'duplicate': False, 'id': row['id']}


async def _matching_customers(user, email):
    scope = await customer_scope(user, 'customer.read')
    rows = await db.customers.find({'$and': [scope, {'email': email, 'onboarding_state': {'$ne': 'pending'}}]},
        {'_id': 0, 'id': 1, 'business_name': 1, 'name': 1, 'email': 1}).limit(10).to_list(10)
    seen = {row['id'] for row in rows}
    contacts = await db.customer_contacts.find({'email': email}, {'_id': 0, 'customer_id': 1}).limit(10).to_list(10)
    unseen_contact_ids = list({contact.get('customer_id') for contact in contacts if contact.get('customer_id') not in seen})
    if unseen_contact_ids:
        contact_customers = await db.customers.find({'$and': [scope, {'id': {'$in': unseen_contact_ids},
            'onboarding_state': {'$ne': 'pending'}}]}, {'_id': 0, 'id': 1, 'business_name': 1,
                'name': 1, 'email': 1}).limit(20).to_list(20)
        rows.extend(contact_customers)
    return rows


def _safe_email_view(row, matches):
    return {key: row.get(key) for key in ('id', 'sender_email', 'sender_name', 'subject', 'text_body',
        'received_at', 'status', 'matched_customer_id', 'ticket_id', 'created_at', 'reviewed_at')} | {'customer_matches': matches}


async def _claim_for_review(email_id, user, customer_id):
    token = secrets.token_hex(16)
    stale_before = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    saved = await db.inbound_support_emails.find_one_and_update({'id': email_id, '$or': [
        {'status': 'pending_review'}, {'status': 'processing', 'processing_at': {'$lt': stale_before}}]},
        {'$set': {'status': 'processing', 'processing_at': now(), 'processing_token': token,
            'matched_customer_id': customer_id, 'reviewed_by': user['id'], 'updated_at': now()}},
        return_document=True, projection={'_id': 0})
    return token if saved else None


async def _release_review(email_id, claim_token):
    await db.inbound_support_emails.update_one({'id': email_id, 'status': 'processing', 'processing_token': claim_token},
        {'$set': {'status': 'pending_review', 'updated_at': now()}, '$unset': {'processing_at': '', 'processing_token': ''}})


@router.get('/support/inbound-email/status', response_model=dict)
async def inbound_status(user=Depends(current_user)):
    await require(user, 'support.assign')
    return {'configured': bool(webhook_secret()), 'plain_text_only': True, 'provider_adapter': 'signed-json-webhook'}


@router.get('/support/inbound-emails', response_model=list[dict])
async def inbound_emails(status: Literal['pending_review', 'ticket_created', 'linked', 'rejected'] | None = 'pending_review',
                         user=Depends(current_user)):
    await require(user, 'support.assign')
    query = {'status': status} if status else {}
    rows = await db.inbound_support_emails.find(query, {'_id': 0}).sort([('created_at', -1), ('id', -1)]).limit(100).to_list(100)
    result = []
    for row in rows:
        result.append(_safe_email_view(row, await _matching_customers(user, row['sender_email'])))
    return result


@router.post('/support/inbound-emails/{email_id}/reject', response_model=dict)
async def reject_inbound_email(email_id: str, body: RejectInboundEmail, user=Depends(current_user)):
    await require(user, 'support.assign')
    row = await db.inbound_support_emails.find_one({'id': email_id}, {'_id': 0})
    if not row:
        fail(404, 'INBOUND_EMAIL_NOT_FOUND', 'Inbound message not found.')
    if row.get('ticket_id'):
        fail(409, 'INBOUND_EMAIL_ALREADY_LINKED', 'A message attached to a support request cannot be rejected.')
    saved = await db.inbound_support_emails.find_one_and_update({'id': email_id, 'status': 'pending_review'},
        {'$set': {'status': 'rejected', 'review_reason': body.reason, 'reviewed_by': user['id'],
            'reviewed_at': now(), 'updated_at': now()}}, return_document=True, projection={'_id': 0})
    if not saved:
        fail(409, 'INBOUND_EMAIL_REVIEW_CONFLICT', 'This inbound message is already being reviewed. Reload the queue.')
    await audit(user, 'support.inbound_email_rejected', 'inbound_support_email', email_id,
        after={'reason': body.reason})
    return _safe_email_view(saved, [])


@router.post('/support/inbound-emails/{email_id}/ticket', response_model=dict)
async def create_ticket_from_email(email_id: str, body: CreateTicketFromEmail, user=Depends(current_user)):
    await require(user, 'support.assign')
    await require(user, 'support.write')
    row = await db.inbound_support_emails.find_one({'id': email_id}, {'_id': 0})
    if not row:
        fail(404, 'INBOUND_EMAIL_NOT_FOUND', 'Inbound message not found.')
    if row.get('ticket_id'):
        if row.get('matched_customer_id') != body.customer_id:
            fail(409, 'INBOUND_EMAIL_ALREADY_LINKED', 'This inbound message is already attached to another customer record.')
        ticket = await db.tickets.find_one({'id': row['ticket_id'], 'customer_id': body.customer_id}, {'_id': 0})
        if ticket:
            return {'email': _safe_email_view(row, []), 'ticket': support.ticket_view(ticket, user)}
    await customer_record(user, body.customer_id, 'support.write')
    claim_token = await _claim_for_review(email_id, user, body.customer_id)
    if not claim_token:
        latest = await db.inbound_support_emails.find_one({'id': email_id}, {'_id': 0})
        if latest and latest.get('ticket_id') and latest.get('matched_customer_id') == body.customer_id:
            ticket = await db.tickets.find_one({'id': latest['ticket_id'], 'customer_id': body.customer_id}, {'_id': 0})
            if ticket:
                return {'email': _safe_email_view(latest, []), 'ticket': support.ticket_view(ticket, user)}
        fail(409, 'INBOUND_EMAIL_REVIEW_CONFLICT', 'This inbound message is already being reviewed. Reload the queue.')
    description = f"Customer email from {row['sender_name'] + ' ' if row.get('sender_name') else ''}<{row['sender_email']}>\n\n{row['text_body']}"[:5000]
    try:
        ticket_body = support.Ticket(customer_id=body.customer_id, subject=body.subject, description=description,
            category=body.category, priority=body.priority)
        ticket = await support.open_ticket(ticket_body, user, idempotency_key='inbound-email:' + email_id,
            source='inbound_email', staff_origin=True, idempotency_scope='inbound-support')
        saved = await db.inbound_support_emails.find_one_and_update({'id': email_id, 'status': 'processing',
            'processing_token': claim_token}, {'$set': {'status': 'ticket_created', 'ticket_id': ticket['id'],
                'reviewed_at': now(), 'updated_at': now()}, '$unset': {'processing_at': '', 'processing_token': ''}},
            return_document=True, projection={'_id': 0})
    except Exception:
        await _release_review(email_id, claim_token)
        raise
    if not saved:
        saved = await db.inbound_support_emails.find_one({'id': email_id, 'ticket_id': ticket['id']}, {'_id': 0})
        if not saved:
            fail(409, 'INBOUND_EMAIL_REVIEW_CONFLICT', 'The inbound message changed during review. Reload the queue.')
    await audit(user, 'support.inbound_email_ticket_created', 'ticket', ticket['id'],
        after={'inbound_email_id': email_id, 'customer_id': body.customer_id})
    return {'email': _safe_email_view(saved, []), 'ticket': support.ticket_view(ticket, user)}


@router.post('/support/inbound-emails/{email_id}/link-ticket', response_model=dict)
async def link_email_to_ticket(email_id: str, body: LinkEmailToTicket, user=Depends(current_user)):
    await require(user, 'support.assign')
    await require(user, 'support.write')
    row = await db.inbound_support_emails.find_one({'id': email_id}, {'_id': 0})
    if not row:
        fail(404, 'INBOUND_EMAIL_NOT_FOUND', 'Inbound message not found.')
    ticket = await support.get_ticket(user, body.ticket_id)
    if ticket.get('customer_id') is None:
        fail(404, 'TICKET_NOT_FOUND', 'Support request not found.')
    if row.get('matched_customer_id') and row['matched_customer_id'] != ticket['customer_id']:
        fail(409, 'INBOUND_EMAIL_CUSTOMER_CONFLICT', 'This message is already associated with another customer.')
    if row.get('ticket_id'):
        if row['ticket_id'] != ticket['id']:
            fail(409, 'INBOUND_EMAIL_ALREADY_LINKED', 'This inbound message is already attached to another ticket.')
        return {'email': _safe_email_view(row, []), 'ticket_id': ticket['id']}
    if ticket.get('status') == 'closed':
        fail(409, 'TICKET_CLOSED', 'This support request is closed.')
    await customer_record(user, ticket['customer_id'], 'support.write')
    claim_token = await _claim_for_review(email_id, user, ticket['customer_id'])
    if not claim_token:
        latest = await db.inbound_support_emails.find_one({'id': email_id}, {'_id': 0})
        if latest and latest.get('ticket_id') == ticket['id']:
            return {'email': _safe_email_view(latest, []), 'ticket_id': ticket['id']}
        fail(409, 'INBOUND_EMAIL_REVIEW_CONFLICT', 'This inbound message is already being reviewed. Reload the queue.')
    message_body = row['text_body']
    request_key = digest('inbound-support-message:' + email_id)
    request_hash = digest(f"{ticket['id']}\0{ticket['customer_id']}\0{message_body}")
    try:
        existing = await db.ticket_messages.find_one({'request_key': request_key}, {'_id': 0})
        if existing and (existing.get('ticket_id') != ticket['id'] or existing.get('request_hash') != request_hash):
            fail(409, 'INBOUND_EMAIL_ALREADY_LINKED', 'This inbound message is already attached elsewhere.')
        if not existing:
            message = document(ticket_id=ticket['id'], customer_id=ticket['customer_id'], author_id='inbound-email:' + email_id,
                author_name=(row.get('sender_name') or row['sender_email']) + ' (email)', body=message_body,
                internal=False, request_key=request_key, request_hash=request_hash)
            try:
                await db.ticket_messages.insert_one(message.copy())
            except DuplicateKeyError:
                existing = await db.ticket_messages.find_one({'request_key': request_key}, {'_id': 0})
                if not existing or existing.get('ticket_id') != ticket['id'] or existing.get('request_hash') != request_hash:
                    fail(409, 'INBOUND_EMAIL_ALREADY_LINKED', 'This inbound message is already attached elsewhere.')
        saved = await db.inbound_support_emails.find_one_and_update({'id': email_id, 'status': 'processing',
            'processing_token': claim_token}, {'$set': {'status': 'linked', 'matched_customer_id': ticket['customer_id'],
                'ticket_id': ticket['id'], 'reviewed_at': now(), 'updated_at': now()},
            '$unset': {'processing_at': '', 'processing_token': ''}}, return_document=True, projection={'_id': 0})
        if not saved:
            saved = await db.inbound_support_emails.find_one({'id': email_id, 'ticket_id': ticket['id']}, {'_id': 0})
            if not saved:
                fail(409, 'INBOUND_EMAIL_REVIEW_CONFLICT', 'The inbound message changed during review. Reload the queue.')
    except Exception:
        await _release_review(email_id, claim_token)
        raise
    await audit(user, 'support.inbound_email_linked', 'ticket', ticket['id'],
        after={'inbound_email_id': email_id, 'customer_id': ticket['customer_id']})
    return {'email': _safe_email_view(saved, []), 'ticket_id': ticket['id']}
