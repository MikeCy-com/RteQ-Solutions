import asyncio
import hashlib
from types import SimpleNamespace
from legacy_storage_audit import audit_legacy, classify, verify_bytes

class Cursor:
    def __init__(self, rows): self.rows = rows
    def limit(self, n): return Cursor(self.rows[:n])
    def __aiter__(self): self.it = iter(self.rows); return self
    async def __anext__(self):
        try: return next(self.it)
        except StopIteration: raise StopAsyncIteration

class DB:
    def __init__(self, rows): self.rows = rows
    def __getitem__(self, key):
        return SimpleNamespace(find=lambda *args: Cursor(self.rows.get(key, [])))

def test_inventory_never_reads_objects_by_default():
    db = DB({'media_assets':[{'storage_path':'legacy/image'}, {'storage_path':'media-local-v1/cms/id.webp'}]})
    report = asyncio.run(audit_legacy(db=db, reader=lambda _: (_ for _ in ()).throw(AssertionError())))
    assert report['media_assets']['legacy'] == 1
    assert report['media_assets']['local'] == 1

def test_integrity_and_namespace_checks():
    data = b'example'
    row = {'storage_path':'legacy/file.pdf','size':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    assert verify_bytes(row,data)
    assert not verify_bytes(row,b'wrong')
    assert classify({'storage_path':'media-local-v1/cms/id.webp'},'private-local-v1/') == 'invalid'
    db = DB({'customer_documents':[row, {'storage_path':'legacy/unverified'}]})
    result = asyncio.run(audit_legacy(db=db,verify=True,reader=lambda _:data))
    assert result['customer_documents']['verified'] == 1
    assert result['customer_documents']['unverified'] == 1
