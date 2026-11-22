"""No external SMTP or marketing sends. Verify double opt-in ownership and revoke rules."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_marketing_consent_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from email_tokens import email_action_token_digest
from email_delivery import account_email_content
import marketing_consent

TOKEN='T'*44
def request():
    return SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))

def test_email_verification_is_nonpromotional_and_contains_unsubscribe_link():
    link='https://rteqsolutions.com/marketing/consent#token='+TOKEN
    for language in ('en','el'):
        subject,text,html=account_email_content('marketing_opt_in','Person',link,language)
        assert '/marketing/consent#token=' in text
        assert '/marketing/unsubscribe#token=' in text
        assert '/marketing/unsubscribe#token=' in html
        assert '48' in text
        assert not any(x in subject.lower() for x in ('discount','sale','offer'))

def test_confirmation_requires_matching_one_time_token_and_records_source(monkeypatch):
    row={'id':'contact-1','email_key':'person@example.com',
         'marketing_optin':{'event_id':'event-1','email_key':'person@example.com'}}
    update=AsyncMock(return_value=SimpleNamespace(modified_count=1))
    insert=AsyncMock()
    registration=AsyncMock(return_value={'id':'registered-1'})
    monkeypatch.setattr(marketing_consent,'rate_limit',AsyncMock())
    monkeypatch.setattr(marketing_consent,'db',SimpleNamespace(
        crm_contacts=SimpleNamespace(find_one=AsyncMock(return_value=row),update_one=update),
        event_registrations=SimpleNamespace(find_one=registration),
        crm_activities=SimpleNamespace(insert_one=insert)))
    answer=asyncio.run(marketing_consent.confirm_marketing_optin(marketing_consent.ConsentToken(token=TOKEN),request()))
    assert answer=={'confirmed':True,'marketing_delivery_enabled':False}
    q,data=update.await_args.args
    assert q['marketing_optin.token_hash']==email_action_token_digest(TOKEN)
    assert q['email_key']=='person@example.com'
    assert q['marketing_optin.email_key']=='person@example.com'
    assert q['marketing_unsubscribed_at'] is None
    assert registration.await_args.args[0]['event_id']=='event-1'
    assert registration.await_args.args[0]['marketing_opt_in'] is True
    assert data['$set']['marketing_consent'] is True
    assert data['$set']['marketing_consent_source']=='event:event-1'
    assert data['$set']['marketing_unsubscribe_token_hash']==email_action_token_digest(TOKEN)
    assert 'marketing_optin' in data['$unset']
    insert.assert_awaited_once()

def test_unsubscribe_clears_verified_consent_without_revealing_identity(monkeypatch):
    update=AsyncMock(return_value={'id':'contact-1'})
    insert=AsyncMock()
    monkeypatch.setattr(marketing_consent,'rate_limit',AsyncMock())
    monkeypatch.setattr(marketing_consent,'db',SimpleNamespace(
        crm_contacts=SimpleNamespace(find_one_and_update=update),
        crm_activities=SimpleNamespace(insert_one=insert)))
    answer=asyncio.run(marketing_consent.unsubscribe_marketing(marketing_consent.ConsentToken(token=TOKEN),request()))
    assert answer=={'unsubscribed':True}
    q,change=update.await_args.args
    assert q['marketing_unsubscribe_token_hash']==email_action_token_digest(TOKEN)
    assert change['$set']['marketing_consent'] is False
    assert change['$set']['marketing_opt_in_pending'] is False
    assert 'marketing_unsubscribe_token_hash' in change['$unset']
    insert.assert_awaited_once()

def test_unknown_unsubscribe_token_is_privacy_safe(monkeypatch):
    lookup=AsyncMock(return_value=None)
    monkeypatch.setattr(marketing_consent,'rate_limit',AsyncMock())
    monkeypatch.setattr(marketing_consent,'db',SimpleNamespace(
        crm_contacts=SimpleNamespace(find_one_and_update=lookup),
        crm_activities=SimpleNamespace(insert_one=AsyncMock())))
    assert asyncio.run(marketing_consent.unsubscribe_marketing(marketing_consent.ConsentToken(token=TOKEN),request()))=={'unsubscribed':True}
    assert lookup.await_count==2

def test_only_real_opted_in_registered_contact_gets_confirmation_link(monkeypatch):
    contact={'id':'contact-1','email':'person@example.com','full_name':'Real Person'}
    fake=SimpleNamespace(crm_contacts=SimpleNamespace(find_one=AsyncMock(return_value=contact)),
       event_registrations=SimpleNamespace(find_one=AsyncMock(return_value={'id':'registration-1','language':'el'})))
    monkeypatch.setattr(marketing_consent,'db',fake)
    result=asyncio.run(marketing_consent.pending_confirmation_context({
        'contact_id':'contact-1','event_id':'event-1',
        'recipient_email_key':'person@example.com'},TOKEN))
    assert result=={'email':'person@example.com','name':'Real Person','language':'el'}
    q=fake.event_registrations.find_one.await_args.args[0]
    assert q['event_id']=='event-1' and q['marketing_opt_in'] is True
    assert 'registered' in q['status']['$in']
    fake.event_registrations.find_one=AsyncMock(return_value=None)
    assert asyncio.run(marketing_consent.pending_confirmation_context({
        'contact_id':'contact-1','event_id':'event-2',
        'recipient_email_key':'person@example.com'},TOKEN)) is None

def test_unrelated_crm_contact_cannot_receive_optin_verification(monkeypatch):
    contact={'id':'contact-1','email_key':'person@example.com'}
    lookup=AsyncMock(side_effect=[contact])
    registration=AsyncMock(return_value=None)
    enqueue=AsyncMock()
    monkeypatch.setattr(marketing_consent,'db',SimpleNamespace(
        crm_contacts=SimpleNamespace(find_one=lookup),
        event_registrations=SimpleNamespace(find_one=registration),
        account_email_outbox=SimpleNamespace(insert_one=enqueue)))
    result=asyncio.run(marketing_consent.queue_marketing_confirmation(
        'contact-1','different-event','person@example.com'))
    assert result is False
    enqueue.assert_not_awaited()
    q=registration.await_args.args[0]
    assert q['event_id']=='different-event'
    assert q['marketing_opt_in'] is True and q['status']=='registered'

def test_optin_confirmation_rejects_changed_email_or_cancelled_registration(monkeypatch):
    from fastapi import HTTPException
    import pytest
    monkeypatch.setattr(marketing_consent,'rate_limit',AsyncMock())
    update=AsyncMock()
    contact=SimpleNamespace(find_one=AsyncMock(return_value={
        'id':'contact-1','email_key':'changed@example.com',
        'marketing_optin':{'event_id':'event-1','email_key':'old@example.com'}}),update_one=update)
    registrations=SimpleNamespace(find_one=AsyncMock(return_value=None))
    monkeypatch.setattr(marketing_consent,'db',SimpleNamespace(
        crm_contacts=contact,event_registrations=registrations,
        crm_activities=SimpleNamespace(insert_one=AsyncMock())))
    with pytest.raises(HTTPException):
        asyncio.run(marketing_consent.confirm_marketing_optin(
            marketing_consent.ConsentToken(token=TOKEN),request()))
    registrations.find_one.assert_not_awaited()
    update.assert_not_awaited()
    contact.find_one=AsyncMock(return_value={
        'id':'contact-1','email_key':'old@example.com',
        'marketing_optin':{'event_id':'event-1','email_key':'old@example.com'}})
    with pytest.raises(HTTPException):
        asyncio.run(marketing_consent.confirm_marketing_optin(
            marketing_consent.ConsentToken(token=TOKEN),request()))
    assert registrations.find_one.await_count==1
    update.assert_not_awaited()
