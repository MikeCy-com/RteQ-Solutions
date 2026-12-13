import os,asyncio,secrets,hashlib,requests
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter,Depends,UploadFile,File,Form,Response
from auth import current_user
from core import db,Result,document,fail,audit,staff,permissions,rate_limit
from customer360_policy import authorize
from storage import put_object,get_tuning_file_object,validated_content_type,image_file_signature_matches
from private_file_storage import save_private_file,PrivateFileStorageUnavailable

router=APIRouter(prefix='/customers/{cid}/360/documents')
FINANCIAL_CATEGORIES=('invoice','credit_note','agreement','payment')
VEHICLE_CATEGORIES=('vehicle_photo','diagnostic_report')
DOCUMENT_CATEGORIES=(*FINANCIAL_CATEGORIES,'purchase','warranty','manual','software','support','other',*VEHICLE_CATEGORIES)

def validate_document_link(category,visibility,vehicle_id,extension):
    if category not in DOCUMENT_CATEGORIES or visibility not in ('staff','customer'):
        fail(422,'INVALID_CATEGORY','Select an allowed document category and visibility.')
    if category in VEHICLE_CATEGORIES:
        if not vehicle_id:fail(422,'VEHICLE_REQUIRED','Select a vehicle for this photo or diagnostic report.')
        if visibility!='customer':fail(422,'CUSTOMER_VISIBILITY_REQUIRED','Vehicle photos and diagnostic reports must be available to the customer.')
        if category=='vehicle_photo' and extension not in ('.png','.jpg','.jpeg','.webp'):
            fail(422,'FILE_TYPE_REJECTED','Vehicle photos must be PNG, JPG or WebP images.')
    elif vehicle_id:
        fail(422,'VEHICLE_CATEGORY_REQUIRED','Choose a vehicle photo or diagnostic report category to link a file to a vehicle.')

def doc_scope(user,cid):
    q={'customer_id':cid,'is_deleted':False}
    if not staff(user):q['visibility']='customer'
    elif 'customer.write' not in permissions(user):q['category']={'$in':FINANCIAL_CATEGORIES}
    return q

@router.get('',response_model=list[Result])
async def list_documents(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'customer.documents.read')
    return await db.customer_documents.find(doc_scope(user,cid),{'_id':0,'storage_path':0,'sha256':0}).sort('created_at',-1).to_list(200)

@router.post('',response_model=Result)
async def upload_document(cid:str,file:UploadFile=File(...),category:str=Form('other'),visibility:str=Form('staff'),vehicle_id:str|None=Form(None),user=Depends(current_user)):
    await authorize(user,cid,'customer.documents.write')
    if not staff(user):fail(403,'STAFF_ONLY','Only authorized staff may upload customer documents.')
    await rate_limit('customer-document:'+user['id'],15,300)
    filename=Path((file.filename or 'document').replace('\\','/')).name[:180];ext=Path(filename).suffix.lower()
    vehicle_id=(vehicle_id or '').strip() or None
    validate_document_link(category,visibility,vehicle_id,ext)
    if vehicle_id:
        await authorize(user,cid,'tools.read')
        vehicle=await db.vehicles.find_one({'id':vehicle_id,'customer_id':cid},{'_id':0,'id':1})
        if not vehicle:fail(404,'VEHICLE_NOT_FOUND','Vehicle not found for this customer.')
    magic={'.pdf':b'%PDF-','.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8','.jpeg':b'\xff\xd8'}
    if ext not in (*magic,'.webp','.txt','.csv'):fail(422,'FILE_TYPE_REJECTED','Only PDF, PNG, JPG, WebP, TXT and CSV documents are allowed.')
    data=await file.read(20*1024*1024+1)
    if not data or len(data)>20*1024*1024:fail(422,'FILE_SIZE_REJECTED','Documents must be between 1 byte and 20 MB.')
    if data.startswith((b'MZ',b'\x7fELF')) or not image_file_signature_matches(ext,data) or (ext in magic and not data.startswith(magic[ext])):fail(422,'FILE_TYPE_REJECTED','Document contents do not match the allowed format.')
    content_type=validated_content_type(ext,data)
    try:
        if (os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or '').strip():
            storage_path=await asyncio.to_thread(save_private_file,data,ext)
        else:
            app_name=(os.environ.get('STORAGE_APP_NAME') or '').strip()
            if not app_name:fail(503,'STORAGE_NOT_CONFIGURED','Private document storage is not configured.')
            path=f"{app_name}/private/{cid}/documents/{secrets.token_hex(24)}{ext}"
            stored=await asyncio.to_thread(put_object,path,data,'application/octet-stream')
            storage_path=stored['path']
    except (requests.RequestException,PrivateFileStorageUnavailable,KeyError):fail(503,'STORAGE_UNAVAILABLE','Private document storage is temporarily unavailable.')
    status='quarantined'
    row=document(customer_id=cid,category=category,visibility=visibility,vehicle_id=vehicle_id,original_filename=filename,content_type=content_type,storage_path=storage_path,sha256=hashlib.sha256(data).hexdigest(),size=len(data),status=status,created_by=user['id'],is_deleted=False)
    await db.customer_documents.insert_one(row.copy())
    from file_scan_worker import enqueue_asset_scan
    await enqueue_asset_scan(row['id'],asset_kind='customer_document')
    await audit(user,'document.uploaded','document',row['id'],after={'customer_id':cid,'category':category,'vehicle_id':vehicle_id,'status':status})
    return {k:v for k,v in row.items() if k not in ('storage_path','sha256')}

@router.get('/{id}/download')
async def download_document(cid:str,id:str,user=Depends(current_user)):
    await authorize(user,cid,'customer.documents.read')
    row=await db.customer_documents.find_one({**doc_scope(user,cid),'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Document not found.')
    if row['status']!='clean':fail(403,'DOCUMENT_QUARANTINED','This document has not passed malware scanning.')
    try:data=await asyncio.to_thread(get_tuning_file_object,row['storage_path'])
    except (requests.RequestException,PrivateFileStorageUnavailable,KeyError):fail(503,'STORAGE_UNAVAILABLE','Document download is unavailable.')
    if len(data)!=row.get('size') or hashlib.sha256(data).hexdigest()!=row['sha256']:fail(503,'INTEGRITY_FAILED','Document integrity check failed.')
    await audit(user,'document.downloaded','document',id,after={'customer_id':cid})
    return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row['original_filename']),'Cache-Control':'no-store'})
