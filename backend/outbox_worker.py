"""Durable dispatcher for the AI outbox consumer.

Events written inside a MongoDB transaction are processed only after commit. The
atomic lease allows multiple API workers to poll the same collection safely.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

from core import db, now

MAX_ATTEMPTS = 8
LEASE_SECONDS = 60
POLL_SECONDS = 1


def _iso_after(seconds, base=None):
    moment = base or datetime.now(timezone.utc)
    return (moment + timedelta(seconds=seconds)).isoformat()


def retry_delay(attempts):
    return min(5 * (2 ** max(0, attempts - 1)), 3600)


def ai_consumer_due_filter(now_value=None, event_id=None):
    """Build a query for unprocessed or retryable AI consumer work."""
    now_value = now_value or now()
    status_filter = {
        '$or': [
            {'consumers.ai': {'$exists': False}},
            {'consumers.ai.status': {'$in': ['pending', 'pending_retry']}},
            {'consumers.ai.status': 'processing', 'consumers.ai.lease_until': {'$lte': now_value}},
        ]
    }
    due_filter = {
        '$or': [
            {'consumers.ai.retry_at': {'$exists': False}},
            {'consumers.ai.retry_at': {'$lte': now_value}},
        ]
    }
    attempts_filter = {
        '$or': [
            {'consumers.ai.attempts': {'$exists': False}},
            {'consumers.ai.attempts': {'$lt': MAX_ATTEMPTS}},
        ]
    }
    query = {'$and': [status_filter, due_filter, attempts_filter]}
    if event_id:
        query['$and'].append({'id': event_id})
    return query


async def claim_ai_event(event_id=None):
    claimed_at = now()
    return await db.outbox_events.find_one_and_update(
        ai_consumer_due_filter(claimed_at, event_id),
        {
            '$set': {
                'consumers.ai.status': 'processing',
                'consumers.ai.claimed_at': claimed_at,
                'consumers.ai.lease_until': _iso_after(LEASE_SECONDS),
            },
            '$unset': {'consumers.ai.retry_at': ''},
            '$inc': {'consumers.ai.attempts': 1},
        },
        sort=[('created_at', 1), ('id', 1)],
        return_document=ReturnDocument.AFTER,
    )


async def _mark_failure(event_doc, error):
    consumer = (event_doc.get('consumers') or {}).get('ai') or {}
    attempts = int(consumer.get('attempts') or 1)
    failure_code = type(error).__name__[:80]
    values = {'consumers.ai.last_failure_code': failure_code, 'consumers.ai.updated_at': now()}
    unset = {'consumers.ai.lease_until': ''}
    if attempts >= MAX_ATTEMPTS:
        values.update({'consumers.ai.status': 'failed', 'consumers.ai.failed_at': now()})
        unset['consumers.ai.retry_at'] = ''
    else:
        delay = retry_delay(attempts)
        values.update({'consumers.ai.status': 'pending_retry', 'consumers.ai.retry_at': _iso_after(delay)})
    await db.outbox_events.update_one({'id': event_doc['id'], 'consumers.ai.status': 'processing'},
        {'$set': values, '$unset': unset})


async def process_claimed_ai_event(event_doc):
    try:
        from ai_events import consume
        await consume(event_doc)
    except asyncio.CancelledError:
        # Leave the lease in place. Another worker can reclaim it after expiry.
        raise
    except Exception as exc:
        logging.warning('ai_outbox_consumer_failed event_id=%s error_type=%s', event_doc.get('id'), type(exc).__name__)
        try:
            await _mark_failure(event_doc, exc)
        except Exception as mark_error:
            # The lease itself is the recovery mechanism if MongoDB is unavailable.
            logging.warning('ai_outbox_retry_record_failed event_id=%s error_type=%s', event_doc.get('id'), type(mark_error).__name__)


async def process_ai_event_once(event_id):
    event_doc = await claim_ai_event(event_id)
    if event_doc:
        await process_claimed_ai_event(event_doc)
    return bool(event_doc)


async def _dead_letter_exhausted_leases():
    failed_at = now()
    await db.outbox_events.update_many(
        {
            'consumers.ai.status': 'processing',
            'consumers.ai.lease_until': {'$lte': failed_at},
            'consumers.ai.attempts': {'$gte': MAX_ATTEMPTS},
        },
        {
            '$set': {
                'consumers.ai.status': 'failed',
                'consumers.ai.failed_at': failed_at,
                'consumers.ai.last_failure_code': 'LeaseExpired',
            },
            '$unset': {'consumers.ai.lease_until': '', 'consumers.ai.retry_at': ''},
        },
    )



def staff_consumer_due_filter(now_value=None):
    """Only new, explicitly enqueued staff notification events are eligible."""
    moment=now_value or now()
    return {'$and':[
        {'$or':[
            {'consumers.staff.status':{'$in':['pending','pending_retry']}},
            {'consumers.staff.status':'processing','consumers.staff.lease_until':{'$lte':moment}},
        ]},
        {'$or':[{'consumers.staff.retry_at':{'$exists':False}},
                {'consumers.staff.retry_at':{'$lte':moment}}]},
        {'consumers.staff.attempts':{'$lt':MAX_ATTEMPTS}},
    ]}


async def claim_staff_event():
    claimed_at=now()
    return await db.outbox_events.find_one_and_update(staff_consumer_due_filter(claimed_at),
        {'$set':{'consumers.staff.status':'processing','consumers.staff.claimed_at':claimed_at,
                 'consumers.staff.lease_until':_iso_after(LEASE_SECONDS)},
         '$unset':{'consumers.staff.retry_at':''},
         '$inc':{'consumers.staff.attempts':1}},
        sort=[('created_at',1),('id',1)],return_document=ReturnDocument.AFTER)


async def process_claimed_staff_event(event_doc):
    try:
        from notification_center import notify
        await notify(event_doc['kind'],entity_id=event_doc.get('entity_id'),
            customer_id=event_doc.get('customer_id'),source_event_id=event_doc['id'])
        await db.outbox_events.update_one(
            {'id':event_doc['id'],'consumers.staff.status':'processing'},
            {'$set':{'consumers.staff.status':'complete','consumers.staff.completed_at':now()},
             '$unset':{'consumers.staff.lease_until':'','consumers.staff.retry_at':''}})
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logging.warning('staff_notification_consumer_failed event_id=%s error_type=%s',
            event_doc.get('id'),type(exc).__name__)
        attempts=int(((event_doc.get('consumers') or {}).get('staff') or {}).get('attempts') or 1)
        values={'consumers.staff.last_failure_code':type(exc).__name__[:80],
                'consumers.staff.updated_at':now()}
        unset={'consumers.staff.lease_until':''}
        if attempts>=MAX_ATTEMPTS:
            values.update({'consumers.staff.status':'failed','consumers.staff.failed_at':now()})
            unset['consumers.staff.retry_at']=''
        else:
            values.update({'consumers.staff.status':'pending_retry',
                           'consumers.staff.retry_at':_iso_after(retry_delay(attempts))})
        try:
            await db.outbox_events.update_one(
                {'id':event_doc['id'],'consumers.staff.status':'processing'},
                {'$set':values,'$unset':unset})
        except Exception as mark_exc:
            logging.warning('staff_notification_retry_record_failed event_id=%s error_type=%s',
                event_doc.get('id'),type(mark_exc).__name__)


async def _dead_letter_staff_leases():
    moment=now()
    await db.outbox_events.update_many(
        {'consumers.staff.status':'processing','consumers.staff.lease_until':{'$lte':moment},
         'consumers.staff.attempts':{'$gte':MAX_ATTEMPTS}},
        {'$set':{'consumers.staff.status':'failed','consumers.staff.failed_at':moment,
                 'consumers.staff.last_failure_code':'LeaseExpired'},
         '$unset':{'consumers.staff.lease_until':'','consumers.staff.retry_at':''}})


async def run_ai_event_worker():
    while True:
        try:
            await _dead_letter_exhausted_leases()
            await _dead_letter_staff_leases()
            event_doc = await claim_ai_event()
            if event_doc:
                await process_claimed_ai_event(event_doc)
            staff_doc=await claim_staff_event()
            if staff_doc:
                await process_claimed_staff_event(staff_doc)
            if not event_doc and not staff_doc:
                await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('ai_outbox_worker_poll_failed error_type=%s', type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)
