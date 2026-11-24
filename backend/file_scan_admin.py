"""Restricted review and bounded manual retry for failed file-scan jobs."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from auth import current_user
from core import Input, Result, audit, db, fail, now, require
from storage import scanner_configured
from support_attachments import scan_collection_for_kind

router = APIRouter()
MAX_MANUAL_RETRIES = 3


class RetryFileScan(Input):
    reason: str = Field(min_length=8, max_length=500)


def failed_scan_query():
    return {'state': 'failed'}


def manual_retry_query(job_id):
    return {'$and': [failed_scan_query(), {'id': job_id}, {'$or': [
        {'manual_retry_count': {'$exists': False}},
        {'manual_retry_count': {'$lt': MAX_MANUAL_RETRIES}},
    ]}]}


def failed_scan_summary(row):
    retries = int(row.get('manual_retry_count') or 0)
    return {
        'id': row.get('id', ''),
        'asset_id': row.get('asset_id', ''),
        'asset_kind': row.get('asset_kind', 'file_asset'),
        'failed_at': row.get('failed_at'),
        'attempts': int(row.get('attempts') or 0),
        'last_error_code': str(row.get('last_error_code') or 'UnknownError')[:80],
        'manual_retry_count': retries,
        'manual_retry_limit': MAX_MANUAL_RETRIES,
        'retryable': retries < MAX_MANUAL_RETRIES,
    }


SCAN_STATES=('pending','pending_retry','processing','failed','processed','skipped')

async def scan_queue_summary():
    # Only status counts and bounded aging metadata. Never expose filenames,
    # storage keys, customer information or bytes from queued attachments.
    counts={}
    for state in SCAN_STATES:
        counts[state]=await db.file_scan_jobs.count_documents({'state':state})
    oldest=await db.file_scan_jobs.find(
        {'state':{'$in':['pending','pending_retry','processing']}},
        {'_id':0,'created_at':1},
    ).sort('created_at',1).limit(1).to_list(1)
    expired=await db.file_scan_jobs.count_documents(
        {'state':'processing','lease_until':{'$lte':now()}})
    return {
        'states':counts,
        'backlog':counts['pending']+counts['pending_retry']+counts['processing'],
        'oldest_queued_at':oldest[0].get('created_at') if oldest else None,
        'expired_leases':expired,
    }


@router.get('/admin/file-scan-jobs/summary', response_model=Result)
async def file_scan_queue_status(user=Depends(current_user)):
    await require(user,'settings.write')
    health=await scan_queue_summary()
    health['scanner_ready']=await asyncio.to_thread(scanner_configured)
    return health


@router.get('/admin/file-scan-jobs/dead-letters', response_model=list[Result])
async def list_failed_file_scans(limit: int = Query(default=100, ge=1, le=100), user=Depends(current_user)):
    await require(user, 'settings.write')
    rows = await db.file_scan_jobs.find(
        failed_scan_query(),
        {'_id': 0, 'id': 1, 'asset_id': 1, 'failed_at': 1, 'attempts': 1,
         'last_error_code': 1, 'manual_retry_count': 1, 'asset_kind': 1},
    ).sort('failed_at', -1).limit(limit).to_list(limit)
    return [failed_scan_summary(row) for row in rows]


@router.post('/admin/file-scan-jobs/dead-letters/{job_id}/retry', response_model=Result)
async def retry_failed_file_scan(job_id: str, body: RetryFileScan, user=Depends(current_user)):
    await require(user, 'settings.write')
    current = await db.file_scan_jobs.find_one(
        manual_retry_query(job_id),
        {'_id': 0, 'id': 1, 'asset_id': 1, 'asset_kind': 1, 'attempts': 1, 'manual_retry_count': 1},
    )
    if not current:
        fail(404, 'NOT_FOUND', 'Failed file-scan job not found or manual retry limit reached.')
    try:
        collection=db[scan_collection_for_kind(current.get('asset_kind','file_asset'))]
    except ValueError:
        fail(409,'SCAN_ASSET_INVALID','The failed job refers to an unsupported asset type.')
    asset=await collection.find_one(
        {'id':current['asset_id'],'status':'quarantined','is_deleted':{'$ne':True}},
        {'_id':0,'id':1},
    )
    if not asset:
        fail(409,'SCAN_ASSET_CHANGED','The attachment is no longer awaiting security scanning. Refresh before retrying.')
    if not await asyncio.to_thread(scanner_configured):
        fail(503,'SCANNER_UNAVAILABLE','The malware scanner is unavailable. Restore it before retrying.')
    current_retries = int(current.get('manual_retry_count') or 0)
    requested_at = now()
    result = await db.file_scan_jobs.update_one(
        manual_retry_query(job_id),
        {'$set': {
            'state': 'pending_retry',
            'attempts': 0,
            'retry_at': requested_at,
            'manual_retry_requested_at': requested_at,
            'manual_retry_requested_by': user['id'],
            'manual_retry_reason': body.reason,
        }, '$inc': {'manual_retry_count': 1}, '$unset': {
            'failed_at': '', 'last_error_code': '', 'lease_until': '',
        }},
    )
    if result.modified_count != 1:
        raise HTTPException(409, {'code': 'RETRY_LIMIT_OR_JOB_CHANGED', 'message': 'The scan job changed or its manual retry limit was reached. Refresh the queue.'})
    await audit(user, 'file.scan_manual_retry_requested', 'file_scan_job', job_id,
                before={'status': 'failed', 'attempts': current.get('attempts', 0)},
                after={'status': 'pending_retry', 'manual_retry_count': current_retries + 1,
                       'asset_id': current.get('asset_id'), 'reason': body.reason})
    return {'ok': True, 'status': 'pending_retry'}
