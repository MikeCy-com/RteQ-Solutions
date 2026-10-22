from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from campaign_tracking import CampaignSessionStart, campaign_session_path, campaign_session_window


def test_campaign_session_requires_explicit_true_consent():
    base = {'session_id': str(uuid4()), 'consent_version': 'v1', 'path': '/products/phoenix'}
    with pytest.raises(ValidationError):
        CampaignSessionStart(**base, consent=False)
    assert CampaignSessionStart(**base, consent=True).consent is True


def test_campaign_utm_values_match_known_non_personal_tags():
    base = {
        'session_id': str(uuid4()), 'consent': True, 'path': '/products/phoenix',
        'utm_source': 'facebook', 'utm_medium': 'social',
        'utm_campaign': 'social_post_3a65a521-1f3b-4d0e-849f-f62ce46054ad', 'utm_content': 'phoenix',
    }
    assert CampaignSessionStart(**base).utm_campaign == base['utm_campaign']
    with pytest.raises(ValidationError):
        CampaignSessionStart(**{**base, 'utm_campaign': 'alice_smith'})


@pytest.mark.parametrize('path', ['https://outside.example', '//outside.example/path', '/products/x?q=email', '/products/x#details', r'/products\\x', '/workspace', '/portal/support', '/el/login'])
def test_campaign_session_rejects_non_path_or_query_data(path):
    with pytest.raises(HTTPException):
        campaign_session_path(path)


def test_campaign_session_accepts_public_path_and_reports_rolling_retention_window():
    current = datetime(2026, 10, 22, tzinfo=timezone.utc)
    assert campaign_session_path('/products/phoenix') == '/products/phoenix'
    query = campaign_session_window(current)
    assert query['created_at']['$gte'] == '2026-09-22T00:00:00+00:00'
    assert query['expires_at']['$gt'] is current
