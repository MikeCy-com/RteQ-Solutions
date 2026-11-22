"""Event registration and pre-customer CRM. Public forms never expose contact data."""
import re
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, Request, Query
from pydantic import EmailStr, Field
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db, Input, Result, document, now, fail, require, rate_limit, audit, permissions

router = APIRouter()
SLUG = re.compile(r'^[a-z0-9][a-z0-9-]{0,99}$')


def normalized_phone(value):
    return re.sub(r'\D', '', value or '')


def event_sessions(publication):
    """Derive registration choices exclusively from published event configuration."""
    configured = publication.get('event_sessions') or []
    if configured:
        return configured
    return [{
        'id': 'default',
        'starts_at': publication.get('event_starts_at', ''),
        'ends_at': publication.get('event_ends_at', ''),
        'location': publication.get('venue', {}),
        'capacity': 0,
    }]


async def published_event(slug):
    if not SLUG.fullmatch(slug):
        fail(404, 'EVENT_NOT_FOUND', 'Event not found.')
    row = await db.events.find_one({'publication.slug': slug}, {'_id': 0, 'id': 1, 'publication': 1})
    if not row or not row.get('publication'):
        fail(404, 'EVENT_NOT_FOUND', 'Event not found.')
    return row


@router.get('/public/events/{slug}/registration', response_model=Result)
async def public_registration_details(slug: str):
    row = await published_event(slug)
    pub = row['publication']
    return {
        'event_id': row['id'],
        'title': pub.get('title', {}),
        'description': pub.get('description', {}),
        'status': pub.get('event_status', 'scheduled'),
        'registration_url': '/events/' + pub['slug'] + '/register',
        'sessions': event_sessions(pub),
    }


class EventSignup(Input):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=5, max_length=40)
    business_name: str = Field(default='', max_length=180)
    session_id: str = Field(min_length=1, max_length=100)
    marketing_opt_in: bool = False
    # Explicitly accept terms about managing this registration; not marketing consent.
    privacy_accepted: bool


async def upsert_contact(email, name, phone, business, marketing_opt_in, source):
    """Return an existing contact by verified identifier; do not fuse ambiguous phone-only matches."""
    key = str(email or '').lower().strip()
    phone_key = normalized_phone(phone)
    if not key and len(phone_key) < 5:
        fail(422, 'PHONE_INVALID', 'Enter a valid contact number.')
    lookup = {'email_key': key} if key else {'phone_key': phone_key, 'email_key': {'$exists': False}}
    row = await db.crm_contacts.find_one(lookup, {'_id': 0})
    if not row:
        candidate = document(
            full_name=name, email=key,
            phone=phone, phone_key=phone_key, business_name=business,
            status='lead', customer_id=None, first_source=source,
            marketing_consent=bool(marketing_opt_in),
            marketing_consent_at=now() if marketing_opt_in else None,
        )
        if key:
            candidate['email_key'] = key
        try:
            await db.crm_contacts.insert_one(candidate.copy())
            row = candidate
        except DuplicateKeyError:
            row = await db.crm_contacts.find_one(lookup, {'_id': 0})
            if not row:
                raise
    changes = {'updated_at': now()}
    # Do not silently overwrite previous profile fields or revoke historic consent.
    for key_name, value in (('full_name', name), ('phone', phone),
                            ('phone_key', phone_key), ('business_name', business)):
        if value and not row.get(key_name):
            changes[key_name] = value
    if marketing_opt_in and not row.get('marketing_consent'):
        changes.update(marketing_consent=True, marketing_consent_at=now())
    await db.crm_contacts.update_one({'id': row['id']}, {'$set': changes})
    return row['id']


async def ingest_external_contact(*, source, source_id, name, email='', phone='', business_name='', summary):
    """Attach a source to the contact timeline. Source records remain authoritative."""
    if not email and len(normalized_phone(phone)) < 5:
        return None
    existing = await db.crm_activities.find_one({'source': source, 'source_id': source_id}, {'_id': 0})
    if existing:
        return existing['contact_id']
    contact_id = await upsert_contact(email, name, phone, business_name, False, source)
    activity = document(contact_id=contact_id, kind='source_contact', source=source,
                        source_id=source_id, summary=summary)
    try:
        await db.crm_activities.insert_one(activity.copy())
    except DuplicateKeyError:
        existing = await db.crm_activities.find_one({'source': source, 'source_id': source_id}, {'_id': 0})
        if existing:
            return existing['contact_id']
        raise
    return contact_id


@router.post('/public/events/{slug}/registration', response_model=Result, status_code=201)
async def register_event(slug: str, body: EventSignup, request: Request):
    await rate_limit('event-signup:' + str(request.client.host if request.client else 'unknown'), limit=12, seconds=60)
    if not body.privacy_accepted:
        fail(422, 'PRIVACY_REQUIRED', 'Accept the registration privacy notice.')
    row = await published_event(slug)
    pub = row['publication']
    if pub.get('event_status') != 'scheduled':
        fail(409, 'EVENT_UNAVAILABLE', 'Registration is not available for this event.')
    sessions = {session['id']: session for session in event_sessions(pub)}
    session = sessions.get(body.session_id)
    if not session:
        fail(422, 'SESSION_INVALID', 'Select an available event location and time.')
    try:
        starts = datetime.fromisoformat(session['starts_at'].replace('Z', '+00:00'))
    except (ValueError, KeyError, AttributeError):
        fail(409, 'SESSION_INVALID', 'Event session configuration is invalid.')
    if starts.tzinfo is None or starts.astimezone(timezone.utc) <= datetime.now(timezone.utc):
        fail(409, 'SESSION_PASSED', 'This event session is no longer open.')
    email_key = str(body.email).strip().lower()
    existing = await db.event_registrations.find_one(
        {'event_id': row['id'], 'email_key': email_key}, {'_id': 0})
    if existing:
        return {'id': existing['id'], 'status': existing['status'], 'already_registered': True}
    # A capacity of zero means unlimited. Atomic seat reservation prevents overbooking.
    capacity = int(session.get('capacity') or 0)
    seat_key = row['id'] + ':' + session['id']
    if capacity:
        reserved = await db.event_seats.find_one_and_update(
            {'id': seat_key, 'reserved': {'$lt': capacity}},
            {'$inc': {'reserved': 1}, '$set': {'updated_at': now()}},
            return_document=True)
        if not reserved:
            # First request initializes the counter, subsequent requests use the atomic update.
            try:
                await db.event_seats.insert_one({'id': seat_key, 'reserved': 1, 'created_at': now()})
            except DuplicateKeyError:
                reserved = await db.event_seats.find_one_and_update(
                    {'id': seat_key, 'reserved': {'$lt': capacity}},
                    {'$inc': {'reserved': 1}}, return_document=True)
                if not reserved:
                    fail(409, 'SESSION_FULL', 'This session is fully booked.')
    try:
        contact_id = await upsert_contact(body.email, body.full_name, body.phone,
                                          body.business_name, body.marketing_opt_in, 'event')
        record = document(event_id=row['id'], event_slug=slug, contact_id=contact_id,
                          email_key=email_key, session_id=body.session_id,
                          session_snapshot=session, status='registered',
                          marketing_opt_in=body.marketing_opt_in,
                          privacy_accepted_at=now())
        await db.event_registrations.insert_one(record.copy())
    except Exception as exc:
        if capacity:
            await db.event_seats.update_one({'id': seat_key, 'reserved': {'$gt': 0}},
                                            {'$inc': {'reserved': -1}})
        if isinstance(exc, DuplicateKeyError):
            existing = await db.event_registrations.find_one(
                {'event_id': row['id'], 'email_key': email_key}, {'_id': 0})
            if existing:
                return {'id': existing['id'], 'status': existing['status'], 'already_registered': True}
        raise
    await db.crm_activities.insert_one(document(
        contact_id=contact_id, kind='event_registration', source='event',
        source_id=record['id'], event_id=row['id'], summary='Registered for event',
        details={'event_slug': slug, 'session_id': body.session_id}))
    return {'id': record['id'], 'status': 'registered', 'already_registered': False}


async def staff_crm_access(user):
    if not ({'super_admin', 'admin', 'sales_manager', 'sales_rep'} & set(user.get('roles', []))):
        fail(403, 'CRM_FORBIDDEN', 'CRM profiles are for authorized staff only.')
    await require(user, 'sales.opportunities.view')


@router.get('/crm/leads', response_model=list[Result])
async def list_leads(search: str = Query('', max_length=100),
                     limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await staff_crm_access(user)
    query = {}
    if search.strip():
        term = {'$regex': re.escape(search.strip()), '$options': 'i'}
        query = {'$or': [{field: term} for field in
                         ('full_name', 'email', 'phone', 'business_name')]}
    return await db.crm_contacts.find(query, {'_id': 0}).sort('updated_at', -1).limit(limit).to_list(limit)


@router.get('/crm/leads/{contact_id}', response_model=Result)
async def lead_detail(contact_id: str, user=Depends(current_user)):
    await staff_crm_access(user)
    contact = await db.crm_contacts.find_one({'id': contact_id}, {'_id': 0})
    if not contact:
        fail(404, 'LEAD_NOT_FOUND', 'Contact not found.')
    activities = await db.crm_activities.find({'contact_id': contact_id}, {'_id': 0}).sort('created_at', -1).limit(200).to_list(200)
    registrations = await db.event_registrations.find({'contact_id': contact_id}, {'_id': 0}).sort('created_at', -1).limit(100).to_list(100)
    return {**contact, 'activities': activities, 'registrations': registrations}


class LeadNote(Input):
    note: str = Field(min_length=1, max_length=3000)


@router.post('/crm/leads/{contact_id}/notes', response_model=Result)
async def add_lead_note(contact_id: str, body: LeadNote, user=Depends(current_user)):
    await staff_crm_access(user)
    if not await db.crm_contacts.find_one({'id': contact_id}, {'id': 1}):
        fail(404, 'LEAD_NOT_FOUND', 'Contact not found.')
    activity = document(contact_id=contact_id, kind='note', source='staff',
                        source_id=None, summary=body.note, actor_user_id=user['id'])
    await db.crm_activities.insert_one(activity.copy())
    await audit(user, 'crm.note_created', 'crm_contact', contact_id)
    return activity


class LinkCustomer(Input):
    customer_id: str = Field(min_length=1, max_length=100)


@router.post('/crm/leads/{contact_id}/convert', response_model=Result)
async def convert_lead(contact_id: str, body: LinkCustomer, user=Depends(current_user)):
    """Link to a real customer record; preserve CRM identity, registrations and activity."""
    await require(user, 'customer.write')
    await staff_crm_access(user)
    contact = await db.crm_contacts.find_one({'id': contact_id}, {'_id': 0})
    if not contact:
        fail(404, 'LEAD_NOT_FOUND', 'Contact not found.')
    from core import customer_record
    customer = await customer_record(user, body.customer_id)
    if contact.get('customer_id') and contact['customer_id'] != customer['id']:
        fail(409, 'ALREADY_CONVERTED', 'This lead is linked to another customer.')
    await db.crm_contacts.update_one({'id': contact_id}, {'$set': {
        'customer_id': customer['id'], 'status': 'customer', 'updated_at': now()}})
    if contact.get('customer_id') != customer['id']:
        await db.crm_activities.insert_one(document(contact_id=contact_id,
            kind='customer_converted', source='staff', source_id=customer['id'],
            summary='Linked to customer account', actor_user_id=user['id']))
        await audit(user, 'crm.customer_linked', 'crm_contact', contact_id,
                    after={'customer_id': customer['id']})
    return {'contact_id': contact_id, 'customer_id': customer['id'], 'status': 'customer'}
