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


def test_scanner_outage_with_pending_private_files_notifies_admins_without_file_data():
    moment=datetime(2026,11,22,18,0,tzinfo=timezone.utc)
    metrics={'file_scanner_ready':False,'queues':{
        'file_scans':{'count':2,'oldest_at':'2026-11-22T17:58:00+00:00'},
    }}
    alerts=operational_alerts.active_alerts(metrics,moment)
    blocked=[alert for alert in alerts if alert['alert_key']=='file_scanner_unavailable']
    assert len(blocked)==1
    assert blocked[0]['observed_value']==2
    assert blocked[0]['action_path'].startswith('/workspace/settings')
    assert all(secret not in blocked[0]['summary'].lower()
               for secret in ('email','filename','password','token','customer'))
    recovered=operational_alerts.active_alerts({**metrics,'file_scanner_ready':True},moment)
    assert not any(alert['alert_key']=='file_scanner_unavailable' for alert in recovered)
    empty=operational_alerts.active_alerts({'file_scanner_ready':False,
        'queues':{'file_scans':{'count':0,'oldest_at':None}}},moment)
    assert empty==[]
