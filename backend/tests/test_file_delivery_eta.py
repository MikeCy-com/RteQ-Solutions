"""Historical, conservative customer ETAs. No provider information leaves API."""
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import asyncio
import pytest

import file_delivery_eta as eta

NOW=datetime(2026,11,24,12,0,tzinfo=timezone.utc)

@pytest.fixture(autouse=True)
def fixed_eta_clock(monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls,tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)
    monkeypatch.setattr(eta,'datetime',FixedClock)


def sample(service='s1',hours=20,tech='t1',days_ago=3):
    finish=NOW-timedelta(days=days_ago)
    start=finish-timedelta(hours=hours)
    return {'id':f'order-{days_ago}-{hours}','assigned_user_id':tech,
        'submitted_at':start.isoformat(),'status':'fulfilled',
        'items':[{'service_id':service,'state':'fulfilled','fulfilled_at':finish.isoformat()}]}


def active(service='s1',tech='t1',hours_ago=1):
    return {'id':'current','status':'working','assigned_user_id':tech,
        'submitted_at':(NOW-timedelta(hours=hours_ago)).isoformat(),
        'items':[{'service_id':service,'state':'working'}]}


def test_eta_uses_slow_tail_and_additional_buffer_not_mean():
    history=[sample(hours=15+i*2,days_ago=i+1) for i in range(8)]
    result=eta.estimate_delivery(active(),history,NOW)
    assert result['status']=='estimated'
    assert result['basis']=='technician_history'
    due=eta.parse_timestamp(result['estimated_by'])
    # 90th percentile=29 h, buffer and 35% => over 50 h, rounded to 6.
    assert due>=NOW+timedelta(hours=48)
    assert result['estimated_from']<result['estimated_by']


def test_no_fabricated_estimate_with_sparse_history():
    history=[sample(hours=3,days_ago=i+1) for i in range(7)]
    assert eta.estimate_delivery(active(),history,NOW)['status']=='being_confirmed'


def test_fallback_to_service_history_when_technician_has_no_samples():
    history=[sample(tech='someone-else',hours=6,days_ago=i+1) for i in range(17)]
    result=eta.estimate_delivery(active(tech='new-technician'),history,NOW)
    assert result['status']=='estimated'
    assert result['basis']=='service_history'
    assert eta.parse_timestamp(result['estimated_by'])>=NOW+timedelta(hours=35)


def test_no_sliding_deadline_or_past_time_promise():
    old=active(hours_ago=100)
    history=[sample(hours=3,days_ago=i+1) for i in range(16)]
    assert eta.estimate_delivery(old,history,NOW)['status']=='needs_update'


def test_multiple_services_cannot_optimistically_overlap():
    old=active()
    old['items'].append({'service_id':'s2','state':'working'})
    history=[sample('s1',hours=24,days_ago=i+1) for i in range(16)]
    history += [sample('s2',hours=28,days_ago=i+1) for i in range(16)]
    single=eta.estimate_delivery(active(),history,NOW)
    combined=eta.estimate_delivery(old,history,NOW)
    assert combined['status']=='estimated'
    assert eta.parse_timestamp(combined['estimated_by'])>eta.parse_timestamp(single['estimated_by'])+timedelta(hours=24)


def test_held_or_revising_orders_do_not_show_invented_due_date():
    for status in ['on_hold','revision_requested']:
        order=active()
        order['status']=status
        assert eta.estimate_delivery(order,[],NOW)['status']=='being_reviewed'


def test_customer_progress_has_no_search_or_vendor_fields():
    class FakeCursor:
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return [sample(days_ago=i+1) for i in range(17)]
    class FakeCollection:
        def find(self,query,projection):
            assert 'winols_search_jobs' not in query
            assert projection.get('customer_name') is None
            return FakeCursor()
    class FakeJobs:
        def find(self,query,projection):
            assert query['status']=={'$in':['no_match','failed']}
            return FakeCursorEmpty()
    class FakeCursorEmpty:
        def limit(self,*args):return self
        async def to_list(self,*args):return []
    row=active()
    progress=asyncio.run(eta.customer_progress(row,[],SimpleNamespace(
        file_orders=FakeCollection(),winols_search_jobs=FakeJobs())))
    assert progress['stage']=='processing'
    assert progress['delivery']['status']=='estimated'
    assert 'winols' not in str(progress).lower()
    assert 'assigned_user_id' not in str(progress).lower()


def test_unverified_possible_match_never_shortens_customer_eta():
    history=[sample(hours=60,days_ago=i+1) for i in range(17)]
    current=active()
    current['items'][0]['id']='current-item'
    regular=eta.estimate_delivery(current,history,NOW)
    assert eta.estimate_delivery(current,history,NOW,verified_items=set(),
        history_verified={('order-1','item-1')})==regular


def test_verified_match_needs_completed_matched_history_to_shorten_eta():
    history=[sample(hours=60,days_ago=i+1) for i in range(17)]
    for i,entry in enumerate(history):
        entry['id']='history-'+str(i)
        entry['items'][0]['id']='item-'+str(i)
    current=active()
    current['items'][0]['id']='current-item'
    baseline=eta.estimate_delivery(current,history,NOW)
    # Staff verification alone cannot manufacture a shorter ETA.
    sparse={('history-'+str(i),'item-'+str(i)) for i in range(3)}
    still=eta.estimate_delivery(current,history,NOW,verified_items={'current-item'},
                                history_verified=sparse)
    assert still['estimated_by']==baseline['estimated_by']
    # With adequate independent matched delivery history, future estimates
    # may use actual matched-job duration, never vendor similarity alone.
    for i,entry in enumerate(history[:10]):
        entry['items'][0]['fulfilled_at']=(
            eta.parse_timestamp(entry['submitted_at'])+timedelta(hours=10)).isoformat()
    evidence={('history-'+str(i),'item-'+str(i)) for i in range(10)}
    shorter=eta.estimate_delivery(current,history,NOW,verified_items={'current-item'},
                                  history_verified=evidence)
    assert shorter['status']=='estimated'
    assert eta.parse_timestamp(shorter['estimated_by']) < eta.parse_timestamp(baseline['estimated_by'])
    assert eta.parse_timestamp(shorter['estimated_by']) >= NOW+timedelta(hours=22)


def test_no_match_hides_optimistic_window_but_never_reveals_provider():
    class Past:
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return [sample(days_ago=i+1) for i in range(17)]
    class CurrentJobs:
        def __init__(self):self.query={}
        def find(self,query,projection):
            self.query=query
            return self
        def limit(self,*args):return self
        async def to_list(self,*args):
            return [{'action_status':'open'}]
    class PastOrders:
        def find(self,*args):return Past()
    jobs=CurrentJobs()
    row=active()
    progress=asyncio.run(eta.customer_progress(row,[],SimpleNamespace(
        file_orders=PastOrders(),winols_search_jobs=jobs)))
    assert progress['stage']=='processing'
    assert progress['delivery']['status']=='being_reviewed'
    assert progress['delivery']['estimated_by'] is None
    assert 'winols' not in str(progress).lower()
    assert 'no_match' not in str(progress).lower()
    assert jobs.query['status']=={'$in':['no_match','failed']}


def test_resolved_no_match_only_uses_manual_completion_history():
    rows=[sample(hours=72,days_ago=i+4) for i in range(18)]
    for i,row in enumerate(rows):
        row['id']='manual-history-'+str(i)
        row['items'][0]['id']='manual-item-'+str(i)
    current=active()
    class History:
        def find(self,query,projection):return self
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return rows
    class JobsCursor:
        def __init__(self,query):self.query=query
        def limit(self,*args):return self
        async def to_list(self,*args):
            if isinstance(self.query.get('order_id'),str):
                return [{'action_status':'resolved'}]
            return [{'order_id':'manual-history-'+str(i),
                'item_id':'manual-item-'+str(i)} for i in range(18)]
    class Jobs:
        def find(self,query,projection):return JobsCursor(query)
    progress=asyncio.run(eta.customer_progress(current,[],SimpleNamespace(
        file_orders=History(),winols_search_jobs=Jobs())))
    assert progress['stage']=='processing'
    assert progress['delivery']['status']=='estimated'
    assert eta.parse_timestamp(progress['delivery']['estimated_by'])>NOW+timedelta(hours=60)
    assert 'no_match' not in str(progress)


def test_eta_waits_for_technician_assignment():
    order=active()
    order.pop('assigned_user_id')
    history=[sample(hours=8,days_ago=i+1) for i in range(20)]
    result=eta.estimate_delivery(order,history,NOW)
    assert result['status']=='being_confirmed'
    assert result['estimated_by'] is None


def test_older_pending_jobs_extend_customer_estimate_conservatively():
    history=[sample(hours=16,days_ago=i+1) for i in range(18)]
    order=active()
    empty=eta.estimate_delivery(order,history,NOW,backlog_count=0)
    busy=eta.estimate_delivery(order,history,NOW,backlog_count=4)
    assert empty['status']==busy['status']=='estimated'
    assert eta.parse_timestamp(busy['estimated_by']) >= (
        eta.parse_timestamp(empty['estimated_by'])+timedelta(hours=48))


def test_customer_progress_counts_only_older_jobs_for_same_technician():
    class History:
        query=None
        def find(self,query,projection):return self
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):
            return [sample(hours=16,days_ago=i+1) for i in range(19)]
        async def count_documents(self,query):
            self.query=query
            return 3
    class Empty:
        def find(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return []
    orders=History()
    progress=asyncio.run(eta.customer_progress(
        active(),[],SimpleNamespace(file_orders=orders,winols_search_jobs=Empty())))
    assert progress['delivery']['status']=='estimated'
    assert orders.query['assigned_user_id']=='t1'
    assert orders.query['id']=={'$ne':'current'}
    assert orders.query['submitted_at']=={'$lt':active()['submitted_at']}


def test_unknown_workload_fails_closed_without_a_short_time_promise():
    class History:
        def find(self,*args):return self
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):
            return [sample(hours=16,days_ago=i+1) for i in range(19)]
        async def count_documents(self,query):raise RuntimeError('Mongo temporary failure')
    class Empty:
        def find(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return []
    progress=asyncio.run(eta.customer_progress(active(),[],SimpleNamespace(
        file_orders=History(),winols_search_jobs=Empty())))
    assert progress['delivery']['status']=='being_confirmed'
    assert progress['delivery']['estimated_by'] is None


def test_customer_eta_refuses_an_implausibly_short_remaining_window():
    history=[sample(hours=2,days_ago=i+1) for i in range(18)]
    order=active(hours_ago=30)
    projected=eta.estimate_delivery(order,history,NOW)
    assert projected['status']=='needs_update'
    assert projected['estimated_by'] is None


def test_very_long_technician_queue_requires_manual_delivery_confirmation():
    class History:
        def find(self,*args):return self
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):
            return [sample(hours=16,days_ago=i+1) for i in range(19)]
        async def count_documents(self,query):return 35
    class Empty:
        def find(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return []
    projected=asyncio.run(eta.customer_progress(
        active(),[],SimpleNamespace(file_orders=History(),winols_search_jobs=Empty())))
    assert projected['delivery']['status']=='being_confirmed'
    assert projected['delivery']['estimated_by'] is None
