"""Pending public registration intake and staff-only review.
No customer, login, wallet, session or email is created by submission.
"""
import re
from datetime import datetime,timedelta,timezone

from fastapi import APIRouter,Depends,Request
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from auth import current_user
from core import db,client,Input,Result,document,now,fail,require,audit,rate_limit,event
from vies import normalize_vat

router=APIRouter()

ACK={'ok':True,'registration_pending':True}

async def submit_registration(body,request):
    ip=request.client.host if request.client else 'unknown'
    await rate_limit('registration-intake-ip:'+ip,5,300)
    email=str(body.email).strip().lower()
    await rate_limit('registration-intake-address:'+email,3,3600)
    business=body.account_type=='business'
    if business and (len(body.business_name.strip())<2 or not body.vat_number.strip()):
        fail(422,'BUSINESS_DETAILS_REQUIRED','Business registration requires a company name and VAT number.')
    if not business and (body.vat_number or body.business_name):
        fail(422,'INDIVIDUAL_DETAILS_ONLY','Individual registration does not accept business fields.')
    vat=''
    if business:
        country,number=normalize_vat(body.country_code,body.vat_number)
        vat=country+number
    row=document(email=email,name=body.name,account_type=body.account_type,
        business_name=body.business_name,country_code=body.country_code.upper(),vat_number=vat,
        language=body.language,status='pending',
        purge_at=datetime.now(timezone.utc)+timedelta(days=90))
    async def commit(session):
        await db.customer_registration_requests.insert_one(row.copy(),session=session)
        await event('registration.requested',entity_id=row['id'],session=session)
    try:
        async with await client.start_session() as session:
            await session.with_transaction(commit)
    except DuplicateKeyError:
        # Same acknowledgement, no CRM query, no overwrite or mail side effect.
        if not await db.customer_registration_requests.find_one({'email':email,'status':{'$in':['pending','invited']}},{'_id':0,'id':1}):
            raise
    return dict(ACK)

async def require_review(user):
    if not set(user.get('roles',[])) & {'super_admin','admin'}:
        fail(403,'FORBIDDEN','Registration review is restricted to administrators.')
    await require(user,'customer.write')
    await require(user,'customer.settings.write')
    await require(user,'customer.read')

def request_view(row):
    return {k:row.get(k) for k in ('id','email','name','account_type','business_name','country_code',
        'vat_number','language','status','created_at','customer_id','contact_id','invite_id')}

@router.get('/customer-registration-requests',response_model=Result)
async def list_registration_requests(user=Depends(current_user)):
    await require_review(user)
    query={'status':{'$in':['pending','invited']},'purge_at':{'$gt':datetime.now(timezone.utc)}}
    rows=await db.customer_registration_requests.find(query,{'_id':0}).sort('created_at',-1).limit(100).to_list(100)
    return {'items':[request_view(row) for row in rows],
        'pending_count':await db.customer_registration_requests.count_documents({**query,'status':'pending'})}

@router.get('/customer-registration-requests/count',response_model=Result)
async def registration_count(user=Depends(current_user)):
    await require_review(user)
    return {'pending_count':await db.customer_registration_requests.count_documents({
        'status':'pending','purge_at':{'$gt':datetime.now(timezone.utc)}})}

@router.get('/customer-registration-requests/{rid}',response_model=Result)
async def registration_review(rid:str,user=Depends(current_user)):
    await require_review(user)
    row=await db.customer_registration_requests.find_one({'id':rid,'purge_at':{'$gt':datetime.now(timezone.utc)}},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Registration request not found.')
    email=row['email']
    # Case-insensitive exact matching for older imported records, not fuzzy auto-linking.
    exact={'$regex':'^'+re.escape(email)+'$','$options':'i'}
    contact_rows=await db.customer_contacts.find({'email':exact},{'_id':0,'customer_id':1}).limit(101).to_list(101)
    crm_rows=await db.crm_contacts.find({'email_key':email,'customer_id':{'$type':'string'}},{'_id':0,'customer_id':1}).limit(101).to_list(101)
    ids=list({r['customer_id'] for r in contact_rows+crm_rows if r.get('customer_id')})
    filters=[{'email':exact},{'id':{'$in':ids}}]
    if row.get('vat_number'):filters.append({'vat_number':row['vat_number']})
    matches=await db.customers.find({'$or':filters},{'_id':0,'id':1,'name':1,'business_name':1,
        'customer_type':1,'status':1,'email':1,'vat_number':1}).limit(101).to_list(101)
    login=await db.users.find_one({'email':email},{'_id':0,'roles':1,'status':1,'email_verified':1})
    invitation=await db.customer_portal_invites.find_one({'id':row.get('invite_id'),'registration_request_id':rid},
        {'_id':0,'status':1,'delivery_status':1,'expires_at':1}) if row.get('invite_id') else None
    invitation_status=invitation.get('status') if invitation else None
    if invitation_status=='pending' and invitation.get('expires_at','')<=now():invitation_status='expired'
    return {'request':request_view(row),'matches':matches[:100],
        'invitation_status':invitation_status,'delivery_status':invitation.get('delivery_status') if invitation else None,
        'matches_truncated':len(matches)>100 or len(contact_rows)>100 or len(crm_rows)>100,
        'existing_login':bool(login),'existing_login_status':login.get('status') if login else None,
        'restricted_login':bool(login and set(login.get('roles') or [])!={'customer'})}

class RejectRegistration(Input):
    reason:str=Field(min_length=3,max_length=300)

@router.post('/customer-registration-requests/{rid}/reject',response_model=Result)
async def reject_registration(rid:str,body:RejectRegistration,user=Depends(current_user)):
    await require_review(user)
    async def commit(session):
        changed=await db.customer_registration_requests.update_one({'id':rid,'status':'pending'},
            {'$set':{'status':'rejected','reviewed_by':user['id'],'updated_at':now()}},session=session)
        if not changed.modified_count:fail(409,'REGISTRATION_CHANGED','This registration is no longer pending.')
        await audit(user,'customer.registration_rejected','registration_request',rid,
                    after={'reason':body.reason},session=session)
    async with await client.start_session() as session:
        await session.with_transaction(commit)
    return {'ok':True}

@router.post('/customer-registration-requests/{rid}/reopen',response_model=Result)
async def reopen_registration(rid:str,user=Depends(current_user)):
    await require_review(user)
    async def commit(session):
        row=await db.customer_registration_requests.find_one({'id':rid,'status':'invited',
            'purge_at':{'$gt':datetime.now(timezone.utc)}},{'_id':0},session=session)
        if not row:fail(409,'REGISTRATION_CHANGED','Registration is not awaiting activation.')
        inv=await db.customer_portal_invites.find_one({'id':row['invite_id'],'registration_request_id':rid},
            {'_id':0},session=session)
        if not inv or not (inv.get('status') in ('revoked','expired') or
            (inv.get('status')=='pending' and inv.get('expires_at','')<=now())):
            fail(409,'INVITATION_ACTIVE','Revoke the active invitation on the customer profile first.')
        if inv['status']=='pending':
            changed=await db.customer_portal_invites.update_one({'id':inv['id'],'status':'pending',
                'expires_at':{'$lte':now()}},{'$set':{'status':'expired'},'$unset':{'token_hash':''}},session=session)
            if not changed.modified_count:fail(409,'INVITATION_CHANGED','Refresh invitation status.')
        changed=await db.customer_registration_requests.update_one({'id':rid,'status':'invited','invite_id':inv['id']},
            {'$set':{'status':'pending','updated_at':now()},'$unset':{'invite_id':'','customer_id':'','contact_id':''}},session=session)
        if not changed.modified_count:fail(409,'REGISTRATION_CHANGED','Refresh registration status.')
        await audit(user,'customer.registration_reopened','registration_request',rid,session=session)
    async with await client.start_session() as session:
        await session.with_transaction(commit)
    return {'ok':True}
