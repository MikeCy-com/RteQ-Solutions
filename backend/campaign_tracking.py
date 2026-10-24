"""Consent-gated, first-party campaign session measurement for the public site."""
from datetime import datetime, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from auth import current_user
from core import ALLOWED_ORIGINS, Input, Result, db, fail, rate_limit, require
from shop_pricing import partner_contract_is_current

router = APIRouter()
RETENTION_DAYS = 30
PAGE_PATH_LIMIT = 100
UTM_SOURCE_PATTERN = r'^(copy_link|facebook|instagram|linkedin|whatsapp|email|tiktok|native_share|google|bing|youtube|newsletter|partner)$'
UTM_MEDIUM_PATTERN = r'^(social|email|referral|organic|cpc)$'
UTM_CAMPAIGN_PATTERN = r'^(product_share|social_post_[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$'


class CampaignSessionStart(Input):
    session_id: UUID
    consent: Literal[True]
    consent_version: Literal['v2'] = 'v2'
    path: str = Field(min_length=1, max_length=300)
    utm_source: str | None = Field(default=None, max_length=32, pattern=UTM_SOURCE_PATTERN)
    utm_medium: str | None = Field(default=None, max_length=32, pattern=UTM_MEDIUM_PATTERN)
    utm_campaign: str | None = Field(default=None, max_length=120, pattern=UTM_CAMPAIGN_PATTERN)
    utm_content: str | None = Field(default=None, max_length=100, pattern=r'^[A-Za-z0-9][A-Za-z0-9-]{0,99}$')
    partner_referral_code: str | None = Field(default=None, min_length=32, max_length=32, pattern=r'^[0-9a-f]{32}$')


class CampaignSessionPage(Input):
    session_id: UUID
    path: str = Field(min_length=1, max_length=300)


class CampaignSessionReferral(Input):
    session_id: UUID
    consent: Literal[True]
    consent_version: Literal['v2'] = 'v2'
    partner_referral_code: str = Field(min_length=32, max_length=32, pattern=r'^[0-9a-f]{32}$')


class CampaignSessionRevoke(Input):
    session_id: UUID


class CampaignSessionEvent(Input):
    session_id: UUID
    consent: Literal[True]
    consent_version: Literal['v2'] = 'v2'
    event: Literal['share_copy', 'share_email', 'share_whatsapp', 'share_facebook', 'share_linkedin', 'share_native', 'add_to_cart', 'checkout_started']
    path: str = Field(min_length=1, max_length=300)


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
        'consent_version': 'v2',
        'created_at': {'$gte': (current - timedelta(days=RETENTION_DAYS)).isoformat()},
        'expires_at': {'$gt': current},
    }


def campaign_order_attribution_stages(current):
    return [
        {'$lookup': {
            'from': 'campaign_order_attributions', 'let': {'session_id': '$id'},
            'pipeline': [
                {'$match': {'$expr': {'$and': [
                    {'$eq': ['$session_id', '$$session_id']},
                    {'$gt': ['$expires_at', current]},
                ]}}},
                {'$lookup': {'from': 'checkout_orders', 'localField': 'order_id', 'foreignField': 'id', 'as': 'order'}},
                {'$unwind': '$order'},
                {'$match': {'order.verified_source': 'provider_api', 'order.payment_status': {'$in': ['paid', 'partially_refunded', 'refunded']}}},
                {'$project': {'_id': 0, 'payment_status': '$order.payment_status', 'amount_total_minor': '$order.amount_total_minor', 'refunded_minor': '$order.refunded_minor', 'currency': '$order.currency'}},
            ], 'as': 'attributed_orders',
        }},
        {'$addFields': {
            'eligible_orders': {'$size': {'$filter': {
                'input': '$attributed_orders', 'as': 'order',
                'cond': {'$in': ['$$order.payment_status', ['paid', 'partially_refunded']]},
            }}},
            'collected_minor': {'$sum': {'$map': {
                'input': '$attributed_orders', 'as': 'order', 'in': {'$ifNull': ['$$order.amount_total_minor', 0]},
            }}},
            'refunded_minor': {'$sum': {'$map': {
                'input': '$attributed_orders', 'as': 'order', 'in': {'$ifNull': ['$$order.refunded_minor', 0]},
            }}},
        }},
    ]


def _require_public_origin(request):
    if request.headers.get('origin') not in ALLOWED_ORIGINS:
        fail(403, 'ORIGIN_REJECTED', 'Open RTEQ from the public website to continue.')


async def _limit_public_request(request, action, limit):
    address = request.client.host if request.client else 'unknown'
    await rate_limit(f'campaign-session:{action}:{address}', limit, 60)


async def partner_id_for_referral_code(code, current):
    partner = await db.partner_profiles.find_one({
        'referral_code': code, 'partner_type': 'affiliate',
    }, {'_id': 0, 'id': 1, 'status': 1, 'contract_starts_at': 1, 'contract_ends_at': 1})
    return partner['id'] if partner_contract_is_current(partner, current) else None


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
        'event_counts': {},
    }
    row.update({key: value for key, value in {
        'utm_source': body.utm_source, 'utm_medium': body.utm_medium,
        'utm_campaign': body.utm_campaign, 'utm_content': body.utm_content,
    }.items() if value is not None})
    if body.partner_referral_code:
        partner_id = await partner_id_for_referral_code(body.partner_referral_code, current)
        if partner_id:
            row['partner_id'] = partner_id
    await db.campaign_sessions.update_one({'id': row['id']}, {'$setOnInsert': row}, upsert=True)
    return {'started': True, 'retention_days': RETENTION_DAYS}


@router.post('/public/campaign-sessions/visit', response_model=Result)
async def record_campaign_page_view(body: CampaignSessionPage, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'visit', 120)
    path = campaign_session_path(body.path)
    current = datetime.now(timezone.utc)
    result = await db.campaign_sessions.update_one(
        {'id': str(body.session_id), 'consent_version': 'v2', 'expires_at': {'$gt': current}},
        {'$set': {'last_seen_at': current.isoformat(), 'last_path': path},
         '$inc': {'page_view_count': 1}, '$push': {'page_paths': {'$each': [path], '$slice': -PAGE_PATH_LIMIT}}},
    )
    return {'recorded': bool(result.matched_count)}


@router.post('/public/campaign-sessions/referral', response_model=Result)
async def attach_campaign_referral(body: CampaignSessionReferral, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'referral', 60)
    current = datetime.now(timezone.utc)
    partner_id = await partner_id_for_referral_code(body.partner_referral_code, current)
    if not partner_id:
        return {'recorded': False}
    result = await db.campaign_sessions.update_one(
        {'id': str(body.session_id), 'consent_version': body.consent_version,
         'expires_at': {'$gt': current}, 'partner_id': {'$exists': False}},
        {'$set': {'partner_id': partner_id, 'last_seen_at': current.isoformat()}},
    )
    return {'recorded': bool(result.modified_count)}


@router.post('/public/campaign-sessions/event', response_model=Result)
async def record_campaign_event(body: CampaignSessionEvent, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'event', 180)
    path = campaign_session_path(body.path)
    current = datetime.now(timezone.utc)
    result = await db.campaign_sessions.update_one(
        {'id': str(body.session_id), 'consent_version': body.consent_version, 'expires_at': {'$gt': current}},
        {'$set': {'last_seen_at': current.isoformat(), 'last_path': path},
         '$inc': {f'event_counts.{body.event}': 1}},
    )
    return {'recorded': bool(result.matched_count)}


@router.post('/public/campaign-sessions/revoke', response_model=Result)
async def revoke_campaign_session(body: CampaignSessionRevoke, request: Request):
    _require_public_origin(request)
    await _limit_public_request(request, 'revoke', 30)
    session_id = str(body.session_id)
    await db.campaign_sessions.delete_one({'id': session_id})
    await db.campaign_order_attributions.delete_many({'session_id': session_id})
    return {'revoked': True}


@router.get('/sales/social/attribution', response_model=Result)
async def campaign_attribution_report(user=Depends(current_user)):
    await require(user, 'sales.social.view')
    current = datetime.now(timezone.utc)
    match = campaign_session_window(current)
    sessions = await db.campaign_sessions.count_documents(match)
    tagged = await db.campaign_sessions.count_documents({**match, 'utm_campaign': {'$type': 'string'}})
    totals = await db.campaign_sessions.aggregate([
        {'$match': match}, *campaign_order_attribution_stages(current),
        {'$group': {'_id': None, 'eligible_orders': {'$sum': {'$ifNull': ['$eligible_orders', 0]}},
            'collected_minor': {'$sum': {'$ifNull': ['$collected_minor', 0]}},
            'refunded_minor': {'$sum': {'$ifNull': ['$refunded_minor', 0]}},
            'share_clicks': {'$sum': {'$add': [
                {'$ifNull': ['$event_counts.share_copy', 0]}, {'$ifNull': ['$event_counts.share_email', 0]},
                {'$ifNull': ['$event_counts.share_whatsapp', 0]}, {'$ifNull': ['$event_counts.share_facebook', 0]},
                {'$ifNull': ['$event_counts.share_linkedin', 0]}, {'$ifNull': ['$event_counts.share_native', 0]},
            ]}}, 'add_to_cart': {'$sum': {'$ifNull': ['$event_counts.add_to_cart', 0]}},
            'checkout_starts': {'$sum': {'$ifNull': ['$event_counts.checkout_started', 0]}}}},
    ]).to_list(1)
    campaigns = await db.campaign_sessions.aggregate([
        {'$match': match}, *campaign_order_attribution_stages(current),
        {'$group': {
            '_id': {
                'source': {'$ifNull': ['$utm_source', 'direct']},
                'medium': {'$ifNull': ['$utm_medium', '']},
                'campaign': {'$ifNull': ['$utm_campaign', '']},
            },
            'sessions': {'$sum': 1}, 'page_views': {'$sum': '$page_view_count'},
            'share_clicks': {'$sum': {'$add': [
                {'$ifNull': ['$event_counts.share_copy', 0]}, {'$ifNull': ['$event_counts.share_email', 0]},
                {'$ifNull': ['$event_counts.share_whatsapp', 0]}, {'$ifNull': ['$event_counts.share_facebook', 0]},
                {'$ifNull': ['$event_counts.share_linkedin', 0]}, {'$ifNull': ['$event_counts.share_native', 0]},
            ]}}, 'add_to_cart': {'$sum': {'$ifNull': ['$event_counts.add_to_cart', 0]}},
            'checkout_starts': {'$sum': {'$ifNull': ['$event_counts.checkout_started', 0]}},
            'eligible_orders': {'$sum': {'$ifNull': ['$eligible_orders', 0]}},
            'collected_minor': {'$sum': {'$ifNull': ['$collected_minor', 0]}},
            'refunded_minor': {'$sum': {'$ifNull': ['$refunded_minor', 0]}},
        }},
        {'$sort': {'sessions': -1, '_id.source': 1, '_id.campaign': 1}}, {'$limit': 50},
        {'$project': {'_id': 0, 'source': '$_id.source', 'medium': '$_id.medium', 'campaign': '$_id.campaign',
            'sessions': 1, 'page_views': 1, 'share_clicks': 1, 'add_to_cart': 1, 'checkout_starts': 1,
            'eligible_orders': 1, 'collected_minor': 1, 'refunded_minor': 1,
            'net_collected_minor': {'$max': [0, {'$subtract': ['$collected_minor', '$refunded_minor']}]}}},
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
        'share_clicks': totals[0]['share_clicks'] if totals else 0,
        'add_to_cart': totals[0]['add_to_cart'] if totals else 0,
        'checkout_starts': totals[0]['checkout_starts'] if totals else 0,
        'eligible_orders': totals[0]['eligible_orders'] if totals else 0,
        'net_collected_minor': max(0, (totals[0]['collected_minor'] - totals[0]['refunded_minor'])) if totals else 0,
        'page_views': page_total[0]['page_views'] if page_total else 0,
        'campaigns': campaigns, 'landing_pages': landing_pages,
        'definitions': 'Includes only sessions created after the visitor opted in to campaign tags, public page visits, product share clicks, add-to-cart events, checkout starts, and eligible paid-order attribution. Session records contain no account ID, cookie, IP address, referrer, query string, customer ID, or order ID. The report derives provider-collected order amounts including tax and shipping and provider-confirmed refunds from time-limited attribution links to verified orders; these are cash collections, not tax-exclusive revenue. Both sessions and attribution links expire after 30 days; withdrawal deletes the session and its attribution links.',
    }
