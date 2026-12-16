"""Validation and link-safety checks for Sales social post planning."""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_social_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from core import PERMISSIONS
import sales_social as social
from core import digest
from sales_social import SocialPostInput, approved_product_assets, build_share_links, build_social_asset_pack, validate_product_asset


def valid_post(**overrides):
    values = {
        'product_id': 'product-1', 'channels': ['instagram', 'linkedin'], 'account_ids': ['account-1','account-2'],
        'language': 'en', 'caption': 'A product update', 'hashtags': ['#RteQ', 'diagnostics'],
    }
    return {**values, **overrides}


def test_social_post_schema_normalizes_hashtags_and_preserves_channel_selection():
    post = SocialPostInput(**valid_post(hashtags=['#RteQ', 'rteq', '#diagnostics']))
    assert post.channels == ['instagram', 'linkedin']
    assert post.hashtags == ['RteQ', 'diagnostics']


@pytest.mark.parametrize('payload', [
    {'channels': []},
    {'channels': ['instagram', 'instagram']},
    {'channels': ['unsupported']},
    {'hashtags': ['bad-tag!']},
    {'caption': '   '},
])
def test_social_post_rejects_invalid_channels_tags_and_caption(payload):
    with pytest.raises(ValidationError):
        SocialPostInput(**valid_post(**payload))


def test_planned_time_requires_timezone_and_must_be_future():
    with pytest.raises(ValidationError):
        SocialPostInput(**valid_post(scheduled_at=(datetime.now() + timedelta(days=1)).isoformat()))
    with pytest.raises(ValidationError):
        SocialPostInput(**valid_post(scheduled_at=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()))
    planned = SocialPostInput(**valid_post(scheduled_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat()))
    assert planned.scheduled_at is not None


def test_share_links_are_localized_and_campaign_tagged_per_channel():
    links = build_share_links({
        'id': 'post-1', 'product_slug': 'phoenix-smart', 'language': 'el',
        'channels': ['instagram', 'email'],
    })
    assert [row['channel'] for row in links] == ['instagram', 'email']
    assert links[0]['path'].startswith('/el/products/phoenix-smart?')
    assert 'utm_source=instagram' in links[0]['path']
    assert 'utm_campaign=social_post_post-1' in links[0]['path']
    assert 'utm_medium=email' in links[1]['path']


def test_only_published_product_assets_can_be_attached():
    assets = approved_product_assets({'image': '/media/front.webp', 'gallery': ['/media/side.webp', '/media/front.webp']})
    assert assets == ['/media/front.webp', '/media/side.webp']
    validate_product_asset('/media/side.webp', assets)
    with pytest.raises(HTTPException) as error:
        validate_product_asset('https://outside.example/tracker.png', assets)
    assert error.value.status_code == 422


def test_social_asset_pack_contains_copy_channel_links_and_selected_image():
    import io
    import json
    import zipfile

    post = {
        'id': 'post-12345678', 'product_id': 'product-1', 'product_sku': 'RTEQ-1',
        'product_title': {'en': 'Diagnostic Tool'}, 'product_slug': 'diagnostic-tool',
        'language': 'en', 'channels': ['instagram', 'email'], 'caption': 'Workshop-ready diagnostics',
        'hashtags': ['RteQ', 'Diagnostics'], 'scheduled_at': None,
        'asset_url': '/api/v1/media/12345678-1234-1234-1234-123456789012',
    }
    image = b'RIFF0000WEBPsample'
    archive = zipfile.ZipFile(io.BytesIO(build_social_asset_pack(post, image)))
    assert set(archive.namelist()) == {
        'README.txt', 'copy/en/caption.txt', 'copy/en/hashtags.txt',
        'copy/en/tracking-links.txt', 'campaign.json', 'assets/product-image.webp',
    }
    assert archive.read('copy/en/caption.txt').decode() == 'Workshop-ready diagnostics\n'
    assert archive.read('copy/en/hashtags.txt').decode() == '#RteQ #Diagnostics\n'
    assert b'utm_source=instagram' in archive.read('copy/en/tracking-links.txt')
    assert archive.read('assets/product-image.webp') == image
    manifest = json.loads(archive.read('campaign.json'))
    assert manifest['embedded_asset'] == 'assets/product-image.webp'
    assert 'storage_path' not in manifest


def test_social_asset_pack_keeps_external_image_as_a_reference_without_fetching_it():
    import io
    import zipfile

    post = {
        'id': 'post-1', 'product_id': 'product-1', 'product_sku': 'RTEQ-1',
        'product_title': {'el': 'Εργαλείο'}, 'product_slug': 'ergaleio',
        'language': 'el', 'channels': ['facebook'], 'caption': 'Διαγνωστικό εργαλείο',
        'hashtags': [], 'asset_url': 'https://images.example.test/tool.webp',
    }
    archive = zipfile.ZipFile(io.BytesIO(build_social_asset_pack(post)))
    assert 'assets/product-image.webp' not in archive.namelist()
    assert 'https://images.example.test/tool.webp' in archive.read('README.txt').decode()


def test_social_permissions_are_limited_to_sales_and_marketing_roles():
    assert {'sales.social.view', 'sales.social.create', 'sales.social.manage'} <= PERMISSIONS['sales_manager']
    assert {'sales.social.view', 'sales.social.create'} <= PERMISSIONS['sales_rep']
    assert 'sales.social.manage' not in PERMISSIONS['sales_rep']
    assert {'sales.social.view', 'sales.social.create', 'sales.social.manage'} <= PERMISSIONS['marketing']
    assert 'sales.social.view' not in PERMISSIONS['customer']



def test_social_provider_configuration_uses_server_credentials_and_fixed_callback(monkeypatch):
    monkeypatch.setenv('META_APP_ID', 'meta-app-id')
    monkeypatch.setenv('META_APP_SECRET', 'meta-app-secret')
    monkeypatch.setenv('META_GRAPH_API_VERSION', 'v24.0')
    config = social._social_provider_config('meta')
    assert config['configured'] is True
    assert config['client_id'] == 'meta-app-id'
    assert config['client_secret'] == 'meta-app-secret'
    assert config['redirect_uri'] == 'http://localhost/api/v1/sales/social/oauth/meta/callback'
    assert 'pages_manage_posts' in config['scopes']
    assert config['authorization_endpoint'].startswith('https://www.facebook.com/v24.0/')


def test_social_account_response_never_exposes_encrypted_or_plain_provider_tokens():
    row = {
        'id': 'account-1', 'provider': 'linkedin', 'platform': 'linkedin',
        'external_id': 'member-1', 'name': 'RTEQ Company', 'scopes': ['w_member_social'],
        'status': 'connected', 'token_ciphertext': 'encrypted-access-secret',
        'refresh_token_ciphertext': 'encrypted-refresh-secret',
        'access_token': 'plain-access-secret', 'refresh_token': 'plain-refresh-secret',
    }
    result = social._social_account_response(row)
    assert result['capabilities']['publish'] is True
    assert result['capabilities']['advertising'] is False
    assert 'token_ciphertext' not in result
    assert 'refresh_token_ciphertext' not in result
    assert 'access_token' not in result
    assert 'refresh_token' not in result
    assert 'encrypted-access-secret' not in str(result)
    assert 'plain-access-secret' not in str(result)


def test_social_provider_capabilities_reflect_only_granted_scopes():
    assert social._social_account_capabilities('facebook', ['pages_manage_posts']) == {
        'publish': True, 'comments': False, 'insights': False, 'advertising': False}
    assert social._social_account_capabilities('instagram', ['instagram_content_publish'])['publish'] is True
    assert social._social_account_capabilities('linkedin', ['openid', 'profile'])['publish'] is False
    assert social._social_account_capabilities('tiktok', ['user.info.basic'])['publish'] is False


def test_start_social_oauth_creates_one_time_hashed_state_and_returns_only_authorization_url(monkeypatch):
    saved = {}
    states = SimpleNamespace(
        delete_many=AsyncMock(),
        insert_one=AsyncMock(side_effect=lambda row: saved.update(row)),
    )
    monkeypatch.setenv('META_APP_ID', 'meta-app-id')
    monkeypatch.setenv('META_APP_SECRET', 'meta-app-secret')
    monkeypatch.setattr(social, 'db', SimpleNamespace(sales_social_oauth_states=states))
    monkeypatch.setattr(social, 'require', AsyncMock())
    monkeypatch.setattr(social, 'rate_limit', AsyncMock())
    result = asyncio.run(social.start_social_oauth('meta', user={'id': 'admin-1', '_session': {'id': 'session-1'}}))
    query = parse_qs(urlparse(result['authorization_url']).query)
    state = query['state'][0]
    assert query['client_id'] == ['meta-app-id']
    assert query['redirect_uri'] == ['http://localhost/api/v1/sales/social/oauth/meta/callback']
    assert saved['state_hash'] == digest(state)
    assert saved['user_id'] == 'admin-1'
    assert saved['session_id'] == 'session-1'
    assert saved['provider'] == 'meta'
    assert saved['expires_at'] > datetime.now(timezone.utc)
    assert 'meta-app-secret' not in result['authorization_url']
    assert state not in str(saved)


def test_social_oauth_provider_not_configured_fails_closed(monkeypatch):
    monkeypatch.delenv('LINKEDIN_CLIENT_ID', raising=False)
    monkeypatch.delenv('LINKEDIN_CLIENT_SECRET', raising=False)
    monkeypatch.setattr(social, 'require', AsyncMock())
    with pytest.raises(HTTPException) as error:
        asyncio.run(social.start_social_oauth('linkedin', user={'id': 'admin-1'}))
    assert error.value.status_code == 409


def test_social_post_schema_rejects_duplicate_account_ids():
    with pytest.raises(ValidationError):
        SocialPostInput(**valid_post(account_ids=['account-1', 'account-1']))


def test_social_post_requires_a_connected_account(monkeypatch):
    monkeypatch.setattr(social, 'published_product', AsyncMock(return_value={
        'product_id': 'product-1', 'approved_assets': [], 'product_sku': 'SKU-1',
        'product_title': {'en': 'Product'}, 'product_slug': 'product',
    }))
    body = SocialPostInput(**valid_post(account_ids=[]))
    with pytest.raises(HTTPException) as error:
        asyncio.run(social.prepared_values(body))
    assert error.value.status_code == 409
    assert error.value.detail['code'] == 'SOCIAL_ACCOUNT_REQUIRED'


def test_social_post_account_selection_must_match_selected_platforms(monkeypatch):
    class Cursor:
        async def to_list(self, limit):
            return [{'id': 'account-1', 'provider': 'meta', 'platform': 'facebook',
                     'external_id': 'page-1', 'name': 'RTEQ Page', 'scopes': ['pages_manage_posts']}]
    monkeypatch.setattr(social, 'published_product', AsyncMock(return_value={
        'product_id': 'product-1', 'approved_assets': [], 'product_sku': 'SKU-1',
        'product_title': {'en': 'Product'}, 'product_slug': 'product',
    }))
    monkeypatch.setattr(social, 'db', SimpleNamespace(
        sales_social_accounts=SimpleNamespace(find=lambda *args, **kwargs: Cursor())))
    body = SocialPostInput(**valid_post(channels=['instagram'], account_ids=['account-1']))
    with pytest.raises(HTTPException) as error:
        asyncio.run(social.prepared_values(body))
    assert error.value.status_code == 422
    assert error.value.detail['code'] == 'SOCIAL_CHANNEL_ACCOUNT_MISMATCH'


def test_social_post_saves_only_selected_account_metadata_and_platforms(monkeypatch):
    class Cursor:
        async def to_list(self, limit):
            return [
                {'id': 'account-1', 'provider': 'meta', 'platform': 'instagram',
                 'external_id': 'ig-1', 'name': 'rteq.official', 'scopes': ['instagram_content_publish']},
                {'id': 'account-2', 'provider': 'linkedin', 'platform': 'linkedin',
                 'external_id': 'member-1', 'name': 'RTEQ LinkedIn', 'scopes': ['w_member_social']},
            ]
    monkeypatch.setattr(social, 'published_product', AsyncMock(return_value={
        'product_id': 'product-1', 'approved_assets': ['/media/product.webp'],
        'product_sku': 'SKU-1', 'product_title': {'en': 'Product'}, 'product_slug': 'product',
    }))
    monkeypatch.setattr(social, 'db', SimpleNamespace(
        sales_social_accounts=SimpleNamespace(find=lambda *args, **kwargs: Cursor())))
    body = SocialPostInput(**valid_post(
        channels=['instagram', 'linkedin'], account_ids=['account-1', 'account-2'],
        asset_url='/media/product.webp'))
    result = asyncio.run(social.prepared_values(body))
    assert result['channels'] == ['instagram', 'linkedin']
    assert result['account_ids'] == ['account-1', 'account-2']
    assert [row['name'] for row in result['account_snapshots']] == ['rteq.official', 'RTEQ LinkedIn']
    assert 'access_token' not in str(result)
    assert 'token_ciphertext' not in str(result)


def test_publication_requires_explicit_gate_and_page_task(monkeypatch):
    account = {'id': 'a', 'provider': 'meta', 'platform': 'facebook', 'status': 'connected',
               'external_id': '123', 'token_ciphertext': 'encrypted',
               'scopes': list(social.FACEBOOK_PUBLISH_SCOPES), 'page_tasks': ['CREATE_CONTENT']}
    monkeypatch.setenv('META_APP_ID', 'test-id')
    monkeypatch.setenv('META_APP_SECRET', 'test-secret')
    monkeypatch.delenv('SOCIAL_FACEBOOK_PUBLISH_ENABLED', raising=False)
    assert social._facebook_publish_blocker(account) == 'publishing_disabled'
    monkeypatch.setenv('SOCIAL_FACEBOOK_PUBLISH_ENABLED', '1')
    assert social._facebook_publish_blocker(account) is None
    assert social._facebook_publish_blocker({**account, 'page_tasks': []}) == 'page_task_missing'
    assert social._facebook_publish_blocker({**account, 'scopes': ['pages_manage_posts']}) == 'permissions_missing'
    assert social._facebook_publish_blocker({**account, 'token_expires_at': '2000-01-01T00:00:00+00:00'}) == 'account_expired'


def test_publication_due_rejects_missing_or_past_schedule():
    moment = datetime.now(timezone.utc)
    assert social._publication_due({}, 'now', moment) == moment.isoformat()
    for value in (None, '2000-01-01T00:00:00+00:00', '2030-01-01T00:00:00'):
        with pytest.raises(HTTPException):
            social._publication_due({'scheduled_at': value}, 'scheduled', moment)
    due = moment + timedelta(hours=1)
    assert social._publication_due({'scheduled_at': due.isoformat()}, 'scheduled', moment) == due.isoformat()


def test_facebook_payload_uses_canonical_product_campaign_link():
    payload = social._facebook_post_payload({'id': 'p', 'product_slug': 'diagnostic-tool',
        'language': 'en', 'channels': ['facebook'], 'caption': 'Product update', 'hashtags': ['RTEQ']})
    assert payload['message'] == 'Product update\n\n#RTEQ'
    assert payload['link'].startswith(social.ORIGIN + '/products/diagnostic-tool?')
    assert 'utm_source=facebook' in payload['link']
    assert payload['published'] == 'true'


def test_worker_claims_only_approved_due_records_and_never_reclaims_uncertain(monkeypatch):
    collection = SimpleNamespace(find_one_and_update=AsyncMock(), update_many=AsyncMock())
    monkeypatch.setattr(social, 'db', SimpleNamespace(sales_social_posts=collection))
    asyncio.run(social.claim_social_publication())
    query, update = collection.find_one_and_update.await_args.args
    assert query['status'] == 'queued'
    assert '$lte' in query['publish_due_at']
    assert update['$set']['status'] == 'publishing'
    asyncio.run(social.recover_expired_social_publications())
    query, update = collection.update_many.await_args.args
    assert query['status'] == 'publishing'
    assert update['$set']['status'] == 'publish_review'


@pytest.mark.parametrize('provider_result, expected', [
    ({'id': '123_456'}, 'published'),
    ({}, 'publish_review'),
    (RuntimeError('transport error'), 'publish_review'),
])
def test_worker_records_provider_confirmation_or_manual_review(monkeypatch, provider_result, expected):
    post = {'id': 'p', 'publish_due_at': datetime.now(timezone.utc).isoformat(),
            'publish_requested_by': 'u', 'product_id': 'product', 'product_slug': 'product',
            'publish_lease_until': (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat(),
            'publish_account_id': 'a', 'channels': ['facebook'], 'caption': 'Update'}
    monkeypatch.setattr(social, 'db', SimpleNamespace(users=SimpleNamespace(
        find_one=AsyncMock(return_value={'id': 'u', 'roles': ['marketing']}))))
    monkeypatch.setattr(social, 'attach_role_capability_overrides', AsyncMock())
    monkeypatch.setattr(social, '_publication_account', AsyncMock(return_value={'id': 'a'}))
    monkeypatch.setattr(social, 'published_product', AsyncMock(return_value={'product_slug': 'product'}))
    send = AsyncMock(side_effect=provider_result) if isinstance(provider_result, Exception) else AsyncMock(return_value=provider_result)
    monkeypatch.setattr(social, '_send_facebook_post', send)
    finish = AsyncMock()
    monkeypatch.setattr(social, '_finish_social_publication', finish)
    asyncio.run(social.process_social_publication(post))
    assert send.await_count == 1
    assert finish.await_args.args[1] == expected
    if expected == 'published':
        assert finish.await_args.kwargs['provider_post_id'] == '123_456'


def test_worker_rechecks_revoked_permissions_before_dispatch(monkeypatch):
    post = {'id': 'p', 'publish_due_at': datetime.now(timezone.utc).isoformat(), 'publish_requested_by': 'u'}
    monkeypatch.setattr(social, 'db', SimpleNamespace(users=SimpleNamespace(
        find_one=AsyncMock(return_value={'id': 'u', 'roles': ['sales_rep']}))))
    monkeypatch.setattr(social, 'attach_role_capability_overrides', AsyncMock())
    send, finish = AsyncMock(), AsyncMock()
    monkeypatch.setattr(social, '_send_facebook_post', send)
    monkeypatch.setattr(social, '_finish_social_publication', finish)
    asyncio.run(social.process_social_publication(post))
    send.assert_not_awaited()
    assert finish.await_args.args[1] == 'publish_failed'


def _connected_engagement_account(**changes):
    return {'id': 'account-1', 'provider': 'meta', 'platform': 'facebook',
            'external_id': '123', 'status': 'connected', 'token_ciphertext': 'encrypted',
            'scopes': list(social.FACEBOOK_ENGAGEMENT_SCOPES), 'page_tasks': ['MODERATE'], **changes}


def _confirmed_engagement_post(**changes):
    return {'id': 'post-1', 'status': 'published', 'channels': ['facebook'],
            'account_ids': ['account-1'], 'publish_account_id': 'account-1',
            'provider_post_id': '123_456', 'account_snapshots': [
                {'id': 'account-1', 'provider': 'meta', 'platform': 'facebook', 'external_id': '123'}],
            **changes}


def test_engagement_readiness_is_independent_of_publication_switch(monkeypatch):
    monkeypatch.setenv('META_APP_ID', 'test-id')
    monkeypatch.setenv('META_APP_SECRET', 'test-secret')
    monkeypatch.setenv('SOCIAL_FACEBOOK_PUBLISH_ENABLED', '0')
    account = _connected_engagement_account()
    assert social._facebook_engagement_blocker(account) is None
    assert social._facebook_publish_blocker(account) == 'publishing_disabled'
    assert social._facebook_engagement_blocker(_connected_engagement_account(page_tasks=[])) == 'page_task_missing'
    assert social._facebook_engagement_blocker(_connected_engagement_account(scopes=['pages_read_engagement'])) == 'permissions_missing'
    assert social._facebook_engagement_blocker(_connected_engagement_account(token_expires_at='invalid')) == 'account_expired'


@pytest.mark.parametrize('changes', [
    {'status': 'planned'}, {'channels': ['instagram']},
    {'provider_post_id': '999_456'}, {'provider_post_id': '123_456/likes'},
    {'publish_account_id': 'other'}, {'account_snapshots': []},
    {'account_snapshots': [{'id':'account-1','provider':'meta','platform':'facebook','external_id':'999'}]},
])
def test_engagement_rejects_unconfirmed_or_cross_page_targets(monkeypatch, changes):
    monkeypatch.setenv('META_APP_ID', 'test-id')
    monkeypatch.setenv('META_APP_SECRET', 'test-secret')
    monkeypatch.setattr(social, 'db', SimpleNamespace(sales_social_accounts=SimpleNamespace(
        find_one=AsyncMock(return_value=_connected_engagement_account()))))
    send = AsyncMock()
    monkeypatch.setattr(social, '_social_http_json', send)
    with pytest.raises(HTTPException) as error:
        asyncio.run(social._engagement_target(_confirmed_engagement_post(**changes)))
    assert error.value.status_code == 409
    send.assert_not_awaited()


def test_engagement_requires_manager_before_accessing_any_post(monkeypatch):
    scoped = AsyncMock()
    monkeypatch.setattr(social, 'scoped_post', scoped)
    monkeypatch.setattr(social, 'require', AsyncMock(side_effect=HTTPException(403)))
    with pytest.raises(HTTPException):
        asyncio.run(social.social_post_engagement('post-1', user={'id':'rep','roles':['sales_rep']}))
    scoped.assert_not_awaited()


@pytest.mark.parametrize('reaction_response, expected', [
    ({'id':'123_456','reactions':{'summary':{'total_count':7}}}, 7),
    ({'id':'999_456','reactions':{'summary':{'total_count':7}}}, None),
    ({'id':'123_456','reactions':{'summary':{'total_count':0}}}, 0),
    (RuntimeError('provider unavailable'), None),
])
def test_engagement_returns_bounded_text_and_counts_without_provider_credentials(monkeypatch, reaction_response, expected):
    account = _connected_engagement_account()
    monkeypatch.setenv('META_APP_ID','test-id')
    monkeypatch.setenv('META_APP_SECRET','test-secret')
    monkeypatch.setattr(social,'db',SimpleNamespace(sales_social_accounts=SimpleNamespace(
        find_one=AsyncMock(return_value=account))))
    monkeypatch.setattr(social,'require',AsyncMock())
    monkeypatch.setattr(social,'rate_limit',AsyncMock())
    monkeypatch.setattr(social,'scoped_post',AsyncMock(return_value=_confirmed_engagement_post()))
    monkeypatch.setattr(social,'_facebook_graph_context',lambda account: ('https://graph.facebook.com/v24.0',{'Authorization':'Bearer secret-fixture'}))
    raw = {'data':[{'message':'Test comment','created_time':'2026-12-01T10:00:00+0000',
                    'from':{'id':'private-id','name':'Private name'}}]*30,
           'summary':{'total_count':32},'paging':{'next':'https://example.test/?access_token=secret-fixture'}}
    provider = AsyncMock(side_effect=[raw,reaction_response])
    monkeypatch.setattr(social,'_social_http_json',provider)
    result = asyncio.run(social.social_post_engagement('post-1',user={'id':'manager','roles':['marketing']}))
    assert len(result['comments']) == 25
    assert result['comment_total'] == 32 and result['has_more_comments'] is True
    assert result['reaction_total'] == expected
    assert 'secret-fixture' not in str(result) and 'private-id' not in str(result) and 'Private name' not in str(result)
    assert provider.await_args_list[0].args == ('GET','https://graph.facebook.com/v24.0/123_456/comments')
    assert provider.await_args_list[1].args == ('GET','https://graph.facebook.com/v24.0/123_456')
    assert provider.await_args_list[0].kwargs['params']['limit'] == 25
