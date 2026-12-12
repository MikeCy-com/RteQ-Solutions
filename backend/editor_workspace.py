"""Private, expiring recovery copies. These endpoints never write editorial records."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, db, digest, fail, now, permissions, rate_limit, require, staff, uid
from editorial import COLLECTIONS
from operational_alerts import _authorize_read
from audit_index_policy import restricted_database_mode
from feature_storage import ensure_available, inspect_storage
from operations_dashboard_policy import registration_review_query

router = APIRouter()
ENTRIES = ('pages', 'training', 'events', 'categories', 'blog_posts', 'blog_categories')
_index_ready = False


class Recovery(Input):
    base: int = Field(ge=0)
    previous: str | None = Field(default=None, max_length=64)
    data: dict


async def recovery_key(area, target, user):
    if not staff(user) or not target or len(target) > 128:
        fail(403, 'FORBIDDEN', 'Staff editor access required.')
    if area == 'product':
        await require(user, 'shop.products.create' if target == 'new' else 'shop.products.edit')
        if target != 'new':
            await require(user, 'shop.products.view')
    elif area == 'presentation' and target == 'catalogue':
        await require(user, 'shop.presentation.edit')
    elif (area == 'site' and target == 'site') or area in ENTRIES:
        await require(user, 'cms.write')
    else:
        fail(404, 'UNKNOWN_EDITOR', 'Unknown editor.')
    ensure_available('editor_recovery')
    # Never reveal an old copy after a cost or other access permission is removed.
    return digest(json.dumps([user['id'], sorted(permissions(user)), area, target]))


def encode_copy(data):
    # Store an inert JSON string, never a document used as a Mongo filter or update.
    try:
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        size = len(raw.encode())
    except (ValueError, RecursionError, TypeError):
        fail(422, 'BAD_RECOVERY', 'Invalid recovery data.')
    if size > 768 * 1024:
        fail(413, 'RECOVERY_LIMIT', 'This draft is too large for automatic recovery.')
    return raw


@router.get('/editor/recovery/{area}/{target}', response_model=Result)
async def read_copy(area: str, target: str, response: Response, user=Depends(current_user)):
    key = await recovery_key(area, target, user)
    response.headers['Cache-Control'] = 'private, no-store'
    row = await db.editor_recovery.find_one({'_id': key, 'expires_at': {'$gt': datetime.now(timezone.utc)}})
    if not row:
        return {}
    return {'tag': row['tag'], 'base': row['base'], 'saved': row['saved'], 'data': json.loads(row['payload'])}


@router.put('/editor/recovery/{area}/{target}', response_model=Result)
async def write_copy(area: str, target: str, body: Recovery, user=Depends(current_user)):
    global _index_ready
    key = await recovery_key(area, target, user)
    await rate_limit('editor-copy:' + user['id'], 60, 60)
    if target != 'new' and area in (*ENTRIES, 'product'):
        table = db['products' if area == 'product' else COLLECTIONS[area]]
        if not await table.find_one({'id': target}, {'_id': 1}):
            fail(404, 'NOT_FOUND', 'Record no longer available.')
    payload = encode_copy(body.data)
    if not _index_ready:
        # Keep recovery optional for restricted installations. Never store without expiry.
        await db.editor_recovery.create_index('expires_at', expireAfterSeconds=0, name='editor_recovery_expiry')
        _index_ready = True
    stamp = datetime.now(timezone.utc)
    changes = {'payload': payload, 'saved': stamp.isoformat(), 'tag': uid(),
               'expires_at': stamp + timedelta(days=7), 'base': body.base}
    criteria = {'_id': key}
    if body.previous:
        criteria['tag'] = body.previous
    else:
        criteria['expires_at'] = {'$lte': stamp}
    try:
        result = await db.editor_recovery.update_one(criteria, {'$set': changes}, upsert=not body.previous)
        if result.matched_count or result.upserted_id is not None:
            return {'tag': changes['tag'], 'saved': changes['saved']}
    except DuplicateKeyError:
        pass
    fail(409, 'RECOVERY_CHANGED', 'Another editor changed this recovery copy. Reopen to review it.')


@router.delete('/editor/recovery/{area}/{target}', response_model=Result)
async def discard_copy(area: str, target: str, tag: str = Query(min_length=1, max_length=64), user=Depends(current_user)):
    key = await recovery_key(area, target, user)
    result = await db.editor_recovery.delete_one({'_id': key, 'tag': tag})
    if not result.deleted_count:
        fail(409, 'RECOVERY_CHANGED', 'This recovery copy has changed.')
    return {'ok': True}


@router.get('/editor/site-history', response_model=list[Result])
async def site_history(user=Depends(current_user)):
    await require(user, 'cms.write')
    return await db.site_history.find({}, {'_id': 0, 'id': 1, 'created_at': 1, 'snapshot': 1}).sort('created_at', -1).limit(20).to_list(20)


@router.get('/admin/storage-readiness', response_model=Result)
async def storage_readiness(response: Response, user=Depends(current_user)):
    if 'super_admin' not in user.get('roles', []):
        fail(403, 'FORBIDDEN', 'Super Admin access required.')
    await _authorize_read(user)
    await rate_limit('storage-check:' + user['id'], 12, 60)
    response.headers['Cache-Control'] = 'private, no-store'
    restricted = restricted_database_mode()
    try:
        checks = await asyncio.wait_for(inspect_storage(db, restricted), timeout=8)
    except asyncio.TimeoutError:
        fail(503, 'CHECK_TIMEOUT', 'The storage check timed out. Please try again.')
    return {'checks': checks, 'restricted': restricted, 'checked': now()}


@router.get('/admin/editor-overview', response_model=Result)
async def overview(response: Response, user=Depends(current_user)):
    if 'super_admin' not in user.get('roles', []):
        fail(403, 'FORBIDDEN', 'Super Admin access required.')
    await _authorize_read(user)
    response.headers['Cache-Control'] = 'private, no-store'
    allowed = permissions(user)
    counts = {}
    if {'cms.write', 'cms.publish'} <= allowed:
        counts['site'] = db.site_drafts.count_documents({'id': 'site', 'workflow': 'in_review'})
        for kind in ENTRIES:
            counts[kind] = db[COLLECTIONS[kind]].count_documents({'workflow': 'in_review'})
    if {'shop.products.view', 'shop.products.publish'} <= allowed:
        counts['products'] = db.products.count_documents({'status': 'draft'})
    if {'customer.write', 'customer.settings.write', 'customer.read'} <= allowed:
        counts['registrations'] = db.customer_registration_requests.count_documents(registration_review_query())
    # One unavailable queue must never look empty or hide the others.
    values = await asyncio.gather(*counts.values(), return_exceptions=True)
    totals = {key: value if isinstance(value, int) else None for key, value in zip(counts, values)}
    if 'site' in totals:
        items = [totals.pop(kind) for kind in ENTRIES]
        totals['entries'] = None if None in items else sum(items)
    return {'counts': totals, 'checked': now()}
