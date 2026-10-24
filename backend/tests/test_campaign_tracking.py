from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from campaign_tracking import CampaignSessionEvent, CampaignSessionReferral, CampaignSessionStart, campaign_order_attribution_stages, campaign_session_path, campaign_session_window


def test_campaign_session_requires_explicit_true_consent():
    base = {'session_id': str(uuid4()), 'consent_version': 'v2', 'path': '/products/phoenix'}
    with pytest.raises(ValidationError):
        CampaignSessionStart(**base, consent=False)
    assert CampaignSessionStart(**base, consent=True).consent is True
    with pytest.raises(ValidationError):
        CampaignSessionStart(**{**base, 'consent_version': 'v1'}, consent=True)


def test_campaign_event_requires_explicit_current_consent_and_allowlisted_action():
    base = {'session_id': str(uuid4()), 'consent_version': 'v2', 'path': '/products/phoenix', 'event': 'add_to_cart'}
    with pytest.raises(ValidationError):
        CampaignSessionEvent(**base, consent=False)
    assert CampaignSessionEvent(**base, consent=True).event == 'add_to_cart'
    with pytest.raises(ValidationError):
        CampaignSessionEvent(**{**base, 'event': 'customer_email'}, consent=True)


def test_campaign_utm_values_match_known_non_personal_tags():
    base = {
        'session_id': str(uuid4()), 'consent': True, 'path': '/products/phoenix',
        'utm_source': 'facebook', 'utm_medium': 'social',
        'utm_campaign': 'social_post_3a65a521-1f3b-4d0e-849f-f62ce46054ad', 'utm_content': 'phoenix',
    }
    assert CampaignSessionStart(**base).utm_campaign == base['utm_campaign']
    assert CampaignSessionStart(**{**base, 'utm_source': 'copy_link'}).utm_source == 'copy_link'
    with pytest.raises(ValidationError):
        CampaignSessionStart(**{**base, 'utm_campaign': 'alice_smith'})


def test_campaign_referral_code_accepts_only_random_public_tokens():
    base = {'session_id': str(uuid4()), 'consent': True, 'path': '/', 'partner_referral_code': '0123456789abcdef0123456789abcdef'}
    assert CampaignSessionStart(**base).partner_referral_code == base['partner_referral_code']
    with pytest.raises(ValidationError):
        CampaignSessionStart(**{**base, 'partner_referral_code': 'malin@example.com'})
    with pytest.raises(ValidationError):
        CampaignSessionReferral(session_id=str(uuid4()), consent=False, partner_referral_code=base['partner_referral_code'])
    assert CampaignSessionReferral(session_id=str(uuid4()), consent=True, partner_referral_code=base['partner_referral_code']).consent


@pytest.mark.parametrize('path', ['https://outside.example', '//outside.example/path', '/products/x?q=email', '/products/x#details', r'/products\\x', '/workspace', '/portal/support', '/el/login'])
def test_campaign_session_rejects_non_path_or_query_data(path):
    with pytest.raises(HTTPException):
        campaign_session_path(path)


def test_campaign_session_accepts_public_path_and_reports_rolling_retention_window():
    current = datetime(2026, 10, 22, tzinfo=timezone.utc)
    assert campaign_session_path('/products/phoenix') == '/products/phoenix'
    query = campaign_session_window(current)
    assert query['consent_version'] == 'v2'
    assert query['created_at']['$gte'] == '2026-09-22T00:00:00+00:00'
    assert query['expires_at']['$gt'] is current


def test_campaign_order_attribution_joins_only_verified_paid_orders_and_nets_refunds():
    current = datetime(2026, 10, 22, tzinfo=timezone.utc)
    lookup, enrich = campaign_order_attribution_stages(current)
    assert lookup['$lookup']['from'] == 'campaign_order_attributions'
    match = lookup['$lookup']['pipeline'][0]['$match']['$expr']['$and']
    assert {'$eq': ['$session_id', '$$session_id']} in match
    order_join = lookup['$lookup']['pipeline'][1]['$lookup']
    assert order_join['from'] == 'checkout_orders'
    assert lookup['$lookup']['pipeline'][3]['$match']['order.verified_source'] == 'provider_api'
    assert 'eligible_orders' in enrich['$addFields']
    assert 'refunded_minor' in enrich['$addFields']
    assert lookup['$lookup']['pipeline'][4]['$project']['currency'] == '$order.currency'
