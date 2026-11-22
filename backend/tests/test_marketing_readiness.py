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
