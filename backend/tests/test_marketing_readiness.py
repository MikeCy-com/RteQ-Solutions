"""Fail-closed campaign previews; no real contact data or outbound messages."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_marketing_preview_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
import marketing_readiness as readiness

def verified():
    return {'email':'person@example.com','email_key':'person@example.com',
        'marketing_consent':True,'marketing_consent_at':'2026-11-22T00:00:00+00:00',
        'marketing_consent_source':'event:verified-test',
        'marketing_unsubscribe_token_hash':'hash',
        'marketing_unsubscribe_ciphertext':'encrypted',
        'marketing_unsubscribed_at':None,'marketing_opt_in_pending':False}

def test_only_current_verified_and_unsubscribable_contact_is_eligible():
    valid=verified()
    assert readiness.email_marketing_eligible(valid)
    for updates in (
        {'marketing_consent':False}, {'marketing_consent_at':None},
        {'marketing_unsubscribed_at':'2026-11-22T01:00:00+00:00'},
        {'marketing_opt_in_pending':True}, {'email_key':'changed@example.com'},
        {'marketing_consent_source':None}, {'marketing_suppressed_at':'2026-11-22'},
        {'marketing_bounced_at':'2026-11-22'}, {'marketing_complained_at':'2026-11-22'},
        {'marketing_unsubscribe_token_hash':None},
        {'marketing_unsubscribe_ciphertext':None}, {'email':'not-an-email'}):
        assert not readiness.email_marketing_eligible({**valid,**updates})
    assert not readiness.email_marketing_eligible({})

def test_limits_do_not_enable_campaign_delivery():
    assert readiness.delivery_caps('email')=={'per_hour':50,'per_day':200,'send_enabled':False}
    assert readiness.delivery_caps('phone')=={'per_hour':0,'per_day':0,'send_enabled':False}

def test_campaign_preview_is_aggregated_and_does_not_expose_email(monkeypatch):
    rows=[verified(),{**verified(),'marketing_unsubscribe_ciphertext':None}]
    cursor=SimpleNamespace(limit=lambda count: SimpleNamespace(to_list=AsyncMock(return_value=rows)))
    db=SimpleNamespace(campaigns=SimpleNamespace(find_one=AsyncMock(return_value={
        'id':'campaign-1','status':'draft','channel':'email'})),
        crm_contacts=SimpleNamespace(find=lambda *args,**kwargs:cursor))
    monkeypatch.setattr(readiness,'db',db)
    monkeypatch.setattr(readiness,'require',AsyncMock())
    result=asyncio.run(readiness.campaign_audience_preview('campaign-1',{'id':'admin'}))
    assert result['eligible']==1
    assert result['reviewed']==2
    assert result['excluded']==1
    assert result['complete'] is True
    assert result['limits']['send_enabled'] is False
    assert 'person@example.com' not in str(result)

def test_sms_campaign_preview_must_be_zero_even_if_twilio_is_configured(monkeypatch):
    db=SimpleNamespace(campaigns=SimpleNamespace(find_one=AsyncMock(return_value={
        'id':'campaign-1','status':'draft','channel':'phone'})))
    monkeypatch.setattr(readiness,'db',db)
    monkeypatch.setattr(readiness,'require',AsyncMock())
    result=asyncio.run(readiness.campaign_audience_preview('campaign-1',{'id':'admin'}))
    assert result['eligible']==0
    assert result['limits']['send_enabled'] is False


def test_preview_deduplicates_addresses_without_disclosing_contacts():
    rows=[verified(),{**verified(),'email':'PERSON@example.com',
                        'email_key':'person@example.com'},verified()]
    # A differently cased email address is still the same verified recipient.
    assert readiness.sample_email_counts(rows)==(1,2)
    assert readiness.sample_email_counts([{**verified(),'marketing_opt_in_pending':True}])==(0,1)

import pytest


@pytest.mark.parametrize('audience_mode', ['event', 'selected'])
def test_campaign_audience_preview_filters_by_event_or_selected_crm_contacts(monkeypatch, audience_mode):
    captured = {}
    campaign = {'id': 'campaign-1', 'status': 'draft', 'channel': 'email',
                'audience_mode': audience_mode}
    registrations = SimpleNamespace(distinct=AsyncMock(return_value=['contact-1', 'contact-2']))
    if audience_mode == 'event':
        campaign['audience_event_id'] = 'event-1'
    else:
        campaign['audience_contact_ids'] = ['contact-1', 'contact-2']
    class Contacts:
        def find(self, query, projection):
            captured['query'] = query
            rows = [verified(), {**verified(), 'email': 'second@example.com',
                    'email_key': 'second@example.com'}]
            return SimpleNamespace(limit=lambda count: SimpleNamespace(
                to_list=AsyncMock(return_value=rows)))
    monkeypatch.setattr(readiness, 'db', SimpleNamespace(
        campaigns=SimpleNamespace(find_one=AsyncMock(return_value=campaign)),
        event_registrations=registrations, crm_contacts=Contacts()))
    monkeypatch.setattr(readiness, 'require', AsyncMock())
    result = asyncio.run(readiness.campaign_audience_preview('campaign-1', {'id': 'marketing'}))
    assert captured['query']['marketing_consent'] is True
    assert captured['query']['marketing_unsubscribed_at'] is None
    assert captured['query']['id'] == {'$in': ['contact-1', 'contact-2']}
    assert result['audience_mode'] == audience_mode
    assert result['eligible'] == 2
    assert result['limits']['send_enabled'] is False
    assert 'contact-1' not in str(result)


def test_selected_contact_audience_does_not_expose_raw_contact_ids_in_preview(monkeypatch):
    campaign = {'id': 'campaign-1', 'status': 'draft', 'channel': 'email',
                'audience_mode': 'selected', 'audience_contact_ids': ['secret-contact-id']}
    cursor = SimpleNamespace(limit=lambda count: SimpleNamespace(to_list=AsyncMock(return_value=[verified()])))
    db = SimpleNamespace(campaigns=SimpleNamespace(find_one=AsyncMock(return_value=campaign)),
                         crm_contacts=SimpleNamespace(find=lambda query, projection: cursor))
    monkeypatch.setattr(readiness, 'db', db)
    monkeypatch.setattr(readiness, 'require', AsyncMock())
    result = asyncio.run(readiness.campaign_audience_preview('campaign-1', {'id': 'marketing'}))
    assert result['eligible'] == 1
    assert 'secret-contact-id' not in str(result)
