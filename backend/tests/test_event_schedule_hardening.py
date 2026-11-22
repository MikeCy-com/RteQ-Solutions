"""Offline hardening for combined event schedule changes; no customer sends."""
import os
os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_schedule_hardening_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
import event_automations as automations
import event_schedule_acceptance as offers

def test_old_jobs_blocked_after_accepted_revision():
    booking={'id':'booking','event_id':'event','contact_id':'lead','email_key':'person@example.com',
             'status':'registered','privacy_accepted_at':'2026-11-22T12:00:00+00:00',
             'schedule_acceptance_status':'accepted','schedule_response_id':'revision-2'}
    job={'event_id':'event','step_id':'confirmation'}
    contact={'id':'lead','email':'person@example.com'}
    config={'steps':automations.DEFAULT_STEPS}
    assert not automations.delivery_allowed(job,booking,config,contact)
    assert not automations.delivery_allowed({**job,'schedule_response_id':'revision-1'},booking,config,contact)
    assert automations.delivery_allowed({**job,'schedule_response_id':'revision-2'},booking,config,contact)
    assert not automations.delivery_allowed({**job,'schedule_response_id':'revision-2'},
        {**booking,'contact_required':True},config,contact)

def test_original_queue_refuses_changed_bookings():
    for status in ('accepted','pending','declined'):
        assert asyncio.run(automations.schedule_registration({'schedule_acceptance_status':status})) is False
    assert asyncio.run(automations.schedule_registration({'contact_required':True})) is False

def test_accepting_durably_marks_notification_work(monkeypatch):
    session={'id':'slot','starts_at':(datetime.now(timezone.utc)+timedelta(days=6)).isoformat(),
             'location':{'en':'Limassol'},'capacity':20}
    booking={'id':'booking','event_id':'event','contact_id':'lead','session_id':'slot',
             'status':'registered','contact_signature':'signature','schedule_acceptance_status':'pending'}
    regs=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)),
                         count_documents=AsyncMock(return_value=1))
    monkeypatch.setattr(offers,'db',SimpleNamespace(event_registrations=regs,
        crm_activities=SimpleNamespace(insert_one=AsyncMock())))
    monkeypatch.setattr(offers,'rate_limit',AsyncMock())
    monkeypatch.setattr(offers,'valid_offer',AsyncMock(return_value=(booking,session)))
    result=asyncio.run(offers.respond_to_schedule_offer(
        offers.OfferDecision(token='a'*43,decision='accept'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['accepted'] is True
    assert result['confirmation_sent'] is False
    assert regs.update_one.await_count == 1
    changes=regs.update_one.await_args.args[1]['$set']
    assert changes['schedule_notification_pending'] is True
    assert changes['schedule_response_id']
    assert changes['session_snapshot'] == session

def test_interrupted_offer_quarantine_without_resend(monkeypatch):
    updates=AsyncMock(return_value=SimpleNamespace(modified_count=2))
    monkeypatch.setattr(offers,'db',SimpleNamespace(
        event_registrations=SimpleNamespace(update_many=updates)))
    assert asyncio.run(offers.quarantine_interrupted_schedule_offers()) == 2
    query,change=updates.await_args.args
    assert query['schedule_offer.delivery_status']=='sending'
    assert change['$set']['schedule_offer.delivery_status']=='needs_review'
    assert change['$set']['schedule_offer.review_reason']=='smtp_outcome_unknown'

def test_approving_offer_requires_admin_role(monkeypatch):
    monkeypatch.setattr(offers,'require',AsyncMock())
    with pytest.raises(HTTPException) as err:
        asyncio.run(offers.approve_schedule_offer('booking',
            offers.OfferApproval(note='Review updated schedule'),
            user={'id':'staff','roles':['marketing_manager']}))
    assert err.value.status_code == 403
