"""Sales-managed product social post drafts and internal publishing plans."""
import asyncio
import os
import secrets
import re
import io
import json
import zipfile
from datetime import datetime, timezone, timedelta
from typing import Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field, field_validator

from auth import current_user, attach_role_capability_overrides
from core import db, Input, Result, document, now, fail, require, audit, permissions, ORIGIN, digest, rate_limit, staff

router = APIRouter(prefix='/sales/social')
SALES_ROLES = {'super_admin', 'admin', 'sales_manager', 'sales_rep', 'marketing'}


class SocialPostInput(Input):
    product_id: str = Field(min_length=1, max_length=100)
    channels: list[Literal['facebook', 'instagram', 'linkedin', 'tiktok']] = Field(min_length=1, max_length=4)
    account_ids: list[str] = Field(default_factory=list, max_length=10)
    language: Literal['en', 'el'] = 'en'
    caption: str = Field(min_length=1, max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    asset_url: str = Field(default='', max_length=1200)
    scheduled_at: datetime | None = None

    @field_validator('channels')
    @classmethod
    def unique_channels(cls, value):
        if len(value) != len(set(value)):
            raise ValueError('Choose each social channel only once.')
        return value

    @field_validator('account_ids')
    @classmethod
    def unique_accounts(cls, value):
        if len(value) != len(set(value)):
            raise ValueError('Choose each connected social account only once.')
        return value

    @field_validator('caption')
    @classmethod
    def nonblank_caption(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Add a caption for this post.')
        return value

    @field_validator('hashtags')
    @classmethod
    def normalize_hashtags(cls, value):
        result = []
        for tag in value:
            normalized = tag.strip().lstrip('#')
            if not re.fullmatch(r'[\w]{2,59}', normalized, flags=re.UNICODE):
                raise ValueError('Hashtags may contain letters, numbers and underscores.')
            if normalized.casefold() not in {existing.casefold() for existing in result}:
                result.append(normalized)
        return result

    @field_validator('scheduled_at')
    @classmethod
    def future_timezone_aware_schedule(cls, value):
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError('Planned publication time must include a timezone.')
            if value.astimezone(timezone.utc) <= datetime.now(timezone.utc):
                raise ValueError('Planned publication time must be in the future.')
        return value


class SocialPostUpdate(SocialPostInput):
    revision: int = Field(ge=1)


class SocialPostCancel(Input):
    revision: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=500)

    @field_validator('reason')
    @classmethod
    def normalize_reason(cls, value):
        value = value.strip()
        if len(value) < 5:
            raise ValueError('Give a reason for cancelling this plan.')
        return value


def is_manager(user):
    return 'sales.social.manage' in permissions(user)


async def social_scope(user):
    await require(user, 'sales.social.view')
    if is_manager(user):
        return {}
    if 'sales_rep' in user.get('roles', []):
        return {'created_by': user['id']}
    fail(403, 'SOCIAL_SCOPE_REQUIRED', 'Social commerce drafts are limited to authorized Sales staff.')


async def published_product(product_id):
    product = await db.products.find_one(
        {'id': product_id, 'status': 'published', 'publication.slug': {'$type': 'string'}},
        {'_id': 0, 'id': 1, 'sku': 1, 'publication': 1},
    )
    if not product:
        fail(422, 'PRODUCT_UNAVAILABLE', 'Choose a published product with a public product page.')
    publication = product.get('publication') or {}
    images = list(dict.fromkeys([value for value in [publication.get('image'), *(publication.get('gallery') or [])] if isinstance(value, str) and value]))
    return {
        'product_id': product['id'],
        'product_sku': product.get('sku', ''),
        'product_title': publication.get('title') or {},
        'product_slug': publication['slug'],
        'approved_assets': images,
    }


def build_share_links(row):
    prefix = '/el' if row.get('language') == 'el' else ''
    path = f"{prefix}/products/{quote(row['product_slug'], safe='')}"
    links = []
    for channel in row.get('channels', []):
        query = urlencode({
            'utm_source': channel,
            'utm_medium': 'email' if channel == 'email' else 'social',
            'utm_campaign': f"social_post_{row['id']}",
            'utm_content': row['product_slug'],
        })
        links.append({'channel': channel, 'path': f'{path}?{query}'})
    return links


def approved_product_assets(publication):
    return list(dict.fromkeys([value for value in [publication.get('image'), *(publication.get('gallery') or [])] if isinstance(value, str) and value]))


def validate_product_asset(asset_url, approved_assets):
    if asset_url and asset_url not in approved_assets:
        fail(422, 'UNAPPROVED_SOCIAL_ASSET', 'Select an image from the published product assets.')


async def prepared_values(body):
    product = await published_product(body.product_id)
    validate_product_asset(body.asset_url, product['approved_assets'])
    if not body.account_ids:
        fail(409, 'SOCIAL_ACCOUNT_REQUIRED', 'Connect a social account in Administration settings before creating a post plan.')
    account_rows = await db.sales_social_accounts.find(
        {'id': {'$in': body.account_ids}, 'status': 'connected'},
        {'_id': 0, 'id': 1, 'provider': 1, 'platform': 1, 'external_id': 1, 'name': 1, 'scopes': 1},
    ).to_list(len(body.account_ids))
    if len(account_rows) != len(body.account_ids):
        fail(409, 'SOCIAL_ACCOUNT_NOT_CONNECTED', 'One or more selected social accounts are no longer connected. Refresh the account list.')
    selected_platforms = sorted({row['platform'] for row in account_rows})
    if sorted(set(body.channels)) != selected_platforms:
        fail(422, 'SOCIAL_CHANNEL_ACCOUNT_MISMATCH', 'Select one or more connected accounts for every selected social platform.')
    account_snapshots = [{'id': row['id'], 'provider': row['provider'], 'platform': row['platform'],
                          'external_id': row['external_id'], 'name': row.get('name') or row['platform']}
                         for row in account_rows]
    return {
        **product,
        'channels': body.channels,
        'account_ids': body.account_ids,
        'account_snapshots': account_snapshots,
        'language': body.language,
        'caption': body.caption,
        'hashtags': body.hashtags,
        'asset_url': body.asset_url,
        'scheduled_at': body.scheduled_at.astimezone(timezone.utc).isoformat() if body.scheduled_at else None,
        'status': 'planned' if body.scheduled_at else 'draft',
    }


async def scoped_post(user, post_id):
    scope = await social_scope(user)
    row = await db.sales_social_posts.find_one({'$and': [scope, {'id': post_id}]}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Social post plan not found.')
    return row


def response_row(row):
    return {**{k: v for k, v in row.items() if k not in ('publish_claim', 'publish_lease_until')}, 'share_links': build_share_links(row)}


def build_social_asset_pack(row, image_data=None):
    """Build a staff-ready ZIP without resolving or downloading external URLs."""
    language = row.get('language', 'en')
    title = row.get('product_title') or {}
    product_title = title.get(language) or title.get('en') or title.get('el') or row.get('product_sku', 'Product')
    links = build_share_links(row)
    link_lines = [f"{item['channel']}: {item['path']}" for item in links]
    hashtag_line = ' '.join(f"#{tag.lstrip('#')}" for tag in row.get('hashtags', []))
    manifest = {
        'format': 'rteq-social-asset-pack-v1',
        'post_id': row['id'],
        'product_id': row['product_id'],
        'product_sku': row.get('product_sku', ''),
        'product_title': product_title,
        'product_slug': row['product_slug'],
        'language': language,
        'channels': row.get('channels', []),
        'caption': row.get('caption', ''),
        'hashtags': row.get('hashtags', []),
        'scheduled_at': row.get('scheduled_at'),
        'share_links': links,
        'selected_asset_url': row.get('asset_url', ''),
        'embedded_asset': 'assets/product-image.webp' if image_data else None,
        'account_ids': row.get('account_ids', []),
        'account_snapshots': row.get('account_snapshots', []),
        'publishing': 'internal content plan; direct provider publishing is enabled only where the provider app and granted permissions support it',
    }
    readme = [
        'RTEQ SOCIAL CAMPAIGN ASSET PACK',
        '',
        f'Product: {product_title} ({row.get("product_sku", "")})',
        f'Language: {language}',
        f'Channels: {", ".join(row.get("channels", []))}',
        '',
        'Copy the caption and hashtags from the copy folder and choose the tracking link for the target channel.',
        'This archive is a campaign handoff. A planned date is not a provider-side scheduled publication. Confirm current product details and image usage before sharing.',
    ]
    if row.get('asset_url') and not image_data:
        readme.extend(['', 'Selected image reference (not embedded):', row['asset_url']])
    files = {
        'README.txt': '\n'.join(readme) + '\n',
        f'copy/{language}/caption.txt': row.get('caption', '') + '\n',
        f'copy/{language}/hashtags.txt': hashtag_line + '\n',
        f'copy/{language}/tracking-links.txt': '\n'.join(link_lines) + '\n',
        'campaign.json': json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
    }
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        for path, content in files.items():
            bundle.writestr(path, content.encode('utf-8'))
        if image_data:
            if len(image_data) > 10 * 1024 * 1024:
                raise ValueError('Campaign image exceeds the asset-pack limit.')
            bundle.writestr('assets/product-image.webp', image_data)
    return archive.getvalue()


@router.get('/products', response_model=list[Result])
async def social_products(user=Depends(current_user)):
    await social_scope(user)
    rows = await db.products.find(
        {'status': 'published', 'publication.slug': {'$type': 'string'}},
        {'_id': 0, 'id': 1, 'sku': 1, 'publication.title': 1, 'publication.slug': 1, 'publication.image': 1, 'publication.gallery': 1},
    ).sort([('publication.title.en', 1), ('id', 1)]).limit(1000).to_list(1000)
    return [{
        'id': row['id'], 'sku': row.get('sku', ''),
        'title': (row.get('publication') or {}).get('title') or {},
        'slug': (row.get('publication') or {}).get('slug', ''),
        'assets': approved_product_assets(row.get('publication') or {}),
    } for row in rows]


@router.get('/posts', response_model=Result)
async def social_posts(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100), user=Depends(current_user)):
    scope = await social_scope(user)
    total = await db.sales_social_posts.count_documents(scope)
    rows = await db.sales_social_posts.find(scope, {'_id': 0}).sort([('scheduled_at', 1), ('created_at', -1), ('id', 1)]).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {'items': [response_row(row) for row in rows], 'total': total, 'page': page, 'page_size': page_size}


@router.post('/posts', response_model=Result)
async def create_social_post(body: SocialPostInput, user=Depends(current_user)):
    await require(user, 'sales.social.create')
    if not set(user.get('roles', [])) & SALES_ROLES:
        fail(403, 'STAFF_REQUIRED', 'Only authorized Sales or Marketing staff can create social post plans.')
    data = await prepared_values(body)
    row = document(**data, revision=1, created_by=user['id'], updated_by=user['id'], cancelled_at=None, cancellation_reason='')
    await db.sales_social_posts.insert_one(row.copy())
    await audit(user, 'sales.social_post_created', 'sales_social_post', row['id'], after={'product_id': row['product_id'], 'channels': row['channels'], 'status': row['status'], 'scheduled_at': row['scheduled_at']})
    return response_row(row)


@router.put('/posts/{post_id}', response_model=Result)
async def update_social_post(post_id: str, body: SocialPostUpdate, user=Depends(current_user)):
    await require(user, 'sales.social.create')
    old = await scoped_post(user, post_id)
    if old['status'] not in ('draft', 'planned'):
        fail(409, 'SOCIAL_POST_LOCKED', 'Only unpublished, unqueued plans can be edited.')
    if body.revision != old.get('revision', 1):
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    data = await prepared_values(body)
    row = {**old, **data, 'revision': body.revision + 1, 'updated_by': user['id'], 'updated_at': now()}
    result = await db.sales_social_posts.update_one({'id': post_id, 'revision': body.revision}, {'$set': {key: value for key, value in row.items() if key != 'id'}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    await audit(user, 'sales.social_post_updated', 'sales_social_post', post_id, after={'product_id': row['product_id'], 'channels': row['channels'], 'status': row['status'], 'revision': row['revision']})
    return response_row(row)


@router.post('/posts/{post_id}/cancel', response_model=Result)
async def cancel_social_post(post_id: str, body: SocialPostCancel, user=Depends(current_user)):
    await require(user, 'sales.social.create')
    old = await scoped_post(user, post_id)
    if old['status'] not in ('draft', 'planned', 'queued'):
        fail(409, 'SOCIAL_POST_LOCKED', 'A claimed, published or completed plan cannot be cancelled here.')
    if old['status'] == 'queued':
        await require(user, 'sales.social.manage')
    if body.revision != old.get('revision', 1):
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    updated_at = now()
    result = await db.sales_social_posts.update_one(
        {'id': post_id, 'revision': body.revision, 'status': {'$in': ['draft', 'planned', 'queued']}},
        {'$set': {'status': 'cancelled', 'cancellation_reason': body.reason, 'cancelled_at': updated_at, 'updated_by': user['id'], 'updated_at': updated_at}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    row = {**old, 'status': 'cancelled', 'cancellation_reason': body.reason, 'cancelled_at': updated_at, 'updated_by': user['id'], 'updated_at': updated_at, 'revision': body.revision + 1}
    await audit(user, 'sales.social_post_cancelled', 'sales_social_post', post_id, before={'status': old['status']}, after={'status': 'cancelled', 'reason': body.reason, 'revision': row['revision']})
    return response_row(row)


@router.get('/posts/{post_id}/asset-pack')
async def download_social_asset_pack(post_id: str, user=Depends(current_user)):
    post = await scoped_post(user, post_id)
    if post.get('status') == 'cancelled':
        fail(409, 'SOCIAL_POST_CANCELLED', 'Cancelled social post plans cannot be downloaded.')
    product = await published_product(post['product_id'])
    image_data = None
    if post.get('asset_url'):
        if post['asset_url'] not in product['approved_assets']:
            fail(409, 'SOCIAL_ASSET_NO_LONGER_APPROVED', 'The selected image is no longer part of the published product. Update the post before downloading its asset pack.')
        match = re.fullmatch(r'/api/v1/media/([0-9a-fA-F-]{36})', post['asset_url'])
        if match:
            media = await db.media_assets.find_one({'id': match.group(1), 'archived': False}, {'_id': 0, 'storage_path': 1, 'size': 1})
            if not media or not isinstance(media.get('size'), int) or not 0 < media['size'] <= 10 * 1024 * 1024:
                fail(409, 'SOCIAL_ASSET_UNAVAILABLE', 'The selected RTEQ media asset is unavailable or exceeds the download limit.')
            try:
                from storage import get_object
                image_data = await asyncio.to_thread(get_object, media['storage_path'])
            except Exception:
                fail(503, 'SOCIAL_ASSET_STORAGE_UNAVAILABLE', 'The selected image could not be retrieved from RTEQ media storage.')
            if len(image_data) != media['size'] or len(image_data) < 12 or image_data[:4] != b'RIFF' or image_data[8:12] != b'WEBP':
                fail(503, 'SOCIAL_ASSET_INTEGRITY_FAILED', 'The selected image failed its stored-media validation.')
    pack = build_social_asset_pack({**post, **product}, image_data)
    await audit(user, 'sales.social_asset_pack_downloaded', 'sales_social_post', post_id,
                after={'product_id': post['product_id'], 'embedded_image': bool(image_data)})
    return Response(pack, media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="rteq-social-{post_id[:8]}.zip"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    })


# Social account connections use one-time OAuth state and Fernet-encrypted provider
# credentials. Provider secrets are read only from the API environment.
SOCIAL_OAUTH_PROVIDERS = {
    'meta': {
        'name': 'Meta', 'platforms': ['facebook', 'instagram'],
        'app_id_env': 'META_APP_ID', 'app_secret_env': 'META_APP_SECRET',
        'scopes': ['pages_show_list', 'pages_read_engagement', 'pages_manage_posts',
                   'pages_read_user_content', 'pages_manage_engagement',
                   'instagram_basic', 'instagram_content_publish'],
        'approval_note': 'Facebook Pages and linked Instagram Business/Creator accounts. Meta app review and Page/Instagram permissions are required before publishing or moderation can be used.',
    },
    'linkedin': {
        'name': 'LinkedIn', 'platforms': ['linkedin'],
        'app_id_env': 'LINKEDIN_CLIENT_ID', 'app_secret_env': 'LINKEDIN_CLIENT_SECRET',
        'scopes': ['openid', 'profile', 'w_member_social'],
        'approval_note': 'Member profile publishing is available only when the LinkedIn app has the Share on LinkedIn product. Organization publishing, analytics and advertising require additional LinkedIn partner access.',
    },
    'tiktok': {
        'name': 'TikTok', 'platforms': ['tiktok'],
        'app_id_env': 'TIKTOK_CLIENT_KEY', 'app_secret_env': 'TIKTOK_CLIENT_SECRET',
        'scopes': ['user.info.basic', 'video.publish', 'video.upload'],
        'approval_note': 'Direct posting requires TikTok Content Posting API approval and audit. Unaudited apps may be restricted to private visibility.',
    },
}


def _social_redirect_uri(provider):
    return f"{ORIGIN}/api/v1/sales/social/oauth/{provider}/callback"


def _social_provider_config(provider):
    settings = SOCIAL_OAUTH_PROVIDERS.get(provider)
    if not settings:
        fail(404, 'SOCIAL_PROVIDER_UNSUPPORTED', 'This social platform is not supported.')
    client_id = os.environ.get(settings['app_id_env'], '').strip()
    client_secret = os.environ.get(settings['app_secret_env'], '').strip()
    configured = bool(client_id and client_secret)
    graph_version = os.environ.get('META_GRAPH_API_VERSION', 'v24.0').strip() or 'v24.0'
    if provider == 'meta':
        endpoint = f"https://www.facebook.com/{graph_version}/dialog/oauth"
    elif provider == 'linkedin':
        endpoint = 'https://www.linkedin.com/oauth/v2/authorization'
    else:
        endpoint = 'https://www.tiktok.com/v2/auth/authorize/'
    return {
        'provider': provider, 'name': settings['name'], 'platforms': settings['platforms'],
        'scopes': settings['scopes'], 'approval_note': settings['approval_note'],
        'configured': configured, 'redirect_uri': _social_redirect_uri(provider),
        'authorization_endpoint': endpoint, 'client_id': client_id,
        'client_secret': client_secret, 'graph_version': graph_version,
    }


def _social_account_capabilities(platform, scopes):
    granted = set(scopes or [])
    if platform == 'facebook':
        return {'publish': 'pages_manage_posts' in granted,
                'comments': {'pages_read_user_content', 'pages_manage_engagement'} <= granted,
                'insights': 'pages_read_engagement' in granted, 'advertising': False}
    if platform == 'instagram':
        return {'publish': 'instagram_content_publish' in granted,
                'comments': 'instagram_basic' in granted,
                'insights': 'instagram_basic' in granted, 'advertising': False}
    if platform == 'linkedin':
        return {'publish': 'w_member_social' in granted,
                'comments': False, 'insights': False, 'advertising': False}
    if platform == 'tiktok':
        return {'publish': 'video.publish' in granted,
                'comments': False, 'insights': 'user.info.basic' in granted,
                'advertising': False}
    return {'publish': False, 'comments': False, 'insights': False, 'advertising': False}


def _social_account_response(row):
    scopes = row.get('scopes') or []
    expiry = row.get('token_expires_at')
    return {
        'id': row['id'], 'provider': row.get('provider'), 'platform': row.get('platform'),
        'external_id': row.get('external_id'), 'name': row.get('name') or '',
        'avatar_url': row.get('avatar_url') or '', 'scopes': scopes,
        'capabilities': _social_account_capabilities(row.get('platform'), scopes),
        'status': row.get('status', 'connected'),
        'connected_at': row.get('connected_at') or row.get('created_at'),
        'token_expires_at': expiry,
        'token_expired': bool(expiry and expiry <= now()),
        'publish_ready': _facebook_publish_blocker(row) is None,
        'engagement_ready': _facebook_engagement_blocker(row) is None,
    }


def _social_encrypt(value):
    from cryptography.fernet import Fernet
    return Fernet(os.environ['ENCRYPTION_KEY'].encode()).encrypt(value.encode()).decode()


async def _social_http_json(method, url, *, params=None, data=None, headers=None):
    import httpx
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.request(method, url, params=params, data=data, headers=headers)
        if response.status_code < 200 or response.status_code >= 300:
            raise RuntimeError('provider_http_error')
        payload = response.json()
        if not isinstance(payload, dict) or payload.get('error'):
            raise RuntimeError('provider_rejected_request')
        return payload
    except Exception as exc:
        # Never expose provider response bodies, access tokens, authorization
        # codes or client secrets in API errors or logs.
        raise RuntimeError('social_provider_request_failed') from exc


def _social_expiry(seconds):
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return None
    return (datetime.now(timezone.utc) + timedelta(seconds=int(seconds))).isoformat()


async def _save_social_account(provider, platform, external_id, name, token,
                              scopes, *, expires_in=None, refresh_token=None,
                              avatar_url='', page_tasks=None):
    if not external_id or not token:
        raise RuntimeError('social_account_identity_missing')
    existing = await db.sales_social_accounts.find_one(
        {'provider': provider, 'platform': platform, 'external_id': str(external_id)},
        {'_id': 0, 'id': 1},
    )
    values = {
        'provider': provider, 'platform': platform, 'external_id': str(external_id),
        'name': str(name or platform)[:200], 'avatar_url': str(avatar_url or '')[:1200],
        'token_ciphertext': _social_encrypt(token),
        'refresh_token_ciphertext': _social_encrypt(refresh_token) if refresh_token else None,
        'token_expires_at': _social_expiry(expires_in),
        'scopes': sorted(set(scopes or [])), 'status': 'connected',
        'page_tasks': sorted(set(page_tasks or [])),
        'connected_at': now(),
    }
    if existing:
        await db.sales_social_accounts.update_one(
            {'id': existing['id']}, {'$set': {**values, 'updated_at': now()}})
        return existing['id']
    row = document(**values)
    await db.sales_social_accounts.insert_one(row.copy())
    return row['id']


async def _complete_meta_oauth(code, config):
    graph = f"https://graph.facebook.com/{config['graph_version']}"
    short = await _social_http_json('GET', f"{graph}/oauth/access_token", params={
        'client_id': config['client_id'], 'client_secret': config['client_secret'],
        'redirect_uri': config['redirect_uri'], 'code': code,
    })
    short_token = short.get('access_token')
    if not short_token:
        raise RuntimeError('meta_token_missing')
    long_lived = await _social_http_json('GET', f"{graph}/oauth/access_token", params={
        'grant_type': 'fb_exchange_token', 'client_id': config['client_id'],
        'client_secret': config['client_secret'], 'fb_exchange_token': short_token,
    })
    user_token = long_lived.get('access_token') or short_token
    permission_data = await _social_http_json('GET', f"{graph}/me/permissions",
                                               params={'access_token': user_token})
    scopes = [item.get('permission') for item in permission_data.get('data', [])
              if item.get('status') == 'granted' and item.get('permission')]
    page_data = await _social_http_json('GET', f"{graph}/me/accounts", params={
        'fields': 'id,name,access_token,tasks,instagram_business_account{id,username}',
        'limit': 100, 'access_token': user_token,
    })
    saved = 0
    for page in page_data.get('data', []):
        page_token = page.get('access_token')
        if not page.get('id') or not page_token:
            continue
        await _save_social_account('meta', 'facebook', page['id'],
            page.get('name') or 'Facebook Page', page_token, scopes,
            expires_in=long_lived.get('expires_in'), page_tasks=page.get('tasks') or [])
        saved += 1
        instagram = page.get('instagram_business_account') or {}
        if instagram.get('id'):
            await _save_social_account('meta', 'instagram', instagram['id'],
                instagram.get('username') or page.get('name') or 'Instagram Business',
                page_token, scopes, expires_in=long_lived.get('expires_in'))
            saved += 1
    if not saved:
        raise RuntimeError('meta_no_pages')
    return saved


async def _complete_linkedin_oauth(code, config):
    token = await _social_http_json('POST', 'https://www.linkedin.com/oauth/v2/accessToken',
        data={'grant_type': 'authorization_code', 'code': code,
              'client_id': config['client_id'], 'client_secret': config['client_secret'],
              'redirect_uri': config['redirect_uri']},
        headers={'Content-Type': 'application/x-www-form-urlencoded'})
    access_token = token.get('access_token')
    if not access_token:
        raise RuntimeError('linkedin_token_missing')
    profile = await _social_http_json('GET', 'https://api.linkedin.com/v2/userinfo',
        headers={'Authorization': f"Bearer {access_token}"})
    scopes = str(token.get('scope') or '').replace(',', ' ').split()
    await _save_social_account('linkedin', 'linkedin', profile.get('sub'),
        profile.get('name') or 'LinkedIn member', access_token, scopes,
        expires_in=token.get('expires_in'), refresh_token=token.get('refresh_token'),
        avatar_url=profile.get('picture') or '')
    return 1


async def _complete_tiktok_oauth(code, config):
    token = await _social_http_json('POST', 'https://open.tiktokapis.com/v2/oauth/token/',
        data={'client_key': config['client_id'], 'client_secret': config['client_secret'],
              'code': code, 'grant_type': 'authorization_code',
              'redirect_uri': config['redirect_uri']},
        headers={'Content-Type': 'application/x-www-form-urlencoded'})
    access_token = token.get('access_token')
    if not access_token:
        raise RuntimeError('tiktok_token_missing')
    profile = await _social_http_json('GET', 'https://open.tiktokapis.com/v2/user/info/',
        params={'fields': 'open_id,display_name,avatar_url'},
        headers={'Authorization': f"Bearer {access_token}"})
    user = profile.get('data', {}).get('user') or {}
    scopes = str(token.get('scope') or '').replace(',', ' ').split()
    await _save_social_account('tiktok', 'tiktok', user.get('open_id'),
        user.get('display_name') or 'TikTok account', access_token, scopes,
        expires_in=token.get('expires_in'), refresh_token=token.get('refresh_token'),
        avatar_url=user.get('avatar_url') or '')
    return 1


def _social_settings_callback_page(status, provider='', reason='', count=0):
    from fastapi.responses import HTMLResponse
    from urllib.parse import urlencode
    provider = provider if provider in SOCIAL_OAUTH_PROVIDERS else ''
    status = status if status in {'connected', 'error'} else 'error'
    params = {'tab': 'integrations', 'integration': 'social_accounts',
              'social': status, 'provider': provider}
    if reason:
        params['reason'] = reason
    if count:
        params['count'] = str(count)
    fallback_url = f"{ORIGIN}/workspace/settings?{urlencode(params)}"
    message = json.dumps({
        'type': 'rteq-social-oauth', 'status': status, 'provider': provider,
        'reason': reason, 'count': count,
    }, separators=(',', ':')).replace('<', '\\u003c')
    target_origin = json.dumps(ORIGIN)
    fallback = json.dumps(fallback_url)
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>RTEQ social account connection</title><meta name="referrer" content="no-referrer"></head>
<body><p>Returning to RTEQ…</p><script>
const result = {message};
if (window.opener && !window.opener.closed) {{
  window.opener.postMessage(result, {target_origin});
  window.close();
}} else {{
  window.location.replace({fallback});
}}
</script></body></html>"""
    return HTMLResponse(html, headers={
        'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
        'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
    })


@router.get('/accounts', response_model=Result)
async def social_accounts(user=Depends(current_user)):
    await require(user, 'sales.social.manage')
    rows = await db.sales_social_accounts.find(
        {'status': 'connected'}, {'_id': 0}).sort(
            [('provider', 1), ('platform', 1), ('name', 1)]).to_list(200)
    providers = []
    for provider in SOCIAL_OAUTH_PROVIDERS:
        config = _social_provider_config(provider)
        providers.append({key: config[key] for key in
            ('provider', 'name', 'platforms', 'scopes', 'approval_note', 'configured', 'redirect_uri')})
    return {'providers': providers, 'accounts': [_social_account_response(row) for row in rows]}


@router.get('/accounts/summary', response_model=Result)
async def social_accounts_summary(user=Depends(current_user)):
    await require(user, 'sales.social.view')
    rows = await db.sales_social_accounts.find(
        {'status': 'connected'}, {'_id': 0}).sort(
            [('platform', 1), ('name', 1)]).to_list(200)
    accounts = [_social_account_response(row) for row in rows]
    return {'accounts': accounts, 'connected_channels': sorted({row['platform'] for row in accounts})}


@router.post('/oauth/{provider}/start', response_model=Result)
async def start_social_oauth(provider: str, user=Depends(current_user)):
    await require(user, 'sales.social.manage')
    config = _social_provider_config(provider)
    if not config['configured']:
        fail(409, 'SOCIAL_PROVIDER_NOT_CONFIGURED',
             'Add this provider app ID/key and secret to the private API environment before connecting an account.')
    await rate_limit('social-oauth-start:' + user['id'], limit=10, seconds=300)
    state = secrets.token_urlsafe(32)
    await db.sales_social_oauth_states.delete_many({'expires_at': {'$lte': datetime.now(timezone.utc)}})
    await db.sales_social_oauth_states.insert_one(document(
        state_hash=digest(state), provider=provider, user_id=user['id'],
        session_id=user['_session']['id'],
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10)))
    from urllib.parse import urlencode
    params = {'response_type': 'code', 'client_id': config['client_id'],
              'redirect_uri': config['redirect_uri'], 'state': state}
    if provider == 'tiktok':
        params.pop('client_id', None)
        params['client_key'] = config['client_id']
        params['scope'] = ','.join(config['scopes'])
    else:
        params['scope'] = ' '.join(config['scopes'])
    return {'authorization_url': config['authorization_endpoint'] + '?' + urlencode(params),
            'redirect_uri': config['redirect_uri'], 'provider': provider}


@router.get('/oauth/{provider}/callback')
async def complete_social_oauth(provider: str, code: str | None = None,
                                state: str | None = None, error: str | None = None,
                                user=Depends(current_user)):
    if provider not in SOCIAL_OAUTH_PROVIDERS or not state:
        return _social_settings_callback_page('error', provider, 'invalid_state')
    state_row = await db.sales_social_oauth_states.find_one_and_delete({
        'state_hash': digest(state), 'provider': provider, 'user_id': user['id'],
        'session_id': user['_session']['id'], 'expires_at': {'$gt': datetime.now(timezone.utc)},
    }, {'_id': 0})
    if not state_row:
        return _social_settings_callback_page('error', provider, 'invalid_state')
    await require(user, 'sales.social.manage')
    if error or not code:
        return _social_settings_callback_page('error', provider, 'authorization_declined')
    config = _social_provider_config(provider)
    if not config['configured']:
        return _social_settings_callback_page('error', provider, 'provider_not_configured')
    try:
        if provider == 'meta':
            count = await _complete_meta_oauth(code, config)
        elif provider == 'linkedin':
            count = await _complete_linkedin_oauth(code, config)
        else:
            count = await _complete_tiktok_oauth(code, config)
        await audit(user, 'sales.social_accounts_connected', 'social_provider', provider,
                    after={'provider': provider, 'connected_account_count': count})
    except Exception:
        return _social_settings_callback_page('error', provider, 'provider_connection_failed')
    return _social_settings_callback_page('connected', provider, count=count)


@router.delete('/accounts/{account_id}', response_model=Result)
async def disconnect_social_account(account_id: str, user=Depends(current_user)):
    await require(user, 'sales.social.manage')
    row = await db.sales_social_accounts.find_one_and_delete(
        {'id': account_id, 'status': 'connected'}, {'_id': 0, 'provider': 1, 'platform': 1})
    if not row:
        fail(404, 'SOCIAL_ACCOUNT_NOT_FOUND', 'Connected social account not found.')
    await audit(user, 'sales.social_account_disconnected', 'sales_social_account', account_id,
                after={'provider': row.get('provider'), 'platform': row.get('platform')})
    return {'id': account_id, 'status': 'disconnected'}


# Explicit publication approval, on the existing post record. Draft dates never
# become live publications implicitly. The first adapter supports one Facebook
# Page product-link post at a time; media/multi-provider posts remain plans.
FACEBOOK_PUBLISH_SCOPES = {'pages_manage_posts', 'pages_read_engagement', 'pages_show_list'}
PUBLISH_LEASE_SECONDS = 120
PUBLISH_MAX_LATENESS_SECONDS = 900


def _facebook_page_blocker(account):
    if account.get('provider') != 'meta' or account.get('platform') != 'facebook':
        return 'unsupported_platform'
    if not account.get('token_ciphertext') or account.get('status') != 'connected':
        return 'account_disconnected'
    if not re.fullmatch(r'[0-9]{1,40}', str(account.get('external_id') or '')):
        return 'invalid_page'
    expiry = account.get('token_expires_at')
    if expiry:
        try:
            if datetime.fromisoformat(expiry) <= datetime.now(timezone.utc):
                return 'account_expired'
        except (ValueError, TypeError):
            return 'account_expired'
    if not _social_provider_config('meta')['configured']:
        return 'provider_not_configured'
    return None


def _facebook_publish_blocker(account):
    if account.get('provider') != 'meta' or account.get('platform') != 'facebook':
        return 'unsupported_platform'
    if os.environ.get('SOCIAL_FACEBOOK_PUBLISH_ENABLED', '0') != '1':
        return 'publishing_disabled'
    blocker = _facebook_page_blocker(account)
    if blocker:
        return blocker
    if not FACEBOOK_PUBLISH_SCOPES <= set(account.get('scopes') or []):
        return 'permissions_missing'
    if not {'CREATE_CONTENT', 'PROFILE_PLUS_CREATE_CONTENT'} & set(account.get('page_tasks') or []):
        return 'page_task_missing'
    return None


FACEBOOK_ENGAGEMENT_SCOPES = {'pages_read_engagement', 'pages_read_user_content', 'pages_show_list'}


def _facebook_engagement_blocker(account):
    blocker = _facebook_page_blocker(account)
    if blocker:
        return blocker
    if not FACEBOOK_ENGAGEMENT_SCOPES <= set(account.get('scopes') or []):
        return 'permissions_missing'
    if not {'MODERATE', 'PROFILE_PLUS_MODERATE'} & set(account.get('page_tasks') or []):
        return 'page_task_missing'
    return None


class SocialPublishRequest(Input):
    revision: int = Field(ge=1)
    mode: Literal['now', 'scheduled']


def _publication_due(post, mode, moment=None):
    moment = moment or datetime.now(timezone.utc)
    if mode == 'now':
        return moment.isoformat()
    value = post.get('scheduled_at')
    try:
        due = datetime.fromisoformat(value) if value else None
        if due is None or due.tzinfo is None or due <= moment:
            raise ValueError('invalid planned date')
    except (ValueError, TypeError):
        fail(422, 'SOCIAL_SCHEDULE_REQUIRED', 'Set a future planned date before approving scheduled publication.')
    return due.astimezone(timezone.utc).isoformat()


async def _publication_account(post):
    ids = post.get('account_ids') or []
    if len(ids) != 1 or post.get('channels') != ['facebook'] or post.get('asset_url'):
        fail(409, 'SOCIAL_PUBLISH_FORMAT_UNSUPPORTED',
             'Direct publishing currently supports one Facebook Page product-link post without a selected image.')
    row = await db.sales_social_accounts.find_one({'id': ids[0], 'status': 'connected'}, {'_id': 0})
    if not row or _facebook_publish_blocker(row):
        fail(409, 'SOCIAL_PUBLISH_NOT_READY', 'Publishing is not enabled or the selected Facebook Page needs reconnecting or additional permissions.')
    snapshots = post.get('account_snapshots') or []
    if len(snapshots) != 1 or snapshots[0].get('id') != row['id'] or snapshots[0].get('external_id') != row['external_id'] or snapshots[0].get('platform') != 'facebook':
        fail(409, 'SOCIAL_ACCOUNT_CHANGED', 'The selected account changed. Update the plan before publication.')
    return row


@router.post('/posts/{post_id}/publish', response_model=Result)
async def approve_social_publication(post_id: str, body: SocialPublishRequest, user=Depends(current_user)):
    await require(user, 'sales.social.manage')
    if not staff(user):
        fail(403, 'STAFF_REQUIRED', 'Only authorized staff can approve publication.')
    post = await scoped_post(user, post_id)
    if post.get('status') not in ('draft', 'planned') or post.get('revision') != body.revision:
        fail(409, 'SOCIAL_POST_LOCKED', 'This plan is already queued, completed or has changed. Refresh first.')
    due = _publication_due(post, body.mode)
    account = await _publication_account(post)
    product = await published_product(post['product_id'])
    if product['product_slug'] != post['product_slug']:
        fail(409, 'SOCIAL_PRODUCT_CHANGED', 'The product link changed. Update the plan first.')
    values = {'status': 'queued', 'publish_due_at': due, 'publish_requested_by': user['id'],
              'publish_requested_at': now(), 'publish_account_id': account['id'], 'updated_at': now()}
    changed = await db.sales_social_posts.update_one(
        {'id': post_id, 'revision': body.revision, 'status': {'$in': ['draft', 'planned']}},
        {'$set': values, '$inc': {'revision': 1}})
    if not changed.modified_count:
        fail(409, 'VERSION_CONFLICT', 'The plan changed before approval. Refresh first.')
    await audit(user, 'sales.social_publication_queued', 'sales_social_post', post_id,
                after={'account_id': account['id'], 'due_at': due, 'mode': body.mode})
    return response_row({**post, **values, 'revision': body.revision + 1})


def _facebook_post_payload(post):
    links = build_share_links(post)
    if len(links) != 1 or links[0]['channel'] != 'facebook':
        raise ValueError('unsupported_channel')
    hashtags = ' '.join('#' + tag.lstrip('#') for tag in post.get('hashtags', []))
    caption = post['caption'] + ('\n\n' + hashtags if hashtags else '')
    return {'message': caption, 'link': ORIGIN + links[0]['path'], 'published': 'true'}


def _facebook_graph_context(account):
    from cryptography.fernet import Fernet
    token = Fernet(os.environ['ENCRYPTION_KEY'].encode()).decrypt(account['token_ciphertext'].encode()).decode()
    version = _social_provider_config('meta')['graph_version']
    if not re.fullmatch(r'v[0-9]+\.[0-9]+', version):
        raise ValueError('invalid_graph_version')
    return f"https://graph.facebook.com/{version}", {'Authorization': f'Bearer {token}'}


async def _send_facebook_post(account, payload):
    graph, headers = _facebook_graph_context(account)
    # No transparent retries or redirects for a non-idempotent provider write.
    return await _social_http_json('POST',
        f"{graph}/{account['external_id']}/feed", data=payload, headers=headers)


def _provider_count(edge):
    summary = edge.get('summary') if isinstance(edge, dict) else None
    count = summary.get('total_count') if isinstance(summary, dict) else None
    return count if type(count) is int and count >= 0 else None


async def _engagement_target(post):
    # The caller supplies only the internal RTEQ post ID. Never accept a raw
    # Graph object ID, account ID, provider URL or access token from the browser.
    ids = post.get('account_ids') or []
    snapshots = post.get('account_snapshots') or []
    if (post.get('status') != 'published' or post.get('channels') != ['facebook']
            or len(ids) != 1 or len(snapshots) != 1 or post.get('publish_account_id') != ids[0]):
        fail(409, 'SOCIAL_ENGAGEMENT_NOT_PUBLISHED', 'Engagement is available for confirmed Facebook Page publications only.')
    account = await db.sales_social_accounts.find_one({'id': ids[0], 'status': 'connected'}, {'_id': 0})
    if not account or _facebook_engagement_blocker(account):
        fail(409, 'SOCIAL_ENGAGEMENT_NOT_READY', 'Reconnect the Facebook Page with its required reading and moderation permissions.')
    snapshot = snapshots[0]
    page_id = str(account['external_id'])
    external = post.get('provider_post_id')
    if (snapshot.get('id') != account['id'] or snapshot.get('external_id') != account['external_id']
            or snapshot.get('platform') != 'facebook' or snapshot.get('provider') != 'meta'
            or not isinstance(external, str) or not re.fullmatch(re.escape(page_id) + r'_[0-9]{1,80}', external)):
        fail(409, 'SOCIAL_ENGAGEMENT_TARGET_CHANGED', 'The confirmed provider post does not match the connected Page.')
    return account, external


@router.get('/posts/{post_id}/engagement', response_model=Result)
async def social_post_engagement(post_id: str, user=Depends(current_user)):
    """On-demand, read-only view of Page-visible comments and reaction count."""
    await require(user, 'sales.social.manage')
    if not staff(user):
        fail(403, 'STAFF_REQUIRED', 'Only authorized staff can review engagement.')
    post = await scoped_post(user, post_id)
    account, external = await _engagement_target(post)
    await rate_limit('social-engagement:' + user['id'], limit=12, seconds=60)
    try:
        graph, headers = _facebook_graph_context(account)
        raw = await _social_http_json('GET', f'{graph}/{external}/comments',
            params={'fields': 'message,created_time', 'filter': 'toplevel', 'limit': 25,
                    'summary': 'total_count'}, headers=headers)
        rows = raw.get('data')
        if not isinstance(rows, list):
            raise ValueError('invalid_comments_response')
        # Render only the required fields. Do not retain comment text, profile
        # identities, access tokens, raw errors or provider paging URLs in RTEQ.
        comments = []
        for row in rows[:25]:
            if not isinstance(row, dict):
                continue
            message = row.get('message')
            created = row.get('created_time')
            if not isinstance(message, str) or not message.strip():
                continue
            comments.append({'message': message[:4000],
                'created_at': created[:64] if isinstance(created, str) else None})
        count = _provider_count(raw)
        paging = raw.get('paging') or {}
        more = (isinstance(paging, dict) and bool(paging.get('next'))) or len(rows) > 25
    except Exception:
        fail(502, 'SOCIAL_ENGAGEMENT_UNAVAILABLE', 'Facebook comments could not be retrieved. Check the Page connection and permissions.')
    # An unavailable aggregate is unknown, not zero. Do not return reactor IDs.
    reaction_count = None
    try:
        detail = await _social_http_json('GET', f'{graph}/{external}',
            params={'fields': 'id,reactions.limit(0).summary(total_count)'}, headers=headers)
        if detail.get('id') == external:
            reaction_count = _provider_count(detail.get('reactions'))
    except Exception:
        pass
    return {'post_id': post_id, 'provider': 'facebook', 'provider_post_id': external,
            'comments': comments, 'comment_total': count, 'reaction_total': reaction_count,
            'has_more_comments': bool(more or (count is not None and count > len(rows))),
            'checked_at': now(), 'comment_limit': 25}


async def claim_social_publication():
    from pymongo import ReturnDocument
    moment = datetime.now(timezone.utc)
    return await db.sales_social_posts.find_one_and_update(
        {'status': 'queued', 'publish_due_at': {'$lte': moment.isoformat()}},
        {'$set': {'status': 'publishing', 'publish_claim': secrets.token_urlsafe(24),
                  'publish_lease_until': (moment + timedelta(seconds=PUBLISH_LEASE_SECONDS)).isoformat(),
                  'updated_at': moment.isoformat()}, '$inc': {'revision': 1}},
        sort=[('publish_due_at', 1), ('id', 1)], return_document=ReturnDocument.AFTER,
        projection={'_id': 0})


async def _finish_social_publication(post, status, **values):
    changed = await db.sales_social_posts.update_one(
        {'id': post['id'], 'status': 'publishing', 'publish_claim': post['publish_claim']},
        {'$set': {'status': status, 'updated_at': now(), **values},
         '$unset': {'publish_claim': '', 'publish_lease_until': ''}, '$inc': {'revision': 1}})
    if changed.modified_count:
        await audit(None, 'sales.social_publication_' + status, 'sales_social_post', post['id'],
                    after={'requested_by': post.get('publish_requested_by'), 'status': status,
                           'provider_post_id': values.get('provider_post_id'), 'failure_code': values.get('publish_failure_code')})


async def process_social_publication(post):
    # Revalidate authorization and target immediately before any external write.
    # An error in this phase is known not to have published anything.
    try:
        due = datetime.fromisoformat(post['publish_due_at'])
        if (datetime.now(timezone.utc) - due).total_seconds() > PUBLISH_MAX_LATENESS_SECONDS:
            raise ValueError('schedule_missed')
        actor = await db.users.find_one({'id': post['publish_requested_by'], 'status': 'active'}, {'_id': 0})
        if not actor:
            raise ValueError('approver_inactive')
        await attach_role_capability_overrides(actor)
        if not staff(actor) or not {'sales.social.manage', 'sales.social.view'} <= permissions(actor):
            raise ValueError('approver_permission_revoked')
        account = await _publication_account(post)
        product = await published_product(post['product_id'])
        if product['product_slug'] != post['product_slug'] or account['id'] != post['publish_account_id']:
            raise ValueError('publication_target_changed')
        payload = _facebook_post_payload(post)
    except asyncio.CancelledError:
        raise
    except Exception:
        await _finish_social_publication(post, 'publish_failed', publish_failure_code='preflight_failed')
        return
    # Do not begin a remote write if the claim no longer has sufficient time.
    # Expired claims may already have been moved to manual review by a peer.
    if datetime.fromisoformat(post['publish_lease_until']) <= datetime.now(timezone.utc) + timedelta(seconds=35):
        await _finish_social_publication(post, 'publish_failed', publish_failure_code='lease_too_short')
        return
    try:
        result = await asyncio.wait_for(_send_facebook_post(account, payload), timeout=30)
        external_id = result.get('id')
        if not isinstance(external_id, str) or not re.fullmatch(r'[0-9_]{1,120}', external_id):
            raise ValueError('missing_provider_confirmation')
    except asyncio.CancelledError:
        # Lease recovery moves this to manual review; never send it twice.
        raise
    except Exception:
        await _finish_social_publication(post, 'publish_review', publish_failure_code='provider_outcome_unknown')
        return
    await _finish_social_publication(post, 'published', provider_post_id=external_id, published_at=now())


async def recover_expired_social_publications():
    # A worker could have crashed after the remote provider accepted the post.
    # Expired claims are never automatically requeued.
    return await db.sales_social_posts.update_many(
        {'status': 'publishing', 'publish_lease_until': {'$lte': now()}},
        {'$set': {'status': 'publish_review', 'publish_failure_code': 'worker_outcome_unknown', 'updated_at': now()},
         '$unset': {'publish_claim': '', 'publish_lease_until': ''}, '$inc': {'revision': 1}})


async def run_social_publication_worker():
    import logging
    while True:
        try:
            await recover_expired_social_publications()
            post = await claim_social_publication()
            if post:
                await process_social_publication(post)
            else:
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('social_publication_worker_failed error_type=%s', type(exc).__name__)
            await asyncio.sleep(5)
