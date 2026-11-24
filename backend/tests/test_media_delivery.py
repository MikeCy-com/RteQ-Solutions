"""Media delivery: verified bytes, conditional ETags and private cache boundaries."""
import asyncio
import hashlib
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_media_delivery_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import editorial
import storage


def request(path='/api/v1/media/example',etag=None):
    headers=[] if etag is None else [(b'if-none-match',etag.encode())]
    return Request({'type':'http','method':'GET','scheme':'http','server':('localhost',80),
                    'path':path,'query_string':b'','headers':headers})


class FakeMedia:
    def __init__(self,row):
        self.row=row

    async def find_one(self,*args,**kwargs):
        return self.row


def prepare(monkeypatch,data,row):
    monkeypatch.setattr(editorial,'db',SimpleNamespace(media_assets=FakeMedia(row)))
    monkeypatch.setattr(storage,'get_object',lambda path:data)


def test_public_image_has_integrity_hash_and_cache_headers(monkeypatch):
    data=b'example-test-image'
    digest=hashlib.sha256(data).hexdigest()
    prepare(monkeypatch,data,{'storage_path':'rteq/cms/img.webp','size':len(data),
                              'sha256':digest,'archived':False})
    response=asyncio.run(editorial.media_get('img',request()))
    assert response.status_code==200
    assert response.body==data
    assert response.headers['etag']=='"'+digest+'"'
    assert response.headers['cache-control']=='public, max-age=3600'
    assert response.media_type=='image/webp'


def test_conditional_image_download_skips_body_without_skipping_integrity(monkeypatch):
    data=b'example-test-image'
    digest=hashlib.sha256(data).hexdigest()
    prepare(monkeypatch,data,{'storage_path':'rteq/shop/img.webp','size':len(data),
                              'sha256':digest,'archived':False})
    response=asyncio.run(editorial.media_get('img',request(etag='"'+digest+'"')))
    assert response.status_code==304
    assert response.body==b''


def test_corrupt_media_never_returns_304_or_200(monkeypatch):
    data=b'corrupted'
    prepare(monkeypatch,data,{'storage_path':'rteq/cms/img.webp','size':len(data),
                              'sha256':hashlib.sha256(b'original').hexdigest()})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(editorial.media_get('img',request(etag='"'+hashlib.sha256(data).hexdigest()+'"')))
    assert exc.value.status_code==503
    assert exc.value.detail['code']=='INTEGRITY_FAILED'


def test_legacy_media_without_hash_remains_retrievable(monkeypatch):
    data=b'legacy-image'
    prepare(monkeypatch,data,{'storage_path':'rteq/cms/img.webp','size':len(data)})
    response=asyncio.run(editorial.media_get('img',request()))
    assert response.status_code==200
    assert response.headers['etag']=='"'+hashlib.sha256(data).hexdigest()+'"'


def test_private_routes_are_never_publicly_cacheable(monkeypatch):
    from server import secure_request
    async def ok(_request):
        return Response(b'private',headers={'Cache-Control':'public, max-age=600'})
    async def check(path):
        req=request(path)
        return await secure_request(req,ok)
    for path in ['/api/v1/auth/profile/avatar','/api/v1/files/asset/download',
                 '/api/v1/customers/one/360/documents','/api/v1/cms/media']:
        response=asyncio.run(check(path))
        assert response.headers['cache-control']=='no-store'
    assert asyncio.run(check('/api/v1/media/asset')).headers['cache-control']=='public, max-age=600'
