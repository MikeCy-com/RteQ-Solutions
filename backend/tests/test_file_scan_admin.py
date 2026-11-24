"""Pure checks for safe failed-file-scan review and bounded manual retries."""
import os
import asyncio
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_scan_admin_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

import file_scan_admin
from file_scan_admin import MAX_MANUAL_RETRIES, RetryFileScan, failed_scan_query, failed_scan_summary, manual_retry_query


def test_failed_scan_review_only_selects_failed_jobs_and_caps_retries():
    assert failed_scan_query() == {'state': 'failed'}
    query = manual_retry_query('job-1')
    assert {'id': 'job-1'} in query['$and']
    assert {'manual_retry_count': {'$lt': MAX_MANUAL_RETRIES}} in query['$and'][2]['$or']


def test_failed_scan_summary_omits_customer_and_file_content():
    summary = failed_scan_summary({
        'id': 'job-1', 'asset_id': 'asset-1', 'customer_id': 'customer-secret',
        'original_filename': 'private.bin', 'storage_path': 'private/object', 'data': b'private',
        'failed_at': '2026-10-23T10:00:00+00:00', 'attempts': 8,
        'last_error_code': 'ScannerTimeout',
    })
    assert summary == {
        'id': 'job-1', 'asset_id': 'asset-1', 'asset_kind': 'file_asset', 'failed_at': '2026-10-23T10:00:00+00:00',
        'attempts': 8, 'last_error_code': 'ScannerTimeout', 'manual_retry_count': 0,
        'manual_retry_limit': 3, 'retryable': True,
    }
    assert not {'customer_id', 'original_filename', 'storage_path', 'data'} & summary.keys()


def test_failed_scan_summary_disables_retry_after_limit():
    summary = failed_scan_summary({'id': 'job-2', 'manual_retry_count': 3})
    assert summary['manual_retry_count'] == MAX_MANUAL_RETRIES
    assert summary['retryable'] is False


def test_file_scan_retry_requires_a_bounded_reason():
    assert RetryFileScan(reason='Scanner database repaired').reason == 'Scanner database repaired'
    with pytest.raises(ValidationError):
        RetryFileScan(reason='short')
    with pytest.raises(ValidationError):
        RetryFileScan(reason='x' * 501)


class FakeCursor:
    def __init__(self,items):self.items=items
    def sort(self,*args):return self
    def limit(self,*args):return self
    async def to_list(self,limit):return self.items[:limit]


def test_file_scan_summary_counts_backlog_and_expired_leases(monkeypatch):
    class Collection:
        async def count_documents(self,query):
            if 'lease_until' in query:return 2
            return {'pending':3,'pending_retry':1,'processing':4,'failed':2,'processed':24,'skipped':1}[query['state']]
        def find(self,query,projection):
            assert 'storage_path' not in projection and 'original_filename' not in projection
            return FakeCursor([{'created_at':'2026-11-24T07:00:00+00:00'}])
    monkeypatch.setattr(file_scan_admin,'db',SimpleNamespace(file_scan_jobs=Collection()))
    result=asyncio.run(file_scan_admin.scan_queue_summary())
    assert result['backlog']==8
    assert result['states']['failed']==2
    assert result['states']['processed']==24
    assert result['expired_leases']==2
    assert result['oldest_queued_at']=='2026-11-24T07:00:00+00:00'


def test_retry_denied_if_attachment_no_longer_quarantined(monkeypatch):
    class Jobs:
        async def find_one(self,*args,**kwargs):
            return {'id':'job-1','asset_id':'file-1','asset_kind':'customer_document','attempts':8}
        async def update_one(self,*args,**kwargs):
            pytest.fail('Must not retry clean or deleted assets')
    class Assets:
        async def find_one(self,*args,**kwargs):return None
    class DB:
        file_scan_jobs=Jobs()
        customer_documents=Assets()
        def __getitem__(self,key):return getattr(self,key)
    async def permit(*args):return None
    monkeypatch.setattr(file_scan_admin,'db',DB())
    monkeypatch.setattr(file_scan_admin,'require',permit)
    monkeypatch.setattr(file_scan_admin,'scanner_configured',
        lambda:pytest.fail('Must validate asset state before scanner readiness'))
    with pytest.raises(Exception) as exc:
        asyncio.run(file_scan_admin.retry_failed_file_scan(
            'job-1',RetryFileScan(reason='Scanner connection repaired'),{'id':'admin-1'}))
    assert exc.value.status_code==409
    assert exc.value.detail['code']=='SCAN_ASSET_CHANGED'


def test_retry_rejects_unavailable_scanner_without_modifying_job(monkeypatch):
    class Jobs:
        async def find_one(self,*args,**kwargs):
            return {'id':'job-1','asset_id':'file-1','asset_kind':'file_asset','attempts':8}
        async def update_one(self,*args,**kwargs):
            pytest.fail('Cannot queue manual scan while scanner is unavailable')
    class Assets:
        async def find_one(self,*args,**kwargs):return {'id':'file-1'}
    class DB:
        file_scan_jobs=Jobs()
        file_assets=Assets()
        def __getitem__(self,key):return getattr(self,key)
    async def permit(*args):return None
    monkeypatch.setattr(file_scan_admin,'db',DB())
    monkeypatch.setattr(file_scan_admin,'require',permit)
    monkeypatch.setattr(file_scan_admin,'scanner_configured',lambda:False)
    with pytest.raises(Exception) as exc:
        asyncio.run(file_scan_admin.retry_failed_file_scan(
            'job-1',RetryFileScan(reason='Trying repaired scanner'),{'id':'admin-1'}))
    assert exc.value.status_code==503
    assert exc.value.detail['code']=='SCANNER_UNAVAILABLE'


def test_retry_after_quarantine_and_scanner_checks_remains_audited(monkeypatch):
    changes=[]
    class Jobs:
        async def find_one(self,*args,**kwargs):
            return {'id':'job-1','asset_id':'file-1','asset_kind':'ticket_attachment','attempts':8,'manual_retry_count':1}
        async def update_one(self,query,update):
            changes.append((query,update))
            return SimpleNamespace(modified_count=1)
    class Assets:
        async def find_one(self,query,projection):
            assert query['status']=='quarantined'
            assert query['is_deleted']=={'$ne':True}
            return {'id':'file-1'}
    class DB:
        file_scan_jobs=Jobs()
        ticket_attachments=Assets()
        def __getitem__(self,key):return getattr(self,key)
    events=[]
    async def permit(*args):return None
    async def audit(*args,**kwargs):events.append((args,kwargs))
    monkeypatch.setattr(file_scan_admin,'db',DB())
    monkeypatch.setattr(file_scan_admin,'require',permit)
    monkeypatch.setattr(file_scan_admin,'audit',audit)
    monkeypatch.setattr(file_scan_admin,'scanner_configured',lambda:True)
    outcome=asyncio.run(file_scan_admin.retry_failed_file_scan(
        'job-1',RetryFileScan(reason='New scanner signatures loaded'),{'id':'admin-1'}))
    assert outcome['status']=='pending_retry'
    assert changes[0][1]['$set']['attempts']==0
    assert changes[0][1]['$inc']['manual_retry_count']==1
    assert events[0][1]['after']['manual_retry_count']==2
