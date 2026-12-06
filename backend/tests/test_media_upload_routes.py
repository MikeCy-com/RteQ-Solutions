"""CMS, Shop and profile image endpoints share the durable object writer."""
import asyncio
import io
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_media_upload_unit_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import editorial
import shop_media
import profile
import hashlib
import media_storage
import avatar_media


def image_bytes():
    data=io.BytesIO()
    Image.new('RGB',(96,48),(123,45,67)).save(data,format='PNG')
    return data.getvalue()


class FakeCollection:
    def __init__(self):self.items=[]
    async def insert_one(self,row):
        self.items.append(row)
        return SimpleNamespace(inserted_id='test')
    async def update_one(self,*args,**kwargs):return SimpleNamespace(modified_count=1)
    async def find_one(self,*args,**kwargs):
        return {'id':'user-1','name':'Customer','email':'test@example.com'}

async def no_op(*args,**kwargs):return None


def prepare(monkeypatch,module,kind):
    uploads=[]
    def store(purpose,media_id,data):
        path=f'media-local-v1/{purpose}/{media_id}.webp'
        uploads.append((path,data,'image/webp'))
        return {'path':path,'sha256':hashlib.sha256(data).hexdigest()}
    def avatar_store(user_id,version,data):
        path='private-local-v1/'+('a'*48)+'.webp'
        uploads.append((path,data,'image/webp'))
        return path
    monkeypatch.setattr(media_storage,'put_media_object',store)
    monkeypatch.setattr(avatar_media,'store_avatar',avatar_store)
    collection=FakeCollection()
    if kind=='profile':
        monkeypatch.setattr(module,'db',SimpleNamespace(users=collection))
        monkeypatch.setattr(module,'safe_user',lambda row: {'id':row['id']})
    else:
        monkeypatch.setattr(module,'db',SimpleNamespace(media_assets=collection))
    monkeypatch.setattr(module,'audit',no_op)
    monkeypatch.setattr(module,'rate_limit',no_op)
    if kind=='cms':monkeypatch.setattr(module,'require',no_op)
    if kind=='shop':monkeypatch.setattr(module,'media_permission',no_op)
    return uploads,collection


@pytest.mark.parametrize(('kind','module','endpoint'),[
    ('cms',editorial,'upload_media'),
    ('shop',shop_media,'upload_image'),
    ('profile',profile,'upload_avatar')
])
def test_supported_image_uploads_use_correct_storage_namespace(kind,module,endpoint,monkeypatch):
    uploads,collection=prepare(monkeypatch,module,kind)
    user={'id':'user-1','_session':{'csrf':'test-csrf'}}
    file=UploadFile(file=io.BytesIO(image_bytes()),filename='test.png')
    result=asyncio.run(getattr(module,endpoint)(file=file,user=user))
    assert len(uploads)==1
    assert uploads[0][0].startswith('private-local-v1/' if kind=='profile' else f'media-local-v1/{kind}/')
    assert uploads[0][2]=='image/webp'
    with Image.open(io.BytesIO(uploads[0][1])) as stored:
        assert stored.format=='WEBP'
    if kind=='profile':
        assert result['user']['id']=='user-1'
    else:
        assert result['url'].startswith('/api/v1/media/')
        assert len(collection.items)==1


@pytest.mark.parametrize(('kind','module','endpoint'),[
    ('cms',editorial,'upload_media'),
    ('shop',shop_media,'upload_image'),
    ('profile',profile,'upload_avatar')
])
def test_invalid_images_never_reach_storage(kind,module,endpoint,monkeypatch):
    uploads,_=prepare(monkeypatch,module,kind)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(getattr(module,endpoint)(
            file=UploadFile(file=io.BytesIO(b'not-an-image'),filename='invalid.png'),
            user={'id':'user-1','_session':{'csrf':'test-csrf'}}))
    assert exc.value.status_code==422
    assert not uploads
