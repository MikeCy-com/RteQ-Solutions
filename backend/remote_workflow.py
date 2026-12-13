from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field
from auth import current_user
from core import db,Input,Result,document,now,fail,audit,require,staff,scoped_rows,customer_record,customer_scope,permissions
from support import get_ticket
from crm import entitlement

router=APIRouter()
class RemoteRequest(Input):
    ticket_id:str
    device_id:str
    tool_id:str|None=None
    mode:Literal['attended','unattended']='attended'
    purpose:str=Field(min_length=5,max_length=1000)

async def get_remote(user,id):
    rows=await scoped_rows(user,'remote_authorizations','remote.read',{'id':id},1)
    if not rows:fail(404,'NOT_FOUND','Remote request not found.')
    r=rows[0]
    if staff(user) and 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'} and r.get('technician_id')!=user['id']:
        fail(404,'NOT_FOUND','Remote request not found.')
    return r

@router.get('/remote/access')
async def remote_access(user=Depends(current_user)):
    """Mirror customer scope for the UI. Each mutation rechecks its own rules."""
    empty={'request':[],'consent':[]}
    if staff(user) or not user.get('roles'):
        return empty
    denied=set(user.get('denials',[]))
    if denied.intersection({'remote.read','remote.write'}):
        return empty
    remote=[await customer_scope(user,p) for p in ('remote.read','remote.write')]
    active={'onboarding_state':{'$ne':'pending'},'status':{'$nin':['blocked','suspended','archived']},
            'portal_enabled':{'$ne':False}}
    allowed=await db.customers.distinct('id',{'$and':remote+[active]})
    if not allowed:
        return empty
    membership=set(user.get('customer_ids') or [])
    consent=[cid for cid in allowed if cid in membership]
    request=[]
    if not denied.intersection({'support.read','support.write'}):
        support=[await customer_scope(user,p) for p in ('support.read','support.write')]
        request=await db.customers.distinct('id',{'$and':support+[{'id':{'$in':allowed}}]})
    return {'request':request,'consent':consent}


@router.get('/remote/requests',response_model=list[Result])
async def remote_requests(user=Depends(current_user)):
    rows=await scoped_rows(user,'remote_authorizations','remote.read')
    if 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:rows=[r for r in rows if r.get('technician_id')==user['id']]
    return rows

@router.post('/remote/requests',response_model=Result)
async def create_remote(body:RemoteRequest,user=Depends(current_user)):
    ticket=await get_ticket(user,body.ticket_id)
    await customer_record(user,ticket['customer_id'],'support.write')
    if staff(user):await require(user,'remote.manage')
    else:await customer_record(user,ticket['customer_id'],'remote.write')
    if ticket['status'] in ('resolved','closed'):fail(409,'TICKET_CLOSED','Reopen or create an eligible support request first.')
    tool=await db.customer_tools.find_one({'customer_id':ticket['customer_id'],'remote_endpoints.id':body.device_id,'status':{'$nin':['retired','transferred']}},{'_id':0})
    if not tool or (body.tool_id and body.tool_id!=tool['id']):fail(404,'NOT_FOUND','Tool remote endpoint not found.')
    if ticket.get('tool_id') and ticket['tool_id']!=tool['id']:fail(409,'TOOL_MISMATCH','Select an endpoint belonging to the ticket tool.')
    if not await entitlement(ticket['customer_id'],tool['id'],remote=True):fail(409,'ENTITLEMENT_REQUIRED','Remote-eligible support coverage for this tool is required.')
    device=next(e for e in tool['remote_endpoints'] if e['id']==body.device_id)
    if not device.get('enabled',True):fail(409,'ENDPOINT_DISABLED','This remote endpoint is disabled.')
    if body.mode=='unattended':
        enrollment=await db.device_enrollments.find_one({'device_id':body.device_id,'customer_id':ticket['customer_id'],'status':'verified','revoked':False,'provider_compatible':True},{'_id':0})
        if not enrollment:fail(409,'ENROLLMENT_REQUIRED','Unattended access requires verified compatible enrollment. Use attended support.')
    row=document(customer_id=ticket['customer_id'],ticket_id=ticket['id'],ticket_no=ticket['ticket_no'],device_id=device['id'],device_name=device['name'],
        mode=body.mode,purpose=body.purpose,state='awaiting_consent',technician_id=ticket.get('assigned_user_id'),created_by=user['id'],provider='teamviewer',provider_session_id=None,
        consent_version=None,consented_by=None,consented_at=None,revoked_at=None)
    row.update(tool_id=tool['id'],tool_name=tool['name'],teamviewer_id=device['teamviewer_id'],platform=device['platform'])
    await db.remote_authorizations.insert_one(row.copy());await audit(user,'remote.requested','remote_request',row['id']);return row

class Consent(Input):
    consent:bool
    version:str=Field(pattern='^remote-consent-v1$')

@router.post('/remote/requests/{id}/consent',response_model=Result)
async def remote_consent(id:str,body:Consent,user=Depends(current_user)):
    r=await get_remote(user,id)
    if r['customer_id'] not in user.get('customer_ids',[]):fail(403,'CUSTOMER_CONSENT_REQUIRED','Only a member of the customer account can grant remote consent.')
    await customer_record(user,r['customer_id'],'remote.write')
    if not body.consent:fail(422,'CONSENT_REQUIRED','Confirm the request scope explicitly or cancel the request.')
    if not await entitlement(r['customer_id'],r.get('tool_id'),remote=True):fail(409,'ENTITLEMENT_REQUIRED','Remote-eligible support coverage is required.')
    result=await db.remote_authorizations.update_one({'id':id,'state':'awaiting_consent'},{'$set':{'state':'ready','consent_version':body.version,'consented_by':user['id'],'consented_at':now()}})
    if not result.modified_count:fail(409,'INVALID_STATE','This request no longer awaits consent.')
    await db.remote_session_events.insert_one(document(remote_request_id=id,customer_id=r['customer_id'],kind='consent.granted',actor_id=user['id'],version=body.version,device_id=r['device_id'],purpose=r['purpose']))
    await audit(user,'remote.consent_granted','remote_request',id);return await get_remote(user,id)

@router.post('/remote/requests/{id}/claim',response_model=Result)
async def remote_claim(id:str,user=Depends(current_user)):
    await require(user,'remote.manage')
    rows=await scoped_rows(user,'remote_authorizations','remote.read',{'id':id},1)
    if not rows:fail(404,'NOT_FOUND','Remote request not found.')
    r=rows[0]
    if r['state'] not in ('ready','assigned') or not r.get('consented_at') or r.get('revoked_at'):
        fail(409,'CONSENT_REQUIRED','The customer must grant active consent first.')
    # Claiming must never steal another assigned technician's session.
    if r.get('technician_id') not in (None,'',user['id']):
        fail(409,'ALREADY_ASSIGNED','This request belongs to another technician.')
    result=await db.remote_authorizations.update_one(
        {'id':id,'state':r['state'],'technician_id':r.get('technician_id'),
         'revoked_at':r.get('revoked_at')},
        {'$set':{'state':'assigned','technician_id':user['id'],'technician_name':user['name'],'updated_at':now()}})
    if not result.matched_count:fail(409,'VERSION_CONFLICT','The remote request changed. Refresh and retry.')
    await audit(user,'remote.assigned','remote_request',id)
    return await get_remote(user,id)

class RemoteAssignment(Input):
    technician_user_id:str=Field(min_length=1,max_length=100)
    reason:str=Field(min_length=5,max_length=1000)


@router.post('/remote/requests/{id}/assign',response_model=Result)
async def remote_assign(id:str,body:RemoteAssignment,user=Depends(current_user)):
    await require(user,'remote.manage')
    if not set(user.get('roles',[]))&{'super_admin','admin'}:
        fail(403,'MANAGER_REQUIRED','Only administrators can reassign remote-support work.')
    if not user.get('_session',{}).get('mfa_verified'):
        fail(403,'MFA_REQUIRED','Administrator MFA is required for remote assignment.')
    rows=await scoped_rows(user,'remote_authorizations','remote.read',{'id':id},1)
    if not rows:fail(404,'NOT_FOUND','Remote request not found.')
    r=rows[0]
    if r['state'] not in ('ready','assigned') or not r.get('consented_at') or r.get('revoked_at'):
        fail(409,'CONSENT_REQUIRED','Only consented, unstarted requests can be assigned.')
    target=await db.users.find_one(
        {'id':body.technician_user_id,'status':'active','roles':'technician'},
        {'_id':0,'id':1,'name':1,'roles':1,'grants':1,'denials':1})
    if not target or 'remote.start' not in permissions(target):
        fail(422,'TECHNICIAN_NOT_ELIGIBLE','Select an active technician authorized for remote support.')
    update=await db.remote_authorizations.update_one(
        {'id':id,'state':r['state'],'technician_id':r.get('technician_id'),
         'revoked_at':r.get('revoked_at')},
        {'$set':{'state':'assigned','technician_id':target['id'],
                 'technician_name':target['name'],'updated_at':now()}})
    if not update.matched_count:
        fail(409,'VERSION_CONFLICT','This request was assigned or revoked elsewhere. Refresh before retrying.')
    await audit(user,'remote.assigned_by_manager','remote_request',id,after={
        'from_technician_id':r.get('technician_id'),'to_technician_id':target['id'],
        'reason':body.reason})
    return await get_remote(user,id)


@router.post('/remote/requests/{id}/authorize',response_model=Result)
async def remote_authorize(id:str,user=Depends(current_user)):
    await require(user,'remote.start');r=await get_remote(user,id)
    if r.get('technician_id')!=user['id']:fail(403,'TECHNICIAN_REQUIRED','Only the assigned technician may authorize this request.')
    if not user['_session'].get('mfa_verified'):fail(403,'MFA_REQUIRED','Staff MFA is required.')
    if not await entitlement(r['customer_id'],r.get('tool_id'),remote=True):fail(409,'ENTITLEMENT_REQUIRED','Entitlement expired. New authorizations are blocked.')
    if r['state']!='assigned' or not r.get('consented_at') or r.get('revoked_at'):fail(409,'CONSENT_REQUIRED','Current customer consent is required.')
    expires=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()
    result=await db.remote_authorizations.update_one({'id':id,'state':'assigned','revoked_at':None},{'$set':{'state':'authorized','authorized_by':user['id'],'expires_at':expires,'authorized_at':now()}})
    if not result.modified_count:fail(409,'INVALID_STATE','Request state changed.')
    await audit(user,'remote.authorized','remote_request',id,after={'expires_at':expires,'device_id':r['device_id']})
    return await get_remote(user,id)

@router.post('/remote/requests/{id}/start',response_model=Result)
async def remote_start(id:str,user=Depends(current_user)):
    await require(user,'remote.start');r=await get_remote(user,id)
    if r.get('technician_id')!=user['id']:fail(403,'TECHNICIAN_REQUIRED','Only the assigned technician can start this session.')
    if not await entitlement(r['customer_id'],r.get('tool_id'),remote=True):fail(409,'ENTITLEMENT_REQUIRED','New sessions require current entitlement.')
    if r['state']!='authorized' or r.get('expires_at','')<=now() or r.get('revoked_at'):fail(409,'AUTHORIZATION_EXPIRED','A current authorization is required.')
    # The user explicitly requires the actual provider to remain blocked until verified.
    fail(503,'REMOTE_NOT_CONFIGURED','Authorization recorded. TeamViewer account and device verification are required before a real connection can start.')

@router.post('/remote/requests/{id}/revoke',response_model=Result)
async def remote_revoke(id:str,user=Depends(current_user)):
    r=await get_remote(user,id)
    if staff(user):await require(user,'remote.manage')
    elif r['customer_id'] not in user.get('customer_ids',[]):fail(403,'FORBIDDEN','Only the customer can revoke this consent.')
    else:await customer_record(user,r['customer_id'],'remote.write')
    if r['state']=='revoked':return {'ok':True,'state':'revoked'}
    if r['state']=='completed':fail(409,'INVALID_STATE','Completed sessions cannot be revoked retroactively.')
    result=await db.remote_authorizations.update_one(
        {'id':id,'state':r['state']},
        {'$set':{'state':'revoked','revoked_at':now(),'revoked_by':user['id']}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','The remote request changed. Refresh and retry.')
    await db.remote_session_events.insert_one(document(remote_request_id=id,customer_id=r['customer_id'],kind='consent.revoked',actor_id=user['id']))
    await audit(user,'remote.revoked','remote_request',id)
    return {'ok':True,'state':'revoked'}