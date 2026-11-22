"""Product image uploads reuse the existing public media store, but Shop permissions."""
import io,asyncio
from fastapi import APIRouter,Depends,UploadFile,File
from PIL import Image,UnidentifiedImageError,ImageOps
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
    raw=await file.read(10*1024*1024+1)
    if not raw or len(raw)>10*1024*1024:
        fail(422,'IMAGE_SIZE','Upload an image smaller than 10 MB.')
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>30_000_000:
                raise ValueError('Unsupported format or dimensions')
            im=ImageOps.exif_transpose(im)
            im.thumbnail((2400,2400))
            out=io.BytesIO();im.convert('RGB').save(out,format='WEBP',quality=88)
            clean=out.getvalue();width,height=im.size
    except (ValueError,UnidentifiedImageError,OSError,Image.DecompressionBombError):
        fail(422,'INVALID_IMAGE','Upload a JPEG, PNG or WebP image under 30 megapixels.')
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
