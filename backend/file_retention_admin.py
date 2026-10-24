"""Manual retention review for private file-service and support attachments."""
import base64
import hashlib
import hmac
import json
import os
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field

from auth import current_user
from core import Input, Result, audit, db, fail, now, require

router = APIRouter()
_ASSET_COLLECTIONS = {'file_asset': 'file_assets', 'ticket_attachment': 'ticket_attachments'}


class RetentionReview(Input):
    reason: str = Field(min_length=8, max_length=500)


def retention_review_query():
    return {'is_deleted': {'$ne': True}, '$or': [
        {'retention_review_status': 'pending'},
        {'retention_review_status': {'$exists': False}},
    ]}


def retention_cursor_context(limit, user_id):
    raw = json.dumps(['file_retention_review_v1', limit, user_id], separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def _retention_cursor_key():
    return hmac.new(os.environ['ENCRYPTION_KEY'].encode(), b'rteq-file-retention-cursor-v1', hashlib.sha256).digest()


def encode_retention_cursor(row, context, user_id):
    payload = json.dumps({
        'v': 1, 'user_id': user_id, 'context': context,
        'created_at': row.get('created_at', ''), 'asset_kind': row['asset_kind'], 'id': row['id'],
    }, separators=(',', ':')).encode()
    signature = hmac.new(_retention_cursor_key(), payload, hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload + b'.' + signature).decode().rstrip('=')


def decode_retention_cursor(token, context, user_id):
    try:
        raw = base64.urlsafe_b64decode(token + '=' * (-len(token) % 4))
        payload, signature = raw.rsplit(b'.', 1)
        data = json.loads(payload)
        expected = hmac.new(_retention_cursor_key(), payload, hashlib.sha256).hexdigest().encode()
    except Exception:
        fail(400, 'INVALID_CURSOR', 'This retention cursor is invalid. Restart the list.')
    if (not hmac.compare_digest(signature, expected) or data.get('v') != 1
            or data.get('user_id') != user_id or data.get('context') != context
            or not isinstance(data.get('created_at'), str) or data.get('asset_kind') not in _ASSET_COLLECTIONS
            or not isinstance(data.get('id'), str)):
        fail(400, 'INVALID_CURSOR', 'This retention cursor does not match the current list. Restart the list.')
    return data


def retention_after_query(after, asset_kind):
    date = after['created_at']
    if asset_kind < after['asset_kind']:
        return {'created_at': {'$gt': date}}
    if asset_kind > after['asset_kind']:
        return {'$or': [{'created_at': {'$gt': date}}, {'created_at': date}]}
    return {'$or': [
        {'created_at': {'$gt': date}},
        {'created_at': date, 'id': {'$gt': after['id']}},
    ]}


def retention_review_row(row, asset_kind):
    fields = ('id', 'original_filename', 'content_type', 'size', 'status', 'created_at', 'retention_policy')
    result = {key: row[key] for key in fields if key in row}
    result['asset_kind'] = asset_kind
    if asset_kind == 'file_asset':
        result['order_id'] = row.get('order_id')
        result['category'] = row.get('category')
        result['role'] = row.get('role')
    else:
        result['ticket_id'] = row.get('ticket_id')
        result['category'] = 'support_attachment'
    return result


async def _retention_rows(limit, after=None):
    rows = []
    projection = {'_id': 0, 'id': 1, 'original_filename': 1, 'content_type': 1, 'size': 1,
                  'status': 1, 'created_at': 1, 'retention_policy': 1, 'order_id': 1,
                  'ticket_id': 1, 'category': 1, 'role': 1}
    for asset_kind, collection_name in _ASSET_COLLECTIONS.items():
        parts = [retention_review_query()]
        if after:
            parts.append(retention_after_query(after, asset_kind))
        found = await db[collection_name].find({'$and': parts}, projection).sort(
            [('created_at', 1), ('id', 1)]
        ).limit(limit + 1).to_list(limit + 1)
        rows.extend(retention_review_row(row, asset_kind) for row in found)
    rows.sort(key=lambda row: (row.get('created_at') or '', row['asset_kind'], row['id']))
    return rows


@router.get('/admin/file-retention/review/page', response_model=Result)
async def pending_file_retention_review_page(
    limit: int = Query(default=100, ge=1, le=250),
    cursor: str | None = Query(None, max_length=1200),
    user=Depends(current_user),
):
    await require(user, 'settings.write')
    context = retention_cursor_context(limit, user['id'])
    after = decode_retention_cursor(cursor, context, user['id']) if cursor else None
    rows = await _retention_rows(limit, after)
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_retention_cursor(items[-1], context, user['id']) if has_more and items else None
    return {'items': items, 'next_cursor': next_cursor}


@router.get('/admin/file-retention/review', response_model=list[Result])
async def pending_file_retention_reviews(limit: int = Query(default=100, ge=1, le=100), user=Depends(current_user)):
    await require(user, 'settings.write')
    return (await _retention_rows(limit))[:limit]


@router.post('/admin/file-retention/{asset_kind}/{asset_id}/review', response_model=Result)
async def mark_file_retained_after_review(asset_kind: Literal['file_asset', 'ticket_attachment'], asset_id: str,
                                          body: RetentionReview, user=Depends(current_user)):
    await require(user, 'settings.write')
    collection = db[_ASSET_COLLECTIONS[asset_kind]]
    pending = retention_review_query()
    target = {'$and': [{'id': asset_id}, pending]}
    row = await collection.find_one(target, {'_id': 0, 'id': 1, 'order_id': 1, 'ticket_id': 1,
                                             'retention_policy': 1, 'record_version': 1})
    if not row:
        fail(404, 'NOT_FOUND', 'Pending retention review not found.')
    reviewed_at = now()
    result = await collection.update_one(target, {'$set': {
        'retention_policy': 'retain_until_manual_review',
        'retention_review_status': 'reviewed_retained',
        'retention_review_decision': 'retain',
        'retention_reviewed_at': reviewed_at,
        'retention_reviewed_by': user['id'],
        'retention_review_reason': body.reason,
        'updated_at': reviewed_at,
    }, '$inc': {'record_version': 1}})
    if result.modified_count != 1:
        fail(409, 'RECORD_CHANGED', 'This retention record changed. Refresh the queue and try again.')
    await audit(user, 'file.retention_reviewed', asset_kind, asset_id,
                before={'status': 'pending'}, after={'status': 'reviewed_retained', 'decision': 'retain',
                                                      'reason': body.reason})
    return {'ok': True, 'id': asset_id, 'retention_review_status': 'reviewed_retained',
            'retention_review_decision': 'retain'}
