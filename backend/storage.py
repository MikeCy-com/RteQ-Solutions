import os,asyncio,requests,secrets,hashlib,subprocess,tempfile
from pathlib import Path
from fastapi import APIRouter,Depends,UploadFile,File,Form,Response
from auth import current_user
from core import db,Result,document,fail,audit,require,staff,rate_limit
from finance_files import order_detail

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

def scan(data):
    scanner=os.environ.get('MALWARE_SCANNER')
    if not scanner:return 'quarantined'
    with tempfile.NamedTemporaryFile() as f:
        f.write(data);f.flush()
        try:
            result=subprocess.run([scanner,'--no-summary',f.name],capture_output=True,timeout=60)
            return 'clean' if result.returncode==0 else 'rejected' if result.returncode==1 else 'quarantined'
        except (OSError,subprocess.TimeoutExpired):return 'quarantined'

@router.post('/file-orders/{order_id}/upload',response_model=Result)
async def upload(order_id:str,file:UploadFile=File(...),role:str=Form('input'),user=Depends(current_user)):
    await rate_limit('upload:'+user['id'],10,300)
    order=await order_detail(order_id,user)
    if role not in ('input','output'):fail(422,'INVALID_FILE_ROLE','Invalid file role.')
    if role=='output' or staff(user):await require(user,'file.write')
    if order['status'] not in ('draft','submitted','working','partially_fulfilled','revision_requested'):fail(409,'INVALID_STATE','Files cannot be uploaded to this order.')
    filename=Path((file.filename or 'file').replace('\\','/')).name[:180]
    ext=Path(filename).suffix.lower()
    if ext not in ('.bin','.ori','.mod','.txt','.csv','.log','.pdf','.png','.jpg','.jpeg'):
        fail(422,'FILE_TYPE_REJECTED','This file type is not permitted.')
    data=await file.read(20*1024*1024+1)
    if not data or len(data)>20*1024*1024:fail(422,'FILE_SIZE_REJECTED','Files must be between 1 byte and 20 MB.')
    if data.startswith((b'MZ',b'\x7fELF')):fail(422,'FILE_TYPE_REJECTED','Executable files are not permitted.')
    magic={'.pdf':b'%PDF-','.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8','.jpeg':b'\xff\xd8'}
    if ext in magic and not data.startswith(magic[ext]):fail(422,'FILE_TYPE_REJECTED','File contents do not match the extension.')
    path=f"{os.environ['STORAGE_APP_NAME']}/private/{order['customer_id']}/{secrets.token_hex(24)}{ext}"
    try:stored=await asyncio.to_thread(put_object,path,data,'application/octet-stream')
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','Private storage is temporarily unavailable.')
    status=await asyncio.to_thread(scan,data)
    row=document(customer_id=order['customer_id'],order_id=order_id,role=role,original_filename=filename,storage_path=stored['path'],
        sha256=hashlib.sha256(data).hexdigest(),size=len(data),status=status,version_no=await db.file_assets.count_documents({'order_id':order_id,'role':role})+1,created_by=user['id'],is_deleted=False)
    await db.file_assets.insert_one(row.copy());await audit(user,'file.uploaded','file_asset',row['id'],after={'status':status,'size':len(data)})
    return {k:v for k,v in row.items() if k!='storage_path'}

@router.get('/files/{file_id}/download')
async def download_file(file_id:str,user=Depends(current_user)):
    meta=await db.file_assets.find_one({'id':file_id,'is_deleted':False},{'_id':0})
    if not meta:fail(404,'NOT_FOUND','File not found.')
    order=await order_detail(meta['order_id'],user)
    if meta['status']!='clean':fail(403,'FILE_QUARANTINED','This file is not cleared for download.')
    if not staff(user) and meta['role']=='output' and not any(i.get('state')=='fulfilled' and i.get('delivery_asset_id')==file_id for i in order['items']):fail(404,'NOT_FOUND','File not found.')
    try:data=await asyncio.to_thread(get_object,meta['storage_path'])
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','File download is temporarily unavailable.')
    if hashlib.sha256(data).hexdigest()!=meta['sha256']:fail(503,'INTEGRITY_FAILED','File integrity verification failed.')
    await audit(user,'file.download','file_asset',file_id)
    from urllib.parse import quote
    return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(meta['original_filename']),'Cache-Control':'no-store'})
