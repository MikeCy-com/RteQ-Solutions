"""Internal monitoring alerts for API, authentication and durable work queues."""
import asyncio
import logging
import os
from backup_health import backup_health
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import db, document, now, require, fail, audit, Input, Result

router = APIRouter()
POLL_SECONDS = 30
API_ERROR_WINDOW_MINUTES = 5
API_ERROR_THRESHOLD = 5
AUTH_FAILURE_WINDOW_MINUTES = 10
AUTH_FAILURE_THRESHOLD = 10
QUEUE_BACKLOG_THRESHOLD = 25
QUEUE_AGE_MINUTES = 5


def _now_dt():
    return datetime.now(timezone.utc)


async def record_api_error():
    """Increment a privacy-safe minute bucket; request data is deliberately omitted."""
    moment = _now_dt()
    bucket = moment.replace(second=0, microsecond=0).isoformat()
    row = {
        'id': f'api-errors:{bucket}',
        'bucket_start': bucket,
        'created_at': bucket,
        'purge_at': moment + timedelta(days=8),
    }
    try:
        await db.operational_error_buckets.update_one(
            {'bucket_start': bucket},
            {'$inc': {'count': 1}, '$setOnInsert': row},
            upsert=True,
        )
    except DuplicateKeyError:
        # Another API worker created this minute bucket concurrently.
        await db.operational_error_buckets.update_one(
            {'bucket_start': bucket}, {'$inc': {'count': 1}}
        )


async def _queue_metric(collection_name, query):
    collection = db[collection_name]
    count = await collection.count_documents(query)
    oldest = None
    if count:
        rows = await collection.find(query, {'_id': 0, 'created_at': 1}).sort('created_at', 1).limit(1).to_list(1)
        oldest = rows[0].get('created_at') if rows else None
    return {'count': count, 'oldest_at': oldest}


async def gather_metrics(moment=None):
    moment = moment or _now_dt()
    iso_now = moment.isoformat()
    error_start = (moment - timedelta(minutes=API_ERROR_WINDOW_MINUTES)).isoformat()
    auth_start = (moment - timedelta(minutes=AUTH_FAILURE_WINDOW_MINUTES)).isoformat()
    buckets = await db.operational_error_buckets.find(
        {'bucket_start': {'$gte': error_start, '$lte': iso_now}}, {'_id': 0, 'count': 1}
    ).to_list(API_ERROR_WINDOW_MINUTES + 2)
    auth_failures = await db.audit_events.count_documents({
        'action': {'$in': ['auth.login_failed', 'auth.mfa_failed']},
        'created_at': {'$gte': auth_start, '$lte': iso_now},
    })
    queues = {
        'email': await _queue_metric('account_email_outbox', {'state': {'$in': ['pending', 'retry', 'sending']}}),
        'ai': await _queue_metric('outbox_events', {'$or': [
            {'consumers.ai.status': {'$in': ['pending', 'pending_retry', 'processing']}},
            {'consumers.ai.status': {'$exists': False}},
        ]}),
        'file_scans': await _queue_metric('file_scan_jobs', {'state': {'$in': ['pending', 'pending_retry', 'processing']}}),
        'report_exports': await _queue_metric('report_exports', {'status': {'$in': ['queued', 'processing']}}),
        'payment_webhooks': await _queue_metric('payment_events', {'status': {'$in': ['queued', 'processing']}}),
    }
    from storage import scanner_configured
    return {
        'backup_health': await asyncio.to_thread(backup_health, os.environ.get('RTEQ_BACKUP_STATUS_FILE')),
        'scanner_unavailable':not await asyncio.to_thread(scanner_configured),
        'failed_file_scans':await db.file_scan_jobs.count_documents({'state':'failed'}),
        'api_errors': sum(int(row.get('count') or 0) for row in buckets),
        'auth_failures': auth_failures,
        'failed_payments': await db.payment_events.count_documents({'status': 'failed'}),
        'event_reconciliation_pending': await db.events.count_documents({'reconciliation_pending.revision':{'$exists':True}}),
        'event_contact_required': await db.event_registrations.count_documents({'status':'registered','contact_required':True}),
        'event_delivery_review': await db.event_automation_jobs.count_documents({'status':'needs_review'}),
        'event_schedule_offer_review': await db.event_registrations.count_documents({
            'status': 'registered', 'schedule_offer.delivery_status': 'needs_review'}),
        'event_schedule_notification_pending': await db.event_registrations.count_documents({
            'status': 'registered', 'schedule_acceptance_status': 'accepted',
            'schedule_notification_pending': True}),
        'queues': queues,
    }


def queue_needs_attention(metric,moment=None):
    """Evaluate queue age in UTC, even when timestamps use different offsets."""
    moment=moment or _now_dt()
    if int(metric.get('count') or 0)>=QUEUE_BACKLOG_THRESHOLD:
        return True
    oldest=metric.get('oldest_at')
    if not isinstance(oldest,str):
        return False
    try:
        parsed=datetime.fromisoformat(oldest.replace('Z','+00:00'))
        if parsed.tzinfo is None:
            parsed=parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)<=(
            moment.astimezone(timezone.utc)-timedelta(minutes=QUEUE_AGE_MINUTES))
    except (ValueError,OverflowError):
        return False


def active_alerts(metrics, moment=None):
    """Return currently actionable alert definitions without user or request data."""
    moment = moment or _now_dt()
    results = []
    if metrics.get('api_errors', 0) >= API_ERROR_THRESHOLD:
        results.append({
            'alert_key': 'api_5xx_rate', 'title': 'Elevated API error rate',
            'summary': f"{metrics['api_errors']} unexpected API errors in the last {API_ERROR_WINDOW_MINUTES} minutes.",
            'observed_value': metrics['api_errors'], 'threshold': API_ERROR_THRESHOLD,
            'window_minutes': API_ERROR_WINDOW_MINUTES, 'action_path': '/workspace/reports',
        })
    if metrics.get('auth_failures', 0) >= AUTH_FAILURE_THRESHOLD:
        results.append({
            'alert_key': 'authentication_anomaly', 'title': 'Authentication failures increased',
            'summary': f"{metrics['auth_failures']} failed login or MFA checks in the last {AUTH_FAILURE_WINDOW_MINUTES} minutes.",
            'observed_value': metrics['auth_failures'], 'threshold': AUTH_FAILURE_THRESHOLD,
            'window_minutes': AUTH_FAILURE_WINDOW_MINUTES, 'action_path': '/workspace/settings?tab=security',
        })
    if metrics.get('scanner_unavailable'):
        results.append({
            'alert_key':'malware_scanner_unavailable','title':'Malware scanner unavailable',
            'summary':'Private uploads remain quarantined until the scanner responds with current signatures.',
            'observed_value':1,'threshold':0,'window_minutes':None,
            'action_path':'/workspace/settings?tab=integrations&integration=file_scans',
        })
    if metrics.get('failed_file_scans',0):
        results.append({
            'alert_key':'file_scan_failures','title':'File scans need administrator review',
            'summary':f"{metrics['failed_file_scans']} scan job(s) failed; files remain unavailable.",
            'observed_value':metrics['failed_file_scans'],'threshold':0,'window_minutes':None,
            'action_path':'/workspace/settings?tab=integrations&integration=file_scans',
        })
    if metrics.get('backup_health') in ('failed','stale','stalled','missing','invalid'):
        state=metrics['backup_health']
        messages={'failed':'The last encrypted backup attempt failed.',
                  'stale':'No successful encrypted backup has been reported in 26 hours.',
                  'stalled':'The backup has been running beyond its expected deadline.',
                  'missing':'No backup status has been received.',
                  'invalid':'Backup status could not be validated.'}
        results.append({
            'alert_key':'database_backup_attention','title':'Database backup requires attention',
            'summary':messages[state],'observed_value':1,'threshold':0,'window_minutes':None,
            'action_path':'/workspace/settings?tab=security',
        })
    if metrics.get('failed_payments', 0):
        results.append({
            'alert_key': 'payment_webhook_failures', 'title': 'Payment webhook delivery failed',
            'summary': f"{metrics['failed_payments']} payment webhook event(s) currently need review.",
            'observed_value': metrics['failed_payments'], 'threshold': 0,
            'window_minutes': None, 'action_path': '/workspace/payments',
        })
    if metrics.get('event_reconciliation_pending',0):
        results.append({
            'alert_key':'event_publication_reconciliation_pending',
            'title':'Event publication follow-up is awaiting reconciliation',
            'summary':f"{metrics['event_reconciliation_pending']} event publication change(s) have pending registration follow-up reconciliation.",
            'observed_value':metrics['event_reconciliation_pending'],'threshold':0,
            'window_minutes':None,'action_path':'/workspace/website',
        })
    if metrics.get('event_contact_required',0):
        results.append({
            'alert_key':'event_schedule_contacts','title':'Event registrants need schedule follow-up',
            'summary':f"{metrics['event_contact_required']} event registration(s) need a person to confirm changed appointment details.",
            'observed_value':metrics['event_contact_required'],'threshold':0,
            'window_minutes':None,'action_path':'/workspace/website',
        })
    if metrics.get('event_delivery_review',0):
        results.append({
            'alert_key':'event_email_delivery_review','title':'Event emails require manual review',
            'summary':f"{metrics['event_delivery_review']} event email job(s) need delivery or schedule review.",
            'observed_value':metrics['event_delivery_review'],'threshold':0,
            'window_minutes':None,'action_path':'/workspace/marketing',
        })
    if metrics.get('event_schedule_offer_review', 0):
        results.append({
            'alert_key': 'event_schedule_offer_delivery_review',
            'title': 'Schedule-change emails have uncertain delivery',
            'summary': f"{metrics['event_schedule_offer_review']} schedule offer(s) need manual delivery review. Never blindly resend.",
            'observed_value': metrics['event_schedule_offer_review'], 'threshold': 0,
            'window_minutes': None, 'action_path': '/workspace/website',
        })
    if metrics.get('event_schedule_notification_pending', 0):
        results.append({
            'alert_key': 'event_schedule_confirmation_pending',
            'title': 'Accepted schedule changes await notification processing',
            'summary': f"{metrics['event_schedule_notification_pending']} accepted event update(s) have notification work outstanding.",
            'observed_value': metrics['event_schedule_notification_pending'], 'threshold': 0,
            'window_minutes': None, 'action_path': '/workspace/marketing',
        })
    queue_destinations = {
        'email': ('Email delivery queue is backing up', '/workspace/settings?tab=integrations&integration=email_outbox'),
        'ai': ('AI outbox queue is backing up', '/workspace/settings?tab=integrations&integration=ai_outbox'),
        'file_scans': ('File scan queue is backing up', '/workspace/settings?tab=integrations&integration=file_scans'),
        'report_exports': ('Report export queue is backing up', '/workspace/reports'),
        'payment_webhooks': ('Payment webhook queue is backing up', '/workspace/payments'),
    }
    for queue_key, metric in (metrics.get('queues') or {}).items():
        count = int(metric.get('count') or 0)
        oldest_at = metric.get('oldest_at')
        if not queue_needs_attention(metric,moment):
            continue
        if queue_key not in queue_destinations:
            continue
        title, action_path = queue_destinations[queue_key]
        results.append({
            'alert_key': f'queue_backlog:{queue_key}', 'title': title,
            'summary': f"{count} queued job(s); oldest queued job: {oldest_at or 'not available'}.",
            'observed_value': count, 'threshold': QUEUE_BACKLOG_THRESHOLD,
            'oldest_at': oldest_at, 'window_minutes': QUEUE_AGE_MINUTES,
            'action_path': action_path,
        })
    return results


async def _notify_admins(alert):
    """Persist deduplicated in-app notices for active administrators."""
    admins = await db.users.find(
        {'status': 'active', 'roles': {'$in': ['admin', 'super_admin']}},
        {'_id': 0, 'id': 1},
    ).to_list(500)
    for admin in admins:
        key = f"operational-alert:{alert['alert_key']}:{alert['incident_number']}:{admin['id']}"
        notice = document(
            recipient_user_id=admin['id'], customer_id=None, kind='operational_alert',
            channel='in_app', status='available', read_at=None, dedupe_key=key,
            operational_alert_id=alert['id'], title=alert['title'], summary=alert['summary'],
            action_path=alert['action_path'],
        )
        await db.staff_notifications.update_one({'dedupe_key': key}, {'$setOnInsert': notice}, upsert=True)


async def _reconcile_alert(definition, detected_at):
    key = definition['alert_key']
    current = await db.operational_alerts.find_one({'alert_key': key}, {'_id': 0})
    if current and current.get('status') != 'resolved':
        await db.operational_alerts.update_one(
            {'alert_key': key, 'status': {'$in': ['open', 'acknowledged']}},
            {'$set': {**definition, 'last_observed_at': detected_at, 'updated_at': detected_at}},
        )
        return

    incident_number = int((current or {}).get('incident_number') or 0) + 1
    incident = document(
        **definition, status='open', incident_number=incident_number,
        first_seen_at=detected_at, last_observed_at=detected_at,
        acknowledged_at=None, acknowledged_by=None, resolution_at=None,
    )
    if current:
        incident['id'] = current['id']
    if not current:
        try:
            await db.operational_alerts.insert_one(incident.copy())
        except DuplicateKeyError:
            return
    else:
        changed = await db.operational_alerts.update_one(
            {'alert_key': key, 'status': 'resolved'},
            {'$set': {**incident, 'updated_at': detected_at}},
        )
        if not getattr(changed, 'modified_count', 0):
            return
    await _notify_admins(incident)


async def monitor_stock():
    """Evaluate the same all-location availability and thresholds as Shop."""
    from shop_inventory import inventory_status_counts
    counts=await inventory_status_counts()
    stamp=now()
    for key in ('low_stock','out_of_stock'):
        alert_key='inventory_'+key
        count=counts[key]
        if count:
            await _reconcile_alert({
                'alert_key':alert_key,
                'title':'Stock below threshold' if key=='low_stock' else 'Items out of stock',
                'summary':f'{count} tracked item(s) across all locations. Review inventory before reordering.',
                'observed_value':count,'threshold':1,'window_minutes':10,
                'action_path':'/workspace/shop/inventory?status='+key,
            },stamp)
        else:
            await db.operational_alerts.update_one({'alert_key':alert_key,'status':{'$in':['open','acknowledged']}},
                {'$set':{'status':'resolved','resolution_at':stamp,'updated_at':stamp}})


async def monitor_once(moment=None):
    moment = moment or _now_dt()
    detected_at = moment.isoformat()
    metrics = await gather_metrics(moment)
    definitions = active_alerts(metrics, moment)
    active_keys = {definition['alert_key'] for definition in definitions}
    async for current in db.operational_alerts.find({'status': {'$in': ['open', 'acknowledged']}}, {'_id': 0, 'alert_key': 1}):
        if current.get('alert_key') in ('inventory_low_stock','inventory_out_of_stock'):
            continue
        if current.get('alert_key') not in active_keys:
            await db.operational_alerts.update_one(
                {'alert_key': current['alert_key'], 'status': {'$in': ['open', 'acknowledged']}},
                {'$set': {'status': 'resolved', 'resolution_at': detected_at, 'updated_at': detected_at}},
            )
    for definition in definitions:
        await _reconcile_alert(definition, detected_at)
    return {'metrics': metrics, 'active_alert_count': len(definitions)}


async def run_monitor_worker():
    loop=asyncio.get_running_loop()
    next_stock=0
    while True:
        try:
            report = await monitor_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            report = None
            logging.warning('operational_alert_monitor_failed error_type=%s', type(exc).__name__)
        try:
            from service_status import capture
            await asyncio.wait_for(capture(report['metrics'] if report else None), timeout=12)
        except Exception as exc:
            logging.warning('service_status_sample_failed error_type=%s',type(exc).__name__)
        if loop.time()>=next_stock:
            next_stock=loop.time()+600
            try:
                await asyncio.wait_for(monitor_stock(),timeout=15)
            except Exception as exc:
                logging.warning('inventory_monitor_failed error_type=%s',type(exc).__name__)
        await asyncio.sleep(POLL_SECONDS)


async def _authorize_read(user):
    if not set(user.get('roles') or []) & {'admin', 'super_admin'}:
        fail(403, 'ADMIN_ONLY', 'Operations alerts are available to administrators only.')
    await require(user, 'operations.alerts.read')
    if not user.get('_session', {}).get('mfa_verified'):
        fail(403, 'MFA_REQUIRED', 'A verified staff MFA session is required to view operations alerts.')


async def dependency_readiness():
    """Read-only admin-facing probes, isolated so one outage cannot hide others.

    Storage performs its normal write/read/delete readiness probe on the
    private volume. This is not a migration or a customer-file operation.
    """
    from delivery_settings import smtp_delivery_ready
    from storage import scanner_configured
    from media_storage import storage_readiness

    async def probe_storage():
        try:
            result=await asyncio.to_thread(storage_readiness)
            status={'ready':'ready','credentials_available':'unverified'}.get(result.get('status'),'unavailable')
            return {'status':status,'backend':result.get('backend','unknown')}
        except Exception:
            return {'status':'unavailable','backend':'unknown'}

    async def probe_scanner():
        try:
            configured=await asyncio.to_thread(scanner_configured)
            return {'status':'available' if configured else 'unavailable'}
        except Exception:
            return {'status':'unavailable'}

    async def probe_email():
        try:
            configured=await smtp_delivery_ready()
            # Configuration presence alone is not a successful delivery test.
            return {'status':'configured' if configured else 'unconfigured'}
        except Exception:
            return {'status':'unavailable'}

    storage,scanner,email=await asyncio.gather(
        probe_storage(),probe_scanner(),probe_email())
    return {'storage':storage,'scanner':scanner,'email':email}


def summarize_operational_health(metrics,dependencies,generated_at):
    """Expose strictly aggregated reliability counters; no names or secrets."""
    allowed_queues=('email','ai','file_scans','report_exports','payment_webhooks')
    created=datetime.fromisoformat(generated_at.replace('Z','+00:00'))
    queues={}
    for name in allowed_queues:
        metric=(metrics.get('queues') or {}).get(name,{})
        queues[name]={
            'count':max(0,int(metric.get('count') or 0)),
            'oldest_at':metric.get('oldest_at'),
            'status':'attention' if queue_needs_attention(metric,created) else 'normal',
        }
    return {
        'generated_at':generated_at,
        'services':dependencies,
        'counters':{
            'api_errors_5m':int(metrics.get('api_errors') or 0),
            'auth_failures_10m':int(metrics.get('auth_failures') or 0),
            'failed_payment_events':int(metrics.get('failed_payments') or 0),
            'failed_file_scans':int(metrics.get('failed_file_scans') or 0),
        },
        'queues':queues,
    }


@router.get('/admin/operational-health', response_model=Result)
async def operational_health(user=Depends(current_user)):
    # Inherits the same admin + permission + verified staff MFA checks as
    # the Operations Alerts page. No resource IDs or private payloads.
    await _authorize_read(user)
    metrics,dependencies=await asyncio.gather(
        gather_metrics(),dependency_readiness())
    return summarize_operational_health(metrics,dependencies,now())


@router.get('/admin/operational-alerts', response_model=list[Result])
async def list_operational_alerts(user=Depends(current_user)):
    await _authorize_read(user)
    # A long history of resolved notifications must never crowd out an older
    # incident that is still open or acknowledged. Bound each list separately.
    order=[('updated_at',-1),('id',-1)]
    current=await db.operational_alerts.find(
        {'status':{'$in':['open','acknowledged']}},{'_id':0}).sort(order).limit(100).to_list(100)
    history=await db.operational_alerts.find(
        {'status':'resolved'},{'_id':0}).sort(order).limit(100).to_list(100)
    return current+history


class AlertAcknowledgement(Input):
    reason: str = Field(min_length=5, max_length=500)


@router.post('/admin/operational-alerts/{alert_id}/acknowledge')
async def acknowledge_operational_alert(alert_id: str, body: AlertAcknowledgement, user=Depends(current_user)):
    await _authorize_read(user)
    await require(user, 'operations.alerts.manage')
    alert = await db.operational_alerts.find_one({'id': alert_id}, {'_id': 0})
    if not alert:
        fail(404, 'NOT_FOUND', 'Operations alert not found.')
    if alert.get('status') == 'resolved':
        fail(409, 'ALERT_RESOLVED', 'A resolved alert cannot be acknowledged.')
    timestamp = now()
    reason = body.reason.strip()
    if len(reason) < 5:
        fail(422, 'INVALID_REASON', 'Provide a reason of at least 5 characters.')
    result = await db.operational_alerts.update_one(
        {'id': alert_id, 'status': 'open'},
        {'$set': {'status': 'acknowledged', 'acknowledged_at': timestamp,
                  'acknowledged_by': user.get('id'), 'acknowledgement_reason': reason,
                  'updated_at': timestamp}},
    )
    if not getattr(result, 'modified_count', 0):
        fail(409, 'ALERT_CHANGED', 'This alert changed before it could be acknowledged.')
    await audit(user, 'operations.alert_acknowledged', 'operational_alert', alert_id,
                before={'status': 'open'}, after={'status': 'acknowledged', 'reason': reason})
    return await db.operational_alerts.find_one({'id': alert_id}, {'_id': 0})
