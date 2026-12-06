"""Public media persistence regression tests for VPS deployments."""
import hashlib
import os
import sys
from types import SimpleNamespace

import pytest

from media_storage import (
    MediaStorageUnavailable, get_media_object, media_key, put_media_object,
)


def test_media_round_trip_without_external_object_store_credentials(monkeypatch,tmp_path):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    monkeypatch.delenv('STORAGE_APP_NAME',raising=False)
    data=b'RIFF' + b'example sanitized webp payload'
    saved=put_media_object('cms','sample-1',data)
    assert saved['path']=='media-local-v1/cms/sample-1.webp'
    assert saved['sha256']==hashlib.sha256(data).hexdigest()
    assert get_media_object(saved['path'])==data
    assert os.stat(tmp_path/'cms'/'sample-1.webp').st_size==len(data)


def test_shop_uses_independent_storage_namespace(monkeypatch,tmp_path):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    a=put_media_object('cms','same',b'cms')
    b=put_media_object('shop','same',b'shop')
    assert get_media_object(a['path'])==b'cms'
    assert get_media_object(b['path'])==b'shop'


def test_storage_missing_persistent_mount_fails_closed(monkeypatch,tmp_path):
    monkeypatch.delenv('MEDIA_STORAGE_ROOT',raising=False)
    with pytest.raises(MediaStorageUnavailable):
        put_media_object('cms','missing',b'data')
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path/'not-mounted'))
    with pytest.raises(MediaStorageUnavailable):
        put_media_object('cms','missing',b'data')


def test_paths_cannot_escape_media_volume(monkeypatch,tmp_path):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    for path in ['../secret','media-local-v1/cms/../secret.webp','media-local-v1/private/file.webp']:
        with pytest.raises(ValueError):
            get_media_object(path if path.startswith('media-local-v1/') else 'media-local-v1/'+path)
    with pytest.raises(ValueError):
        media_key('cms','../../private')
    with pytest.raises(ValueError):
        media_key('private','file')


def test_legacy_media_is_read_through_existing_storage_backend(monkeypatch):
    monkeypatch.setitem(sys.modules,'storage',SimpleNamespace(get_object=lambda key: b'previous media' if key=='old/cms/asset.webp' else b''))
    assert get_media_object('old/cms/asset.webp')==b'previous media'


def test_existing_ids_are_never_silently_overwritten(monkeypatch,tmp_path):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    put_media_object('cms','existing',b'old content')
    with pytest.raises(MediaStorageUnavailable):
        put_media_object('cms','existing',b'new content')
    assert get_media_object('media-local-v1/cms/existing.webp')==b'old content'


def test_parallel_uploads_cannot_replace_an_existing_asset(monkeypatch,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    def submit(n):
        try:
            put_media_object('shop','parallel',f'image-{n}'.encode())
            return n
        except MediaStorageUnavailable:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(submit,range(8)))
    successful=[n for n in results if n is not None]
    assert len(successful)==1
    assert get_media_object('media-local-v1/shop/parallel.webp')==f'image-{successful[0]}'.encode()


def test_required_mount_rejects_existing_ephemeral_directory(monkeypatch,tmp_path):
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    from private_file_storage import save_private_file, PrivateFileStorageUnavailable
    with pytest.raises(MediaStorageUnavailable):
        put_media_object('cms','unmounted',b'data')
    with pytest.raises(PrivateFileStorageUnavailable):
        save_private_file(b'data','.pdf')
    assert not list(tmp_path.iterdir())
