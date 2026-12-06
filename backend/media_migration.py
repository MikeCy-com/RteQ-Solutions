"""Verified migration to the current separated public and private storage adapters.

Dry-run is the default and does not fetch bytes or write records. Execute only
during a backed-up maintenance window. Legacy objects are never deleted.
"""
import argparse
import asyncio
import hashlib
import os
import re
from pathlib import PurePosixPath

SOURCES=(
    ('media_assets','storage_path','sha256','size','media-local-v1/'),
    ('users','avatar_path','avatar_sha256',None,'private-local-v1/'),
    ('website_key_quotes','storage_path','image_sha256','image_size','private-local-v1/'),
    ('customer_documents','storage_path','sha256','size','private-local-v1/'),
    ('ticket_attachments','storage_path','sha256','size','private-local-v1/'),
    ('file_assets','storage_path','sha256','size','private-local-v1/'),
)

def verify_bytes(data,expected_sha,expected_size=None):
    if not isinstance(data,bytes) or not data or len(data)>20*1024*1024:
        raise ValueError('Invalid media payload.')
    if not isinstance(expected_sha,str) or not re.fullmatch(r'[0-9a-f]{64}',expected_sha):
        raise ValueError('Verified historical SHA-256 is required.')
    if hashlib.sha256(data).hexdigest()!=expected_sha:
        raise ValueError('Media integrity mismatch.')
    if expected_size is not None and (type(expected_size) is not int or len(data)!=expected_size):
        raise ValueError('Media size mismatch.')

def _public_copy(row,data):
    from media_storage import media_key,put_media_object,get_media_object,MediaStorageUnavailable
    from PIL import Image
    from io import BytesIO
    purpose=row.get('purpose') or 'cms'
    key=media_key(purpose,row['id'])
    # Preserve the verified source bytes, but never publish an unsupported
    # format or animation through the managed WebP route.
    with Image.open(BytesIO(data)) as image:
        if image.format!='WEBP' or image.width*image.height>30_000_000 or getattr(image,'is_animated',False):
            raise ValueError('Unsupported public image.')
        image.verify()
    try:
        put_media_object(purpose,row['id'],data)
    except MediaStorageUnavailable:
        # A previous interrupted migration may have written this immutable ID.
        # The readback below must match exactly; never overwrite it.
        pass
    if get_media_object(key)!=data:
        raise ValueError('Public media readback mismatch.')
    return key

def _private_copy(row,data,path_field):
    from private_file_storage import save_private_file,read_private_file,EXTENSIONS
    ext=PurePosixPath(row[path_field]).suffix.lower()
    if ext not in EXTENSIONS:
        raise ValueError('Unsupported private file extension.')
    key=save_private_file(data,ext)
    if read_private_file(key)!=data:
        raise ValueError('Private media readback mismatch.')
    return key

async def run_migration(*,execute=False,limit=100,db=None,reader=None,public_copy=None,private_copy=None):
    if not 1<=limit<=10000:
        raise ValueError('Limit must be between 1 and 10000 per collection.')
    if execute:
        if os.environ.get('STORAGE_REQUIRE_MOUNT')!='1':
            raise RuntimeError('Writes require STORAGE_REQUIRE_MOUNT=1.')
        if not (os.environ.get('EMERGENT_LLM_KEY') or '').strip():
            raise RuntimeError('Legacy storage credentials are required.')
        if reader is None:
            from storage import get_object
            reader=get_object
        public_copy=public_copy or _public_copy
        private_copy=private_copy or _private_copy
    if db is None:
        from core import db as app_db
        db=app_db
    summary=dict(checked=0,present=0,missing=0,copied=0,unverified=0,failed=0)
    for collection,path_field,sha_field,size_field,prefix in SOURCES:
        projection={'_id':0,'id':1,path_field:1,sha_field:1,'purpose':1}
        if size_field:projection[size_field]=1
        cursor=db[collection].find({path_field:{'$type':'string','$ne':''}},projection).limit(limit)
        async for row in cursor:
            summary['checked']+=1
            key=row.get(path_field)
            digest=row.get(sha_field)
            size=row.get(size_field) if size_field else None
            try:
                if not isinstance(key,str) or not key or not row.get('id'):
                    raise ValueError('Invalid reference.')
                if key.startswith(prefix):
                    summary['present']+=1
                    continue
                if key.startswith(('media-local-v1/','private-local-v1/')):
                    raise ValueError('Wrong storage namespace.')
                if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest) or (size_field and (type(size) is not int or size<=0)):
                    summary['unverified']+=1
                    continue
                summary['missing']+=1
                if not execute:continue
                data=await asyncio.to_thread(reader,key)
                verify_bytes(data,digest,size)
                if collection=='media_assets':
                    new_key=await asyncio.to_thread(public_copy,row,data)
                else:
                    new_key=await asyncio.to_thread(private_copy,row,data,path_field)
                if not isinstance(new_key,str) or not new_key.startswith(prefix):
                    raise ValueError('Unexpected destination namespace.')
                # Only change the pointer if the source record is unchanged.
                # Scan results, permissions, hashes and legacy objects remain intact.
                query={'id':row['id'],path_field:key,sha_field:digest}
                if size_field:query[size_field]=size
                result=await db[collection].update_one(query,{'$set':{path_field:new_key}})
                if result.matched_count!=1:
                    raise RuntimeError('Source changed during migration.')
                summary['copied']+=1
            except Exception:
                # Report aggregate failures only; no paths or customer identifiers.
                summary['failed']+=1
    return summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true',help='Copy verified objects and update unchanged references.')
    parser.add_argument('--limit',type=int,default=100)
    args=parser.parse_args()
    if not 1<=args.limit<=10000:parser.error('limit must be 1..10000')
    result=asyncio.run(run_migration(execute=args.execute,limit=args.limit))
    for key,value in result.items():print(f'{key}: {value}')
    if result['failed'] or result['unverified']:raise SystemExit(1)

if __name__=='__main__':main()
