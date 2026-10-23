"""Restricted review and manual retry controls for exhausted AI outbox work."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from auth import current_user
from core import Input, Result, audit, db, fail, now, require

router = APIRouter()


class RetryAIEvent(Input):
    reason: str = Field(min_length=8, max_length=500)


def dead_letter_query():
    return {'consumers.ai.status': 'failed'}


def dead_letter_summary(row):
    """Return operational metadata only; never expose the event payload."""
    consumer = (row.get('consumers') or {}).get('ai') or {}
    return {
        'id': row.get('id', ''),
        'kind': str(row.get('kind') or 'unknown')[:100],
        'created_at': row.get('created_at'),
        'failed_at': consumer.get('failed_at'),
        'attempts': int(consumer.get('attempts') or 0),
        'last_failure_code': str(consumer.get('last_failure_code') or 'UnknownError')[:80],
    }


@router.get('/admin/ai-outbox/dead-letters', response_model=list[Result])
async def list_ai_dead_letters(limit: int = Query(default=100, ge=1, le=100), user=Depends(current_user)):
    await require(user, 'settings.write')
    rows = await db.outbox_events.find(
        dead_letter_query(),
        {'_id': 0, 'id': 1, 'kind': 1, 'created_at': 1,
         'consumers.ai.failed_at': 1, 'consumers.ai.attempts': 1,
         'consumers.ai.last_failure_code': 1},
    ).sort('consumers.ai.failed_at', -1).limit(limit).to_list(limit)
    return [dead_letter_summary(row) for row in rows]


@router.post('/admin/ai-outbox/dead-letters/{event_id}/retry', response_model=Result)
async def retry_ai_dead_letter(event_id: str, body: RetryAIEvent, user=Depends(current_user)):
    await require(user, 'settings.write')
    current = await db.outbox_events.find_one(
        {'$and': [dead_letter_query(), {'id': event_id}]},
        {'_id': 0, 'id': 1, 'kind': 1, 'consumers.ai.attempts': 1},
    )
    if not current:
        fail(404, 'NOT_FOUND', 'Failed AI event not found.')
    requested_at = now()
    result = await db.outbox_events.update_one(
        {'$and': [dead_letter_query(), {'id': event_id}]},
        {'$set': {
            'consumers.ai.status': 'pending_retry',
            'consumers.ai.attempts': 0,
            'consumers.ai.retry_at': requested_at,
            'consumers.ai.manual_retry_requested_at': requested_at,
            'consumers.ai.manual_retry_requested_by': user['id'],
            'consumers.ai.manual_retry_reason': body.reason,
        }, '$unset': {
            'consumers.ai.failed_at': '',
            'consumers.ai.last_failure_code': '',
            'consumers.ai.lease_until': '',
        }},
    )
    if result.modified_count != 1:
        raise HTTPException(409, {'code': 'EVENT_CHANGED', 'message': 'The event changed. Refresh the queue and try again.'})
    await audit(user, 'outbox.ai.manual_retry_requested', 'outbox_event', event_id,
                before={'status': 'failed', 'attempts': current.get('consumers', {}).get('ai', {}).get('attempts', 0)},
                after={'status': 'pending_retry', 'reason': body.reason})
    return {'ok': True, 'status': 'pending_retry'}
