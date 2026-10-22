"""Consent-gated, first-party campaign session measurement for the public site."""
from datetime import datetime, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from auth import current_user
from core import ALLOWED_ORIGINS, Input, Result, db, fail, rate_limit, require

router = APIRouter()
RETENTION_DAYS = 30
PAGE_PATH_LIMIT = 100
UTM_SOURCE_PATTERN = r'^(facebook|instagram|linkedin|whatsapp|email|tiktok|native_share|google|bing|youtube|newsletter|partner)$'
UTM_MEDIUM_PATTERN = r'^(social|email|referral|organic|cpc)$'
UTM_CAMPAIGN_PATTERN = r'^(product_share|social_post_[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$'


class CampaignSessionStart(Input):
    session_id: UUID
    consent: Literal[True]
    consent_version: Literal['v1'] = 'v1'
    path: str = Field(min_length=1, max_length=300)
    utm_source: str | None = Field(default=None, max_length=32, pattern=UTM_SOURCE_PATTERN)
    utm_medium: str | None = Field(default=None, max_length=32, pattern=UTM_MEDIUM_PATTERN)
    utm_campaign: str | None = Field(default=None, max_length=120, pattern=UTM_CAMPAIGN_PATTERN)
    utm_content: str | None = Field(default=None, max_length=100, pattern=r'^[A-Za-z0-9][A-Za-z0-9-]{0,99}$')


class CampaignSessionPage(Input):
    session_id: UUID
    path: str = Field(min_length=1, max_length=300)


class CampaignSessionRevoke(Input):
    session_id: UUID


def campaign_session_path(value):
    parts = value.lstrip('/').split('/') if isinstance(value, str) else []
    private_root = parts[0] if parts else ''
    private_child = parts[1] if len(parts) > 1 else ''
    if (not isinstance(value, str) or not value.startswith('/') or value.startswith('//')
            or '?' in value or '#' in value or '\\' in value
            or any(ord(char) < 32 for char in value)
            or private_root in {'workspace', 'portal', 'login', 'register', 'setup', 'payment'}
            or private_root == 'el' and private_child in {'workspace', 'portal', 'login', 'register', 'setup', 'payment'}):
        fail(422, 'INVALID_CAMPAIGN_PATH', 'Only a public site path can be recorded.')
    return value


def campaign_session_window(current):
    return {
        'created_at': {'$gte': (current - timedelta(days=RETENTION_DAYS)).isoformat()},
        'expires_at': {'$gt': current},
    }


def _require_public_origin(request):
    if request.headers.get('origin') not in ALLOWED_ORIGINS:
        fail(403, 'ORIGIN_REJECTED', 'Open RTEQ from the public website to continue.')


async def _limit_public_request(request, action, limit):
    address = request.client.host if request.client else 'unknown'
    await rate_limit(f'campaign-session:{action}:{address}', limit, 60)


@router.post('/public/campaign-sessions/start', response_model=Result)
async def start_campaign_session(body: CampaignSessionStart, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'start', 12)
    path = campaign_session_path(body.path)
    current = datetime.now(timezone.utc)
    timestamp = current.isoformat()
    row = {
        'id': str(body.session_id), 'consented_at': timestamp, 'consent_version': body.consent_version,
        'created_at': timestamp, 'last_seen_at': timestamp, 'expires_at': current + timedelta(days=RETENTION_DAYS),
        'landing_path': path, 'last_path': path, 'page_view_count': 1, 'page_paths': [path],
    }
    row.update({key: value for key, value in {
        'utm_source': body.utm_source, 'utm_medium': body.utm_medium,
        'utm_campaign': body.utm_campaign, 'utm_content': body.utm_content,
    }.items() if value is not None})
    await db.campaign_sessions.update_one({'id': row['id']}, {'$setOnInsert': row}, upsert=True)
    return {'started': True, 'retention_days': RETENTION_DAYS}


@router.post('/public/campaign-sessions/visit', response_model=Result)
async def record_campaign_page_view(body: CampaignSessionPage, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'visit', 120)
    path = campaign_session_path(body.path)
    current = datetime.now(timezone.utc)
    result = await db.campaign_sessions.update_one(
        {'id': str(body.session_id), 'expires_at': {'$gt': current}},
        {'$set': {'last_seen_at': current.isoformat(), 'last_path': path},
         '$inc': {'page_view_count': 1}, '$push': {'page_paths': {'$each': [path], '$slice': -PAGE_PATH_LIMIT}}},
    )
    return {'recorded': bool(result.matched_count)}


@router.post('/public/campaign-sessions/revoke', response_model=Result)
async def revoke_campaign_session(body: CampaignSessionRevoke, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'revoke', 30)
    await db.campaign_sessions.delete_one({'id': str(body.session_id)})
    return {'revoked': True}


@router.get('/sales/social/attribution', response_model=Result)
async def campaign_attribution_report(user=Depends(current_user)):
    await require(user, 'sales.social.view')
    current = datetime.now(timezone.utc)
    match = campaign_session_window(current)
    sessions = await db.campaign_sessions.count_documents(match)
    tagged = await db.campaign_sessions.count_documents({**match, 'utm_campaign': {'$type': 'string'}})
    campaigns = await db.campaign_sessions.aggregate([
        {'$match': match},
        {'$group': {
            '_id': {
                'source': {'$ifNull': ['$utm_source', 'direct']},
                'medium': {'$ifNull': ['$utm_medium', '']},
                'campaign': {'$ifNull': ['$utm_campaign', '']},
            },
            'sessions': {'$sum': 1}, 'page_views': {'$sum': '$page_view_count'},
        }},
        {'$sort': {'sessions': -1, '_id.source': 1, '_id.campaign': 1}}, {'$limit': 50},
        {'$project': {'_id': 0, 'source': '$_id.source', 'medium': '$_id.medium', 'campaign': '$_id.campaign', 'sessions': 1, 'page_views': 1}},
    ]).to_list(50)
    landing_pages = await db.campaign_sessions.aggregate([
        {'$match': match}, {'$group': {'_id': '$landing_path', 'sessions': {'$sum': 1}}},
        {'$sort': {'sessions': -1, '_id': 1}}, {'$limit': 20},
        {'$project': {'_id': 0, 'path': '$_id', 'sessions': 1}},
    ]).to_list(20)
    page_total = await db.campaign_sessions.aggregate([
        {'$match': match}, {'$group': {'_id': None, 'page_views': {'$sum': '$page_view_count'}}},
        {'$project': {'_id': 0, 'page_views': 1}},
    ]).to_list(1)
    return {
        'window_days': RETENTION_DAYS, 'sessions': sessions, 'campaign_sessions': tagged,
        'page_views': page_total[0]['page_views'] if page_total else 0,
        'campaigns': campaigns, 'landing_pages': landing_pages,
        'definitions': 'Includes only sessions created after the visitor opted in. No account ID, cookie, IP address, referrer, query string, or customer/order data is stored in campaign session records. Session records expire after 30 days; withdrawal deletes the current session record.',
    }
