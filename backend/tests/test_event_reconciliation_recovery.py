"""A publication change must never lose customer follow-up work on worker failure."""
import asyncio
import os
from copy import deepcopy
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_event_reconcile_recovery')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
import event_rescheduling as review


class Events:
    def __init__(self,event):
        self.row=deepcopy(event)
        self.calls=0
    async def find_one(self,query,projection):
        assert query['id']==self.row['id']
        if 'reconciliation_pending' not in self.row:return None
        return deepcopy(self.row)
    async def update_one(self,query,update):
        self.calls+=1
        if self.row.get('reconciliation_pending',{}).get('revision')==query['reconciliation_pending.revision']:
            self.row.pop('reconciliation_pending',None)
            return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


def pending_event(action='publish'):
    publication={'event_status':'scheduled','event_sessions':[{
        'id':'venue-a','starts_at':'2027-01-15T11:00:00Z',
        'location':{'en':'Limassol','el':'Λεμεσός'}}]} if action=='publish' else None
    return {'id':'event-1','publication':publication,
            'reconciliation_pending':{'revision':7,'old_status':'scheduled','action':action}}


def test_successful_recovery_consumes_only_current_revision(monkeypatch):
    events=Events(pending_event())
    captured=[]
    async def reconcile(event_id,old_pub,new_pub):
        captured.append((event_id,old_pub,new_pub))
        return 3
    monkeypatch.setattr(review,'db',SimpleNamespace(events=events))
    monkeypatch.setattr(review,'reconcile_published_event',reconcile)
    assert asyncio.run(review.reconcile_pending_event('event-1'))==3
    assert 'reconciliation_pending' not in events.row
    assert events.calls==1
    assert captured[0][0]=='event-1'
    assert captured[0][1]['event_status']=='scheduled'
    assert captured[0][2]==events.row['publication']


def test_worker_failure_keeps_pending_reconciliation_for_retry(monkeypatch):
    events=Events(pending_event())
    attempts=[]
    async def fail_once(event_id,old_pub,new_pub):
        attempts.append(event_id)
        if len(attempts)==1:raise RuntimeError('temporary database interruption')
        return 2
    monkeypatch.setattr(review,'db',SimpleNamespace(events=events))
    monkeypatch.setattr(review,'reconcile_published_event',fail_once)
    with pytest.raises(RuntimeError,match='temporary database'):
        asyncio.run(review.reconcile_pending_event('event-1'))
    assert 'reconciliation_pending' in events.row
    assert events.calls==0
    assert asyncio.run(review.reconcile_pending_event('event-1'))==2
    assert len(attempts)==2
    assert 'reconciliation_pending' not in events.row


def test_archived_publication_recovery_creates_cancellation_followup(monkeypatch):
    events=Events(pending_event('archive'))
    observed=[]
    async def reconcile(event_id,old_pub,new_pub):
        observed.append((old_pub,new_pub))
        return 1
    monkeypatch.setattr(review,'db',SimpleNamespace(events=events))
    monkeypatch.setattr(review,'reconcile_published_event',reconcile)
    assert asyncio.run(review.reconcile_pending_event('event-1'))==1
    assert observed[0][1]=={'event_status':'cancelled','event_sessions':[]}


def test_newer_publication_revision_is_not_cleared_by_stale_worker(monkeypatch):
    events=Events(pending_event())
    async def concurrent_publish(event_id,old_pub,new_pub):
        events.row['reconciliation_pending']['revision']=8
        return 1
    monkeypatch.setattr(review,'db',SimpleNamespace(events=events))
    monkeypatch.setattr(review,'reconcile_published_event',concurrent_publish)
    assert asyncio.run(review.reconcile_pending_event('event-1'))==1
    assert events.row['reconciliation_pending']['revision']==8
