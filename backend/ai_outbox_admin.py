"""Restricted review and manual retry controls for exhausted AI outbox work."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from auth import current_user
from core import Input, Result, audit, db, fail, now, require

router = APIRouter()
MAX_MANUAL_RETRIES = 3


class RetryAIEvent(Input):
    reason: str = Field(min_length=8, max_length=500)


def dead_letter_query():
    return {'consumers.ai.status': 'failed'}


def manual_retry_query(event_id):
    return {'$and': [dead_letter_query(), {'id': event_id}, {'$or': [
        {'consumers.ai.manual_retry_count': {'$exists': False}},
        {'consumers.ai.manual_retry_count': {'$lt': MAX_MANUAL_RETRIES}},
    ]}]}


def dead_letter_summary(row):
    """Return operational metadata only; never expose the event payload."""
    consumer = (row.get('consumers') or {}).get('ai') or {}
    manual_retries = int(consumer.get('manual_retry_count') or 0)
    return {
        'id': row.get('id', ''),
        'kind': str(row.get('kind') or 'unknown')[:100],
        'created_at': row.get('created_at'),
        'failed_at': consumer.get('failed_at'),
        'attempts': int(consumer.get('attempts') or 0),
        'last_failure_code': str(consumer.get('last_failure_code') or 'UnknownError')[:80],
        'manual_retry_count': manual_retries,
        'manual_retry_limit': MAX_MANUAL_RETRIES,
        'retryable': manual_retries < MAX_MANUAL_RETRIES,
    }


@router.get('/admin/ai-outbox/dead-letters', response_model=list[Result])
async def list_ai_dead_letters(limit: int = Query(default=100, ge=1, le=100), user=Depends(current_user)):
    await require(user, 'settings.write')
    rows = await db.outbox_events.find(
        dead_letter_query(),
        {'_id': 0, 'id': 1, 'kind': 1, 'created_at': 1,
         'consumers.ai.failed_at': 1, 'consumers.ai.attempts': 1,
         'consumers.ai.last_failure_code': 1, 'consumers.ai.manual_retry_count': 1},
    ).sort('consumers.ai.failed_at', -1).limit(limit).to_list(limit)
    return [dead_letter_summary(row) for row in rows]


@router.post('/admin/ai-outbox/dead-letters/{event_id}/retry', response_model=Result)
async def retry_ai_dead_letter(event_id: str, body: RetryAIEvent, user=Depends(current_user)):
    await require(user, 'settings.write')
    current = await db.outbox_events.find_one(
        manual_retry_query(event_id),
        {'_id': 0, 'id': 1, 'kind': 1, 'consumers.ai.attempts': 1,
         'consumers.ai.manual_retry_count': 1},
    )
    if not current:
        fail(404, 'NOT_FOUND', 'Failed AI event not found or manual retry limit reached.')
    current_ai = current.get('consumers', {}).get('ai', {})
    requested_at = now()
    result = await db.outbox_events.update_one(
        manual_retry_query(event_id),
        {'$set': {
            'consumers.ai.status': 'pending_retry',
            'consumers.ai.attempts': 0,
            'consumers.ai.retry_at': requested_at,
            'consumers.ai.manual_retry_requested_at': requested_at,
            'consumers.ai.manual_retry_requested_by': user['id'],
            'consumers.ai.manual_retry_reason': body.reason,
        }, '$inc': {'consumers.ai.manual_retry_count': 1}, '$unset': {
            'consumers.ai.failed_at': '',
            'consumers.ai.last_failure_code': '',
            'consumers.ai.lease_until': '',
        }},
    )
    if result.modified_count != 1:
        raise HTTPException(409, {'code': 'RETRY_LIMIT_OR_EVENT_CHANGED', 'message': 'The event changed or its manual retry limit was reached. Refresh the queue.'})
    await audit(user, 'outbox.ai.manual_retry_requested', 'outbox_event', event_id,
                before={'status': 'failed', 'attempts': current_ai.get('attempts', 0)},
                after={'status': 'pending_retry', 'manual_retry_count': current_ai.get('manual_retry_count', 0) + 1,
                       'reason': body.reason})
    return {'ok': True, 'status': 'pending_retry'}
