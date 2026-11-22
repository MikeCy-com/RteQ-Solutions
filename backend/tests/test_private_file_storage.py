"""Private ECU file volume never exposes unscoped paths or overwrites files."""
import io
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
import private_file_storage as p


def test_private_store_roundtrip_and_not_overwritten(tmp_path,monkeypatch):
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    payload=b'original-binary-read\x00\x10'
    key=p.save_private_file(payload,'.bin')
    assert key.startswith('private-local-v1/')
    assert p.read_private_file(key)==payload
    path=tmp_path/key.removeprefix(p.PREFIX)
    assert path.exists()
    assert path.stat().st_mode&0o777==0o600
    other=p.save_private_file(b'modified',' .bin'.strip())
    assert other!=key
    assert p.read_private_file(key)==payload


@pytest.mark.parametrize('key',[
    'private-local-v1/../somefile.bin',
    'private-local-v1/01234.bin',
    'private-local-v1/'+('a'*48)+'/secret.bin',
    'private-local-v1/'+('a'*48)+'.exe',
    'private-local-v1/'+('A'*48)+'.bin',
    'old-service/private/account.bin',
])
def test_invalid_local_storage_paths_rejected(tmp_path,monkeypatch,key):
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    with pytest.raises(p.PrivateFileStorageUnavailable):
        p.read_private_file(key)


def test_missing_or_symlinked_root_fails_closed(tmp_path,monkeypatch):
    monkeypatch.delenv('PRIVATE_FILE_STORAGE_ROOT',raising=False)
    with pytest.raises(p.PrivateFileStorageUnavailable):p.save_private_file(b'a','.bin')
    root=tmp_path/'private'
    root.mkdir()
    symlink=tmp_path/'link'
    symlink.symlink_to(root,target_is_directory=True)
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(symlink))
    with pytest.raises(p.PrivateFileStorageUnavailable):p.save_private_file(b'a','.bin')


def test_symlinked_asset_is_not_followed(tmp_path,monkeypatch):
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    key='private-local-v1/'+('a'*48)+'.bin'
    outside=tmp_path.parent/'external-example.bin'
    outside.write_bytes(b'not-public')
    (tmp_path/key.removeprefix(p.PREFIX)).symlink_to(outside)
    with pytest.raises(p.PrivateFileStorageUnavailable):p.read_private_file(key)


def test_concurrent_uploads_get_distinct_keys(tmp_path,monkeypatch):
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    with ThreadPoolExecutor(max_workers=8) as pool:
        keys=list(pool.map(lambda i:p.save_private_file(bytes([i])*512,'.ori'),range(16)))
    assert len(set(keys))==16
    for i,key in enumerate(keys):assert p.read_private_file(key)==bytes([i])*512


def test_rejects_unsupported_extensions_and_oversize(tmp_path,monkeypatch):
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    for ext in ('.exe','../evil','.zip'):
        with pytest.raises(p.PrivateFileStorageUnavailable):
            p.save_private_file(b'hello',ext)
    with pytest.raises(p.PrivateFileStorageUnavailable):
        p.save_private_file(b'X'*(p.MAX_STORED_BYTES+1),'.bin')


def test_both_compose_profiles_mount_private_non_public_volume():
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    for file in ('docker-compose.yml','docker-compose.hostinger.yml'):
        src=(root/file).read_text()
        assert 'private_file_data:\n    name: rteq_private_file_data' in src
        assert 'PRIVATE_FILE_STORAGE_ROOT: /var/lib/rteq/private-files' in src
        api=src.split('  api:\n',1)[1].split('\n  frontend:\n',1)[0]
        assert '- private_file_data:/var/lib/rteq/private-files' in api
        assert 'private-files-init:\n        condition: service_completed_successfully' in api
        init=src.split('  private-files-init:\n',1)[1].split('\n  api:\n',1)[0]
        assert 'chown 10001:10001 /var/lib/rteq/private-files' in init
        assert 'chmod 0700 /var/lib/rteq/private-files' in init
        assert 'network_mode: "none"' in init
        frontend=src.split('  frontend:\n',1)[1].split('\nvolumes:',1)[0]
        assert '- private_file_data:/var/lib/rteq/private-files' not in frontend
