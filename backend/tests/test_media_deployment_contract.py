"""Regression: both supported VPS Compose paths must persist uploaded images."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def test_both_compose_variants_attach_same_durable_image_volume():
    for filename in ('docker-compose.yml','docker-compose.hostinger.yml'):
        text=(ROOT/filename).read_text(encoding='utf-8')
        api=text.split('  api:\n',1)[1].split('\n  frontend:\n',1)[0]
        assert 'MEDIA_STORAGE_ROOT: /var/lib/rteq/media' in api
        assert '- media_data:/var/lib/rteq/media' in api
        assert 'media_data:\n    name: rteq_media_data' in text


def test_hostinger_unprivileged_api_volume_has_nonnetworked_owner_initialization():
    text=(ROOT/'docker-compose.hostinger.yml').read_text(encoding='utf-8')
    start=text.index('  media-init:\n')
    end=text.index('\n  api:\n',start)
    init=text[start:end]
    assert 'user: "0:0"' in init
    assert 'network_mode: "none"' in init
    assert 'chown 10001:10001 /var/lib/rteq/media' in init
    assert '- media_data:/var/lib/rteq/media' in init
    api=text[end:text.index('\n  frontend:\n',end)]
    assert 'user: "10001:10001"' in api
    assert 'media-init:\n        condition: service_completed_successfully' in api


def test_hostinger_api_dependencies_are_versioned_by_requirements_content():
    config=(ROOT/'docker-compose.hostinger.yml').read_text(encoding='utf-8')
    api=config.split('  api:\n',1)[1].split('\n  frontend:\n',1)[0]
    assert 'requirements_hash=$$(sha256sum /src/backend/requirements.txt' in api
    assert 'installed_hash=$$(cat /tmp/rteq-python-libs/.requirements-sha' in api
    assert 'if [ "$$requirements_hash" != "$$installed_hash" ]; then' in api
    assert 'printf ' in api and '/tmp/rteq-python-libs/.requirements-sha' in api
    assert '.requirements-installed' not in api
