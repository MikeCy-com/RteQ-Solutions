"""Sales-managed product social post drafts and internal publishing plans."""
import re
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator

from auth import current_user
from core import db, Input, Result, document, now, fail, require, audit, permissions

router = APIRouter(prefix='/sales/social')
MANAGER_ROLES = {'super_admin', 'admin', 'sales_manager', 'marketing'}
SALES_ROLES = {'super_admin', 'admin', 'sales_manager', 'sales_rep', 'marketing'}


class SocialPostInput(Input):
    product_id: str = Field(min_length=1, max_length=100)
    channels: list[Literal['facebook', 'instagram', 'linkedin', 'whatsapp', 'email', 'tiktok']] = Field(min_length=1, max_length=6)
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
    return bool(set(user.get('roles', [])) & MANAGER_ROLES or 'sales.social.manage' in permissions(user))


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
    return {
        **product,
        'channels': body.channels,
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
    return {**row, 'share_links': build_share_links(row)}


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
    if old['status'] == 'cancelled':
        fail(409, 'SOCIAL_POST_CANCELLED', 'Cancelled plans cannot be edited.')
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
    if old['status'] == 'cancelled':
        fail(409, 'SOCIAL_POST_CANCELLED', 'This plan is already cancelled.')
    if body.revision != old.get('revision', 1):
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    updated_at = now()
    result = await db.sales_social_posts.update_one(
        {'id': post_id, 'revision': body.revision, 'status': {'$ne': 'cancelled'}},
        {'$set': {'status': 'cancelled', 'cancellation_reason': body.reason, 'cancelled_at': updated_at, 'updated_by': user['id'], 'updated_at': updated_at}, '$inc': {'revision': 1}},
    )
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'This social post plan changed. Reload before saving.')
    row = {**old, 'status': 'cancelled', 'cancellation_reason': body.reason, 'cancelled_at': updated_at, 'updated_by': user['id'], 'updated_at': updated_at, 'revision': body.revision + 1}
    await audit(user, 'sales.social_post_cancelled', 'sales_social_post', post_id, before={'status': old['status']}, after={'status': 'cancelled', 'reason': body.reason, 'revision': row['revision']})
    return response_row(row)
