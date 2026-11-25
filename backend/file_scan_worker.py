"""Durable, leased malware scanning for quarantined customer file assets."""
import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import db, document, now
from id_index_migration import ensure_unique_sparse_id_index
from storage import get_object, get_tuning_file_object, scan, scanner_configured

MAX_ATTEMPTS = 8
LEASE_SECONDS = 180
POLL_SECONDS = 1
RECOVERY_SECONDS = 30


def _iso_after(seconds, base=None):
    moment = base or datetime.now(timezone.utc)
    return (moment + timedelta(seconds=seconds)).isoformat()


def retry_delay(attempts):
    return min(30 * (2 ** max(0, attempts - 1)), 3600)


def scan_job_due_filter(now_value=None, job_id=None):
    now_value = now_value or now()
    status_filter = {'$or': [
        {'state': {'$in': ['pending', 'pending_retry']}},
        {'state': 'processing', 'lease_until': {'$lte': now_value}},
    ]}
    due_filter = {'$or': [
        {'retry_at': {'$exists': False}},
        {'retry_at': {'$lte': now_value}},
    ]}
    attempts_filter = {'attempts': {'$lt': MAX_ATTEMPTS}}
    query = {'$and': [status_filter, due_filter, attempts_filter]}
    if job_id:
        query['$and'].append({'id': job_id})
    return query


async def ensure_indexes():
    await ensure_unique_sparse_id_index(db.file_scan_jobs)
    await db.file_scan_jobs.create_index('asset_id', unique=True, name='unique_file_scan_asset')
    await db.file_scan_jobs.create_index([('state', 1), ('retry_at', 1), ('created_at', 1)], name='file_scan_retry_queue')
    await db.file_scan_jobs.create_index([('state', 1), ('lease_until', 1)], name='file_scan_lease_queue')
    await db.file_scan_jobs.create_index([('state', 1), ('failed_at', -1)], name='file_scan_dead_letter_queue')


async def enqueue_asset_scan(asset_id, asset_kind='file_asset'):
    row = document(asset_id=asset_id, asset_kind=asset_kind, state='pending', attempts=0)
    await db.file_scan_jobs.update_one({'asset_id': asset_id}, {'$setOnInsert': row}, upsert=True)


async def _enqueue_orphaned_quarantined_assets():
    for collection_name, asset_kind in (('file_assets', 'file_asset'), ('ticket_attachments', 'ticket_attachment'),
                                         ('customer_documents', 'customer_document')):
        rows = await db[collection_name].aggregate([
            {'$match': {'status': 'quarantined', '$or': [{'is_deleted': False}, {'is_deleted': {'$exists': False}}]}},
            {'$lookup': {'from': 'file_scan_jobs', 'localField': 'id', 'foreignField': 'asset_id', 'as': 'scan_jobs'}},
            {'$match': {'scan_jobs.0': {'$exists': False}}},
            {'$sort': {'created_at': 1, 'id': 1}},
            {'$limit': 100},
            {'$project': {'_id': 0, 'id': 1}},
        ]).to_list(100)
        for row in rows:
            await enqueue_asset_scan(row['id'], asset_kind=asset_kind)


async def claim_scan_job(job_id=None):
    claimed_at = now()
    return await db.file_scan_jobs.find_one_and_update(
        scan_job_due_filter(claimed_at, job_id),
        {'$set': {
            'state': 'processing',
            'claimed_at': claimed_at,
            'lease_until': _iso_after(LEASE_SECONDS),
        }, '$unset': {'retry_at': ''}, '$inc': {'attempts': 1}},
        sort=[('created_at', 1), ('id', 1)],
        return_document=ReturnDocument.AFTER,
    )


async def _mark_failure(job, error):
    attempts = int(job.get('attempts') or 1)
    values = {'last_error_code': type(error).__name__[:80], 'updated_at': now()}
    unset = {'lease_until': ''}
    if attempts >= MAX_ATTEMPTS:
        values.update({'state': 'failed', 'failed_at': now()})
        unset['retry_at'] = ''
    else:
        values.update({'state': 'pending_retry', 'retry_at': _iso_after(retry_delay(attempts))})
    await db.file_scan_jobs.update_one(
        {'id': job['id'], 'state': 'processing'}, {'$set': values, '$unset': unset}
    )


async def _dead_letter_exhausted_leases():
    failed_at = now()
    await db.file_scan_jobs.update_many(
        {'state': 'processing', 'lease_until': {'$lte': failed_at}, 'attempts': {'$gte': MAX_ATTEMPTS}},
        {'$set': {'state': 'failed', 'failed_at': failed_at, 'last_error_code': 'LeaseExpired'},
         '$unset': {'lease_until': '', 'retry_at': ''}},
    )


async def _record_scan_result(job, asset, status):
    audit_id = f"file-scan:{job['id']}"
    audit_row = document(
        id=audit_id,
        actor_user_id=None,
        actor_name='File Scan Worker',
        action='file.scan_result_detected',
        entity_type=job.get('asset_kind', 'file_asset'),
        entity_id=asset['id'],
        after={'scan_status': status, 'size': asset.get('size', 0)},
    )
    try:
        await db.audit_events.insert_one(audit_row)
    except DuplicateKeyError:
        # Duplicate retry is accepted only for the exact prior scan decision.
        # No audit update permission is needed or used.
        existing=await db.audit_events.find_one({'id':audit_id},{'_id':0,'action':1,'entity_type':1,'entity_id':1,'after':1})
        if not existing or any(existing.get(k)!=audit_row.get(k) for k in ('action','entity_type','entity_id','after')):
            raise RuntimeError('Conflicting immutable scan audit result.')


async def process_claimed_scan_job(job):
    asset_id = job.get('asset_id')
    asset_kind = job.get('asset_kind', 'file_asset')
    try:
        from support_attachments import scan_collection_for_kind
        collection = db[scan_collection_for_kind(asset_kind)]
        asset = await collection.find_one(
            {'id': asset_id, 'status': 'quarantined', 'is_deleted': {'$ne': True}},
            {'_id': 0, 'id': 1, 'storage_path': 1, 'sha256': 1, 'size': 1, 'status': 1},
        )
        if not asset:
            await db.file_scan_jobs.update_one(
                {'id': job['id'], 'state': 'processing'},
                {'$set': {'state': 'skipped', 'processed_at': now()}, '$unset': {'lease_until': '', 'retry_at': ''}},
            )
            return
        loader = get_tuning_file_object if asset_kind == 'file_asset' else get_object
        data = await asyncio.to_thread(loader, asset['storage_path'])
        if len(data) != asset.get('size') or hashlib.sha256(data).hexdigest() != asset.get('sha256'):
            raise RuntimeError('Stored file integrity check failed.')
        status = await asyncio.to_thread(scan, data)
        if status not in ('clean', 'rejected'):
            raise RuntimeError('Scanner returned an unsupported result.')
        await _record_scan_result(job, asset, status)
        changed = await collection.update_one(
            {'id': asset_id, 'status': 'quarantined', 'is_deleted': {'$ne': True}},
            {'$set': {'status': status, 'scanned_at': now()}, '$inc': {'record_version': 1}},
        )
        final_state = 'processed' if changed.modified_count == 1 else 'skipped'
        await db.file_scan_jobs.update_one(
            {'id': job['id'], 'state': 'processing'},
            {'$set': {'state': final_state, 'processed_at': now(), 'scan_status': status},
             '$unset': {'lease_until': '', 'retry_at': '', 'last_error_code': ''}},
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logging.warning('file_scan_job_failed job_id=%s asset_id=%s error_type=%s',
                        job.get('id'), asset_id, type(exc).__name__)
        try:
            await _mark_failure(job, exc)
        except Exception as mark_error:
            logging.warning('file_scan_retry_record_failed job_id=%s error_type=%s',
                            job.get('id'), type(mark_error).__name__)


async def run_file_scan_worker():
    next_recovery = 0.0
    while True:
        try:
            if not await asyncio.to_thread(scanner_configured):
                await asyncio.sleep(POLL_SECONDS * 5)
                continue
            loop_time = asyncio.get_running_loop().time()
            if loop_time >= next_recovery:
                await _enqueue_orphaned_quarantined_assets()
                next_recovery = loop_time + RECOVERY_SECONDS
            await _dead_letter_exhausted_leases()
            job = await claim_scan_job()
            if job:
                await process_claimed_scan_job(job)
            else:
                await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('file_scan_worker_poll_failed error_type=%s', type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)
