"""Portal merchandising uses published products and existing first-party account signals."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, HTTPException
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, customer_scope, db, fail, now, permissions, require, staff
from editorial import public_product_entries
from shop_assistance import read_cart, suggestions

router = APIRouter(prefix='/shop/portal')
LIVE = {'publication.channels': 'website', 'publication.slug': {'$type': 'string', '$ne': ''}}
PROJECTION = {'_id': 0, 'id': 1, 'publication': 1}


class Display(Input):
    mode: Literal['automatic', 'manual', 'combined', 'off']
    products: list[str] = Field(max_length=6)
    revision: int = Field(ge=0)


class Preference(Input):
    personalized: bool


def shopper(user):
    if staff(user) or not set(user.get('roles', [])) & {'customer','dealer'}:
        fail(403, 'CUSTOMER_REQUIRED', 'Sign in with a shopping account.')


async def editor(user):
    if not staff(user) or 'marketing.write' in user.get('denials', []):
        fail(403, 'STAFF_ONLY', 'Marketing access is required.')
    if set(user['roles']) & {'super_admin','admin'} and 'marketing.write' not in permissions(user):
        await require(user, 'cms.write')
    else:
        await require(user, 'marketing.write')


async def display():
    row = await db.shop_presentations.find_one({'_id': 'portal-picks'}, {'_id': 0, 'revision': 1, 'mode': 1, 'products': 1})
    return row or {'mode': 'combined', 'products': [], 'revision': 0}


@router.get('/display', response_model=Result)
async def settings(user=Depends(current_user)):
    await editor(user)
    data = await display()
    data['selected'] = await db.products.find({**LIVE, 'id': {'$in': data['products']}},
        {'_id': 0, 'id': 1, 'publication.title': 1}).to_list(6)
    return data


@router.put('/display', response_model=Result)
async def update(body: Display, user=Depends(current_user)):
    await editor(user)
    if body.mode == 'manual' and not body.products:
        fail(422, 'NO_SELECTION', 'Choose at least one product.')
    if body.products:
        valid = await db.products.distinct('id', {**LIVE, 'id': {'$in': body.products}})
        if len(valid) != len(body.products):
            fail(422, 'UNAVAILABLE', 'Choose distinct published website products.')
    changes = {'mode': body.mode, 'products': body.products, 'updated_at': now(), 'updated_by': user['id']}
    try:
        result = await db.shop_presentations.update_one({'_id': 'portal-picks', 'revision': body.revision},
            {'$set': changes, '$inc': {'revision': 1}, '$setOnInsert': {'id': 'portal-picks'}},
            upsert=body.revision == 0)
    except DuplicateKeyError:
        fail(409, 'STALE', 'Reload the latest product choices.')
    if not result.matched_count and not result.upserted_id:
        fail(409, 'STALE', 'Reload the latest product choices.')
    await audit(user, 'shop.portal_display', 'shop_presentation', 'portal-picks', after=body.model_dump())
    return {'revision': body.revision + 1}


@router.put('/preference', response_model=Result)
async def preference(body: Preference, user=Depends(current_user)):
    shopper(user)
    await db.users.update_one({'id': user['id']}, {'$set': {'shop_personalized': body.personalized}})
    return body.model_dump()


async def available():
    return not await db.shop_settings.find_one({'id': 'shop', 'storefront_enabled': False}, {'_id': 1})


@router.get('/catalogue', response_model=Result)
async def catalogue(q: str = '', page: int = Query(0, ge=0, le=10000), user=Depends(current_user)):
    if staff(user):
        await editor(user)
    else:
        shopper(user)
    if not await available():
        return {'products': [], 'more': False}
    query = dict(LIVE)
    if q.strip():
        match = {'$regex': re.escape(q.strip()[:80]), '$options': 'i'}
        query['$or'] = [{'publication.' + field: match} for field in
                        ('title.en','title.el','sku','brand','description.en','description.el','product_type')]
    rows = await db.products.find(query, PROJECTION).sort([('publication.order', 1), ('id', 1)]).skip(
        page * 24).limit(25).to_list(25)
    return {'products': await public_product_entries(rows[:24]), 'more': len(rows) > 24}


async def related(user):
    ids = user.get('customer_ids') or []
    matches = []
    if ids and 'tools.read' not in user.get('denials', []) and not await db.ai_settings.find_one(
            {'id': 'gateway', 'device_recommendations': False}, {'_id': 1}):
        scope = await customer_scope(user, 'tools.read')
        permitted = await db.customers.distinct('id', {'$and': [scope, {'id': {'$in': ids}, 'status': 'active'}]})
        tools = await db.customer_tools.distinct('product_id', {'customer_id': {'$in': permitted},
            'status': 'active', 'product_id': {'$type':'string', '$ne':''}})
        matches = [item['id'] for item in await suggestions(tools[:200])]
    saved = (user.get('favorite_product_ids') or [])[:50]
    try:
        cart = await read_cart(Response(), user)
        basket = [line['product_id'] for line in cart['items']]
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        basket = []
    interests = await db.products.find({**LIVE, 'id': {'$in': saved + basket}},
        {'_id': 0, 'id': 1, 'publication.category_ids': 1}).to_list(80)
    categories = list({c for row in interests for c in row['publication'].get('category_ids', [])})
    similar = []
    if categories:
        similar = await db.products.find({**LIVE, 'publication.category_ids': {'$in': categories},
            'id': {'$nin': saved + basket}}, {'_id': 0, 'id': 1}).sort('id', 1).limit(12).to_list(12)
    return ([(i, 'device') for i in matches if i not in basket] +
            [(r['id'], 'similar') for r in similar] +
            [(i, 'saved') for i in saved if i not in basket])


def rank(mode, picks, automatic):
    if mode == 'off':
        return {}
    if mode == 'automatic':
        picks = []
    if mode == 'manual':
        automatic = []
    ranked = {}
    for i in range(max(len(picks), len(automatic))):
        if i < len(picks):
            ranked.setdefault(picks[i], 'team')
        if i < len(automatic):
            pid, reason = automatic[i]
            ranked.setdefault(pid, reason)
    return ranked


@router.get('/overview', response_model=Result)
async def overview(user=Depends(current_user)):
    shopper(user)
    cfg = await display()
    personalized = user.get('shop_personalized', True)
    result = {'personalized': personalized, 'products': [], 'mode': cfg['mode']}
    if cfg['mode'] == 'off' or not await available():
        return result
    automatic = []
    if cfg['mode'] != 'manual':
        if personalized:
            automatic = await related(user)
        general = await db.products.find(LIVE, {'_id': 0, 'id': 1}).sort(
            [('publication.featured', -1), ('publication.order', 1), ('id', 1)]).limit(16).to_list(16)
        automatic += [(r['id'], 'catalogue') for r in general]
    ranked = rank(cfg['mode'], cfg['products'], automatic)
    rows = await db.products.find({**LIVE, 'id': {'$in': list(ranked)[:40]}}, PROJECTION).to_list(40)
    products = {p['id']: p for p in await public_product_entries(rows)}
    cards = [{**products[i], 'reason': reason} for i, reason in ranked.items() if i in products]
    def unavailable(item):
        return item.get('availability', {}).get('status') == 'out_of_stock'
    if cfg['mode'] != 'manual':
        cards = sorted(cards, key=lambda p: (unavailable(p), p['reason'] == 'catalogue', p.get('purchase_mode') != 'purchase'))
    result['products'] = cards[:6]
    return result
