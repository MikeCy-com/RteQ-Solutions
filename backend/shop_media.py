"""Product image uploads reuse the existing public media store, but Shop permissions."""
import asyncio
from fastapi import APIRouter,Depends,UploadFile,File
from auth import current_user
from core import db,Result,document,audit,rate_limit,fail,permissions,staff
from shop_policy import action

router=APIRouter(prefix='/shop')

async def media_permission(user,write=False):
    if not staff(user):fail(403,'STAFF_REQUIRED','Shop media is restricted to RTEQ staff.')
    permitted={'shop.products.create','shop.products.edit'} if write else {'shop.products.view','shop.products.create','shop.products.edit'}
    if not permitted.intersection(permissions(user)):
        await action(user,'shop.products.edit' if write else 'shop.products.view')

@router.get('/media',response_model=list[Result])
async def media_list(user=Depends(current_user)):
    await media_permission(user)
    return await db.media_assets.find({'archived':False,'purpose':'shop'},
        {'_id':0,'storage_path':0}).sort('created_at',-1).limit(200).to_list(200)

@router.post('/media',response_model=Result)
async def upload_image(file:UploadFile=File(...),user=Depends(current_user)):
    await media_permission(user,True)
    await rate_limit('shop-media-upload:'+user['id'],30,300)
    from media_image import sanitize_public_image,InvalidMediaImage,MAX_UPLOAD_BYTES
    raw=await file.read(MAX_UPLOAD_BYTES+1)
    try:
        clean,width,height=await asyncio.to_thread(sanitize_public_image,raw)
    except InvalidMediaImage:
        fail(422,'INVALID_IMAGE','Upload a static JPEG, PNG or WebP under 10 MB and 30 megapixels.')
    from media_storage import put_media_object,MediaStorageUnavailable
    row=document(name=(file.filename or 'product-image')[:180],purpose='shop',
        alt={'en':'','el':''},size=len(clean),width=width,height=height,
        archived=False,created_by=user['id'])
    try:
        stored=await asyncio.to_thread(put_media_object,'shop',row['id'],clean)
    except MediaStorageUnavailable:
        fail(503,'STORAGE_UNAVAILABLE','Image storage is temporarily unavailable. Contact your administrator.')
    row['storage_path']=stored['path']
    row['sha256']=stored['sha256']
    row['url']='/api/v1/media/'+row['id']
    await db.media_assets.insert_one(row.copy())
    await audit(user,'shop.media_uploaded','media',row['id'])
    return {k:v for k,v in row.items() if k!='storage_path'}
