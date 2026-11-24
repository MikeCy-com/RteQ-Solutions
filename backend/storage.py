import os,asyncio,requests,secrets,hashlib,subprocess,tempfile,shutil
from pathlib import Path
from fastapi import APIRouter,Depends,UploadFile,File,Form,Response
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,Result,document,fail,audit,require,staff,rate_limit
from finance_files import order_detail,normalize_file_asset_category,retention_metadata_for_file_asset,is_return_file_asset,can_access_internal_file_assets

router=APIRouter()
# The Hostinger VPS uses its own persistent, private media volume. The legacy
# Emergent integration remains available for deployments explicitly selecting it.
STORAGE_BASE=(os.environ.get('INTEGRATION_PROXY_URL') or '').strip() or 'https://integrations.emergentagent.com'
STORAGE_URL=STORAGE_BASE.rstrip('/')+'/objstore/api/v1/storage'
storage_key=None

def storage_backend():
    backend=(os.environ.get('STORAGE_BACKEND') or 'emergent').strip().lower()
    if backend not in ('local','emergent'):
        raise requests.RequestException('Unsupported storage backend.')
    return backend

def persistent_media_root():
    root=Path(os.environ.get('STORAGE_LOCAL_ROOT') or '/var/lib/rteq/assets').resolve()
    if os.environ.get('STORAGE_REQUIRE_MOUNT')=='1':
        # Docker bind mounts can share their parent device number, so
        # os.path.ismount() is insufficient. Read Linux's authoritative mount table.
        try:
            escaped=str(root).replace('\\\\',r'\\134').replace(' ',r'\\040')
            with open('/proc/self/mountinfo',encoding='utf-8') as mountinfo:
                found=any(fields[4]==escaped for line in mountinfo
                          if (fields:=line.split()) and len(fields)>4)
        except OSError as exc:
            raise requests.RequestException('Cannot verify persistent media volume.') from exc
        if not found:
            raise requests.RequestException('Persistent media volume is not mounted.')
    return root

def local_object_path(path):
    # No absolute paths, traversal, symlinks from an untrusted object name.
    from pathlib import PurePosixPath
    if not isinstance(path,str) or not path or '\\' in path:
        raise requests.RequestException('Invalid storage object path.')
    relative=PurePosixPath(path)
    if relative.is_absolute() or any(part in ('.','..','') for part in path.split('/')):
        raise requests.RequestException('Invalid storage object path.')
    root=persistent_media_root()
    target=(root / Path(*relative.parts)).resolve()
    if root not in target.parents:
        raise requests.RequestException('Invalid storage object path.')
    return target

def init_storage(force=False):
    global storage_key
    if storage_key and not force:return storage_key
    key=(os.environ.get('EMERGENT_LLM_KEY') or '').strip()
    if not key:raise requests.RequestException('Legacy object-storage credentials are unavailable.')
    r=requests.post(STORAGE_URL+'/init',json={'emergent_key':key},timeout=30)
    r.raise_for_status();storage_key=r.json()['storage_key'];return storage_key

def _remote_get(path):
    r=requests.get(STORAGE_URL+'/objects/'+path,headers={'X-Storage-Key':init_storage()},timeout=60)
    r.raise_for_status();return r.content

def put_object(path,data,content_type):
    if storage_backend()=='local':
        import tempfile
        try:
            target=local_object_path(path)
            target.parent.mkdir(parents=True,exist_ok=True)
            # Write atomically so interrupted uploads are never served as images.
            with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.upload-',delete=False) as tmp:
                pending=Path(tmp.name)
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            try:
                os.chmod(pending,0o600)
                os.replace(pending,target)
            finally:
                pending.unlink(missing_ok=True)
            return {'path':path}
        except OSError as exc:
            raise requests.RequestException('Persistent media storage is unavailable.') from exc
    r=requests.put(STORAGE_URL+'/objects/'+path,headers={'X-Storage-Key':init_storage(),'Content-Type':content_type},data=data,timeout=120)
    r.raise_for_status();return r.json()

def get_object(path):
    if storage_backend()=='local':
        try:return local_object_path(path).read_bytes()
        except FileNotFoundError as exc:
            # Optional migration bridge for assets stored before Hostinger.
            if os.environ.get('STORAGE_FALLBACK_TO_REMOTE')=='1':
                return _remote_get(path)
            raise requests.RequestException('Stored media object does not exist in the local volume.') from exc
        except OSError as exc:
            raise requests.RequestException('Persistent media storage is unavailable.') from exc
    return _remote_get(path)


def storage_readiness():
    """Authenticated staff diagnostic: verify actual local upload volume I/O."""
    try:backend=storage_backend()
    except requests.RequestException:return {'backend':'unknown','status':'unavailable'}
    if backend=='emergent':
        # A legacy key check alone cannot prove an upload; don't misreport READY.
        try:
            init_storage()
        except (requests.RequestException,KeyError,ValueError):
            return {'backend':'emergent','status':'unavailable'}
        return {'backend':'emergent','status':'credentials_available'}
    import tempfile
    try:
        root=persistent_media_root()
        if not root.is_dir():
            return {'backend':'local','status':'unavailable'}
        # This fails if the mounted volume is read-only or incorrectly owned.
        with tempfile.NamedTemporaryFile(dir=root,prefix='.rteq-storage-check-',delete=True) as probe:
            probe.write(b'rteq-storage-ready')
            probe.flush()
            os.fsync(probe.fileno())
            probe.seek(0)
            if probe.read()!=b'rteq-storage-ready':
                raise OSError('Media readback mismatch.')
        return {'backend':'local','status':'ready'}
    except (OSError,requests.RequestException):
        return {'backend':'local','status':'unavailable'}


def scanner_executable():
    configured=(os.environ.get('MALWARE_SCANNER') or '').strip()
    return shutil.which(configured) if configured else None

def clamd_target():
    host=(os.environ.get('CLAMAV_HOST') or '').strip()
    if not host:return None
    try:
        port=int(os.environ.get('CLAMAV_PORT') or '3310')
        if not 1<=port<=65535:raise ValueError()
    except ValueError as exc:
        raise RuntimeError('Invalid ClamAV daemon connection settings.') from exc
    return host,port

def scanner_configured():
    try:target=clamd_target()
    except RuntimeError:return False
    if target:
        from clamav_client import daemon_ready
        return daemon_ready(*target)
    return scanner_executable() is not None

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
    target=clamd_target()
    if target:
        from clamav_client import scan_stream
        return scan_stream(data,*target)
    scanner=scanner_executable()
    if not scanner:raise RuntimeError('Malware scanner is not configured.')
    with tempfile.NamedTemporaryFile() as f:
        f.write(data);f.flush()
        try:
            result=subprocess.run([scanner,'--no-summary',f.name],capture_output=True,timeout=60)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise RuntimeError('Malware scanner execution failed.') from exc
    return scan_status_for_return_code(result.returncode)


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
    item_id=item_id or None
    item=next((row for row in order.get('items',[]) if row['id']==item_id),None) if item_id else None
    if item_id and not item:fail(404,'NOT_FOUND','Order item not found.')
    if role=='output':
        await require(user,'tuning.files.work')
        if not item_id:fail(422,'ORDER_ITEM_REQUIRED','Select the service item for this output file.')
        if order.get('assigned_user_id')!=user['id']:fail(403,'ASSIGNMENT_REQUIRED','Only the assigned technician can upload an output file.')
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
    if not image_file_signature_matches(ext,data):fail(422,'FILE_TYPE_REJECTED','Image contents do not match the extension.')
    if ext in magic and not data.startswith(magic[ext]):fail(422,'FILE_TYPE_REJECTED','File contents do not match the extension.')
    content_type=validated_content_type(ext,data)
    path=f"{os.environ['STORAGE_APP_NAME']}/private/{order['customer_id']}/{secrets.token_hex(24)}{ext}"
    try:stored=await asyncio.to_thread(put_object,path,data,'application/octet-stream')
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','Private storage is temporarily unavailable.')
    retention=retention_metadata_for_file_asset(role,category)
    row=document(customer_id=order['customer_id'],order_id=order_id,item_id=item_id,role=role,category=category,**retention,
        content_type=content_type,original_filename=filename,storage_path=stored['path'],
        sha256=hashlib.sha256(data).hexdigest(),size=len(data),status='quarantined',
        version_no=await next_asset_version(order_id,role,item_id),created_by=user['id'],is_deleted=False)
    await db.file_assets.insert_one(row.copy())
    from file_scan_worker import enqueue_asset_scan
    await enqueue_asset_scan(row['id'])
    await audit(user,'file.uploaded','file_asset',row['id'],after={'status':'quarantined','size':len(data),'category':category})
    private_fields={'storage_path','retention_policy','retention_review_status','retention_review_decision','retention_reviewed_at','retention_reviewed_by','retention_review_reason'}
    return {k:v for k,v in row.items() if k not in private_fields}

@router.get('/files/{file_id}/download')
async def download_file(file_id:str,user=Depends(current_user)):
    meta=await db.file_assets.find_one({'id':file_id,'is_deleted':False},{'_id':0})
    if not meta:fail(404,'NOT_FOUND','File not found.')
    order=await order_detail(meta['order_id'],user)
    if meta['status']!='clean':fail(403,'FILE_QUARANTINED','This file is not cleared for download.')
    if meta['role']=='output':
        is_customer_delivery=is_return_file_asset(meta) and any(i.get('state')=='fulfilled' and i.get('delivery_asset_id')==file_id for i in order['items'])
        if not is_customer_delivery and not can_access_internal_file_assets(user):fail(404,'NOT_FOUND','File not found.')
    try:data=await asyncio.to_thread(get_object,meta['storage_path'])
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','File download is temporarily unavailable.')
    if hashlib.sha256(data).hexdigest()!=meta['sha256']:fail(503,'INTEGRITY_FAILED','File integrity verification failed.')
    await audit(user,'file.download','file_asset',file_id)
    from urllib.parse import quote
    return Response(data,media_type=meta.get('content_type') or 'application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(meta['original_filename']),'Cache-Control':'no-store'})
