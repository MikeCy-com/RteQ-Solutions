import os,asyncio,secrets,hashlib,requests
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter,Depends,UploadFile,File,Form,Response
from auth import current_user
from core import db,Result,document,fail,audit,staff,permissions,rate_limit
from customer360_policy import authorize
from storage import put_object,get_object,scan

router=APIRouter(prefix='/customers/{cid}/360/documents')
FINANCIAL_CATEGORIES=('invoice','credit_note','agreement','payment')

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
async def upload_document(cid:str,file:UploadFile=File(...),category:str=Form('other'),visibility:str=Form('staff'),user=Depends(current_user)):
    await authorize(user,cid,'customer.documents.write')
    if not staff(user):fail(403,'STAFF_ONLY','Only authorized staff may upload customer documents.')
    await rate_limit('customer-document:'+user['id'],15,300)
    if category not in ('invoice','credit_note','purchase','warranty','agreement','support','payment','other') or visibility not in ('staff','customer'):fail(422,'INVALID_CATEGORY','Select an allowed document category and visibility.')
    filename=Path((file.filename or 'document').replace('\\','/')).name[:180];ext=Path(filename).suffix.lower()
    magic={'.pdf':b'%PDF-','.png':b'\x89PNG\r\n\x1a\n','.jpg':b'\xff\xd8','.jpeg':b'\xff\xd8'}
    if ext not in (*magic,'.txt','.csv'):fail(422,'FILE_TYPE_REJECTED','Only PDF, PNG, JPG, TXT and CSV documents are allowed.')
    data=await file.read(20*1024*1024+1)
    if not data or len(data)>20*1024*1024:fail(422,'FILE_SIZE_REJECTED','Documents must be between 1 byte and 20 MB.')
    if data.startswith((b'MZ',b'\x7fELF')) or (ext in magic and not data.startswith(magic[ext])):fail(422,'FILE_TYPE_REJECTED','Document contents do not match the allowed format.')
    path=f"{os.environ['STORAGE_APP_NAME']}/private/{cid}/documents/{secrets.token_hex(24)}{ext}"
    try:stored=await asyncio.to_thread(put_object,path,data,'application/octet-stream')
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','Private document storage is temporarily unavailable.')
    status=await asyncio.to_thread(scan,data)
    row=document(customer_id=cid,category=category,visibility=visibility,original_filename=filename,storage_path=stored['path'],sha256=hashlib.sha256(data).hexdigest(),size=len(data),status=status,created_by=user['id'],is_deleted=False)
    await db.customer_documents.insert_one(row.copy());await audit(user,'document.uploaded','document',row['id'],after={'customer_id':cid,'status':status})
    return {k:v for k,v in row.items() if k not in ('storage_path','sha256')}

@router.get('/{id}/download')
async def download_document(cid:str,id:str,user=Depends(current_user)):
    await authorize(user,cid,'customer.documents.read')
    row=await db.customer_documents.find_one({**doc_scope(user,cid),'id':id},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Document not found.')
    if row['status']!='clean':fail(403,'DOCUMENT_QUARANTINED','This document has not passed malware scanning.')
    try:data=await asyncio.to_thread(get_object,row['storage_path'])
    except requests.RequestException:fail(503,'STORAGE_UNAVAILABLE','Document download is unavailable.')
    if hashlib.sha256(data).hexdigest()!=row['sha256']:fail(503,'INTEGRITY_FAILED','Document integrity check failed.')
    await audit(user,'document.downloaded','document',id,after={'customer_id':cid})
    return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row['original_filename']),'Cache-Control':'no-store'})