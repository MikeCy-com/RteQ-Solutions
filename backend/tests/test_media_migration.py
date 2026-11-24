"""Read-only and verified-copy tests for the Hostinger migration command."""
import asyncio
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_media_migration_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from media_migration import run_migration,verify_bytes


class Cursor:
    def __init__(self,rows):self.rows=rows
    def limit(self,n):return Cursor(self.rows[:n])
    def __aiter__(self):
        self.items=iter(self.rows)
        return self
    async def __anext__(self):
        try:return next(self.items)
        except StopIteration:raise StopAsyncIteration


class FakeDB:
    def __init__(self,rows):self.rows=rows
    def __getitem__(self,key):
        records=self.rows.get(key,[])
        return SimpleNamespace(find=lambda query,projection:Cursor(records))


def setup(tmp_path,remote):
    def target(path):
        assert path and '..' not in path and not path.startswith('/')
        return tmp_path.joinpath(*path.split('/'))
    def put(path,data,content_type):
        destination=target(path)
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_bytes(data)
        return {'path':path}
    return SimpleNamespace(
        storage_backend=lambda:'local',
        storage_readiness=lambda:{'status':'ready'},
        local_object_path=target,
        put_object=put,
        _remote_get=lambda path:remote[path],
    )


def record_for(data,path='rteq/cms/pic.webp'):
    return {'storage_path':path,'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}


def test_dry_run_does_not_fetch_or_write_legacy_media(tmp_path,monkeypatch):
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    db=FakeDB({'media_assets':[record_for(b'legacy-image')]})
    storage=setup(tmp_path,{})
    summary=asyncio.run(run_migration(db=db,storage=storage))
    assert summary=={'checked':1,'present':0,'missing':1,'copied':0,'failed':0}
    assert not list(tmp_path.rglob('*.webp'))


def test_execute_copies_only_verified_missing_media(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.setenv('EMERGENT_LLM_KEY','test-placeholder')
    original=b'image-with-integrity'
    path='rteq/shop/asset.webp'
    db=FakeDB({'media_assets':[record_for(original,path)]})
    storage=setup(tmp_path,{path:original})
    first=asyncio.run(run_migration(execute=True,db=db,storage=storage))
    second=asyncio.run(run_migration(execute=True,db=db,storage=storage))
    assert first['copied']==1 and first['failed']==0
    assert second['copied']==0 and second['present']==1
    assert (tmp_path/path).read_bytes()==original


def test_corrupted_remote_asset_is_not_saved(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.setenv('EMERGENT_LLM_KEY','test-placeholder')
    path='rteq/private/file.jpg'
    db=FakeDB({'customer_documents':[record_for(b'correct',path)]})
    storage=setup(tmp_path,{path:b'corrupted'})
    status=asyncio.run(run_migration(execute=True,db=db,storage=storage))
    assert status['failed']==1 and status['copied']==0
    assert not (tmp_path/path).exists()


def test_existing_mismatched_copy_is_never_overwritten(tmp_path,monkeypatch):
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.setenv('EMERGENT_LLM_KEY','test-placeholder')
    path='rteq/private/file.jpg'
    destination=tmp_path/path
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b'mismatched')
    db=FakeDB({'file_assets':[record_for(b'correct',path)]})
    status=asyncio.run(run_migration(execute=True,db=db,storage=setup(tmp_path,{path:b'correct'})))
    assert status['failed']==1 and status['copied']==0
    assert destination.read_bytes()==b'mismatched'


def test_copy_requires_mount_guard_and_remote_credentials(tmp_path,monkeypatch):
    storage=setup(tmp_path,{})
    monkeypatch.delenv('STORAGE_REQUIRE_MOUNT',raising=False)
    with pytest.raises(RuntimeError,match='STORAGE_REQUIRE_MOUNT'):
        asyncio.run(run_migration(execute=True,db=FakeDB({}),storage=storage))
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    with pytest.raises(RuntimeError,match='credentials'):
        asyncio.run(run_migration(execute=True,db=FakeDB({}),storage=storage))


def test_integrity_check_requires_nonempty_bytes_and_matches_size():
    verify_bytes(b'data',hashlib.sha256(b'data').hexdigest(),4)
    with pytest.raises(ValueError):
        verify_bytes(b'',None,None)
    with pytest.raises(ValueError):
        verify_bytes(b'data',None,10)
