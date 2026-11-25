"""Persistent local media storage must survive request/restart boundaries."""
import os
import pytest
import requests

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_storage_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from storage import put_object,get_object,local_object_path

def test_private_local_media_is_persisted_and_read_back(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    result=put_object('rteq/cms/image.webp',b'valid-webp-bytes','image/webp')
    assert result['path']=='rteq/cms/image.webp'
    assert get_object(result['path'])==b'valid-webp-bytes'
    assert (tmp_path/'rteq/cms/image.webp').is_file()

@pytest.mark.parametrize('object_name', ['../secret', 'rteq/../secret', '/etc/passwd', r'rteq\bad', ''])
def test_local_storage_never_reads_outside_private_volume(tmp_path,monkeypatch,object_name):
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    with pytest.raises(requests.RequestException):
        local_object_path(object_name)

def test_missing_media_does_not_silently_create_an_empty_image(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    monkeypatch.delenv('STORAGE_FALLBACK_TO_REMOTE',raising=False)
    with pytest.raises(requests.RequestException):
        get_object('rteq/cms/missing.webp')

def test_webp_signature_for_private_uploads():
    from storage import image_file_signature_matches, validated_content_type
    valid=b'RIFF'+(12).to_bytes(4,'little')+b'WEBPVP8 '+b'content'
    assert image_file_signature_matches('.webp',valid)
    assert validated_content_type('.webp',valid)=='image/webp'
    assert not image_file_signature_matches('.webp',b'RIFF1234WAVE')
    assert not image_file_signature_matches('.webp',b'<html>broken upload</html>')
    assert image_file_signature_matches('.png',b'\x89PNG\r\n\x1a\n')


def test_storage_readiness_uses_the_actual_volume_and_cleans_up(tmp_path,monkeypatch):
    from storage import storage_readiness
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    assert storage_readiness()=={'backend':'local','status':'ready'}
    assert not list(tmp_path.iterdir())


def test_symlink_cannot_redirect_a_media_upload_outside_the_volume(tmp_path,monkeypatch):
    external=tmp_path/'external'
    external.mkdir()
    root=tmp_path/'media'
    root.mkdir()
    (root/'unsafe').symlink_to(external,target_is_directory=True)
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(root))
    with pytest.raises(requests.RequestException):
        put_object('unsafe/stolen.webp',b'data','image/webp')
    assert not (external/'stolen.webp').exists()


def test_local_storage_overwrite_is_atomic_and_latest_bytes_survive(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    monkeypatch.delenv('STORAGE_FALLBACK_TO_REMOTE',raising=False)
    name='rteq/shop/product.webp'
    put_object(name,b'first','image/webp')
    put_object(name,b'second','image/webp')
    assert get_object(name)==b'second'
    assert not list((tmp_path/'rteq/shop').glob('.upload-*'))


def test_missing_required_docker_mount_blocks_writes_and_readiness(tmp_path,monkeypatch):
    from storage import storage_readiness
    monkeypatch.setenv('STORAGE_BACKEND','local')
    monkeypatch.setenv('STORAGE_LOCAL_ROOT',str(tmp_path))
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    assert storage_readiness()=={'backend':'local','status':'unavailable'}
    with pytest.raises(requests.RequestException,match='Persistent media storage is unavailable'):
        put_object('rteq/cms/no-volume.webp',b'image','image/webp')
    assert not (tmp_path/'rteq').exists()
