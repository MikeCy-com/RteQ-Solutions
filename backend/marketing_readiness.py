"""Fail-closed marketing eligibility and campaign preview; never sends messages."""
import re
from fastapi import APIRouter, Depends
from core import db, Result, fail, require
from auth import current_user

router = APIRouter()
DEFAULT_HOURLY_CAP = 50
DEFAULT_DAILY_CAP = 200
MAX_PREVIEW_CONTACTS = 500

def email_marketing_eligible(contact):
    """Verified, current email preference and valid one-click withdrawal token required."""
    if not isinstance(contact, dict):
        return False
    email = str(contact.get('email') or '').strip().lower()
    key = str(contact.get('email_key') or '').strip().lower()
    if not email or email != key or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        return False
    return bool(str(contact.get('marketing_consent_source') or '').startswith('event:')
                and contact.get('marketing_consent') is True
                and contact.get('marketing_consent_at')
                and contact.get('marketing_unsubscribe_token_hash')
                and contact.get('marketing_unsubscribe_ciphertext')
                and contact.get('marketing_unsubscribed_at') is None
                and not contact.get('marketing_opt_in_pending')
                and not contact.get('marketing_suppressed_at')
                and not contact.get('marketing_bounced_at')
                and not contact.get('marketing_complained_at'))

def sample_email_counts(rows):
    """Count distinct, currently verified addresses; duplicates are not recipients."""
    seen = set()
    eligible = excluded = 0
    for contact in rows:
        if not email_marketing_eligible(contact):
            excluded += 1
            continue
        email = str(contact['email']).strip().lower()
        if email in seen:
            excluded += 1
            continue
        seen.add(email)
        eligible += 1
    return eligible, excluded


def delivery_caps(channel):
    """Conservative defaults for a future approved sender, not an activation switch."""
    return {'per_hour': DEFAULT_HOURLY_CAP if channel == 'email' else 0,
            'per_day': DEFAULT_DAILY_CAP if channel == 'email' else 0,
            'send_enabled': False}

@router.get('/marketing/campaigns/{campaign_id}/audience-preview', response_model=Result)
async def campaign_audience_preview(campaign_id: str, user=Depends(current_user)):
    await require(user, 'marketing.write')
    campaign = await db.campaigns.find_one(
        {'id': campaign_id, 'sender_org_id': 'rteq'},
        {'_id': 0, 'id': 1, 'status': 1, 'channel': 1, 'audience_mode': 1,
         'audience_event_id': 1, 'audience_contact_ids': 1})
    if not campaign:
        fail(404, 'CAMPAIGN_NOT_FOUND', 'Campaign not found.')
    channel = campaign.get('channel', 'email')
    caps = delivery_caps(channel)
    if channel != 'email':
        return {'campaign_id': campaign_id, 'channel': channel, 'eligible': 0,
                'reviewed': 0, 'sample_limit': MAX_PREVIEW_CONTACTS,
                'complete': False, 'explanation': 'Verified SMS consent and sending are unavailable.',
                'limits': caps}
    query = {'marketing_consent': True, 'marketing_unsubscribed_at': None}
    audience_mode = campaign.get('audience_mode') or 'all_consented'
    if audience_mode == 'event':
        event_id = campaign.get('audience_event_id')
        if not event_id:
            fail(409, 'CAMPAIGN_AUDIENCE_INVALID', 'The event audience is incomplete.')
        contact_ids = await db.event_registrations.distinct('contact_id', {'event_id': event_id})
        query['id'] = {'$in': contact_ids}
    elif audience_mode == 'selected':
        contact_ids = campaign.get('audience_contact_ids') or []
        query['id'] = {'$in': contact_ids}
    cursor = db.crm_contacts.find(query, {'_id': 0, 'email': 1, 'email_key': 1,
        'marketing_consent': 1, 'marketing_consent_at': 1, 'marketing_consent_source': 1,
        'marketing_unsubscribe_token_hash': 1, 'marketing_unsubscribe_ciphertext': 1,
        'marketing_unsubscribed_at': 1, 'marketing_opt_in_pending': 1,
        'marketing_suppressed_at': 1, 'marketing_bounced_at': 1,
        'marketing_complained_at': 1}).limit(MAX_PREVIEW_CONTACTS + 1)
    rows = await cursor.to_list(MAX_PREVIEW_CONTACTS + 1)
    reviewed = rows[:MAX_PREVIEW_CONTACTS]
    count, excluded = sample_email_counts(reviewed)
    return {'campaign_id': campaign_id, 'channel': 'email', 'audience_mode': audience_mode,
            'eligible': count, 'excluded': excluded, 'reviewed': len(reviewed),
            'sample_limit': MAX_PREVIEW_CONTACTS, 'complete': len(rows) <= MAX_PREVIEW_CONTACTS,
            'explanation': 'Verified CRM contacts only. Sample preview; not permission to send.',
            'limits': caps}
