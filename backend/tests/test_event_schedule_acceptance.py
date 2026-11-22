"""Offline schedule-response contract tests: no real email, Twilio, or customer traffic."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_schedule_offer_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import asyncio
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
import event_schedule_acceptance as offers

def future_session():
    return {'id':'slot','starts_at':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),
            'ends_at':(datetime.now(timezone.utc)+timedelta(days=7,hours=1)).isoformat(),
            'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':20}

def test_offer_matches_only_valid_upcoming_published_session():
    registration={'session_id':'slot'}
    session=future_session()
    publication={'event_status':'scheduled','event_sessions':[session]}
    assert offers.current_offer_session(registration,publication)==session
    assert offers.current_offer_session(registration,{**publication,'event_status':'cancelled'}) is None
    assert offers.current_offer_session(registration,{**publication,'event_sessions':[]}) is None
    assert offers.current_offer_session(registration,{**publication,'event_sessions':[{
        **session,'starts_at':'2020-01-01T12:00:00+00:00'}]}) is None

def test_acceptance_decision_requires_explicit_action():
    from pydantic import ValidationError
    assert offers.OfferDecision(token='a'*43,decision='accept').decision=='accept'
    assert offers.OfferDecision(token='a'*43,decision='decline').decision=='decline'
    with pytest.raises(ValidationError):
        offers.OfferDecision(token='short',decision='accept')
    with pytest.raises(ValidationError):
        offers.OfferDecision(token='a'*43,decision='yes')

def test_schedule_routes_have_staff_approval_and_public_response():
    paths={r.path:r for r in offers.router.routes}
    assert '/cms/event-registrations/{registration_id}/schedule-offer' in paths
    assert '/public/events/schedule-response' in paths
    assert {'POST'} <= paths['/public/events/schedule-response'].methods

def test_invalid_or_revised_offer_is_blocked_before_any_write(monkeypatch):
    session=future_session()
    token='a'*43
    from email_tokens import email_action_token_digest
    digest=email_action_token_digest(token)
    record={'id':'reg','event_id':'event','session_id':'slot','contact_signature':'sig',
            'schedule_offer':{'token_hash':digest,'expires_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
                              'session':session,'contact_signature':'sig'},
            'schedule_acceptance_status':'pending','status':'registered'}
    regs=SimpleNamespace(find_one=AsyncMock(return_value=record))
    events=SimpleNamespace(find_one=AsyncMock(return_value={
        'publication':{'event_status':'scheduled','event_sessions':[{**session,'location':{'en':'Nicosia'}}]}}))
    monkeypatch.setattr(offers,'db',SimpleNamespace(event_registrations=regs,events=events))
    with pytest.raises(HTTPException) as e:
        asyncio.run(offers.valid_offer(token))
    assert e.value.status_code==409
    assert regs.find_one.await_args.args[0]['schedule_offer.token_hash']==digest
    assert regs.find_one.await_args.args[0]['schedule_offer.expires_at']['$gt']


@pytest.mark.parametrize('contact_email, offer_email, valid', [
    ('owner@example.com', 'owner@example.com', True),
    ('changed@example.com', 'owner@example.com', False),
    ('owner@example.com', 'other@example.com', False),
    ('', 'owner@example.com', False),
])
def test_schedule_offer_requires_original_recipient_identity(monkeypatch, contact_email, offer_email, valid):
    token='r'*43
    from email_tokens import email_action_token_digest
    digest=email_action_token_digest(token)
    session=future_session()
    record={'id':'reg','event_id':'event','session_id':'slot','contact_id':'contact',
            'email_key':'owner@example.com','contact_signature':'signature',
            'schedule_acceptance_status':'pending','status':'registered',
            'schedule_offer':{'token_hash':digest,
                'expires_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
                'recipient_email_key':offer_email,'session':session,'contact_signature':'signature'}}
    mock_db=SimpleNamespace(
        event_registrations=SimpleNamespace(find_one=AsyncMock(return_value=record)),
        events=SimpleNamespace(find_one=AsyncMock(return_value={
            'publication':{'event_status':'scheduled','event_sessions':[session]}})),
        crm_contacts=SimpleNamespace(find_one=AsyncMock(return_value={'email':contact_email})))
    monkeypatch.setattr(offers,'db',mock_db)
    if valid:
        found,_=asyncio.run(offers.valid_offer(token))
        assert found['id']=='reg'
    else:
        with pytest.raises(HTTPException) as error:
            asyncio.run(offers.valid_offer(token))
        assert error.value.status_code==409


@pytest.mark.parametrize('decision, accepted', [('accept', True), ('decline', False)])
def test_customer_response_commits_even_if_secondary_crm_activity_fails(monkeypatch, decision, accepted):
    session=future_session()
    record={'id':'reg','event_id':'event','session_id':'slot','contact_id':'contact',
            'contact_signature':'revision','schedule_acceptance_status':'pending',
            'status':'registered'}
    changed=SimpleNamespace(modified_count=1)
    updates=AsyncMock(return_value=changed)
    registrations=SimpleNamespace(update_one=updates,
                                  count_documents=AsyncMock(return_value=1))
    activities=SimpleNamespace(insert_one=AsyncMock(side_effect=RuntimeError('staging activity unavailable')))
    monkeypatch.setattr(offers,'db',SimpleNamespace(
        event_registrations=registrations,crm_activities=activities))
    monkeypatch.setattr(offers,'rate_limit',AsyncMock())
    monkeypatch.setattr(offers,'valid_offer',AsyncMock(return_value=(record,session)))
    result=asyncio.run(offers.respond_to_schedule_offer(
        offers.OfferDecision(token='c'*43,decision=decision),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['accepted'] is accepted
    assert result['confirmation_sent'] is False
    changes=updates.await_args.args[1]['$set']
    assert changes['schedule_acceptance_status']==('accepted' if accepted else 'declined')
    assert changes['contact_required'] is (not accepted)
    if accepted:
        assert changes['schedule_notification_pending'] is True
        assert changes['schedule_response_id']
        assert changes['session_snapshot']==session
    else:
        assert 'schedule_notification_pending' not in changes
        assert 'schedule_response_id' not in changes
        assert 'session_snapshot' not in changes


def test_schedule_offer_staff_approval_requires_admin_mfa(monkeypatch):
    monkeypatch.setattr(offers,'require',AsyncMock())
    for user in ({'id':'staff','roles':['marketing'],'_session':{'mfa_verified':True}},
                 {'id':'admin','roles':['admin'],'_session':{'mfa_verified':False}}):
        with pytest.raises(HTTPException) as error:
            asyncio.run(offers.approve_schedule_offer(
                'reg',offers.OfferApproval(note='Updated event location'),
                user=user))
        assert error.value.status_code==403
