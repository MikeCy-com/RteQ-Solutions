"""No live messages; verify scheduling review and audit lifecycle."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_event_schedule_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from datetime import datetime, timezone
import event_rescheduling as review
import operational_alerts

def test_event_schedule_changes_detect_venue_time_removal_and_cancellation():
    original={'id':'city','starts_at':'2027-01-20T12:00:00+02:00',
              'ends_at':'2027-01-20T13:00:00+02:00',
              'location':{'en':'Limassol','el':'Λεμεσός'}}
    assert review.appointment_change(original,dict(original)) is None
    assert review.appointment_change(original,{**original,'starts_at':'2027-01-20T14:00:00+02:00'})=='session_changed'
    assert review.appointment_change(original,{**original,'location':{'en':'Nicosia','el':'Λευκωσία'}})=='session_changed'
    assert review.appointment_change(original,None)=='session_removed'
    assert review.appointment_change(original,original,'scheduled','cancelled')=='event_cancelled'

def test_changed_publication_flags_real_registrations_and_quarantines_queued_emails(monkeypatch):
    original={'id':'slot','starts_at':'2027-01-20T12:00:00+02:00',
              'location':{'en':'Limassol','el':'Λεμεσός'}}
    changed={**original,'starts_at':'2027-01-20T13:00:00+02:00'}
    async def rows():
        yield {'id':'registered-1','status':'registered','session_id':'slot',
               'session_snapshot':original,'event_id':'event-one'}
    class Registrations:
        def __init__(self):self.operations=[]
        def find(self,*args,**kwargs):return rows()
        async def update_one(self,query,update):
            self.operations.append((query,update))
            return SimpleNamespace(modified_count=1)
    contacts=Registrations()
    jobs=SimpleNamespace(update_many=AsyncMock())
    monkeypatch.setattr(review,'db',SimpleNamespace(event_registrations=contacts,event_automation_jobs=jobs))
    assert asyncio.run(review.reconcile_published_event('event-one',
        {'event_status':'scheduled','event_sessions':[original]},
        {'event_status':'scheduled','event_sessions':[changed]}))==1
    query,changes=contacts.operations[0]
    assert query['id']=='registered-1'
    assert query['contact_signature']['$ne']
    assert changes['$set']['contact_required'] is True
    assert changes['$set']['contact_reason']=='session_changed'
    assert changes['$set']['schedule_acceptance_status']=='pending'
    assert 'schedule_offer' in changes['$unset']
    assert 'schedule_response_id' in changes['$unset']
    assert changes['$set']['schedule_notification_pending'] is False
    assert changes['$set'].get('session_snapshot') is None
    jobs.update_many.assert_awaited_once()
    assert jobs.update_many.await_args.args[0]['registration_id']=='registered-1'
    assert jobs.update_many.await_args.args[1]['$set']['status']=='needs_review'

def test_first_publication_with_no_existing_appointments_does_not_create_work(monkeypatch):
    async def broken(*args,**kwargs):raise AssertionError('No customer data access expected')
    monkeypatch.setattr(review,'db',SimpleNamespace(event_registrations=SimpleNamespace(find=broken)))
    assert asyncio.run(review.reconcile_published_event('new-event',None,{'event_sessions':[]}))==0

def test_operations_monitor_event_contact_and_ambiguous_email_backlogs():
    moment=datetime(2026,11,22,12,0,tzinfo=timezone.utc)
    metrics={'api_errors':0,'auth_failures':0,'failed_payments':0,'queues':{},
             'event_contact_required':2,'event_delivery_review':3}
    alerts=operational_alerts.active_alerts(metrics,moment)
    assert {a['alert_key'] for a in alerts}=={'event_schedule_contacts','event_email_delivery_review'}
    assert all('name' not in a and 'email' not in a for a in alerts)
    assert all(a['action_path'].startswith('/workspace/') for a in alerts)

def test_withdrawn_or_archived_event_requires_contact_without_fake_session():
    from event_rescheduling import publication_for_followup,appointment_change
    session={'id':'one','starts_at':'2027-02-01T10:00:00+02:00',
             'location':{'en':'Limassol','el':'Λεμεσός'}}
    for action in ('withdraw','archive'):
        pub=publication_for_followup(action,None)
        assert pub['event_status']=='cancelled'
        assert pub['event_sessions']==[]
        assert appointment_change(session,None,'scheduled',pub['event_status'])=='event_cancelled'
    assert publication_for_followup('publish',{'event_sessions':[session]})=={'event_sessions':[session]}


def test_reconciliation_retry_backlog_has_privacy_safe_operator_alert():
    alerts=operational_alerts.active_alerts({
        'event_reconciliation_pending':2,'queues':{},
    },datetime(2026,11,22,12,0,tzinfo=timezone.utc))
    matching=[a for a in alerts if a['alert_key']=='event_publication_reconciliation_pending']
    assert len(matching)==1
    alert=matching[0]
    assert alert['observed_value']==2
    assert alert['action_path']=='/workspace/website'
    assert all(private not in alert['summary'].lower() for private in ('email','token','password'))



def test_event_capacity_cannot_be_reduced_below_existing_bookings(monkeypatch):
    from fastapi import HTTPException
    class Registrations:
        def __init__(self,booked):self.booked=booked;self.queries=[]
        def aggregate(self,pipeline):
            self.queries.append(pipeline)
            return SimpleNamespace(to_list=lambda count:asyncio.sleep(
                0,result=[{'_id':'session-one','booked':self.booked}]))
    regs=Registrations(3)
    monkeypatch.setattr(review,'db',SimpleNamespace(event_registrations=regs))
    slots=[{'id':'session-one','capacity':2}]
    try:
        asyncio.run(review.ensure_published_capacity('event-one',slots))
        raise AssertionError('Publishing with fewer seats than confirmed bookings was accepted')
    except HTTPException as exc:
        assert exc.status_code==409
        assert exc.detail['code']=='EVENT_CAPACITY_BELOW_BOOKINGS'
    assert regs.queries[0][0]['$match']['event_id']=='event-one'
    regs.booked=2
    assert asyncio.run(review.ensure_published_capacity('event-one',slots)) is None
    count=len(regs.queries)
    assert asyncio.run(review.ensure_published_capacity('event-one',[{'id':'session-one','capacity':0}])) is None
    assert len(regs.queries)==count
