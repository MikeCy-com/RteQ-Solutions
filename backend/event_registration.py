"""Event registration and pre-customer CRM. Public forms never expose contact data."""
import re
from datetime import datetime, timezone, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, Request, Query
from pydantic import EmailStr, Field
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db, Input, Result, document, now, fail, require, rate_limit, audit

router = APIRouter()
SLUG = re.compile(r'^[a-z0-9][a-z0-9-]{0,99}$')


def normalized_phone(value):
    return re.sub(r'\D', '', value or '')


def event_sessions(publication):
    """The original venue is location 1, even after a second venue is added.

    Existing explicit session IDs are preserved for reservations and capacity
    counters. The fallback default is added only when no configured session
    already covers the primary venue.
    """
    configured = publication.get('event_sessions') or []
    primary = publication.get('venue') or {}
    default = {
        'id': 'default',
        'starts_at': publication.get('event_starts_at', ''),
        'ends_at': publication.get('event_ends_at', ''),
        'location': primary,
        'capacity': 0,
    }
    # Old published records have a single event window instead of the hourly
    # slots now saved by the CMS. Derive stable, bookable hours without rewriting
    # reservations. Preserve the original 'default' ID for the first hour.
    def fallback_hours():
        # An event supports at most 30 bookable sessions in total. Never
        # drop historical configured session IDs to manufacture default hours.
        budget=max(0,30-len(configured))
        if not budget:return []
        try:
            start = datetime.fromisoformat(default['starts_at'].replace('Z', '+00:00'))
            end = datetime.fromisoformat(default['ends_at'].replace('Z', '+00:00'))
            if start.tzinfo is None or end.tzinfo is None or end <= start:
                return [default]
            cursor = start.replace(minute=0, second=0, microsecond=0)
            if cursor < start:
                cursor += timedelta(hours=1)
            slots = []
            while cursor + timedelta(hours=1) <= end and len(slots) < budget:
                slots.append({**default,
                    'id': 'default' if not slots else f'default-hour-{len(slots)}',
                    'starts_at': cursor.isoformat(),
                    'ends_at': (cursor + timedelta(hours=1)).isoformat()})
                cursor += timedelta(hours=1)
            return slots or [default]
        except (ValueError, TypeError, AttributeError):
            return [default]

    if not configured:
        return fallback_hours()
    if not any(str(primary.get(lang) or '').strip() for lang in ('en','el')):
        return configured
    def same_venue(candidate):
        loc = candidate.get('location') or {}
        return any(str(primary.get(lang) or '').strip().casefold() ==
                   str(loc.get(lang) or '').strip().casefold()
                   for lang in ('en','el') if str(primary.get(lang) or '').strip())
    if any(same_venue(session) for session in configured):
        return configured
    return [*fallback_hours(), *configured]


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
    language: Literal['en','el'] = 'en'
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
            marketing_consent=False,
            marketing_consent_at=None,
            marketing_opt_in_pending=bool(marketing_opt_in),
            marketing_unsubscribed_at=None, owner_user_id=None,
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
    if marketing_opt_in and not row.get('marketing_consent') and not row.get('marketing_unsubscribed_at'):
        # Registrations do not verify ownership of an email address. Do not
        # activate marketing until a separate verified opt-in is completed.
        changes['marketing_opt_in_pending'] = True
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
        # When a formerly unlimited session becomes capacity-limited, count
        # registrations already accepted before initializing its seat ledger.
        already_registered = await db.event_registrations.count_documents({
            'event_id': row['id'], 'session_id': session['id'],
            'status': {'$in': ['registered', 'attended', 'no_show']}})
        if already_registered:
            await db.event_seats.update_one({'id': seat_key},
                {'$max': {'reserved': already_registered}})
        reserved = await db.event_seats.find_one_and_update(
            {'id': seat_key, 'reserved': {'$lt': capacity}},
            {'$inc': {'reserved': 1}, '$set': {'updated_at': now()}},
            return_document=True)
        if not reserved:
            # First concurrent writer creates the counter; other writers use
            # the unique index and bounded atomic increment above.
            if already_registered >= capacity:
                fail(409, 'SESSION_FULL', 'This session is fully booked.')
            try:
                await db.event_seats.insert_one({
                    'id': seat_key, 'reserved': already_registered + 1,
                    'created_at': now(), 'updated_at': now()})
            except DuplicateKeyError:
                reserved = await db.event_seats.find_one_and_update(
                    {'id': seat_key, 'reserved': {'$lt': capacity}},
                    {'$inc': {'reserved': 1}, '$set': {'updated_at': now()}},
                    return_document=True)
                if not reserved:
                    fail(409, 'SESSION_FULL', 'This session is fully booked.')
    try:
        contact_id = await upsert_contact(body.email, body.full_name, body.phone,
                                          body.business_name, body.marketing_opt_in, 'event')
        record = document(event_id=row['id'], event_slug=slug, contact_id=contact_id,
                          full_name=body.full_name, business_name=body.business_name, language=body.language,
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
    try:
        from notification_center import notify
        await notify('event_registration.created',entity_id=record['id'],
            summary='New event appointment registration',
            source_event_id='event-registration:'+record['id'])
    except Exception as exc:
        import logging
        logging.warning('event_staff_notification_failed type=%s',type(exc).__name__)
    # Queue only for an accepted registration, never from sample/marketing lists.
    try:
        from event_automations import schedule_registration
        await schedule_registration(record)
    except Exception as exc:
        import logging
        logging.warning('event_automation_enqueue_failed type=%s',type(exc).__name__)
    confirmation_queued=False
    if body.marketing_opt_in:
        try:
            from marketing_consent import queue_marketing_confirmation
            confirmation_queued=await queue_marketing_confirmation(contact_id,row['id'],email_key)
        except Exception as exc:
            import logging
            logging.warning('marketing_confirmation_enqueue_failed error_type=%s',type(exc).__name__)
    return {'id': record['id'], 'status': 'registered', 'already_registered': False,
            'marketing_confirmation_queued':confirmation_queued}


def crm_contact_response(row):
    """Staff CRM responses must not disclose bearer-token digests or encrypted secrets."""
    return {key: value for key, value in row.items()
            if key != 'marketing_optin'
            and not key.endswith(('_token_hash', '_ciphertext'))
            and not key.startswith('_')}


def event_registration_response(row):
    """Only show safe schedule-offer status, never the token or staff note."""
    result = {key: value for key, value in row.items() if key != 'schedule_offer'}
    offer = row.get('schedule_offer')
    if offer:
        result['schedule_offer'] = {
            'delivery_status': offer.get('delivery_status'),
            'expires_at': offer.get('expires_at')}
    return result


async def staff_crm_access(user):
    if not ({'super_admin', 'admin', 'sales_manager', 'sales_rep'} & set(user.get('roles', []))):
        fail(403, 'CRM_FORBIDDEN', 'CRM profiles are for authorized staff only.')
    await require(user, 'sales.opportunities.view')


def manager(user):
    return bool({'super_admin', 'admin', 'sales_manager'} & set(user.get('roles', [])))


def contact_scope(user):
    return {} if manager(user) else {'owner_user_id': user['id']}


async def scoped_contact(user, contact_id):
    await staff_crm_access(user)
    row = await db.crm_contacts.find_one({'id': contact_id, **contact_scope(user)}, {'_id': 0})
    if not row:
        fail(404, 'LEAD_NOT_FOUND', 'Contact not found.')
    return row


@router.get('/crm/events', response_model=list[Result])
async def list_crm_events(user=Depends(current_user)):
    """Event filters are limited to events represented in the user's CRM scope."""
    await staff_crm_access(user)
    visible_contact_ids = await db.crm_contacts.distinct('id', contact_scope(user))
    if not visible_contact_ids:
        return []
    event_ids = await db.event_registrations.distinct(
        'event_id', {'contact_id': {'$in': visible_contact_ids}})
    if not event_ids:
        return []
    rows = await db.events.find(
        {'id': {'$in': event_ids}},
        {'_id': 0, 'id': 1, 'publication.title': 1, 'publication.slug': 1,
         'publication.event_status': 1},
    ).limit(100).to_list(100)
    result = []
    for row in rows:
        publication = row.get('publication') or {}
        result.append({
            'id': row['id'],
            'slug': publication.get('slug') or '',
            'title': publication.get('title') or {'en': publication.get('slug') or 'Event'},
            'status': publication.get('event_status') or 'unknown',
            'registration_count': await db.event_registrations.count_documents({
                'event_id': row['id'], 'contact_id': {'$in': visible_contact_ids}}),
        })
    return sorted(result, key=lambda item: str((item.get('title') or {}).get('en') or '').casefold())


@router.get('/crm/leads', response_model=list[Result])
async def list_leads(search: str = Query('', max_length=100),
                     source: str = Query('', max_length=60),
                     event_id: str = Query('', max_length=100),
                     status: str = Query('', max_length=40),
                     limit: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    await staff_crm_access(user)
    clauses = [contact_scope(user)] if contact_scope(user) else []
    if source.strip():
        source_value = source.strip().lower()
        if not re.fullmatch(r'[a-z0-9_-]{1,60}', source_value):
            fail(422, 'INVALID_SOURCE', 'Select a valid CRM source filter.')
        clauses.append({'first_source': source_value})
    if status.strip():
        status_value = status.strip().lower()
        if status_value not in {'lead', 'contacted', 'qualified', 'opportunity', 'lost', 'customer'}:
            fail(422, 'INVALID_STATUS', 'Select a valid CRM status filter.')
        clauses.append({'status': status_value})
    if event_id.strip():
        contact_ids = await db.event_registrations.distinct(
            'contact_id', {'event_id': event_id.strip()})
        clauses.append({'id': {'$in': contact_ids}})
    if search.strip():
        term = {'$regex': re.escape(search.strip()), '$options': 'i'}
        clauses.append({'$or': [{field: term} for field in
                        ('full_name', 'email', 'phone', 'business_name')]})
    query = {'$and': clauses} if len(clauses) > 1 else (clauses[0] if clauses else {})
    rows = await db.crm_contacts.find(query, {'_id': 0}).sort('updated_at', -1).limit(limit).to_list(limit)
    return [crm_contact_response(row) for row in rows]


class LeadCreate(Input):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr | None = None
    phone: str = Field(default='', max_length=40)
    business_name: str = Field(default='', max_length=180)
    owner_user_id: str | None = Field(default=None, max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=20)


@router.post('/crm/leads', response_model=Result, status_code=201)
async def create_manual_lead(body: LeadCreate, user=Depends(current_user)):
    """Create a CRM-only lead; never infer or grant marketing consent."""
    await require(user, 'sales.opportunities.create')
    await staff_crm_access(user)
    email = str(body.email).strip().lower() if body.email else ''
    phone = body.phone.strip()
    phone_key = normalized_phone(phone)
    if not email and len(phone_key) < 5:
        fail(422, 'CONTACT_METHOD_REQUIRED', 'Provide a valid email address or phone number.')
    if any(not re.fullmatch(r'[\w -]{1,40}', tag) for tag in body.tags):
        fail(422, 'INVALID_TAG', 'Use short tags without special characters.')
    duplicate_query = ({'email_key': email} if email else
                       {'phone_key': phone_key, 'email_key': {'$exists': False}})
    if await db.crm_contacts.find_one(duplicate_query, {'_id': 0, 'id': 1}):
        fail(409, 'LEAD_EXISTS', 'A CRM contact with this verified email or phone already exists.')
    if manager(user):
        owner_user_id = body.owner_user_id
        if owner_user_id:
            owner = await db.users.find_one({'id': owner_user_id, 'status': 'active'},
                                            {'_id': 0, 'roles': 1})
            if not owner or not set(owner.get('roles') or []) & {
                'sales_rep', 'sales_manager', 'admin', 'super_admin'
            }:
                fail(422, 'INVALID_OWNER', 'Select an active sales team member.')
    else:
        if body.owner_user_id and body.owner_user_id != user['id']:
            fail(403, 'CRM_MANAGER_REQUIRED', 'Sales representatives can assign new leads only to themselves.')
        owner_user_id = user['id']
    row = document(
        full_name=body.full_name.strip(), email=email, phone=phone,
        phone_key=phone_key, business_name=body.business_name.strip(),
        status='lead', customer_id=None, first_source='manual',
        creation_method='manual', owner_user_id=owner_user_id,
        tags=sorted(set(body.tags)),
        marketing_consent=False, marketing_consent_at=None,
        marketing_opt_in_pending=False, marketing_unsubscribed_at=None,
    )
    if email:
        row['email_key'] = email
    try:
        await db.crm_contacts.insert_one(row.copy())
    except DuplicateKeyError:
        fail(409, 'LEAD_EXISTS', 'A CRM contact with this email or phone already exists.')
    await db.crm_activities.insert_one(document(
        contact_id=row['id'], kind='lead_created', source='staff',
        source_id=None, summary='Manual lead created', actor_user_id=user['id'],
        details={'source': 'manual'}))
    await audit(user, 'crm.manual_lead_created', 'crm_contact', row['id'],
                after={'source': 'manual', 'owner_user_id': owner_user_id})
    return crm_contact_response(row)


@router.get('/crm/leads/{contact_id}', response_model=Result)
async def lead_detail(contact_id: str, user=Depends(current_user)):
    contact = await scoped_contact(user, contact_id)
    activities = await db.crm_activities.find({'contact_id': contact_id}, {'_id': 0}).sort('created_at', -1).limit(200).to_list(200)
    registrations = await db.event_registrations.find({'contact_id': contact_id}, {'_id': 0}).sort('created_at', -1).limit(100).to_list(100)
    appointments = await db.crm_appointment_requests.find({'contact_id': contact_id}, {'_id': 0}).sort('created_at', -1).limit(100).to_list(100)
    return {**crm_contact_response(contact), 'activities': activities,
            'registrations': [event_registration_response(row) for row in registrations],
            'appointment_requests': appointments}


class LeadNote(Input):
    note: str = Field(min_length=1, max_length=3000)


@router.post('/crm/leads/{contact_id}/notes', response_model=Result)
async def add_lead_note(contact_id: str, body: LeadNote, user=Depends(current_user)):
    await scoped_contact(user, contact_id)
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
    contact = await scoped_contact(user, contact_id)
    from core import customer_record
    customer = await customer_record(user, body.customer_id)
    if contact.get('customer_id') and contact['customer_id'] != customer['id']:
        fail(409, 'ALREADY_CONVERTED', 'This lead is linked to another customer.')
    await db.crm_contacts.update_one({'id': contact_id, **contact_scope(user)}, {'$set': {
        'customer_id': customer['id'], 'status': 'customer', 'updated_at': now()}})
    if contact.get('customer_id') != customer['id']:
        await db.crm_activities.insert_one(document(contact_id=contact_id,
            kind='customer_converted', source='staff', source_id=customer['id'],
            summary='Linked to customer account', actor_user_id=user['id']))
        await audit(user, 'crm.customer_linked', 'crm_contact', contact_id,
                    after={'customer_id': customer['id']})
    return {'contact_id': contact_id, 'customer_id': customer['id'], 'status': 'customer'}



class LeadUpdate(Input):
    status: Literal['lead', 'contacted', 'qualified', 'opportunity', 'lost'] | None = None
    owner_user_id: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(default=None, max_length=20)


@router.patch('/crm/leads/{contact_id}', response_model=Result)
async def update_lead(contact_id: str, body: LeadUpdate, user=Depends(current_user)):
    if not manager(user):
        fail(403, 'CRM_MANAGER_REQUIRED', 'Only sales managers can assign or classify leads.')
    contact = await scoped_contact(user, contact_id)
    changes = {}
    if 'status' in body.model_fields_set:
        if contact.get('customer_id'):
            fail(409, 'ALREADY_CUSTOMER', 'Do not change customer status using the lead workflow.')
        changes['status'] = body.status or 'lead'
    if 'owner_user_id' in body.model_fields_set:
        if body.owner_user_id:
            agent = await db.users.find_one({'id': body.owner_user_id}, {'_id': 0, 'roles': 1})
            if not agent or not set(agent.get('roles', [])) & {'sales_rep', 'sales_manager', 'admin', 'super_admin'}:
                fail(422, 'INVALID_OWNER', 'Select a sales team member.')
        changes['owner_user_id'] = body.owner_user_id
    if body.tags is not None:
        if any(not re.fullmatch(r'[\w -]{1,40}', tag) for tag in body.tags):
            fail(422, 'INVALID_TAG', 'Use short tags without special characters.')
        changes['tags'] = sorted(set(body.tags))
    if changes:
        changes['updated_at'] = now()
        await db.crm_contacts.update_one({'id': contact_id}, {'$set': changes})
        await db.crm_activities.insert_one(document(contact_id=contact_id, source='staff',
            kind='lead_updated', summary='Lead profile updated', actor_user_id=user['id'],
            details={'fields': sorted(k for k in changes if k != 'updated_at')}))
        await audit(user, 'crm.lead_updated', 'crm_contact', contact_id,
                    after={'fields': sorted(changes)})
    return await lead_detail(contact_id, user)


class LeadFollowUp(Input):
    title: str = Field(min_length=3, max_length=200)
    due_at: datetime
    note: str = Field(default='', max_length=1000)


@router.post('/crm/leads/{contact_id}/follow-ups', response_model=Result)
async def create_follow_up(contact_id: str, body: LeadFollowUp, user=Depends(current_user)):
    await scoped_contact(user, contact_id)
    if body.due_at.tzinfo is None:
        fail(422, 'TIMEZONE_REQUIRED', 'Include a timezone in the follow-up date.')
    activity = document(contact_id=contact_id, kind='follow_up', source='staff',
        summary=body.title, due_at=body.due_at.isoformat(), note=body.note,
        state='open', actor_user_id=user['id'])
    await db.crm_activities.insert_one(activity.copy())
    await audit(user, 'crm.follow_up_created', 'crm_contact', contact_id)
    return activity


class ConsentUpdate(Input):
    consent: bool
    reason: str = Field(min_length=3, max_length=500)


@router.post('/crm/leads/{contact_id}/marketing-consent', response_model=Result)
async def change_marketing_consent(contact_id: str, body: ConsentUpdate, user=Depends(current_user)):
    # Staff can suppress marketing, but cannot grant consent on somebody else's behalf.
    if body.consent:
        fail(422, 'SELF_OPT_IN_REQUIRED', 'Marketing opt-in must come from the contact.')
    await scoped_contact(user, contact_id)
    await db.crm_contacts.update_one({'id': contact_id},
        {'$set': {'marketing_consent': False, 'marketing_opt_in_pending': False, 'marketing_unsubscribed_at': now(), 'updated_at': now()}})
    await db.crm_activities.insert_one(document(contact_id=contact_id, kind='marketing_opt_out',
        source='staff', summary='Marketing consent withdrawn', actor_user_id=user['id']))
    await audit(user, 'crm.marketing_opt_out', 'crm_contact', contact_id,
                after={'reason': body.reason})
    return {'contact_id': contact_id, 'marketing_consent': False}


class CreateCustomerFromLead(Input):
    country_code: str = Field(default='CY', pattern=r'^[A-Z]{2}$')


@router.post('/crm/leads/{contact_id}/create-customer', response_model=Result)
async def create_customer_from_lead(contact_id: str, body: CreateCustomerFromLead,
                                    user=Depends(current_user)):
    await require(user, 'customer.write')
    contact = await scoped_contact(user, contact_id)
    if contact.get('customer_id'):
        fail(409, 'ALREADY_CONVERTED', 'This contact already has a customer account.')
    # Never create another customer when an existing account may match.
    conditions = []
    if contact.get('email'):
        conditions.append({'email': contact['email']})
    if contact.get('phone_key'):
        conditions.append({'phone_normalized': contact['phone_key']})
    if conditions and await db.customers.find_one({'$or': conditions,
                                                   'onboarding_state': {'$ne': 'pending'}},
                                                  {'_id': 0, 'id': 1}):
        fail(409, 'EXISTING_CUSTOMER_POSSIBLE',
             'A matching customer exists. Review and link the existing account.')
    from crm import Customer, create_customer
    company = contact.get('business_name') or contact['full_name']
    payload = Customer(business_name=company, name=contact['full_name'],
        email=contact.get('email') or '', phone=contact.get('phone') or '',
        customer_type='business' if contact.get('business_name') else 'individual',
        country_code=body.country_code, status='active', creation_method='manual')
    customer = await create_customer(payload, user=user,
        idempotency_key='crm-lead-' + contact_id)
    await convert_lead(contact_id, LinkCustomer(customer_id=customer['id']), user=user)
    return {'contact_id': contact_id, 'customer_id': customer['id'],
            'status': 'customer'}



class PublicAppointmentRequest(Input):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=5, max_length=40)
    business_name: str = Field(default='', max_length=180)
    requested_at: datetime
    location: str = Field(min_length=2, max_length=180)
    reason: str = Field(min_length=5, max_length=1000)
    privacy_accepted: bool


@router.post('/public/appointment-requests', response_model=Result, status_code=201)
async def request_appointment(body: PublicAppointmentRequest, request: Request):
    """A request is not a confirmed appointment or calendar reservation."""
    await rate_limit('appointment-request:' + str(request.client.host if request.client else 'unknown'),
                     limit=5, seconds=300)
    if not body.privacy_accepted:
        fail(422, 'PRIVACY_REQUIRED', 'Accept the appointment privacy notice.')
    if body.requested_at.tzinfo is None:
        fail(422, 'TIMEZONE_REQUIRED', 'Include a timezone in your preferred date and time.')
    if body.requested_at.astimezone(timezone.utc) <= datetime.now(timezone.utc):
        fail(422, 'APPOINTMENT_PASSED', 'Choose a future date and time.')
    if len(normalized_phone(body.phone)) < 5:
        fail(422, 'PHONE_INVALID', 'Enter a valid phone number.')
    contact_id = await upsert_contact(body.email, body.full_name, body.phone,
                                      body.business_name, False, 'appointment_request')
    row = document(contact_id=contact_id, requested_at=body.requested_at.isoformat(),
                   location=body.location, reason=body.reason, status='requested',
                   privacy_accepted_at=now())
    await db.crm_appointment_requests.insert_one(row.copy())
    await db.crm_activities.insert_one(document(contact_id=contact_id,
        kind='appointment_request', source='appointment_request', source_id=row['id'],
        summary='Requested an appointment', details={
            'requested_at': row['requested_at'], 'location': body.location}))
    return {'id': row['id'], 'status': 'requested', 'confirmed': False}


class AppointmentRequestDecision(Input):
    status: Literal['contacted', 'confirmed', 'declined', 'cancelled']
    note: str = Field(default='', max_length=1000)


@router.patch('/crm/appointment-requests/{request_id}', response_model=Result)
async def decide_appointment_request(request_id: str, body: AppointmentRequestDecision,
                                     user=Depends(current_user)):
    await staff_crm_access(user)
    row = await db.crm_appointment_requests.find_one({'id': request_id}, {'_id': 0})
    if not row:
        fail(404, 'APPOINTMENT_NOT_FOUND', 'Request not found.')
    await scoped_contact(user, row['contact_id'])
    if row.get('status') in ('declined', 'cancelled') and body.status == 'confirmed':
        fail(409, 'APPOINTMENT_CLOSED', 'Closed requests must be reviewed before confirming.')
    result = await db.crm_appointment_requests.update_one(
        {'id': request_id, 'status': row['status']},
        {'$set': {'status': body.status, 'updated_at': now(),
                  'reviewed_by': user['id'], 'decision_note': body.note}})
    if not result.modified_count:
        fail(409, 'APPOINTMENT_CHANGED', 'Request status changed. Reload and retry.')
    await db.crm_activities.insert_one(document(contact_id=row['contact_id'],
        kind='appointment_request_updated', source='staff', summary='Appointment request ' + body.status,
        actor_user_id=user['id'], details={'appointment_request_id': request_id}))
    await audit(user, 'crm.appointment_request_updated', 'crm_appointment_request',
                request_id, before={'status': row['status']}, after={'status': body.status})
    return {'id': request_id, 'status': body.status, 'confirmed': body.status == 'confirmed'}



async def event_registration_staff(user):
    await require(user, 'cms.write')


@router.get('/crm/event-registrations', response_model=list[Result])
async def list_event_appointments(user=Depends(current_user), registration_id: str | None = None):
    await event_registration_staff(user)
    registrations = await db.event_registrations.find({'id':registration_id} if registration_id else {}, {'_id':0,'id':1,'event_id':1,'event_slug':1,'contact_id':1,'status':1,'created_at':1,'session_snapshot':1,'contact_required':1,'viewed_by':1}
        ).sort('created_at',-1).limit(300).to_list(300)
    if not registrations:return []
    event_ids=list({item['event_id'] for item in registrations})
    contact_ids=list({item['contact_id'] for item in registrations})
    events=await db.events.find({'id':{'$in':event_ids}},
        {'_id':0,'id':1,'title':1,'publication.title':1}).to_list(len(event_ids))
    contacts=await db.crm_contacts.find({'id':{'$in':contact_ids}},
        {'_id':0,'id':1,'full_name':1,'email':1,'phone':1,'business_name':1}).to_list(len(contact_ids))
    event_by_id={item['id']:item for item in events}
    contact_by_id={item['id']:item for item in contacts}
    output=[]
    for reg in registrations:
        event=event_by_id.get(reg['event_id']) or {}
        output.append({
            'id':reg['id'],'event_id':reg['event_id'],'event_slug':reg.get('event_slug'),
            'event_title':(event.get('publication') or {}).get('title') or event.get('title') or {},
            'contact':contact_by_id.get(reg['contact_id']) or {},
            'status':reg.get('status'),'created_at':reg.get('created_at'),
            'session_snapshot':reg.get('session_snapshot') or {},
            'contact_required':bool(reg.get('contact_required')),
            'unread':user['id'] not in (reg.get('viewed_by') or [])
        })
    return output


@router.post('/crm/event-registrations/{registration_id}/view', response_model=Result)
async def view_event_appointment(registration_id:str,user=Depends(current_user)):
    await event_registration_staff(user)
    result=await db.event_registrations.update_one({'id':registration_id},
        {'$addToSet':{'viewed_by':user['id']}})
    if not result.matched_count:
        fail(404,'REGISTRATION_NOT_FOUND','Registration not found.')
    return {'id':registration_id,'unread':False}


@router.get('/cms/events/{event_id}/registrations', response_model=Result)
async def event_registration_roster(event_id: str,
                                    user=Depends(current_user)):
    await require(user, 'cms.write')
    event=await db.events.find_one({'id': event_id}, {'_id':0,'id':1,'publication':1})
    if not event:
        fail(404, 'EVENT_NOT_FOUND', 'Event not found.')
    current_sessions={slot['id']:slot for slot in event_sessions(event['publication'])} if event.get('publication') else {}
    rows = await db.event_registrations.find({'event_id': event_id}, {'_id': 0}).sort('created_at', -1).limit(500).to_list(500)
    ids = list({row['contact_id'] for row in rows})
    contacts = await db.crm_contacts.find({'id': {'$in': ids}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1, 'business_name': 1}).to_list(len(ids)) if ids else []
    contact_by_id = {contact['id']: contact for contact in contacts}
    return {'event_id': event_id, 'total': len(rows),
            'contact_required_count':sum(1 for row in rows if row.get('status')=='registered' and row.get('contact_required')),
            'items': [
        {**{key:value for key,value in row.items() if key!='schedule_offer'},
         'schedule_offer':({'delivery_status':row['schedule_offer'].get('delivery_status'),
                            'expires_at':row['schedule_offer'].get('expires_at')}
                           if row.get('schedule_offer') else None),
         'contact': contact_by_id.get(row['contact_id']),
         'current_session':current_sessions.get(row.get('session_id'))} for row in rows]}


class EventContactAcknowledgement(Input):
    method:Literal['phone','email','in_person','other']
    note:str=Field(min_length=3,max_length=1000)

@router.post('/cms/event-registrations/{registration_id}/contact-acknowledgement',response_model=Result)
async def acknowledge_registration_contact(registration_id:str,body:EventContactAcknowledgement,
                                            user=Depends(current_user)):
    await require(user,'cms.write')
    row=await db.event_registrations.find_one({'id':registration_id},{'_id':0})
    if not row:fail(404,'REGISTRATION_NOT_FOUND','Registration not found.')
    if row.get('status')!='registered' or not row.get('contact_required'):
        fail(409,'CONTACT_NOT_REQUIRED','This registration has no outstanding schedule contact.')
    stamp=now()
    changed=await db.event_registrations.update_one(
        {'id':registration_id,'status':'registered','contact_required':True,
         'contact_signature':row.get('contact_signature')},
        {'$set':{'contact_required':False,'contacted_at':stamp,'contacted_by':user['id'],
                 'contact_method':body.method,'updated_at':stamp}})
    if not changed.modified_count:
        fail(409,'CONTACT_CHANGED','Registration follow-up changed; reload.')
    await db.crm_activities.insert_one(document(
        contact_id=row['contact_id'],kind='event_schedule_contacted',source='staff',
        source_id=registration_id,summary='Staff confirmed event schedule contact',
        actor_user_id=user['id'],details={'event_id':row['event_id'],'method':body.method,
                                          'note':body.note,'contact_signature':row.get('contact_signature')}))
    await audit(user,'cms.event_schedule_contact_acknowledged','event_registration',registration_id,
                after={'contact_method':body.method,'event_id':row['event_id']})
    return {'id':registration_id,'contact_required':False,'contacted_at':stamp}

class RegistrationDecision(Input):
    status: Literal['cancelled', 'attended', 'no_show']


@router.patch('/cms/event-registrations/{registration_id}', response_model=Result)
async def update_event_registration(registration_id: str, body: RegistrationDecision,
                                     user=Depends(current_user)):
    await require(user, 'cms.write')
    row = await db.event_registrations.find_one({'id': registration_id}, {'_id': 0})
    if not row:
        fail(404, 'REGISTRATION_NOT_FOUND', 'Registration not found.')
    if row['status'] == body.status:
        return {'id': row['id'], 'status': row['status']}
    if row['status'] != 'registered':
        fail(409, 'REGISTRATION_CLOSED', 'Only active registrations can be updated.')
    result = await db.event_registrations.update_one(
        {'id': registration_id, 'status': 'registered'},
        {'$set': {'status': body.status, 'updated_at': now(),
                  'reviewed_by': user['id']}})
    if not result.modified_count:
        fail(409, 'REGISTRATION_CHANGED', 'Registration changed. Refresh and retry.')
    if body.status == 'cancelled':
        key = row['event_id'] + ':' + row['session_id']
        await db.event_seats.update_one({'id': key, 'reserved': {'$gt': 0}},
                                        {'$inc': {'reserved': -1}})
    await db.crm_activities.insert_one(document(contact_id=row['contact_id'],
        kind='event_registration_updated', source='staff',
        summary='Event registration ' + body.status,
        actor_user_id=user['id'], details={'registration_id': registration_id}))
    await audit(user, 'crm.event_registration_updated', 'event_registration',
                registration_id, before={'status': row['status']},
                after={'status': body.status})
    return {'id': registration_id, 'status': body.status}



class LeadOpportunity(Input):
    title: str = Field(min_length=3, max_length=200)
    priority: Literal['low', 'normal', 'high'] = 'normal'
    next_action: str = Field(default='Contact lead', max_length=1000)


@router.post('/crm/leads/{contact_id}/opportunity', response_model=Result)
async def opportunity_from_lead(contact_id: str, body: LeadOpportunity,
                                user=Depends(current_user)):
    await require(user, 'sales.opportunities.create')
    contact = await scoped_contact(user, contact_id)
    existing = await db.sales_opportunities.find_one(
        {'crm_contact_id': contact_id, 'status': 'open'},
        {'_id': 0, 'id': 1, 'title': 1})
    if existing:
        return {'id': existing['id'], 'title': existing['title'], 'already_exists': True}
    from sales import OpportunityCreate, create_opportunity
    company = contact.get('business_name') or contact['full_name']
    payload = OpportunityCreate(
        title=body.title, company_name=company,
        contact_name=contact['full_name'], contact_email=contact.get('email') or '',
        contact_phone=contact.get('phone') or '',
        customer_id=contact.get('customer_id'),
        source='event' if contact.get('first_source') == 'event' else 'website',
        priority=body.priority, next_action=body.next_action)
    created = await create_opportunity(payload, user=user)
    await db.sales_opportunities.update_one({'id': created['id']},
        {'$set': {'crm_contact_id': contact_id}})
    await db.crm_activities.insert_one(document(contact_id=contact_id,
        kind='opportunity_created', source='staff', source_id=created['id'],
        summary='Sales opportunity created', actor_user_id=user['id']))
    await audit(user, 'crm.opportunity_created', 'crm_contact', contact_id,
                after={'opportunity_id': created['id']})
    return {'id': created['id'], 'title': body.title, 'already_exists': False}
