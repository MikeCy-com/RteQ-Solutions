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
