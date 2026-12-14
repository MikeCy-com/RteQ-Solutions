"""Threshold and persistence behavior for internal operations alerts."""
import asyncio
import os
from datetime import datetime, timezone
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_operational_alert_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import operational_alerts


def test_alert_thresholds_cover_api_auth_payments_and_stale_queues():
    moment = datetime(2026, 10, 25, 12, 0, tzinfo=timezone.utc)
    metrics = {
        'api_errors': 5,
        'auth_failures': 10,
        'failed_payments': 1,
        'queues': {
            'email': {'count': 25, 'oldest_at': None},
            'file_scans': {'count': 1, 'oldest_at': '2026-10-25T11:54:00+00:00'},
            'ai': {'count': 24, 'oldest_at': '2026-10-25T11:58:00+00:00'},
        },
    }

    alerts = operational_alerts.active_alerts(metrics, moment)

    assert {alert['alert_key'] for alert in alerts} == {
        'api_5xx_rate', 'authentication_anomaly', 'payment_webhook_failures',
        'queue_backlog:email', 'queue_backlog:file_scans',
    }
    assert all(alert['action_path'].startswith('/workspace/') for alert in alerts)
    assert all('customer' not in alert and 'request_id' not in alert for alert in alerts)


def test_alert_thresholds_do_not_raise_for_normal_metrics():
    moment = datetime(2026, 10, 25, 12, 0, tzinfo=timezone.utc)
    metrics = {
        'api_errors': 4,
        'auth_failures': 9,
        'failed_payments': 0,
        'queues': {'email': {'count': 24, 'oldest_at': '2026-10-25T11:59:00+00:00'}},
    }
    assert operational_alerts.active_alerts(metrics, moment) == []


def test_api_error_counter_only_writes_aggregated_minute_bucket(monkeypatch):
    class Buckets:
        def __init__(self):
            self.query = None
            self.update = None
            self.upsert = None

        async def update_one(self, query, update, upsert=False):
            self.query, self.update, self.upsert = query, update, upsert

    buckets = Buckets()
    monkeypatch.setattr(operational_alerts, 'db', SimpleNamespace(operational_error_buckets=buckets))

    asyncio.run(operational_alerts.record_api_error())

    assert buckets.query['bucket_start'].endswith(':00+00:00')
    assert buckets.update['$inc'] == {'count': 1}
    assert buckets.upsert is True
    assert 'request_id' not in buckets.update['$setOnInsert']
    assert 'customer_id' not in buckets.update['$setOnInsert']
    assert 'payload' not in buckets.update['$setOnInsert']


def test_new_alert_is_open_and_notifies_only_active_administrators(monkeypatch):
    class Alerts:
        def __init__(self):
            self.inserted = None

        async def find_one(self, query, projection):
            return None

        async def insert_one(self, row):
            self.inserted = row

    class Users:
        def find(self, query, projection):
            assert query == {'status': 'active', 'roles': {'$in': ['admin', 'super_admin']}}
            return SimpleNamespace(to_list=lambda limit: asyncio.sleep(0, result=[{'id': 'admin-1'}]))

    class Notices:
        def __init__(self):
            self.rows = []

        async def update_one(self, query, update, upsert=False):
            self.rows.append((query, update, upsert))

    alerts, notices = Alerts(), Notices()
    monkeypatch.setattr(operational_alerts, 'db', SimpleNamespace(
        operational_alerts=alerts, users=Users(), staff_notifications=notices))
    definition = {
        'alert_key': 'api_5xx_rate', 'title': 'Elevated API error rate',
        'summary': '5 unexpected API errors in the last 5 minutes.',
        'observed_value': 5, 'threshold': 5, 'window_minutes': 5,
        'action_path': '/workspace/reports',
    }

    asyncio.run(operational_alerts._reconcile_alert(definition, '2026-10-25T12:00:00+00:00'))

    assert alerts.inserted['status'] == 'open'
    assert alerts.inserted['incident_number'] == 1
    assert alerts.inserted['action_path'] == '/workspace/reports'
    assert len(notices.rows) == 1
    notice_query, notice_update, upsert = notices.rows[0]
    assert notice_query['dedupe_key'] == f"operational-alert:api_5xx_rate:1:admin-1"
    assert notice_update['$setOnInsert']['kind'] == 'operational_alert'
    assert upsert is True


def test_event_schedule_delivery_alerts_are_staff_only_and_privacy_safe():
    moment = datetime(2026, 11, 22, 15, 0, tzinfo=timezone.utc)
    alerts = operational_alerts.active_alerts({
        'api_errors': 0, 'auth_failures': 0, 'failed_payments': 0,
        'event_schedule_offer_review': 2,
        'event_schedule_notification_pending': 1,
        'queues': {},
    }, moment)
    assert {a['alert_key'] for a in alerts} == {
        'event_schedule_offer_delivery_review',
        'event_schedule_confirmation_pending'}
    assert all(a['action_path'].startswith('/workspace/') for a in alerts)
    assert all('@' not in a['summary'] and 'token' not in a['summary'].lower()
               for a in alerts)
    assert operational_alerts.active_alerts({
        'event_schedule_offer_review': 0,
        'event_schedule_notification_pending': 0,
        'queues': {},
    }, moment) == []


def test_scanner_missing_and_dead_letters_raise_privacy_safe_alerts():
    alerts=operational_alerts.active_alerts({'scanner_unavailable':True,'failed_file_scans':2})
    assert {a['alert_key'] for a in alerts}=={'malware_scanner_unavailable','file_scan_failures'}
    assert all('file_scans' in a['action_path'] for a in alerts)


def test_operational_health_omits_customer_and_private_storage_metadata():
    metrics={
        'api_errors':4,'auth_failures':7,'failed_payments':1,'failed_file_scans':2,
        'customer_email':'private@example.com','storage_path':'secret-media',
        'queues':{
            'email':{'count':3,'oldest_at':'2026-11-24T09:00:00+00:00','filename':'hidden.pdf'},
            'file_scans':{'count':8,'oldest_at':None,'asset_id':'private-id'},
            'untrusted':{'count':999,'customer_id':'secret'},
        },
    }
    services={'storage':{'status':'ready','backend':'local'},
              'scanner':{'status':'available'},'email':{'status':'configured'}}
    snapshot=operational_alerts.summarize_operational_health(
        metrics,services,'2026-11-24T10:00:00+00:00')
    assert snapshot['counters']=={
        'api_errors_5m':4,'auth_failures_10m':7,'failed_payment_events':1,
        'failed_file_scans':2}
    assert snapshot['queues']['file_scans']=={'count':8,'oldest_at':None,'status':'normal'}
    assert snapshot['queues']['email']['count']==3
    assert 'untrusted' not in snapshot['queues']
    assert not any(term in str(snapshot) for term in
                   ('private@example.com','hidden.pdf','private-id','secret-media'))


def test_operational_health_requires_verified_admin_mfa(monkeypatch):
    import pytest
    from fastapi import HTTPException
    async def allow(*args,**kwargs):return None
    monkeypatch.setattr(operational_alerts,'require',allow)
    for principal in (
        {'id':'customer','roles':['customer'],'_session':{'mfa_verified':True}},
        {'id':'admin','roles':['admin'],'_session':{'mfa_verified':False}},
    ):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(operational_alerts.operational_health(principal))
        assert exc.value.status_code==403


def test_health_dependency_probe_catches_independent_provider_failure(monkeypatch):
    import sys
    from types import ModuleType
    from delivery_settings import smtp_delivery_ready
    from storage import scanner_configured
    from media_storage import storage_readiness
    import delivery_settings,storage,media_storage
    async def fail_smtp():raise RuntimeError('Unreachable delivery config')
    monkeypatch.setattr(delivery_settings,'smtp_delivery_ready',fail_smtp)
    monkeypatch.setattr(storage,'scanner_configured',lambda:True)
    monkeypatch.setattr(media_storage,'storage_readiness',lambda:{'backend':'local','status':'ready'})
    result=asyncio.run(operational_alerts.dependency_readiness())
    assert result=={'storage':{'status':'ready','backend':'local'},
                    'scanner':{'status':'available'},
                    'email':{'status':'unavailable'}}


def test_operational_health_route_preserves_aggregates_behind_admin_mfa(monkeypatch):
    checks=[]
    async def require_permission(user,permission):
        checks.append(permission)
    async def get_metrics():
        return {'api_errors':1,'auth_failures':0,'failed_payments':0,
                'failed_file_scans':2,'queues':{'file_scans':{'count':3,'oldest_at':None}}}
    async def get_services():
        return {'storage':{'status':'unverified','backend':'emergent'},
                'scanner':{'status':'unavailable'},'email':{'status':'unconfigured'}}
    monkeypatch.setattr(operational_alerts,'require',require_permission)
    monkeypatch.setattr(operational_alerts,'gather_metrics',get_metrics)
    monkeypatch.setattr(operational_alerts,'dependency_readiness',get_services)
    response=asyncio.run(operational_alerts.operational_health({
        'id':'admin-1','roles':['admin'],'_session':{'mfa_verified':True},
    }))
    assert checks==['operations.alerts.read']
    assert response['services']['storage']['status']=='unverified'
    assert response['counters']['failed_file_scans']==2
    assert response['queues']['file_scans']['count']==3
    assert response['generated_at']


def test_external_credentials_are_never_reported_as_verified_storage(monkeypatch):
    import delivery_settings,storage,media_storage
    async def configured_email():return True
    monkeypatch.setattr(delivery_settings,'smtp_delivery_ready',configured_email)
    monkeypatch.setattr(storage,'scanner_configured',lambda:False)
    monkeypatch.setattr(media_storage,'storage_readiness',
        lambda:{'backend':'emergent','status':'credentials_available'})
    result=asyncio.run(operational_alerts.dependency_readiness())
    assert result['storage']=={'status':'unverified','backend':'emergent'}
    assert result['scanner']=={'status':'unavailable'}
    assert result['email']=={'status':'configured'}


def test_queue_backlog_age_respects_timezone_offsets_and_count_thresholds():
    moment=datetime(2026,11,24,12,0,tzinfo=timezone.utc)
    assert operational_alerts.queue_needs_attention({
        'count':1,'oldest_at':'2026-11-24T13:54:00+02:00'},moment)
    assert not operational_alerts.queue_needs_attention({
        'count':1,'oldest_at':'2026-11-24T13:58:00+02:00'},moment)
    assert operational_alerts.queue_needs_attention({
        'count':25,'oldest_at':None},moment)
    assert not operational_alerts.queue_needs_attention({
        'count':2,'oldest_at':'invalid'},moment)
    snapshot=operational_alerts.summarize_operational_health(
        {'queues':{'file_scans':{'count':1,'oldest_at':'2026-11-24T13:54:00+02:00'}}},
        {},moment.isoformat())
    assert snapshot['queues']['file_scans']['status']=='attention'


def test_list_operational_alerts_keeps_open_incidents_separate_from_history(monkeypatch):
    calls=[]
    class Cursor:
        def __init__(self,rows):self.rows=rows
        def sort(self,order):return self
        def limit(self,limit):
            assert limit==100
            return self
        async def to_list(self,limit):return self.rows
    class Alerts:
        def find(self,query,projection):
            calls.append(query)
            if query=={'status':{'$in':['open','acknowledged']}}:
                return Cursor([{'id':'open-incident','status':'open'}])
            if query=={'status':'resolved'}:
                return Cursor([{'id':'resolved-history','status':'resolved'}])
            raise AssertionError('List must scope active and resolved separately')
    monkeypatch.setattr(operational_alerts,'db',SimpleNamespace(operational_alerts=Alerts()))
    async def permit(*args,**kwargs):return None
    monkeypatch.setattr(operational_alerts,'_authorize_read',permit)
    rows=asyncio.run(operational_alerts.list_operational_alerts({'id':'admin'}))
    assert [row['id'] for row in rows]==['open-incident','resolved-history']
    assert len(calls)==2



def test_status_scope_and_security_do_not_disclose_internal_checks():
    import service_status as status

    def scope(role, **kwargs):
        return asyncio.run(status.visible_services(dict(id='u',roles=[role],**kwargs)))

    client = scope('customer', grants=['cms.write','operations.alerts.read'])
    assert client == {'platform','shop','assistant'}
    assert 'seo' in scope('marketing') and 'wallet' not in scope('marketing')
    assert 'support' in scope('technician') and 'seo' not in scope('technician')
    assert 'wallet' in scope('accountant_read_only') and 'support' not in scope('accountant_read_only')
    assert 'backups' not in scope('admin')
    assert scope('super_admin', _session={'mfa_verified':True}) == status.ALL
    assert 'database' not in scope('super_admin', _session={'mfa_verified':True},denials=['operations.alerts.read'])
    assert status.security({'email_verified':True,'mfa_enabled':True,'recovery_code_hashes':['secret']}) == {
        'email':True,'mfa':True,'recovery':True,'session':False}
    assert status.worst(status.project({},client)) == 'warning'


def test_status_timeline_scopes_incidents_and_never_assumes_recovery():
    import service_status as status
    from datetime import timedelta
    start = datetime(2026,12,10,tzinfo=timezone.utc)

    def sample(minute, healthy=False):
        return {'at':(start+timedelta(minutes=minute)).isoformat(),'services':{
            'platform':status.result(),'seo':status.result('unavailable','offline'),
            'shop':status.result() if healthy else status.result('warning','slow',1400)}}

    rows = [sample(0),sample(1),sample(2,True),sample(3),sample(9,True)]
    end = start+timedelta(minutes=10)
    report = status.timeline(rows,{'platform','shop'},end)
    assert report['operational']==2 and report['samples']==5
    assert len(report['gaps'])==1 and len(report['incidents'])==2
    latest,first = report['incidents']
    assert first['resolved'] and first['until']==rows[2]['at']
    assert first['last']==rows[1]['at']
    assert not latest['resolved'] and latest['until'] is None
    assert 'seo' not in str(report)
    assert status.timeline(rows,{'seo'},end)['operational']==0


def test_status_uses_queue_thresholds_and_keeps_worst_outage(monkeypatch):
    import service_status as status
    items={'payments':status.result('unavailable','timeout')}
    status.apply_metrics(items,{'backup_health':'failed','failed_payments':1,
        'queues':{'ai':{'count':2000}}}, {'storage':{'status':'ready'}},status.now())
    assert items['payments']==status.result('unavailable','timeout')
    assert items['assistant']['reason']=='queue'
    assert items['backups']['state']=='unavailable'
    assert items['storage']['state']=='operational'
    async def probe():
        return status.result()
    ticks=iter([10,11.1])
    monkeypatch.setattr(status,'time',SimpleNamespace(perf_counter=lambda: next(ticks)))
    assert asyncio.run(status.timed(probe))==status.result('warning','slow',1100)


def test_unconfigured_email_is_a_configuration_warning_not_platform_outage():
    import service_status as status
    dependencies={'email':{'status':'unconfigured'},'storage':{'status':'ready'},'scanner':{'status':'available'}}
    report=status.apply_metrics({'platform':status.result()},{'backup_health':'success'},dependencies,status.now())
    assert report['email']==status.result('warning','not_configured')
    assert report['platform']['state']=='operational'
    assert status.worst(report)=='warning'
    dependencies['email']['status']='unavailable'
    report=status.apply_metrics({}, {'backup_health':'success'},dependencies,status.now())
    assert report['email']==status.result('unavailable','offline')
    assert status.worst(report)=='unavailable'


def test_email_configuration_warning_never_downgrades_a_verified_outage():
    import service_status as status
    report=status.apply_metrics({'email':status.result('unavailable','timeout')},{},
                                {'email':{'status':'unconfigured'}},status.now())
    assert report['email']==status.result('unavailable','timeout')


def test_invalid_missing_stale_and_future_samples_return_unknown_without_500(monkeypatch):
    import service_status as status
    from datetime import timedelta
    moment=datetime(2026,12,14,12,0,tzinfo=timezone.utc)
    monkeypatch.setattr(status,'now',lambda:moment)
    class Buckets:
        row=None
        async def find_one(self,*args,**kwargs):return self.row
    buckets=Buckets()
    monkeypatch.setattr(status,'db',SimpleNamespace(operational_error_buckets=buckets))
    async def scope(_user):return {'platform'}
    monkeypatch.setattr(status,'visible_services',scope)
    user={'id':'member','roles':['customer']}
    for stamp in (None,'invalid',42,'2026-12-14T12:00:00',
                  (moment-timedelta(seconds=151)).isoformat(),(moment+timedelta(seconds=1)).isoformat()):
        buckets.row={'at':stamp,'services':{'platform':status.result('unavailable','offline')}}
        report=asyncio.run(status.current(user))
        assert report['stale'] is True and report['state']=='warning'
        assert report['services']['platform']['reason']=='not_checked'
    buckets.row=None
    assert asyncio.run(status.current(user))['at'] is None
    for level in ('operational','unavailable'):
        buckets.row={'at':moment.isoformat(),'services':{'platform':status.result(level,'ok' if level=='operational' else 'offline')}}
        report=asyncio.run(status.current(user))
        assert report['stale'] is False and report['state']==level
