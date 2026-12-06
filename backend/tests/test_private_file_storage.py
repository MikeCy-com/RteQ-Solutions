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



@pytest.mark.parametrize('kind,collection',[('file_asset','file_assets'),('ticket_attachment','ticket_attachments'),('customer_document','customer_documents')])
def test_scan_worker_reads_private_volume_and_marks_clean_after_scanner_clearance(tmp_path,monkeypatch,kind,collection):
    import asyncio
    import hashlib
    from types import SimpleNamespace
    import file_scan_worker as worker

    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    original=b'FAKE-ECU-READ-NOT-A-REAL-CALIBRATION'
    key=p.save_private_file(original,'.bin')
    asset={'id':'asset-1','status':'quarantined','storage_path':key,
           'size':len(original),'sha256':hashlib.sha256(original).hexdigest()}
    class Assets:
        async def find_one(self,query,projection):return dict(asset)
        async def update_one(self,query,changes):
            assert query['id']=='asset-1' and query['status']=='quarantined'
            asset.update(changes['$set'])
            return SimpleNamespace(modified_count=1)
    class Updates:
        def __init__(self):self.rows=[]
        async def insert_one(self,row):
            self.rows.append(row)
            return SimpleNamespace(inserted_id=row['id'])
        async def update_one(self,query,update,upsert=False):
            self.rows.append((query,update))
            return SimpleNamespace(modified_count=1)
    jobs,events=Updates(),Updates()
    class FakeDB:
        file_assets=Assets()
        file_scan_jobs=jobs
        audit_events=events
        def __getitem__(self,key):
            assert key==collection
            return self.file_assets
    monkeypatch.setattr(worker,'db',FakeDB())
    # Simulate a configured trusted scanner returning clean after examining bytes.
    monkeypatch.setattr(worker,'scan',lambda raw:'clean' if raw==original else 'rejected')
    asyncio.run(worker.process_claimed_scan_job({
        'id':'scan-1','asset_id':'asset-1','asset_kind':kind,'attempts':1}))
    assert asset['status']=='clean'
    assert any(row[1].get('$set',{}).get('state')=='processed' for row in jobs.rows)
    assert events.rows
