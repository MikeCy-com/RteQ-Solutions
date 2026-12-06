"""Offline regression tests for verified migration and compare-and-swap references."""
import asyncio
import hashlib
from types import SimpleNamespace
import pytest
from media_migration import run_migration,verify_bytes

class Cursor:
    def __init__(self,rows):self.rows=rows
    def limit(self,n):return Cursor(self.rows[:n])
    def __aiter__(self):self.it=iter(self.rows);return self
    async def __anext__(self):
        try:return dict(next(self.it))
        except StopIteration:raise StopAsyncIteration

class Collection:
    def __init__(self,rows):self.rows=rows;self.updates=[]
    def find(self,query,projection):return Cursor(self.rows)
    async def update_one(self,query,update):
        self.updates.append((query,update))
        for row in self.rows:
            if all(row.get(k)==v for k,v in query.items()):
                row.update(update['$set'])
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)

class DB:
    def __init__(self,rows):self.collections={k:Collection(v) for k,v in rows.items()}
    def __getitem__(self,key):return self.collections.setdefault(key,Collection([]))

def record(data):
    return {'id':'asset-1','storage_path':'old/shop/pic.webp','sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}

def enable(monkeypatch):
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.setenv('EMERGENT_LLM_KEY','test-placeholder')

def test_dry_run_never_reads_or_writes(monkeypatch):
    db=DB({'media_assets':[record(b'original')]})
    result=asyncio.run(run_migration(db=db,reader=lambda _:pytest.fail('Unexpected read')))
    assert result==dict(checked=1,present=0,missing=1,copied=0,unverified=0,failed=0)
    assert not db['media_assets'].updates

def test_verified_copy_updates_pointer_only_and_is_idempotent(monkeypatch):
    enable(monkeypatch)
    row=record(b'original')
    db=DB({'media_assets':[row]})
    options=dict(execute=True,db=db,reader=lambda _:b'original',
                 public_copy=lambda row,data:'media-local-v1/shop/asset-1.webp')
    first=asyncio.run(run_migration(**options))
    second=asyncio.run(run_migration(**options))
    assert first['copied']==1 and first['failed']==0
    assert second['present']==1 and second['copied']==0
    assert db['media_assets'].updates[0][1]=={'$set':{'storage_path':'media-local-v1/shop/asset-1.webp'}}

def test_corrupt_source_never_reaches_destination(monkeypatch):
    enable(monkeypatch)
    db=DB({'customer_documents':[record(b'original')]})
    result=asyncio.run(run_migration(execute=True,db=db,reader=lambda _:b'bad',
                 private_copy=lambda *args:pytest.fail('Unexpected copy')))
    assert result['failed']==1 and not db['customer_documents'].updates

def test_unverified_source_is_not_copied(monkeypatch):
    enable(monkeypatch)
    row=record(b'original');row.pop('sha256')
    db=DB({'media_assets':[row]})
    result=asyncio.run(run_migration(execute=True,db=db,reader=lambda _:pytest.fail('Unexpected read')))
    assert result['unverified']==1 and not db['media_assets'].updates

def test_concurrent_record_change_prevents_pointer_swap(monkeypatch):
    enable(monkeypatch)
    row=record(b'original')
    db=DB({'media_assets':[row]})
    def copy(old,data):
        row['storage_path']='newer/path.webp'
        return 'media-local-v1/shop/asset-1.webp'
    result=asyncio.run(run_migration(execute=True,db=db,reader=lambda _:b'original',public_copy=copy))
    assert result['failed']==1 and row['storage_path']=='newer/path.webp'

def test_execution_requires_mount_and_credentials(monkeypatch):
    monkeypatch.delenv('STORAGE_REQUIRE_MOUNT',raising=False)
    with pytest.raises(RuntimeError,match='STORAGE_REQUIRE_MOUNT'):
        asyncio.run(run_migration(execute=True,db=DB({})))
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    with pytest.raises(RuntimeError,match='credentials'):
        asyncio.run(run_migration(execute=True,db=DB({})))

def test_verification_requires_exact_metadata():
    data=b'data'
    verify_bytes(data,hashlib.sha256(data).hexdigest(),len(data))
    with pytest.raises(ValueError):verify_bytes(data,None,len(data))
    with pytest.raises(ValueError):verify_bytes(data,hashlib.sha256(data).hexdigest(),99)
