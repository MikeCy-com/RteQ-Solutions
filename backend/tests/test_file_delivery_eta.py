"""Historical, conservative customer ETAs. No provider information leaves API."""
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import asyncio
import pytest

import file_delivery_eta as eta

NOW=datetime(2026,11,24,12,0,tzinfo=timezone.utc)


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
    row=active()
    progress=asyncio.run(eta.customer_progress(row,[],SimpleNamespace(file_orders=FakeCollection())))
    assert progress['stage']=='processing'
    assert progress['delivery']['status']=='estimated'
    assert 'winols' not in str(progress).lower()
    assert 'assigned_user_id' not in str(progress).lower()
