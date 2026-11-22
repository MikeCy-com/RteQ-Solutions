"""Offline marketing and SMS policy regressions; never send messages."""
import os
os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_marketing_hardening_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import delivery_settings
import marketing_readiness as readiness


def consented(email='person@example.com'):
    return {'email': email, 'email_key': email, 'marketing_consent': True,
            'marketing_consent_at': '2026-11-22T00:00:00+00:00',
            'marketing_consent_source': 'event:verified-test',
            'marketing_unsubscribe_token_hash': 'digest',
            'marketing_unsubscribe_ciphertext': 'ciphertext',
            'marketing_unsubscribed_at': None, 'marketing_opt_in_pending': False}


def test_complaints_bounces_and_suppression_block_audience():
    assert readiness.email_marketing_eligible(consented())
    for key in ('marketing_suppressed_at', 'marketing_bounced_at',
                'marketing_complained_at'):
        assert not readiness.email_marketing_eligible({
            **consented(), key: '2026-11-22T12:00:00+00:00'})


def test_preview_counts_distinct_verified_email_addresses(monkeypatch):
    rows = [consented(), consented(), consented('second@example.com'),
            {**consented('unsub@example.com'), 'marketing_unsubscribed_at':
             '2026-11-22T00:00:00+00:00'}]
    cursor = SimpleNamespace(limit=lambda _: SimpleNamespace(
        to_list=AsyncMock(return_value=rows)))
    monkeypatch.setattr(readiness, 'db', SimpleNamespace(
        campaigns=SimpleNamespace(find_one=AsyncMock(return_value={
            'id': 'campaign', 'sender_org_id': 'rteq', 'channel': 'email'})),
        crm_contacts=SimpleNamespace(find=lambda *args, **kwargs: cursor)))
    monkeypatch.setattr(readiness, 'require', AsyncMock())
    data = asyncio.run(readiness.campaign_audience_preview(
        'campaign', {'id': 'marketing-user'}))
    assert data['reviewed'] == 4
    assert data['eligible'] == 2
    assert data['limits'] == {'per_hour': 50, 'per_day': 200, 'send_enabled': False}
    assert 'person@example.com' not in str(data)
    assert 'second@example.com' not in str(data)


def test_twilio_validation_does_not_enable_sms():
    response = delivery_settings.redact({
        'id': 'twilio', 'validated': True,
        'account_sid': 'AC' + 'a' * 32,
        'sender_number': '+35799000000',
        'token_ciphertext': 'encrypted-value'}, 'twilio')
    assert response['ready'] is True
    assert response['sms_send_enabled'] is False
    assert not any(response['sms_release_gates'].values())
    assert readiness.delivery_caps('phone')['send_enabled'] is False
    assert readiness.delivery_caps('phone')['per_day'] == 0
