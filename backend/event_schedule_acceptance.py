"""Staff-approved, single-use event schedule offers. No marketing or SMS delivery."""
from datetime import datetime, timezone, timedelta
from html import escape
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from core import db, Input, Result, now, uid, fail, require, rate_limit, audit, document
from auth import current_user
from event_registration import event_sessions
from event_rescheduling import session_identity
from email_tokens import new_email_action_token, email_action_token_digest
from email_delivery import send_account_email, account_action_link
from delivery_settings import event_email_enabled

router = APIRouter()
OFFER_LIFETIME_HOURS = 48
INTERRUPTED_OFFER_MINUTES = 10

async def quarantine_interrupted_schedule_offers():
    """Ambiguous SMTP offer delivery must be reviewed, never automatically retried."""
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=INTERRUPTED_OFFER_MINUTES)).isoformat()
    result = await db.event_registrations.update_many(
        {'schedule_acceptance_status': 'pending',
         'schedule_offer.delivery_status': 'sending',
         'schedule_offer.approved_at': {'$lte': cutoff}},
        {'$set': {'schedule_offer.delivery_status': 'needs_review',
                  'schedule_offer.review_reason': 'smtp_outcome_unknown',
                  'updated_at': now()}})
    return result.modified_count

class OfferApproval(Input):
    note: str = Field(min_length=3, max_length=1000)

class OfferDecision(Input):
    token: str = Field(min_length=32, max_length=200)
    decision: str = Field(pattern=r'^(accept|decline)$')

def current_offer_session(registration, publication):
    if not publication or publication.get('event_status') != 'scheduled':
        return None
    session = next((s for s in event_sessions(publication)
                    if s.get('id') == registration.get('session_id')), None)
    if not session or not session.get('starts_at'):
        return None
    try:
        starts = datetime.fromisoformat(session['starts_at'].replace('Z', '+00:00'))
        if starts.tzinfo is None or starts.astimezone(timezone.utc) <= datetime.now(timezone.utc):
            return None
    except (ValueError, TypeError):
        return None
    return session

async def valid_offer(token):
    digest = email_action_token_digest(token)
    registration = await db.event_registrations.find_one({
        'schedule_offer.token_hash': digest, 'schedule_offer.expires_at': {'$gt': now()},
        'schedule_acceptance_status': 'pending', 'status': 'registered'}, {'_id': 0})
    if not registration:
        fail(400, 'OFFER_INVALID', 'This schedule offer is invalid or expired.')
    event = await db.events.find_one({'id': registration['event_id']}, {'_id': 0, 'publication': 1})
    session = current_offer_session(registration, (event or {}).get('publication'))
    offer = registration['schedule_offer']
    if (not session or session_identity(session) != session_identity(offer['session'])
            or offer.get('contact_signature') != registration.get('contact_signature')):
        fail(409, 'OFFER_CHANGED', 'The event schedule has changed. Please contact the organizer.')
    # A valid offer must remain bound to the exact recipient email it was sent to.
    # Changing a CRM contact address invalidates the previously issued link.
    contact = await db.crm_contacts.find_one(
        {'id': registration.get('contact_id')}, {'_id': 0, 'email': 1})
    recipient = str((contact or {}).get('email') or '').strip().lower()
    if (not recipient or recipient != registration.get('email_key')
            or recipient != offer.get('recipient_email_key')):
        fail(409, 'RECIPIENT_CHANGED', 'The registration email has changed. Contact the organizer.')
    return registration, session

@router.post('/cms/event-registrations/{registration_id}/schedule-offer', response_model=Result)
async def approve_schedule_offer(registration_id: str, body: OfferApproval, user=Depends(current_user)):
    await require(user, 'cms.write')
    if not ({'admin', 'super_admin'} & set(user.get('roles') or [])):
        fail(403, 'APPROVAL_REQUIRED', 'Administrator approval is required.')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'Administrator MFA is required to approve a schedule offer.')
    if not await event_email_enabled():
        fail(409, 'EMAIL_DISABLED', 'Verified transactional event email is required.')
    registration = await db.event_registrations.find_one({'id': registration_id}, {'_id': 0})
    if not registration:
        fail(404, 'REGISTRATION_NOT_FOUND', 'Registration not found.')
    if (registration.get('status') != 'registered'
            or registration.get('schedule_acceptance_status') != 'pending'
            ):
        fail(409, 'OFFER_NOT_REQUIRED', 'This registration has no pending schedule change.')
    event = await db.events.find_one({'id': registration['event_id']}, {'_id': 0, 'publication': 1})
    session = current_offer_session(registration, (event or {}).get('publication'))
    if not session:
        fail(409, 'SESSION_UNAVAILABLE', 'The proposed session is unavailable.')
    # A changed capacity must not turn an accepted registration into an overbooked offer.
    capacity = int(session.get('capacity') or 0)
    if capacity and await db.event_registrations.count_documents({
        'event_id': registration['event_id'], 'session_id': registration['session_id'],
        'status': {'$in': ['registered', 'attended', 'no_show']}}) > capacity:
        fail(409, 'SESSION_FULL', 'Review session capacity before offering this schedule.')
    contact = await db.crm_contacts.find_one({'id': registration['contact_id']}, {'_id': 0, 'email': 1})
    email = (contact or {}).get('email', '').strip().lower()
    if not email or email != registration.get('email_key'):
        fail(409, 'RECIPIENT_CHANGED', 'Registration recipient email no longer matches.')
    await rate_limit('event-offer:' + registration_id, 2, 86400)
    if registration.get('schedule_offer'):
        fail(409, 'OFFER_ALREADY_ISSUED', 'Review the existing offer before issuing another.')
    token = new_email_action_token()
    digest = email_action_token_digest(token)
    expiry = (datetime.now(timezone.utc) + timedelta(hours=OFFER_LIFETIME_HOURS)).isoformat()
    offer = {'token_hash': digest, 'expires_at': expiry, 'session': session,
             'recipient_email_key': email,
             'contact_signature': registration.get('contact_signature'),
             'approved_by': user['id'], 'approved_at': now(), 'approval_note': body.note.strip(),
             'delivery_status': 'sending'}
    updated = await db.event_registrations.update_one({
        'id': registration_id, 'status': 'registered',
        'schedule_acceptance_status': 'pending', 'contact_signature': registration.get('contact_signature'),
        'schedule_offer': {'$exists': False}
    }, {'$set': {'schedule_offer': offer, 'updated_at': now()}})
    if not updated.modified_count:
        fail(409, 'OFFER_CHANGED', 'Registration changed. Reload before approving.')
    link = account_action_link('/events/schedule-response', token)
    local = 'el' if registration.get('language') == 'el' else 'en'
    place = (session.get('location') or {}).get(local) or (session.get('location') or {}).get('en', '')
    title = ((event or {}).get('publication') or {}).get('title') or {}
    name = title.get(local) or title.get('en') or 'Event'
    subject = ('Αλλαγή ώρας εκδήλωσης — επιβεβαίωση' if local == 'el'
               else 'Event schedule change — response required')
    message = (f'{name}\n{place}\n{session["starts_at"]}\n\n'
               + ('Επιβεβαιώστε ή απορρίψτε τη νέα ώρα:' if local == 'el'
                  else 'Review and explicitly accept or decline the new schedule:')
               + f'\n{link}\n\nThis offer expires in 48 hours.')
    try:
        await send_account_email(email, subject, message,
            '<div style="white-space:pre-line">' + escape(message) + '</div>')
    except Exception:
        # SMTP may have accepted an email before a timeout. Never retry automatically.
        await db.event_registrations.update_one(
            {'id': registration_id, 'schedule_offer.token_hash': digest},
            {'$set': {'schedule_offer.delivery_status': 'needs_review'}})
        await audit(user, 'cms.event_schedule_offer_delivery_uncertain', 'event_registration',
                    registration_id, after={'event_id': registration['event_id']})
        fail(502, 'OFFER_DELIVERY_REVIEW', 'Delivery outcome requires staff review; do not resend automatically.')
    await db.event_registrations.update_one(
        {'id': registration_id, 'schedule_offer.token_hash': digest},
        {'$set': {'schedule_offer.delivery_status': 'sent', 'schedule_offer.sent_at': now()}})
    await audit(user, 'cms.event_schedule_offer_sent', 'event_registration', registration_id,
                after={'event_id': registration['event_id'], 'session_id': registration['session_id']})
    return {'id': registration_id, 'offer_status': 'pending', 'delivery_status': 'sent'}

@router.post('/public/events/schedule-response', response_model=Result)
async def respond_to_schedule_offer(body: OfferDecision, request: Request):
    await rate_limit('schedule-response:' + (request.client.host if request.client else 'unknown'), 15, 300)
    registration, session = await valid_offer(body.token)
    digest = email_action_token_digest(body.token)
    if body.decision == 'accept':
        capacity = int(session.get('capacity') or 0)
        if capacity and await db.event_registrations.count_documents({
            'event_id': registration['event_id'], 'session_id': registration['session_id'],
            'status': {'$in': ['registered', 'attended', 'no_show']}}) > capacity:
            fail(409, 'SESSION_FULL', 'The revised session requires a capacity review.')
    stamp = now()
    accepted = body.decision == 'accept'
    # The original snapshot is changed only through an explicit recipient action.
    changes = {'schedule_acceptance_status': 'accepted' if accepted else 'declined',
               'schedule_responded_at': stamp, 'contact_required': not accepted,
               'updated_at': stamp}
    if accepted:
        changes['session_snapshot'] = session
        # The worker durably creates new revision-specific confirmation/reminder
        # jobs. Keep this flag in the same atomic update as the acceptance.
        changes['schedule_notification_pending'] = True
        # A fresh identifier must never be reused even if the event later
        # cycles back to an earlier published schedule fingerprint.
        changes['schedule_response_id'] = uid()
    result = await db.event_registrations.update_one({
        'id': registration['id'], 'status': 'registered',
        'schedule_acceptance_status': 'pending',
        'contact_signature': registration.get('contact_signature'),
        'schedule_offer.token_hash': digest,
        'schedule_offer.expires_at': {'$gt': stamp}
    }, {'$set': changes, '$unset': {'schedule_offer': ''}})
    if not result.modified_count:
        fail(409, 'OFFER_ALREADY_PROCESSED', 'This offer was already answered.')
    try:
        await db.crm_activities.insert_one(document(
            contact_id=registration['contact_id'], kind='event_schedule_response',
            source='public', source_id=registration['id'],
            summary='Registrant ' + ('accepted' if accepted else 'declined') + ' revised event schedule',
            details={'event_id': registration['event_id'], 'session_id': registration['session_id']}))
    except Exception:
        # The booking acceptance is already committed and single-use. Never
        # turn a successful response into a misleading error or invite a replay.
        import logging
        logging.warning('event_schedule_response_activity_write_failed')
    return {'decision': body.decision, 'accepted': accepted,
            'confirmation_sent': False}
