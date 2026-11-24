"""Audit or safely copy legacy Emergent media into the Hostinger Docker volume.

Run only *inside* the mounted API container with the existing, private DB and
object-storage credentials. Dry-run is the default. Nothing is removed from
the legacy store. Never log object paths, customer IDs, or secret credentials.
"""
import argparse
import asyncio
import hashlib
import os
from pathlib import Path

import requests

SOURCES=(
    ('media_assets','storage_path','sha256','size'),
    ('users','avatar_path','avatar_sha256',None),
    ('website_key_quotes','storage_path','image_sha256','image_size'),
    ('customer_documents','storage_path','sha256','size'),
    ('ticket_attachments','storage_path','sha256','size'),
    ('file_assets','storage_path','sha256','size'),
)


def verify_bytes(data,expected_sha=None,expected_size=None):
    """Fail before any write if known historical integrity metadata differs."""
    if not isinstance(data,bytes) or not data:
        raise ValueError('Empty or invalid legacy media object.')
    if expected_sha and hashlib.sha256(data).hexdigest()!=expected_sha:
        raise ValueError('Legacy media SHA256 mismatch.')
    if expected_size is not None and len(data)!=int(expected_size):
        raise ValueError('Legacy media size mismatch.')


def check_target(path,expected_sha,expected_size,*,local_object_path):
    """Return true if a complete, verified local copy already exists."""
    target=local_object_path(path)
    if not target.exists():
        return False
    if not target.is_file():
        raise ValueError('Local media path is not a regular file.')
    verify_bytes(target.read_bytes(),expected_sha,expected_size)
    return True


async def run_migration(*,execute=False,limit=0,db=None,storage=None):
    if storage is None:
        import storage as storage_module
        storage=storage_module
    if db is None:
        from core import db as app_db
        db=app_db
    if storage.storage_backend()!='local':
        raise RuntimeError('Migration requires STORAGE_BACKEND=local.')
    if execute and os.environ.get('STORAGE_REQUIRE_MOUNT')!='1':
        raise RuntimeError('Writes require STORAGE_REQUIRE_MOUNT=1 in the API container.')
    if execute and not (os.environ.get('EMERGENT_LLM_KEY') or '').strip():
        raise RuntimeError('Legacy storage credentials are required to copy missing objects.')
    if storage.storage_readiness().get('status')!='ready':
        raise RuntimeError('The Hostinger persistent-media volume is not ready.')
    summary={'checked':0,'present':0,'missing':0,'copied':0,'failed':0}
    for collection,path_field,sha_field,size_field in SOURCES:
        query={path_field:{'$type':'string','$ne':''}}
        projection={'_id':0,path_field:1,sha_field:1}
        if size_field:
            projection[size_field]=1
        cursor=db[collection].find(query,projection)
        if limit:cursor=cursor.limit(limit)
        async for record in cursor:
            summary['checked']+=1
            path=record.get(path_field)
            expected_sha=record.get(sha_field)
            expected_size=record.get(size_field) if size_field else None
            try:
                exists=await asyncio.to_thread(
                    check_target,path,expected_sha,expected_size,
                    local_object_path=storage.local_object_path)
                if exists:
                    summary['present']+=1
                elif not execute:
                    summary['missing']+=1
                else:
                    original=await asyncio.to_thread(storage._remote_get,path)
                    verify_bytes(original,expected_sha,expected_size)
                    await asyncio.to_thread(storage.put_object,path,original,
                                            'application/octet-stream')
                    ok=await asyncio.to_thread(
                        check_target,path,expected_sha,expected_size,
                        local_object_path=storage.local_object_path)
                    if not ok:
                        raise RuntimeError('Copied media could not be read back.')
                    summary['copied']+=1
            except (OSError,ValueError,TypeError,RuntimeError,requests.RequestException):
                # Fail individual records without exposing their private paths.
                summary['failed']+=1
    return summary


def main():
    parser=argparse.ArgumentParser(description='Audit/copy legacy private media into Hostinger')
    parser.add_argument('--execute',action='store_true',help='Copy verified missing assets; default is read-only.')
    parser.add_argument('--limit',type=int,default=0,
                        help='Maximum records per collection; 0 means no limit.')
    options=parser.parse_args()
    if options.limit<0:parser.error('--limit must not be negative')
    summary=asyncio.run(run_migration(execute=options.execute,limit=options.limit))
    for key,value in summary.items():
        print(f'{key}: {value}')
    if summary['failed']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
