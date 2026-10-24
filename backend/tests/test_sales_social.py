"""Validation and link-safety checks for Sales social post planning."""
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_social_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from core import PERMISSIONS
from sales_social import SocialPostInput, approved_product_assets, build_share_links, build_social_asset_pack, validate_product_asset


def valid_post(**overrides):
    values = {
        'product_id': 'product-1', 'channels': ['instagram', 'linkedin'],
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
