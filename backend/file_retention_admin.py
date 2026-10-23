"""Manual retention review for private file-service and support attachments."""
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


@router.get('/admin/file-retention/review', response_model=list[Result])
async def pending_file_retention_reviews(limit: int = Query(default=100, ge=1, le=100), user=Depends(current_user)):
    await require(user, 'settings.write')
    rows = []
    projection = {'_id': 0, 'id': 1, 'original_filename': 1, 'content_type': 1, 'size': 1,
                  'status': 1, 'created_at': 1, 'retention_policy': 1, 'order_id': 1,
                  'ticket_id': 1, 'category': 1, 'role': 1}
    for asset_kind, collection_name in _ASSET_COLLECTIONS.items():
        found = await db[collection_name].find(retention_review_query(), projection).sort(
            [('created_at', 1), ('id', 1)]
        ).limit(limit).to_list(limit)
        rows.extend(retention_review_row(row, asset_kind) for row in found)
    rows.sort(key=lambda row: (row.get('created_at') or '', row['id']))
    return rows[:limit]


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
