"""Fail-closed WinOLS OLS530 bridge: review-only project discovery.

There is NO undocumented WinOLS HTTP API here. A licensed Windows OLS530
agent can pull tickets and return *untrusted match suggestions*. Uploading an
output or releasing it to a customer is deliberately NOT implemented here:
the existing scanned-asset, technician, independent-MFA-QA, and wallet workflow
remains the only route to customer delivery.
"""
import asyncio
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import requests
from fastapi import APIRouter, Depends, Header, Response
from pydantic import Field, model_validator
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import Input, Result, audit, db, document, fail, now, require, scoped_rows, permissions, staff

router = APIRouter()
MAX_ATTEMPTS = 3
LEASE_SECONDS = 600
ORDER_SEARCHABLE = frozenset((
    'submitted', 'working', 'revision_requested', 'partially_fulfilled',
))
HEX_SHA = re.compile(r'^[a-f0-9]{64}$')
SAFE_SOURCE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,119}$')


def agent_is_configured():
    secret = os.environ.get('RTEQ_WINOLS_AGENT_TOKEN', '')
    enabled = os.environ.get('RTEQ_WINOLS_BRIDGE_ENABLED', 'false').lower() == 'true'
    return bool(enabled and len(secret) >= 32)


def require_winols_agent(key: str | None = Header(default=None, alias='X-RTEQ-WINOLS-Key')):
    if not agent_is_configured():
        fail(503, 'WINOLS_DISABLED', 'WinOLS bridge is disabled or not configured.')
    if not key or not hmac.compare_digest(
        key.encode(), os.environ['RTEQ_WINOLS_AGENT_TOKEN'].encode()
    ):
        fail(401, 'WINOLS_AGENT_UNAUTHORIZED', 'Invalid agent credentials.')
    return True


def request_key(order_id: str, item_id: str, asset_id: str, sha256: str) -> str:
    return hashlib.sha256(
        ('winols-search:v1:' + ':'.join((order_id, item_id, asset_id, sha256))).encode()
    ).hexdigest()


def matches_original_asset(asset, order):
    """A clean, non-deleted original on this order; never expose private paths."""
    return bool(
        asset and order and asset.get('order_id') == order.get('id')
        and asset.get('customer_id') == order.get('customer_id')
        and asset.get('role') == 'input'
        and asset.get('category', 'original') == 'original'
        and asset.get('status') == 'clean'
        and asset.get('is_deleted') is not True
        and isinstance(asset.get('sha256'), str)
        and HEX_SHA.fullmatch(asset['sha256'])
        and isinstance(asset.get('size'), int)
        and 0 < asset['size'] <= 20 * 1024 * 1024
    )


def search_hints(order, item):
    """No customer names, number plates, emails, wallet or secret storage URLs."""
    intake = (order.get('technical_intake') or {}).get('customer_report') or {}
    vehicle = intake.get('vehicle') or {}
    read_method = (order.get('technical_intake') or {}).get('read_method') or {}
    return {
        # Use structured ECU identifiers; freeform vehicle/ECU notes can contain PII.
        'hardware_number': str(vehicle.get('hardware_number') or '')[:160],
        'software_number': str(vehicle.get('software_number') or '')[:160],
        'ecu_type': str(vehicle.get('ecu_type') or '')[:120],
        'read_method': str(read_method.get('code') or '')[:48],
        'service_id': item['service_id'],
    }


def public_job(row):
    return {key: row.get(key) for key in (
        'id', 'order_id', 'item_id', 'status', 'attempts', 'created_at',
        'updated_at', 'completed_at', 'candidates', 'message', 'original_sha256',
        'action_required', 'action_status', 'action_updated_at',
        'match_verified', 'verified_candidate_ref', 'verified_at',
    )}


def _lease_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def leased_job(job_id, lease):
    if not lease or len(lease) < 24:
        fail(403, 'WINOLS_LEASE_REQUIRED', 'A valid active lease is required.')
    row = await db.winols_search_jobs.find_one({
        'id': job_id, 'status': 'leased',
        'lease_digest': _lease_digest(lease),
        'lease_expires_at': {'$gt': now()},
    }, {'_id': 0})
    if not row:
        fail(409, 'WINOLS_LEASE_EXPIRED', 'This job lease expired or was replaced.')
    return row


class WinolsCandidate(Input):
    source_ref: str = Field(min_length=1, max_length=120)
    similarity_percent: float = Field(ge=0, le=100)
    original_sha256: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    hardware_number: str = Field(default='', max_length=160)
    software_number: str = Field(default='', max_length=160)
    checksum_verified: bool = False
    rights_verified: bool = False

    # This is an opaque local WinOLS project reference, never a path or URL.
    # The server cannot treat a remote agent's confidence or claims as proof.
    @model_validator(mode='after')
    def validate_reference(self):
        if not SAFE_SOURCE.fullmatch(self.source_ref):
            raise ValueError('Use an opaque project reference, not a path or URL.')
        return self


class WinolsMatchResult(Input):
    status: Literal['candidates', 'no_match', 'failed']
    candidates: list[WinolsCandidate] = Field(default_factory=list, max_length=15)
    message: str = Field(default='', max_length=250)

    @model_validator(mode='after')
    def validate_candidates(self):
        if self.status == 'candidates' and not self.candidates:
            raise ValueError('Candidate results must include at least one match.')
        if self.status != 'candidates' and self.candidates:
            raise ValueError('Only candidate results may include matches.')
        refs = [c.source_ref.casefold() for c in self.candidates]
        if len(refs) != len(set(refs)):
            raise ValueError('Duplicate project references are not permitted.')
        return self


@router.get('/winols/status', response_model=Result)
async def winols_status(user=Depends(current_user)):
    await require(user, 'tuning.orders.read')
    configured = agent_is_configured()
    latest = await db.winols_agent_status.find_one({'id': 'primary'}, {'_id': 0, 'last_seen': 1}) if configured else None
    online = False
    if latest and isinstance(latest.get('last_seen'), str):
        try:
            delta = datetime.now(timezone.utc) - datetime.fromisoformat(latest['last_seen'])
            online = 0 <= delta.total_seconds() <= 120
        except ValueError:
            online = False
    return {
        'enabled': configured, 'agent_polling': online,
        'provider': 'EVC WinOLS OLS530 Lua (licensed Windows agent)',
        'mode': 'candidate_review_only',
        'automatic_delivery_enabled': False,
        'instructions': 'Agent polling does not prove WinOLS or a licensed project is ready.',
    }


@router.get('/winols/jobs', response_model=list[Result])
async def recent_winols_jobs(user=Depends(current_user)):
    await require(user, 'tuning.orders.manage')
    # A tuning manager may be limited to specific customers. Never return
    # another customer account's WinOLS candidates from a global listing.
    scoped_orders = await scoped_rows(user, 'file_orders', 'file.read', limit=200)
    permitted_ids = [order['id'] for order in scoped_orders if order.get('id')]
    if not permitted_ids:
        return []
    rows = await db.winols_search_jobs.find(
        {'order_id': {'$in': permitted_ids}}, {'_id': 0}
    ).sort([('created_at', -1), ('id', -1)]).limit(100).to_list(100)
    return [public_job(row) for row in rows]


@router.post('/winols/orders/{order_id}/items/{item_id}/search', response_model=Result)
async def queue_winols_search(order_id: str, item_id: str, user=Depends(current_user)):
    await require(user, 'tuning.orders.manage')
    if not agent_is_configured():
        fail(503, 'WINOLS_DISABLED', 'Configure the licensed WinOLS agent before queuing a search.')
    rows = await scoped_rows(user, 'file_orders', 'file.read', {'id': order_id}, 1)
    if not rows:
        fail(404, 'NOT_FOUND', 'Order not found.')
    order = rows[0]
    if order.get('status') not in ORDER_SEARCHABLE:
        fail(409, 'ORDER_NOT_SEARCHABLE', 'Only active submitted orders can be searched.')
    item = next((i for i in order.get('items', []) if i.get('id') == item_id), None)
    if not item:
        fail(404, 'NOT_FOUND', 'Order item not found.')
    if item.get('state') not in ('draft', 'working', 'revision_requested'):
        fail(409, 'ITEM_NOT_SEARCHABLE', 'This item is not eligible for a new search.')
    if (item.get('fitment') or {}).get('state') != 'confirmed':
        fail(409, 'FITMENT_REVIEW_REQUIRED', 'Verified service fitment is required.')
    assets = await db.file_assets.find({
        'order_id': order_id, 'customer_id': order['customer_id'],
        'role': 'input', 'status': 'clean', 'is_deleted': {'$ne': True},
    }, {'_id': 0}).sort([('created_at', -1), ('id', -1)]).limit(100).to_list(100)
    asset = next((a for a in assets if matches_original_asset(a, order)), None)
    if not asset:
        fail(409, 'CLEAN_ORIGINAL_REQUIRED', 'Upload and scan an original file first.')
    key = request_key(order_id, item_id, asset['id'], asset['sha256'])
    existing = await db.winols_search_jobs.find_one({'request_key': key}, {'_id': 0})
    if existing:
        return {'job': public_job(existing), 'already_queued': True}
    record = document(request_key=key, order_id=order_id,
        item_id=item_id, original_asset_id=asset['id'],
        original_sha256=asset['sha256'], original_size=asset['size'],
        hints=search_hints(order, item),
        status='queued', attempts=0, alert_generation=0, candidates=[], message='',
        created_by=user['id'], automatic_delivery=False)
    try:
        await db.winols_search_jobs.insert_one(record.copy())
    except DuplicateKeyError:
        existing = await db.winols_search_jobs.find_one({'request_key': key}, {'_id': 0})
        if not existing:
            fail(409, 'JOB_CONFLICT', 'The search was updated concurrently. Refresh.')
        return {'job': public_job(existing), 'already_queued': True}
    await audit(user, 'winols.search_queued', 'file_order', order_id,
        after={'item_id': item_id, 'job_id': record['id']})
    return {'job': public_job(record), 'already_queued': False}


@router.get('/winols/orders/{order_id}/matches', response_model=list[Result])
async def list_winols_matches(order_id: str, user=Depends(current_user)):
    await require(user, 'tuning.orders.read')
    found = await scoped_rows(user, 'file_orders', 'file.read', {'id': order_id}, 1)
    if not found:
        fail(404, 'NOT_FOUND', 'Order not found.')
    rows = await db.winols_search_jobs.find(
        {'order_id': order_id}, {'_id': 0}
    ).sort('created_at', -1).limit(50).to_list(50)
    return [public_job(row) for row in rows]


def can_act_on_winols_alert(user,order):
    grants=permissions(user)
    return 'tuning.orders.manage' in grants or (
        'tuning.files.work' in grants and order.get('assigned_user_id')==user.get('id'))


async def publish_winols_staff_alert(job, order):
    """Use the existing durable staff bell with idempotent source IDs.

    The recipient policy is internal. The customer receives no provider
    information or no-match notice; their normal RTEQ workflow continues.
    """
    from notification_center import notify
    await notify(
        kind='file_order.match_action_required',
        entity_id=order['id'],
        assigned_user_id=order.get('assigned_user_id'),
        customer_id=order.get('customer_id'),
        recipient_roles=('tuning_manager', 'admin'),
        summary='File matching requires manual technician review',
        source_event_id='winols-search-alert:' + job['id'] + ':' + str(job.get('alert_generation',0)),
    )
    await db.winols_search_jobs.update_one(
        {'id':job['id'], 'status':{'$in':['no_match','failed']},
         '$or':([
             {'alert_generation':0},
             {'alert_generation':{'$exists':False}},
         ] if not job.get('alert_generation') else [
             {'alert_generation':job['alert_generation']},
         ])},
        {'$set':{'staff_alert_emitted':True,'staff_alert_emitted_at':now()}})


def staff_alert_view(job,order):
    return {
        'id':job['id'],'order_id':job['order_id'],'item_id':job['item_id'],
        'order_no':order.get('order_no') or job['order_id'],
        'customer_id':order.get('customer_id'),
        'status':job.get('status'),'action_status':job.get('action_status','open'),
        'created_at':job.get('created_at'),'completed_at':job.get('completed_at'),
        'assigned_user_id':order.get('assigned_user_id'),
        # No external-provider details should be included in customer endpoints.
        'action_title':'No matching project found' if job.get('status')=='no_match'
            else 'Automated search failed',
        'next_action':'Review the original file and process manually or select a verified alternative.',
    }


@router.get('/winols/alerts',response_model=list[Result])
async def winols_action_alerts(user=Depends(current_user)):
    if not staff(user):
        fail(403,'STAFF_ONLY','File matching alerts are internal.')
    await require(user,'tuning.orders.read')
    jobs=await db.winols_search_jobs.find({
        'status':{'$in':['no_match','failed']},
        'action_status':{'$ne':'resolved'},
    },{'_id':0}).sort([('completed_at',-1),('id',-1)]).limit(150).to_list(150)
    if not jobs:return []
    # Scope the found jobs in ONE order query, rather than limiting the
    # account's last 350 orders (which could hide an older unresolved alert).
    ids=list({job['order_id'] for job in jobs})
    orders=await scoped_rows(user,'file_orders','file.read',
        {'id':{'$in':ids}},len(ids))
    allowed={order['id']:order for order in orders
             if can_act_on_winols_alert(user,order)}
    # Recover a notification if an agent committed the result while the
    # bell service was unavailable. Unique source IDs prevent duplicates.
    for job in [item for item in jobs
                if item['order_id'] in allowed and not item.get('staff_alert_emitted')][:5]:
        try:
            await publish_winols_staff_alert(job,allowed[job['order_id']])
        except Exception:
            # The persisted action remains visible even if bell delivery
            # needs another poll. Never turn an admin's alert view into 500.
            pass
    return [staff_alert_view(job,allowed[job['order_id']]) for job in jobs
            if job['order_id'] in allowed][:100]


class WinolsAlertAction(Input):
    action:Literal['acknowledge','resolve']
    reason:str=Field(min_length=10,max_length=1000)


@router.post('/winols/alerts/{job_id}/action',response_model=Result)
async def winols_alert_action(job_id:str,body:WinolsAlertAction,
    user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Only staff may handle matching alerts.')
    await require(user,'tuning.orders.read')
    job=await db.winols_search_jobs.find_one({'id':job_id,
        'status':{'$in':['no_match','failed']}},{'_id':0})
    if not job:fail(404,'NOT_FOUND','Matching alert not found.')
    scoped=await scoped_rows(user,'file_orders','file.read',
                             {'id':job['order_id']},1)
    if not scoped or not can_act_on_winols_alert(user,scoped[0]):
        fail(404,'NOT_FOUND','Matching alert not found.')
    if job.get('action_status')=='resolved':
        fail(409,'ALREADY_RESOLVED','This alert has already been resolved.')
    state='in_progress' if body.action=='acknowledge' else 'resolved'
    # A resolved alert means staff addressed the manual work; it does not
    # approve or deliver a calibration file.
    result=await db.winols_search_jobs.update_one({
        'id':job_id,'status':{'$in':['no_match','failed']},
        'action_status':{'$ne':'resolved'},
    },{'$set':{'action_status':state,'action_updated_at':now(),
              'action_by_user_id':user['id'],
              'action_note':body.reason,
              'action_required':body.action!='resolve'}})
    if not result.modified_count:
        fail(409,'VERSION_CONFLICT','The alert changed. Refresh and retry.')
    await audit(user,'winols.alert_'+body.action,'file_order',job['order_id'],
        after={'job_id':job_id,'item_id':job['item_id'],'status':state})
    return {'ok':True,'action_status':state}


class WinolsMatchVerification(Input):
    source_ref:str=Field(min_length=1,max_length=120)
    hardware_verified:bool
    software_verified:bool
    flash_layout_verified:bool
    checksum_verified:bool
    rights_verified:bool
    fitment_verified:bool
    technical_note:str=Field(min_length=20,max_length=1500)

    @model_validator(mode='after')
    def require_full_review(self):
        checks=(self.hardware_verified,self.software_verified,
            self.flash_layout_verified,self.checksum_verified,
            self.rights_verified,self.fitment_verified)
        if not all(checks):
            raise ValueError('All compatibility, checksum, and licensing checks must pass.')
        if not SAFE_SOURCE.fullmatch(self.source_ref):
            raise ValueError('Invalid project reference.')
        return self


@router.post('/winols/jobs/{job_id}/verify-match',response_model=Result)
async def verify_winols_match(job_id:str,body:WinolsMatchVerification,
    user=Depends(current_user)):
    if not staff(user):fail(403,'STAFF_ONLY','Only staff may verify a candidate.')
    await require(user,'tuning.orders.manage')
    job=await db.winols_search_jobs.find_one(
        {'id':job_id,'status':'review_required'},{'_id':0})
    if not job:fail(404,'NOT_FOUND','Candidate review not found.')
    scoped=await scoped_rows(user,'file_orders','file.read',{'id':job['order_id']},1)
    if not scoped:fail(404,'NOT_FOUND','Order not found.')
    order=scoped[0]
    if order.get('status') not in ORDER_SEARCHABLE:
        fail(409,'ORDER_NOT_SEARCHABLE','The order is no longer eligible.')
    item=next((i for i in order.get('items',[]) if i.get('id')==job['item_id']),None)
    if not item or (item.get('fitment') or {}).get('state')!='confirmed':
        fail(409,'FITMENT_REVIEW_REQUIRED','Confirmed service fitment is required.')
    if item.get('state') not in ('draft','working','revision_requested'):
        fail(409,'ITEM_NOT_SEARCHABLE','The service item is no longer eligible.')
    candidate=next((c for c in job.get('candidates',[])
        if c.get('source_ref')==body.source_ref),None)
    if not candidate:fail(422,'INVALID_MATCH','Select an existing candidate.')
    asset=await db.file_assets.find_one({
        'id':job['original_asset_id'],'order_id':job['order_id'],
        'customer_id':order['customer_id']},{'_id':0})
    if not matches_original_asset(asset,order) or asset['sha256']!=job['original_sha256']:
        fail(409,'ORIGINAL_CHANGED','The original file is no longer eligible.')
    # Verification controls only the ETA model; output still requires the
    # original malware scanner, technician work and independent MFA QA.
    updated=await db.winols_search_jobs.update_one({
        'id':job_id,'status':'review_required','match_verified':{'$ne':True},
    },{'$set':{
        'match_verified':True,'verified_candidate_ref':body.source_ref,
        'verified_at':now(),'verified_by_user_id':user['id'],
        'verified_checks':body.model_dump(exclude={'technical_note','source_ref'}),
        'verification_note':body.technical_note,
        'updated_at':now(),
    }})
    if not updated.modified_count:
        fail(409,'VERSION_CONFLICT','This match has already been verified or changed.')
    await audit(user,'winols.match_manually_verified','file_order',job['order_id'],
        after={'job_id':job_id,'item_id':job['item_id'],
               'compatibility_reviewed':True,'automatic_delivery':False})
    return {'ok':True,'status':'staff_verified','automatic_delivery':False}


@router.post('/winols/jobs/{job_id}/retry', response_model=Result)
async def retry_winols_search(job_id: str, user=Depends(current_user)):
    await require(user, 'tuning.orders.manage')
    if not agent_is_configured():
        fail(503, 'WINOLS_DISABLED', 'The WinOLS bridge is not active.')
    job = await db.winols_search_jobs.find_one({'id': job_id}, {'_id': 0})
    if not job:fail(404, 'NOT_FOUND', 'Search job not found.')
    permitted = await scoped_rows(user, 'file_orders', 'file.read',
        {'id': job['order_id']}, 1)
    if not permitted:fail(404, 'NOT_FOUND', 'Order not found.')
    order = permitted[0]
    if order.get('status') not in ORDER_SEARCHABLE:
        fail(409, 'ORDER_NOT_SEARCHABLE', 'The order is no longer eligible.')
    if job.get('status') not in ('failed', 'no_match'):
        fail(409, 'INVALID_STATE', 'Only completed unsuccessful searches can be retried.')
    item = next((i for i in order.get('items', []) if i.get('id') == job['item_id']), None)
    if not item or item.get('state') not in ('draft', 'working', 'revision_requested'):
        fail(409, 'ITEM_NOT_SEARCHABLE', 'The item is no longer eligible.')
    if (item.get('fitment') or {}).get('state') != 'confirmed':
        fail(409, 'FITMENT_REVIEW_REQUIRED', 'Confirmed fitment is required.')
    asset = await db.file_assets.find_one({'id': job['original_asset_id'],
        'order_id': job['order_id'], 'customer_id': order['customer_id']}, {'_id': 0})
    if not matches_original_asset(asset, order) or asset['sha256'] != job['original_sha256']:
        fail(409, 'ORIGINAL_CHANGED', 'The source file is no longer available.')
    updated = await db.winols_search_jobs.update_one(
        {'id': job_id, 'status': job['status']},
        {'$set': {'status': 'queued', 'attempts': 0, 'candidates': [],
                  'message': '', 'updated_at': now(),
                  'action_status':'none','action_required':False,
                  'staff_alert_emitted':False},
         '$inc':{'alert_generation':1},
         '$unset': {'completed_at': '', 'lease_digest': '', 'lease_expires_at': ''}})
    if not updated.modified_count:
        fail(409, 'VERSION_CONFLICT', 'The search state changed during retry.')
    await audit(user, 'winols.search_retried', 'file_order', job['order_id'],
        after={'item_id': job['item_id'], 'job_id': job_id})
    return {'ok': True, 'status': 'queued'}


@router.get('/winols/agent/jobs/next', response_model=Result)
async def claim_winols_job(agent=Depends(require_winols_agent)):
    await db.winols_agent_status.update_one({'id': 'primary'},
        {'$set': {'last_seen': now(), 'mode': 'metadata_only'}, '$setOnInsert': {'id': 'primary'}},
        upsert=True)
    # Reap exhausted, expired leases instead of leaving jobs indefinitely processing.
    await db.winols_search_jobs.update_many({
        'status': 'leased', 'attempts': {'$gte': MAX_ATTEMPTS},
        'lease_expires_at': {'$lte': now()},
    }, {'$set': {'status': 'failed', 'updated_at': now(),
                 'completed_at':now(), 'action_required':True,
                 'action_status':'open', 'staff_alert_emitted':False,
                 'message': 'The WinOLS agent exhausted its retry budget.'},
        '$unset': {'lease_digest': '', 'lease_expires_at': ''}})
    lease = secrets.token_urlsafe(32)
    expiry = (datetime.now(timezone.utc) + timedelta(seconds=LEASE_SECONDS)).isoformat()
    row = await db.winols_search_jobs.find_one_and_update({
        'attempts': {'$lt': MAX_ATTEMPTS},
        '$or': [
            {'status': 'queued'},
            {'status': 'leased', 'lease_expires_at': {'$lte': now()}},
        ],
    }, {
        '$set': {'status': 'leased', 'lease_digest': _lease_digest(lease),
                 'lease_expires_at': expiry, 'updated_at': now()},
        '$inc': {'attempts': 1},
    }, sort=[('created_at', 1), ('id', 1)],
       return_document=ReturnDocument.AFTER, projection={'_id': 0})
    if not row:
        return {'job': None}
    return {'job': {
        'id': row['id'], 'order_id': row['order_id'],
        'item_id': row['item_id'], 'original_sha256': row['original_sha256'],
        'original_size': row['original_size'], 'hints': row['hints'],
        'lease': lease, 'expires_at': expiry,
    }}


@router.get('/winols/agent/jobs/{job_id}/original')
async def download_winols_original(job_id: str,
    lease: str | None = Header(default=None, alias='X-RTEQ-WinOLS-Lease'),
    agent=Depends(require_winols_agent)):
    row = await leased_job(job_id, lease)
    order = await db.file_orders.find_one({'id': row['order_id']}, {'_id': 0})
    if not order or order.get('status') not in ORDER_SEARCHABLE:
        fail(409, 'ORDER_NOT_SEARCHABLE', 'The order is no longer eligible.')
    item = next((i for i in order.get('items', []) if i.get('id') == row['item_id']), None)
    if not item or item.get('state') not in ('draft', 'working', 'revision_requested'):
        fail(409, 'ITEM_NOT_SEARCHABLE', 'The service item is no longer eligible.')
    asset = await db.file_assets.find_one({
        'id': row['original_asset_id'], 'order_id': row['order_id'],
        'customer_id': order['customer_id'], 'role': 'input',
        'status': 'clean', 'is_deleted': {'$ne': True},
    }, {'_id': 0})
    if not matches_original_asset(asset, order) or asset['sha256'] != row['original_sha256']:
        fail(409, 'ORIGINAL_CHANGED', 'The original file no longer matches the search.')
    from storage import get_object
    try:
        data = await asyncio.to_thread(get_object, asset['storage_path'])
    except (requests.RequestException, OSError, KeyError):
        fail(503, 'STORAGE_UNAVAILABLE', 'Private storage is unavailable.')
    if (len(data) != row['original_size'] or
        hashlib.sha256(data).hexdigest() != row['original_sha256']):
        fail(503, 'INTEGRITY_FAILED', 'Original file integrity failed.')
    # Record access before returning private bytes; fail closed if audit storage fails.
    await audit(None, 'winols.agent.original_accessed', 'file_asset', asset['id'],
        after={'order_id': row['order_id'], 'job_id': job_id, 'size': len(data)})
    return Response(data, media_type='application/octet-stream', headers={
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'attachment; filename="winols-original.bin"',
    })


@router.post('/winols/agent/jobs/{job_id}/result', response_model=Result)
async def submit_winols_result(job_id: str, body: WinolsMatchResult,
    lease: str | None = Header(default=None, alias='X-RTEQ-WinOLS-Lease'),
    agent=Depends(require_winols_agent)):
    row = await leased_job(job_id, lease)
    order = await db.file_orders.find_one({'id': row['order_id']}, {'_id': 0})
    if not order or order.get('status') not in ORDER_SEARCHABLE:
        fail(409, 'ORDER_NOT_SEARCHABLE', 'The order is no longer eligible.')
    item = next((i for i in order.get('items', []) if i.get('id') == row['item_id']), None)
    if not item or item.get('state') not in ('draft', 'working', 'revision_requested'):
        fail(409, 'ITEM_NOT_SEARCHABLE', 'The service item is no longer eligible.')
    asset = await db.file_assets.find_one({
        'id': row['original_asset_id'], 'order_id': row['order_id'],
        'customer_id': order['customer_id'], 'role': 'input',
        'status': 'clean', 'is_deleted': {'$ne': True},
    }, {'_id': 0})
    if not matches_original_asset(asset, order) or asset['sha256'] != row['original_sha256']:
        fail(409, 'ORIGINAL_CHANGED', 'The original file was revoked or changed.')
    if (item.get('fitment') or {}).get('state') != 'confirmed':
        fail(409, 'FITMENT_REVIEW_REQUIRED', 'Confirmed fitment is required.')
    # Scores and rights flags are untrusted; no match can be automatically delivered.
    candidates = [
        {
            **candidate.model_dump(),
            'exact_original_digest_claim': (
                candidate.original_sha256 == row['original_sha256']
                if candidate.original_sha256 else False
            ),
            'approved': False,
        }
        for candidate in body.candidates
    ]
    next_state = {'candidates': 'review_required', 'no_match': 'no_match',
                  'failed': 'failed'}[body.status]
    # Audit the attempted result before mutating the job. The audit omits
    # local project references, customer details, and WinOLS file paths.
    await audit(None, 'winols.agent.result_submitted', 'file_order', row['order_id'],
        after={'job_id': job_id, 'status': next_state, 'candidate_count': len(candidates)})
    updated = await db.winols_search_jobs.update_one({
        'id': job_id, 'status': 'leased',
        'lease_digest': _lease_digest(lease),
        'lease_expires_at': {'$gt': now()},
    }, {'$set': {
        'status': next_state, 'candidates': candidates,
        'message': body.message, 'completed_at': now(), 'updated_at': now(),
        'action_required':next_state in ('no_match','failed'),
        'action_status':'open' if next_state in ('no_match','failed') else 'none',
        'staff_alert_emitted':False,
    }, '$unset': {'lease_digest': '', 'lease_expires_at': ''}})
    if not updated.modified_count:
        fail(409, 'WINOLS_LEASE_EXPIRED', 'Another agent already finished this job.')
    if next_state in ('no_match','failed'):
        try:
            await publish_winols_staff_alert({**row,'id':job_id},order)
        except Exception:
            # Durable search result and action_required remain recorded;
            # staff alert listing retries bell publication.
            pass
    return {'ok': True, 'status': next_state, 'automatic_delivery': False}
