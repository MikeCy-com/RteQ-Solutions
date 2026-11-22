"""Offline contract tests: no customer emails, SMS, network, or fake campaign dispatch."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_automation_contract')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
from datetime import datetime, timezone
import pytest
from fastapi import HTTPException
from event_automations import (
    DEFAULT_STEPS, Step, check_steps, render, registration_values,
    schedule_time, delivery_allowed
)

def test_default_automation_has_operational_messages_and_no_active_sales_campaign():
    assert {s['id'] for s in DEFAULT_STEPS} >= {'confirmation','reminder_24h','pre_event_tips'}
    assert all(s['kind']=='operational' for s in DEFAULT_STEPS if s['enabled'])
    assert not any(s['kind']=='marketing' and s['enabled'] for s in DEFAULT_STEPS)

def test_templates_use_only_registration_variables():
    assert render('Hello {{name}} - {{event}} at {{location}}', {
        'name':'Registered Name','event':'Training Event','location':'Limassol'
    })=='Hello Registered Name - Training Event at Limassol'
    import event_automations
    with pytest.raises(HTTPException):
        event_automations.validate_template('Hello {{invented_offer}}')
    with pytest.raises(HTTPException):
        event_automations.validate_template('Hello {{name')

def test_personalization_uses_actual_registration_name_and_cyprus_summer_time():
    values=registration_values(
        {'full_name':'Old CRM Name','business_name':'Workshop X'},
        {'title':{'en':'RTEQ Workshop','el':'Εργαστήριο RTEQ'}},
        {'starts_at':'2027-07-15T10:30:00+03:00',
         'location':{'en':'Limassol','el':'Λεμεσός'}},'el',
        {'full_name':'Actual Registrant'})
    assert values['name']=='Actual Registrant'
    assert values['event']=='Εργαστήριο RTEQ'
    assert values['location']=='Λεμεσός'
    assert values['date']=='15/07/2027'
    assert values['time']=='10:30'

def test_session_relative_reminder_dates_and_timezone():
    result=schedule_time('2027-01-15T11:00:00+02:00',24)
    assert result==datetime(2027,1,14,9,0,tzinfo=timezone.utc)
    assert schedule_time('not-a-date',24) is None

def test_cancellation_or_wrong_contact_blocks_delivery():
    job={'event_id':'event-1','step_id':'confirmation'}
    registration={'event_id':'event-1','status':'registered','contact_id':'lead-1','email_key':'person@example.com',
                  'privacy_accepted_at':'2026-11-22T10:00:00+00:00'}
    contact={'id':'lead-1','email':'person@example.com'}
    config={'steps':DEFAULT_STEPS}
    assert delivery_allowed(job,registration,config,contact)
    assert not delivery_allowed(job,{**registration,'contact_required':True},config,contact)
    # Recording a completed staff call must not imply customer acceptance.
    assert not delivery_allowed(job,{**registration,'contact_required':False,
                                    'schedule_acceptance_status':'pending'},config,contact)
    assert not delivery_allowed(job,{**registration,'schedule_acceptance_status':'declined'},config,contact)
    assert not delivery_allowed({**job,'schedule_response_id':'older'},
        {**registration,'schedule_response_id':'newer','schedule_acceptance_status':'accepted'},config,contact)
    assert not delivery_allowed(job,{**registration,'status':'cancelled'},config,contact)
    assert not delivery_allowed(job,{**registration,'event_id':'event-2'},config,contact)
    assert not delivery_allowed(job,registration,config,{**contact,'id':'different-lead'})
    assert not delivery_allowed(job,registration,config,{**contact,'email':''})
    assert not delivery_allowed({**job,'step_id':'pre_event_tips'},registration,config,contact)

def test_marketing_cannot_be_enabled_until_verified_consent_workflow_exists():
    with pytest.raises(HTTPException):
        check_steps([Step(**{**DEFAULT_STEPS[2],'enabled':True})])
    with pytest.raises(HTTPException):
        check_steps([Step(**{**DEFAULT_STEPS[0],'channel':'sms'})])

def test_stale_send_cutoff_is_five_minutes_and_timezone_aware():
    from datetime import timedelta
    from event_automations import stale_send_cutoff
    clock=datetime(2027,1,3,12,0,tzinfo=timezone.utc)
    assert stale_send_cutoff(clock)==(clock-timedelta(minutes=5)).isoformat()

def test_interrupted_send_is_quarantined_not_retried(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import event_automations
    class Result:
        modified_count=2
    mock=AsyncMock(return_value=Result())
    from types import SimpleNamespace
    monkeypatch.setattr(event_automations,'db',SimpleNamespace(event_automation_jobs=SimpleNamespace(update_many=mock)))
    assert asyncio.run(event_automations.quarantine_stale_sends())==2
    args,kwargs=mock.call_args
    assert args[0]['status']=='sending'
    assert args[0]['updated_at']['$lte']
    assert args[1]['$set']['status']=='needs_review'
    assert args[1]['$set']['review_reason']=='worker_interrupted_delivery_unknown'
    assert 'pending' not in str(args[1])


def test_accepted_schedule_creates_revision_specific_jobs_without_reopening_old_mail(monkeypatch):
    import asyncio
    from datetime import timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import event_automations as module

    starts=(datetime.now(timezone.utc)+timedelta(days=5)).isoformat()
    session={'id':'slot','starts_at':starts,
             'ends_at':(datetime.now(timezone.utc)+timedelta(days=5,hours=1)).isoformat(),
             'location':{'en':'Limassol','el':'Λεμεσός'}}
    record={'id':'reg','event_id':'event','session_id':'slot','contact_signature':'rev-123',
            'schedule_responded_at':datetime.now(timezone.utc).isoformat(),
            'schedule_response_id':'accepted-revision-1',
            'session_snapshot':session,'status':'registered',
            'schedule_acceptance_status':'accepted','contact_required':False}
    jobs=SimpleNamespace(update_one=AsyncMock())
    events=SimpleNamespace(find_one=AsyncMock(return_value={
        'publication':{'event_status':'scheduled','event_sessions':[session]}}))
    monkeypatch.setattr(module,'db',SimpleNamespace(events=events,event_automation_jobs=jobs))
    monkeypatch.setattr(module,'get_config',AsyncMock(return_value={'steps':module.DEFAULT_STEPS}))
    assert asyncio.run(module.schedule_accepted_revision(record))
    keys=[call.args[0]['delivery_key'] for call in jobs.update_one.await_args_list]
    assert set(keys)=={'event:reg:accepted:accepted-revision-1:confirmation',
                      'event:reg:accepted:accepted-revision-1:reminder_24h'}
    assert all(call.kwargs['upsert'] is True and
               call.args[1]['$setOnInsert']['schedule_response_id']=='accepted-revision-1'
               for call in jobs.update_one.await_args_list)

    jobs.update_one.reset_mock()
    assert not asyncio.run(module.schedule_accepted_revision({
        **record,'schedule_acceptance_status':'pending'}))
    assert not asyncio.run(module.schedule_accepted_revision({
        **record,'schedule_responded_at':'invalid-date'}))
    assert not asyncio.run(module.schedule_accepted_revision({
        **record,'session_snapshot':{**session,'starts_at':'2020-01-01T00:00:00+00:00'}}))
    jobs.update_one.assert_not_awaited()


def test_revised_schedule_confirmation_is_explicit_bilingual_and_not_promotional():
    from event_automations import accepted_schedule_confirmation
    values={'name':'Alex','event':'Workshop','location':'Limassol',
            'date':'12/12/2026','time':'17:30'}
    en_subject,en_body=accepted_schedule_confirmation(values,'en')
    el_subject,el_body=accepted_schedule_confirmation(values,'el')
    assert 'Updated event schedule confirmed' in en_subject
    assert '12/12/2026 at 17:30' in en_body
    assert 'Limassol' in en_body and 'Alex' in en_body
    assert 'Επιβεβαίωση νέου προγράμματος' in el_subject
    assert '12/12/2026, ώρα 17:30' in el_body
    assert 'Alex' in el_body and 'Workshop' in el_body
    assert 'unsubscribe' not in en_body.lower()  # transactional, not a sales campaign
