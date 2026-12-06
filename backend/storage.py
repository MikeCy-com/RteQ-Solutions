import os,asyncio,requests,secrets,hashlib
from pathlib import Path
from private_file_storage import save_private_file,read_private_file,PrivateFileStorageUnavailable,PREFIX as PRIVATE_PREFIX
from tuning_order_access import can_work_on_file_order,admin_file_override
from clamav_client import endpoint,check_health,scan_remote,ScannerUnavailable
from fastapi import APIRouter,Depends,UploadFile,File,Form,Response
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,Result,document,fail,audit,require,staff,rate_limit,customer_record
from finance_files import order_detail,normalize_file_asset_category,retention_metadata_for_file_asset,is_return_file_asset,can_access_internal_file_assets

router=APIRouter()
STORAGE_BASE=(os.environ.get('INTEGRATION_PROXY_URL') or '').strip() or 'https://integrations.emergentagent.com'
STORAGE_URL=STORAGE_BASE.rstrip('/')+'/objstore/api/v1/storage'
storage_key=None

def init_storage(force=False):
    global storage_key
    if storage_key and not force:return storage_key
    r=requests.post(STORAGE_URL+'/init',json={'emergent_key':os.environ['EMERGENT_LLM_KEY']},timeout=30)
    r.raise_for_status();storage_key=r.json()['storage_key'];return storage_key

def put_object(path,data,content_type):
    r=requests.put(STORAGE_URL+'/objects/'+path,headers={'X-Storage-Key':init_storage(),'Content-Type':content_type},data=data,timeout=120)
    r.raise_for_status();return r.json()

def get_object(path):
    r=requests.get(STORAGE_URL+'/objects/'+path,headers={'X-Storage-Key':init_storage()},timeout=60)
    r.raise_for_status();return r.content

def get_tuning_file_object(path):
    """Both scanner and authenticated downloads must use the same adapter."""
    if path.startswith(PRIVATE_PREFIX):
        return read_private_file(path)
    return get_object(path)


def scanner_configured():
    try:
        address=endpoint()
        if address:
            check_health(address)
            return True
        return False
    except ScannerUnavailable:
        return False

def scan_status_for_return_code(return_code):
    if return_code==0:return 'clean'
    if return_code==1:return 'rejected'
    raise RuntimeError('Malware scanner returned an error.')

def image_file_signature_matches(ext,data):
    """Validate image headers without trusting a filename or multipart MIME."""
    magic={'.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8','.jpeg':b'\xff\xd8'}
    if ext=='.webp':
        return len(data)>=12 and data[:4]==b'RIFF' and data[8:12]==b'WEBP'
    return ext not in magic or data.startswith(magic[ext])

def validated_content_type(ext,data):
    if ext in ('.bin','.ori','.mod'):return 'application/octet-stream'
    if ext=='.pdf':return 'application/pdf'
    if ext=='.png':return 'image/png'
    if ext in ('.jpg','.jpeg'):return 'image/jpeg'
    if ext=='.webp':return 'image/webp'
    if ext=='.csv':content_type='text/csv'
    elif ext in ('.txt','.log'):content_type='text/plain'
    else:fail(422,'FILE_TYPE_REJECTED','This file type is not permitted.')
    if b'\x00' in data:fail(422,'FILE_TYPE_REJECTED','Text files cannot contain binary data.')
    try:data.decode('utf-8')
    except UnicodeDecodeError:fail(422,'FILE_TYPE_REJECTED','Text files must use UTF-8 encoding.')
    return content_type

def scan(data):
    address=endpoint()
    if not address:raise ScannerUnavailable('Private malware scanner is not configured.')
    return scan_remote(address,data)



async def next_asset_version(order_id,role,item_id=None):
    sequence_key={'order_id':order_id,'role':role,'item_id':item_id}
    version_query={'order_id':order_id,'role':role}
    if item_id:
        version_query['$or']=[{'item_id':item_id},{'item_id':{'$exists':False}}]
    else:
        version_query['item_id']=None
    existing=await db.file_assets.count_documents(version_query)
    seed=document(**sequence_key,last_version=existing)
    try:
        await db.file_asset_sequences.update_one(sequence_key,{'$setOnInsert':seed},upsert=True)
    except DuplicateKeyError:
        pass
    sequence=await db.file_asset_sequences.find_one_and_update(sequence_key,{'$inc':{'last_version':1}},
        projection={'_id':0,'last_version':1},return_document=ReturnDocument.AFTER)
    return sequence['last_version']

@router.post('/file-orders/{order_id}/upload',response_model=Result)
async def upload(order_id:str,file:UploadFile=File(...),role:str=Form('input'),category:str|None=Form(None),item_id:str|None=Form(None),user=Depends(current_user)):
    await rate_limit('upload:'+user['id'],10,300)
    order=await order_detail(order_id,user)
    if role not in ('input','output'):fail(422,'INVALID_FILE_ROLE','Invalid file role.')
    try:category=normalize_file_asset_category(role,category)
    except ValueError:fail(422,'INVALID_FILE_CATEGORY','Choose a file category supported for this upload role.')
    if role=='output' or staff(user):await require(user,'file.write')
    customer=await customer_record(user,order['customer_id'],'file.write')
    if not staff(user) and (customer.get('status')!='active' or customer.get('file_services_enabled') is False):
        fail(403,'CUSTOMER_RESTRICTED','File uploads are disabled for this customer.')
    item_id=item_id or None
    item=next((row for row in order.get('items',[]) if row['id']==item_id),None) if item_id else None
    if item_id and not item:fail(404,'NOT_FOUND','Order item not found.')
    if role=='output':
        await require(user,'tuning.files.work')
        if not item_id:fail(422,'ORDER_ITEM_REQUIRED','Select the service item for this output file.')
        if not can_work_on_file_order(order,user):
            fail(403,'ASSIGNMENT_REQUIRED','Only the assigned technician or an MFA-verified authorized administrator can upload a modified file.')
        if item.get('state') not in ('draft','working','revision_requested'):
            fail(409,'INVALID_STATE','Output files can only be added while the service item is in progress or revision.')
    if order['status'] not in ('draft','submitted','working','partially_fulfilled','revision_requested'):fail(409,'INVALID_STATE','Files cannot be uploaded to this order.')
    filename=Path((file.filename or 'file').replace('\\','/')).name[:180]
    ext=Path(filename).suffix.lower()
    if ext not in ('.bin','.ori','.mod','.txt','.csv','.log','.pdf','.png','.jpg','.jpeg','.webp'):
        fail(422,'FILE_TYPE_REJECTED','This file type is not permitted.')
    if category in ('supporting_attachment','diagnostic_report') and ext in ('.bin','.ori','.mod'):
        fail(422,'FILE_TYPE_REJECTED','Supporting and diagnostic attachments must be a document, image, or text file.')
    data=await file.read(20*1024*1024+1)
    if not data or len(data)>20*1024*1024:fail(422,'FILE_SIZE_REJECTED','Files must be between 1 byte and 20 MB.')
    if data.startswith((b'MZ',b'\x7fELF')):fail(422,'FILE_TYPE_REJECTED','Executable files are not permitted.')
    magic={'.pdf':b'%PDF-','.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8','.jpeg':b'\xff\xd8'}
    if not image_file_signature_matches(ext,data) or (ext in magic and not data.startswith(magic[ext])):fail(422,'FILE_TYPE_REJECTED','File contents do not match the extension.')
    content_type=validated_content_type(ext,data)
    if (os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or '').strip():
        try:
            storage_path=await asyncio.to_thread(save_private_file,data,ext)
        except PrivateFileStorageUnavailable:
            fail(503,'STORAGE_UNAVAILABLE','Private file storage is temporarily unavailable.')
    else:
        # Legacy deployments may retain their existing remote storage.
        if not os.environ.get('STORAGE_APP_NAME') or not os.environ.get('EMERGENT_LLM_KEY'):
            fail(503,'STORAGE_UNAVAILABLE','Private file storage has not been configured.')
        path=f"{os.environ['STORAGE_APP_NAME']}/private/{order['customer_id']}/{secrets.token_hex(24)}{ext}"
        try:stored=await asyncio.to_thread(put_object,path,data,'application/octet-stream')
        except (requests.RequestException,KeyError):
            fail(503,'STORAGE_UNAVAILABLE','Private storage is temporarily unavailable.')
        storage_path=stored['path']
    retention=retention_metadata_for_file_asset(role,category)
    row=document(customer_id=order['customer_id'],order_id=order_id,item_id=item_id,role=role,category=category,**retention,
        content_type=content_type,original_filename=filename,storage_path=storage_path,
        sha256=hashlib.sha256(data).hexdigest(),size=len(data),status='quarantined',
        version_no=await next_asset_version(order_id,role,item_id),created_by=user['id'],is_deleted=False)
    await db.file_assets.insert_one(row.copy())
    from file_scan_worker import enqueue_asset_scan
    await enqueue_asset_scan(row['id'])
    await audit(user,'file.uploaded','file_asset',row['id'],after={'status':'quarantined','size':len(data),'category':category,'order_id':order_id,'item_id':item_id,'admin_override':bool(role=='output' and order.get('assigned_user_id')!=user['id'] and admin_file_override(user))})
    private_fields={'storage_path','retention_policy','retention_review_status','retention_review_decision','retention_reviewed_at','retention_reviewed_by','retention_review_reason'}
    return {k:v for k,v in row.items() if k not in private_fields}

@router.get('/files/{file_id}/download')
async def download_file(file_id:str,user=Depends(current_user)):
    meta=await db.file_assets.find_one({'id':file_id,'is_deleted':False},{'_id':0})
    if not meta:fail(404,'NOT_FOUND','File not found.')
    order=await order_detail(meta['order_id'],user)
    if meta.get('customer_id')!=order['customer_id']:fail(404,'NOT_FOUND','File not found.')
    if meta['status']!='clean':fail(403,'FILE_QUARANTINED','This file is not cleared for download.')
    if meta['role']=='output':
        is_customer_delivery=is_return_file_asset(meta) and any(a.get('id')==file_id for a in order.get('assets',[]))
        if not is_customer_delivery and not can_access_internal_file_assets(user):fail(404,'NOT_FOUND','File not found.')
    try:data=await asyncio.to_thread(get_tuning_file_object,meta['storage_path'])
    except (requests.RequestException,PrivateFileStorageUnavailable,KeyError):fail(503,'STORAGE_UNAVAILABLE','File download is temporarily unavailable.')
    if hashlib.sha256(data).hexdigest()!=meta['sha256']:fail(503,'INTEGRITY_FAILED','File integrity verification failed.')
    await audit(user,'file.download','file_asset',file_id)
    from urllib.parse import quote
    return Response(data,media_type=meta.get('content_type') or 'application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(meta['original_filename']),'Cache-Control':'no-store'})
