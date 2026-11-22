"""Offline release regressions for changed event schedules; no customer sends."""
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


def future_session():
    starts = datetime.now(timezone.utc) + timedelta(days=6)
    return {'id': 'slot', 'starts_at': starts.isoformat(),
            'ends_at': (starts + timedelta(hours=1)).isoformat(),
            'location': {'en': 'Limassol', 'el': 'Λεμεσός'}, 'capacity': 20}


def test_revisioned_automation_keys_are_distinct_and_deterministic():
    registration = {'id': 'registration', 'status': 'registered', 'event_id': 'event'}
    initial = automations.event_delivery_key(registration, 'confirmation')
    accepted = {**registration, 'contact_signature': 'a' * 64,
                'schedule_acceptance_status': 'accepted'}
    changed = automations.event_delivery_key(accepted, 'confirmation')
    assert initial == 'event:registration:confirmation'
    assert changed == 'event:registration:confirmation:' + 'a' * 24
    assert changed != initial
    assert automations.event_delivery_key(accepted, 'confirmation') == changed
    assert automations.event_delivery_key({**accepted, 'contact_signature': ''}, 'confirmation') is None


def test_old_notifications_remain_blocked_after_customer_acceptance():
    registration = {'id': 'registration', 'event_id': 'event', 'contact_id': 'contact',
                    'email_key': 'recipient@example.com', 'status': 'registered',
                    'privacy_accepted_at': '2026-11-22T10:00:00+00:00',
                    'contact_signature': 'a' * 64, 'schedule_acceptance_status': 'accepted'}
    contact = {'id': 'contact', 'email': 'recipient@example.com'}
    config = {'steps': automations.DEFAULT_STEPS}
    job = {'event_id': 'event', 'step_id': 'confirmation',
           'delivery_key': 'event:registration:confirmation'}
    assert not automations.delivery_allowed(job, registration, config, contact)
    assert automations.delivery_allowed(
        {**job, 'delivery_key': automations.event_delivery_key(registration, 'confirmation')},
        registration, config, contact)
    assert not automations.delivery_allowed(
        {**job, 'delivery_key': automations.event_delivery_key(registration, 'confirmation')},
        {**registration, 'contact_required': True}, config, contact)


def test_accepted_schedule_queues_new_revision_only(monkeypatch):
    event_jobs = SimpleNamespace(update_one=AsyncMock())
    monkeypatch.setattr(automations, 'db', SimpleNamespace(
        events=SimpleNamespace(find_one=AsyncMock(return_value={'publication': {}})),
        event_automation_jobs=event_jobs))
    monkeypatch.setattr(automations, 'get_config',
                        AsyncMock(return_value={'steps': [automations.DEFAULT_STEPS[0]]}))
    record = {'id': 'registration', 'event_id': 'event', 'session_snapshot': future_session(),
              'schedule_acceptance_status': 'accepted', 'contact_signature': 'a' * 64}
    assert asyncio.run(automations.schedule_registration(record)) is True
    assert event_jobs.update_one.await_count == 1
    assert event_jobs.update_one.await_args.args[0] == {
        'delivery_key': 'event:registration:confirmation:' + 'a' * 24}
    event_jobs.update_one.reset_mock()
    assert asyncio.run(automations.schedule_registration(
        {**record, 'schedule_acceptance_status': 'pending'})) is False
    assert asyncio.run(automations.schedule_registration(
        {**record, 'contact_required': True})) is False
    event_jobs.update_one.assert_not_awaited()


def test_accepting_customer_action_enqueues_new_operational_notice(monkeypatch):
    session = future_session()
    registration = {'id': 'registration', 'event_id': 'event', 'contact_id': 'contact',
                    'session_id': 'slot', 'status': 'registered',
                    'contact_signature': 'a' * 64, 'schedule_acceptance_status': 'pending'}
    regs = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)),
                           count_documents=AsyncMock(return_value=1))
    activities = SimpleNamespace(insert_one=AsyncMock())
    monkeypatch.setattr(offers, 'db', SimpleNamespace(
        event_registrations=regs, crm_activities=activities))
    monkeypatch.setattr(offers, 'rate_limit', AsyncMock())
    monkeypatch.setattr(offers, 'valid_offer', AsyncMock(return_value=(registration, session)))
    scheduled = AsyncMock(return_value=True)
    monkeypatch.setattr(automations, 'schedule_registration', scheduled)
    body = offers.OfferDecision(token='a' * 43, decision='accept')
    result = asyncio.run(offers.respond_to_schedule_offer(
        body, SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['accepted'] is True
    assert result['confirmation_sent'] is False
    assert result['operational_jobs_queued'] is True
    assert scheduled.await_count == 1
    queued_record = scheduled.await_args.args[0]
    assert queued_record['session_snapshot'] == session
    assert queued_record['schedule_acceptance_status'] == 'accepted'
    assert queued_record['contact_required'] is False


def test_declined_schedule_never_creates_a_confirmation(monkeypatch):
    session = future_session()
    registration = {'id': 'registration', 'event_id': 'event', 'contact_id': 'contact',
                    'session_id': 'slot', 'status': 'registered',
                    'contact_signature': 'a' * 64, 'schedule_acceptance_status': 'pending'}
    regs = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)))
    monkeypatch.setattr(offers, 'db', SimpleNamespace(
        event_registrations=regs, crm_activities=SimpleNamespace(insert_one=AsyncMock())))
    monkeypatch.setattr(offers, 'rate_limit', AsyncMock())
    monkeypatch.setattr(offers, 'valid_offer', AsyncMock(return_value=(registration, session)))
    scheduled = AsyncMock()
    monkeypatch.setattr(automations, 'schedule_registration', scheduled)
    result = asyncio.run(offers.respond_to_schedule_offer(
        offers.OfferDecision(token='a' * 43, decision='decline'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['accepted'] is False
    assert result['operational_jobs_queued'] is False
    assert regs.update_one.await_args.args[1]['$set']['contact_required'] is True
    scheduled.assert_not_awaited()


def test_accepted_booking_is_flagged_for_staff_if_queue_fails(monkeypatch):
    session = future_session()
    registration = {'id': 'registration', 'event_id': 'event', 'contact_id': 'contact',
                    'session_id': 'slot', 'status': 'registered',
                    'contact_signature': 'a' * 64, 'schedule_acceptance_status': 'pending'}
    regs = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)),
                           count_documents=AsyncMock(return_value=1))
    monkeypatch.setattr(offers, 'db', SimpleNamespace(
        event_registrations=regs, crm_activities=SimpleNamespace(insert_one=AsyncMock())))
    monkeypatch.setattr(offers, 'rate_limit', AsyncMock())
    monkeypatch.setattr(offers, 'valid_offer', AsyncMock(return_value=(registration, session)))
    monkeypatch.setattr(automations, 'schedule_registration',
                        AsyncMock(side_effect=RuntimeError('simulated queue outage')))
    result = asyncio.run(offers.respond_to_schedule_offer(
        offers.OfferDecision(token='a' * 43, decision='accept'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['accepted'] is True
    assert result['operational_jobs_queued'] is False
    assert regs.update_one.await_count == 2
    review_update = regs.update_one.await_args.args[1]['$set']
    assert review_update['schedule_jobs_need_review'] is True
    assert review_update['contact_required'] is True
    assert review_update['contact_reason'] == 'accepted_schedule_notification_needs_review'


def test_abandoned_smtp_offer_is_quarantined_without_retry(monkeypatch):
    update = AsyncMock(return_value=SimpleNamespace(modified_count=2))
    monkeypatch.setattr(offers, 'db', SimpleNamespace(
        event_registrations=SimpleNamespace(update_many=update)))
    assert asyncio.run(offers.quarantine_interrupted_schedule_offers()) == 2
    query, changes = update.await_args.args
    assert query['schedule_offer.delivery_status'] == 'sending'
    assert query['schedule_acceptance_status'] == 'pending'
    assert changes['$set']['schedule_offer.delivery_status'] == 'needs_review'
    assert changes['$set']['schedule_offer.review_reason'] == 'smtp_outcome_unknown'
    assert 'sent' not in str(changes)


def test_changed_recipient_cannot_use_previous_schedule_offer(monkeypatch):
    session = future_session()
    token = 'a' * 43
    from email_tokens import email_action_token_digest
    registration = {
        'id': 'booking', 'event_id': 'event', 'contact_id': 'contact',
        'session_id': 'slot', 'email_key': 'original@example.com',
        'status': 'registered', 'schedule_acceptance_status': 'pending',
        'contact_signature': 'signature',
        'schedule_offer': {'token_hash': email_action_token_digest(token),
                           'expires_at': (datetime.now(timezone.utc) +
                                          timedelta(days=1)).isoformat(),
                           'session': session, 'contact_signature': 'signature'}}
    db = SimpleNamespace(
        event_registrations=SimpleNamespace(find_one=AsyncMock(return_value=registration)),
        events=SimpleNamespace(find_one=AsyncMock(return_value={
            'publication': {'event_status': 'scheduled', 'event_sessions': [session]}})),
        crm_contacts=SimpleNamespace(find_one=AsyncMock(return_value={
            'email': 'changed@example.com'})))
    monkeypatch.setattr(offers, 'db', db)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(offers.valid_offer(token))
    assert exc.value.status_code == 409
    assert db.crm_contacts.find_one.await_count == 1


def test_non_admin_cannot_approve_schedule_offer(monkeypatch):
    monkeypatch.setattr(offers, 'require', AsyncMock())
    with pytest.raises(HTTPException) as error:
        asyncio.run(offers.approve_schedule_offer(
            'registration', offers.OfferApproval(note='Please review this time'),
            user={'id': 'staff', 'roles': ['marketing_manager']}))
    assert error.value.status_code == 403
