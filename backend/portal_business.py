"""Account-scoped company applications. A submission never changes access."""
import os
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import Field

import vies
from auth import current_user
from core import (Input, Result, audit, client, customer_record, customer_scope, db, permissions,
                  event, fail, now, rate_limit, require, staff, uid)

router = APIRouter()


class Application(Input):
    business_name: str = Field(min_length=2, max_length=180)
    country_code: str = Field(min_length=2, max_length=2)
    vat_number: str = Field(min_length=2, max_length=40)


class Decision(Input):
    action: Literal['approve', 'reject']
    application_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=8, max_length=500)


def approved(row):
    return row.get('customer_type') == 'business' and row.get('business_approval_state') == 'approved'


def member(user):
    if staff(user) or not set(user.get('roles', [])) & {'customer', 'dealer'}:
        fail(403, 'CUSTOMER_REQUIRED', 'Sign in with a customer account.')


def describe(row, user, writable):
    app = row.get('business_application') or {}
    # Staff can later suspend a business. An old application cannot override the live decision.
    state = row.get('business_approval_state') or 'not_required'
    if not approved(row) and app.get('state') in ('pending', 'rejected'):
        state = app['state']
    result = dict(id=row['id'], name=row.get('business_name') or row.get('name') or row['id'],
                  state=state, can_apply=writable and state != 'approved' and app.get('state') != 'pending')
    if approved(row):
        result.update({k: row.get(k, '') for k in ('business_name', 'legal_name', 'country_code',
                                                  'vat_number', 'address', 'city', 'postal_code')})
        result['verification'] = (row.get('vat_validation') or {}).get('state')
    elif app.get('user_id') == user['id']:
        result.update({k: app.get(k, '') for k in ('business_name', 'vat_number', 'country_code', 'submitted_at')})
    elif row.get('customer_type') == 'business' and writable:
        result.update({k: row.get(k, '') for k in ('business_name', 'vat_number', 'country_code')})
    return result


@router.get('/profile/business', response_model=Result)
async def profile_business(user=Depends(current_user)):
    member(user)
    own = {'id': {'$in': user.get('customer_ids', [])}, 'status': 'active', 'portal_enabled': {'$ne': False},
           'onboarding_state': {'$in': [None, 'ready']}}
    read = await customer_scope(user, 'customer.read')
    writable = 'self.write' in permissions(user)
    fields = {k: 1 for k in ('id', 'name', 'business_name', 'legal_name', 'country_code', 'vat_number',
              'address', 'city', 'postal_code', 'vat_validation.state', 'business_application',
              'business_approval_state', 'customer_type')}
    rows = await db.customers.find({'$and': [own, read]}, {'_id': 0, **fields}).sort('id', 1).to_list(500)
    return {'countries': ['GR' if c == 'EL' else c for c in vies.VIES_COUNTRIES],
            'accounts': [describe(row, user, writable) for row in rows]}


@router.post('/profile/business/{cid}', response_model=Result)
async def apply_business(cid: str, body: Application, user=Depends(current_user)):
    member(user)
    if cid not in user.get('customer_ids', []):
        fail(403, 'ACCOUNT_REQUIRED', 'Select your own customer account.')
    # Submitting a proposal never grants billing privileges or changes invoicing.
    await require(user, 'self.write')
    row = await customer_record(user, cid, 'customer.read')
    if approved(row) or row.get('status') != 'active' or row.get('onboarding_state') not in (None, 'ready'):
        fail(409, 'APPLICATION_UNAVAILABLE', 'This account cannot request business approval.')
    country, vat = vies.normalize_vat(body.country_code, body.vat_number)
    await rate_limit('business-application:' + user['id'], 6, 3600)
    app = dict(id=uid(), user_id=user['id'], state='pending', submitted_at=now(),
               business_name=body.business_name, country_code='GR' if country == 'EL' else country, vat_number=country+vat)
    saved = await db.customers.update_one(
        {'id': cid, 'record_version': row.get('record_version'), 'status': 'active', 'portal_enabled': {'$ne': False},
         'business_application.state': {'$ne': 'pending'}, 'business_approval_state': {'$ne': 'approved'}},
        {'$set': {'business_application': app, 'updated_at': now()}, '$inc': {'record_version': 1}})
    if not saved.matched_count:
        fail(409, 'APPLICATION_CHANGED', 'An application already exists or this account changed. Refresh the page.')
    await audit(user, 'business.requested', 'customer', cid, after={'application_id': app['id']})
    return {'state': 'pending'}


async def review_scope(user):
    if not set(user.get('roles', [])) & {'admin', 'super_admin'}:
        fail(403, 'STAFF_ONLY', 'Business approval requires administrator access.')
    await require(user, 'customer.settings.write')
    await require(user, 'customer.write')
    return await customer_scope(user, 'customer.read')


@router.get('/crm/business-applications', response_model=list[Result])
async def queue(user=Depends(current_user)):
    scope = await review_scope(user)
    rows = await db.customers.find({'$and': [scope, {'business_application.state': 'pending'}]},
        {'_id': 0, 'id': 1, 'name': 1, 'business_name': 1, 'business_application': 1}).sort(
            'business_application.submitted_at', 1).limit(100).to_list(100)
    applicants = await db.users.find({'id': {'$in': [r['business_application']['user_id'] for r in rows]}},
        {'_id': 0, 'id': 1, 'name': 1, 'email_verified': 1, 'email': 1}).to_list(100)
    by_id = {u['id']: u for u in applicants}
    return [dict(customer_id=r['id'], customer_name=r.get('business_name') or r.get('name'),
                 applicant=by_id.get(r['business_application']['user_id']),
                 **r['business_application']) for r in rows]


@router.post('/crm/business-applications/{cid}', response_model=Result)
async def decide(cid: str, body: Decision, user=Depends(current_user)):
    scope = await review_scope(user)
    target = {'$and': [scope, {'id': cid, 'business_application.id': body.application_id,
              'business_application.state': 'pending', 'business_approval_state': {'$ne': 'approved'}}]}
    row = await db.customers.find_one(target, {'_id': 0})
    if not row:
        fail(409, 'STALE_REQUEST', 'Reload the business applications before reviewing this request.')
    app = row['business_application']
    state = 'approved' if body.action == 'approve' else 'rejected'
    changes = {'business_application.state': state, 'updated_at': now()}
    if state == 'approved':
        if row.get('status') != 'active' or row.get('portal_enabled') is False or row.get('onboarding_state') not in (None, 'ready'):
            fail(409, 'ACCOUNT_INACTIVE', 'A completed active account is required.')
        country, vat = vies.normalize_vat(app['country_code'], app['vat_number'])
        evidence = await vies.check_provider(country, vat) if os.environ.get('VIES_API_URL') else {}
        if evidence.get('state') != 'valid':
            fail(409, 'VIES_REQUIRED', 'Live VAT verification must succeed. The application stays pending.')
        changes.update(business_name=app['business_name'], customer_type='business', business_approval_state=state,
                       business_approval_actor_id=user['id'], business_approval_at=now(),
                       country_code=app['country_code'], vat_number=app['vat_number'],
                       vat_validation=dict(state='valid', source='EC_VIES', checked_at=now(),
                                           request_identifier=evidence.get('request_identifier','')))

    async def commit(session):
        if state == 'approved':
            denied = await db.customer_contacts.find_one({'customer_id': cid, 'portal_user_id': app['user_id'],
                '$or': [{'portal_enabled': {'$ne': True}}, {'portal_permissions': {'$ne': 'customer.read'}}]},
                {'_id': 1}, session=session)
            if denied:
                fail(409, 'ACCESS_CHANGED', 'The applicant no longer has the required access.')
            result = await db.users.update_one({'id': app['user_id'], 'customer_ids': cid, 'email_verified': True,
                'status': 'active', 'denials': {'$nin': ['self.read','self.write','customer.read']},
                'roles': {'$in': ['customer','dealer'], '$not': {'$elemMatch': {'$nin': ['customer','dealer']}}}},
                {'$set': {'account_type': 'business', 'business_approval_state': state}}, session=session)
            if not result.matched_count:
                fail(409, 'APPLICANT_REQUIRED', 'The applicant must be linked, active and have a verified email.')
        result = await db.customers.update_one({**target, 'record_version': row.get('record_version')},
            {'$set': changes, '$inc': {'record_version': 1}}, session=session)
        if not result.matched_count:
            fail(409, 'STALE_REQUEST', 'Customer details changed. Reload before continuing.')
        await audit(user, 'business.' + state, 'customer', cid,
                    after={'application_id': app['id'], 'reason': body.reason}, session=session)
        await event('customer.updated', cid, cid, session=session)

    async with await client.start_session() as session:
        await session.with_transaction(commit)
    return {'state': state}


# Business-owner managed portal team. A member is scoped to one customer contact;
# the role presets only grant permissions supported by the existing contact policy.
from pydantic import EmailStr
from core import document

TEAM_ROLE_PERMISSIONS = {
    # These are customer-contact permissions, not internal staff role grants.
    # The account's self.read/self.write capabilities come from its customer login;
    # resource access is narrowed independently by customer_contacts.portal_permissions.
    'technician': ['customer.read','tools.read','tools.write','licenses.read',
                   'support.read','support.write','file.read','file.write','remote.read','remote.write'],
    'financial_advisor': ['customer.read','finance.read','customer.documents.read','customer.activity.read'],
    'operations': ['customer.read','tools.read','support.read','file.read','remote.read'],
    'viewer': ['customer.read'],
}

class TeamMemberCreate(Input):
    name: str = Field(min_length=2,max_length=160)
    email: EmailStr
    role: Literal['technician','financial_advisor','operations','viewer']
    phone: str = Field(default='',max_length=40)
    language: Literal['en','el'] = 'en'

async def business_owner_customer(user,cid):
    member(user)
    if cid not in user.get('customer_ids',[]):
        fail(403,'ACCOUNT_REQUIRED','Select your own business account.')
    row=await db.customers.find_one({'id':cid,'status':'active','portal_enabled':{'$ne':False},
        'customer_type':'business','business_approval_state':'approved',
        'business_application.user_id':user['id']},{'_id':0})
    if not row:
        # Legacy approved accounts may predate the self-service application.
        # Their owner can be designated by an administrator as the primary
        # linked customer contact in Customer 360.
        legacy=await db.customers.find_one({'id':cid,'status':'active','portal_enabled':{'$ne':False},
            'customer_type':'business','business_approval_state':'approved',
            'primary_contact_id':{'$type':'string'}},{'_id':0})
        if legacy:
            primary=await db.customer_contacts.find_one({'id':legacy['primary_contact_id'],
                'customer_id':cid,'portal_user_id':user['id'],'portal_enabled':True},
                {'_id':0,'id':1})
            if primary:row=legacy
    if not row:
        fail(403,'BUSINESS_OWNER_REQUIRED','Only the verified business owner can manage this team.')
    return row

@router.get('/profile/business/{cid}/team',response_model=Result)
async def business_team(cid:str,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    rows=await db.customer_contacts.find({'customer_id':cid},{'_id':0,
        'id':1,'name':1,'email':1,'position':1,'phone':1,'language':1,'portal_user_id':1,
        'portal_enabled':1,'portal_access':1,'portal_permissions':1,'created_at':1,
        'record_version':1}).sort('created_at',1).limit(200).to_list(200)
    invites=await db.customer_portal_invites.find({'customer_id':cid},{'_id':0,
        'id':1,'contact_id':1,'status':1,'delivery_status':1,'created_at':1,
        'expires_at':1,'accepted_at':1,'revoked_at':1}).sort('created_at',-1).limit(300).to_list(300)
    latest={}
    for invite in invites:
        latest.setdefault(invite['contact_id'],invite)
    result=[]
    for row in rows:
        result.append({**row,'invitation':latest.get(row['id']),
            'team_role':row.get('team_role','viewer')})
    return {'members':result,'roles':sorted(TEAM_ROLE_PERMISSIONS)}

@router.post('/profile/business/{cid}/team',response_model=Result)
async def add_business_team_member(cid:str,body:TeamMemberCreate,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    await rate_limit('business-team-add:'+user['id'],20,3600)
    email=str(body.email).strip().lower()
    if await db.customer_contacts.find_one({'customer_id':cid,'email':email},{'_id':0,'id':1}):
        fail(409,'TEAM_EMAIL_EXISTS','A team contact already uses this email address.')
    if await db.users.find_one({'email':email,'roles':{'$nin':['customer','dealer']}},{'_id':0,'id':1}):
        fail(409,'TEAM_EMAIL_RESTRICTED','This email belongs to a staff account and cannot be added as a business member.')
    permissions_for_role=TEAM_ROLE_PERMISSIONS[body.role]
    contact=document(customer_id=cid,name=body.name.strip(),email=email,phone=body.phone,
        language=body.language,position=body.role,team_role=body.role,
        primary=False,billing=body.role=='financial_advisor',technical=body.role=='technician',
        transactional_email=True,portal_user_id=None,portal_enabled=False,portal_access='not_linked',
        portal_permissions=permissions_for_role,created_by=user['id'])
    await db.customer_contacts.insert_one(contact.copy())
    await audit(user,'business.team_member_added','customer_contact',contact['id'],
        after={'customer_id':cid,'team_role':body.role,'permissions':permissions_for_role})
    return {'member':{k:contact.get(k) for k in ('id','name','email','phone','language','team_role','portal_permissions','created_at')},
            'invitation_ready':True}

class TeamMemberUpdate(Input):
    name: str = Field(min_length=2,max_length=160)
    phone: str = Field(default='',max_length=40)
    language: Literal['en','el'] = 'en'
    record_version: int = Field(ge=1)

@router.put('/profile/business/{cid}/team/{contact_id}',response_model=Result)
async def update_business_team_member(cid:str,contact_id:str,body:TeamMemberUpdate,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    contact=await db.customer_contacts.find_one({'id':contact_id,'customer_id':cid},{'_id':0})
    if not contact:fail(404,'TEAM_MEMBER_NOT_FOUND','Team member not found.')
    if contact.get('record_version',1)!=body.record_version:
        fail(409,'VERSION_CONFLICT','This team member changed. Refresh and try again.')
    changed=await db.customer_contacts.update_one(
        {'id':contact_id,'customer_id':cid,'record_version':body.record_version},
        {'$set':{'name':body.name.strip(),'phone':body.phone.strip(),'language':body.language,'updated_at':now()},
         '$inc':{'record_version':1}})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','This team member changed. Refresh and try again.')
    await audit(user,'business.team_member_profile_updated','customer_contact',contact_id,
        before={'name':contact.get('name'),'phone':contact.get('phone'),'language':contact.get('language')},
        after={'customer_id':cid,'name':body.name.strip(),'phone':body.phone.strip(),'language':body.language})
    return {'ok':True}

class TeamRoleChange(Input):
    role: Literal['technician','financial_advisor','operations','viewer']
    record_version: int = Field(ge=1)

@router.put('/profile/business/{cid}/team/{contact_id}/role',response_model=Result)
async def change_business_team_role(cid:str,contact_id:str,body:TeamRoleChange,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    contact=await db.customer_contacts.find_one({'id':contact_id,'customer_id':cid},{'_id':0})
    if not contact:fail(404,'TEAM_MEMBER_NOT_FOUND','Team member not found.')
    if contact.get('record_version',1)!=body.record_version:
        fail(409,'VERSION_CONFLICT','This team member changed. Refresh and try again.')
    role_permissions=TEAM_ROLE_PERMISSIONS[body.role]
    changed=await db.customer_contacts.update_one(
        {'id':contact_id,'customer_id':cid,'record_version':body.record_version},
        {'$set':{'team_role':body.role,'position':body.role,'portal_permissions':role_permissions,'updated_at':now()},
         '$inc':{'record_version':1}})
    if not changed.modified_count:fail(409,'VERSION_CONFLICT','This team member changed. Refresh and try again.')
    await audit(user,'business.team_member_role_changed','customer_contact',contact_id,
        before={'team_role':contact.get('team_role','viewer')},
        after={'customer_id':cid,'team_role':body.role,'permissions':role_permissions})
    return {'ok':True,'team_role':body.role,'portal_permissions':role_permissions}

@router.post('/profile/business/{cid}/team/{contact_id}/invite',response_model=Result)
async def invite_business_team_member(cid:str,contact_id:str,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    contact=await db.customer_contacts.find_one({'id':contact_id,'customer_id':cid},{'_id':0})
    if not contact:fail(404,'TEAM_MEMBER_NOT_FOUND','Team member not found.')
    if contact.get('portal_user_id'):fail(409,'TEAM_MEMBER_ALREADY_ACTIVE','This team member already has portal access.')
    from customer_invites import IssueCustomerInvite,_issue
    result=await _issue(cid,IssueCustomerInvite(contact_id=contact_id),user,manual=False)
    await audit(user,'business.team_invitation_sent','customer_contact',contact_id,
        after={'customer_id':cid,'delivery_queued':bool(result.get('delivery_queued'))})
    return result

@router.post('/profile/business/{cid}/team/{contact_id}/disable',response_model=Result)
async def disable_business_team_member(cid:str,contact_id:str,user=Depends(current_user)):
    await business_owner_customer(user,cid)
    contact=await db.customer_contacts.find_one({'id':contact_id,'customer_id':cid},{'_id':0})
    if not contact:fail(404,'TEAM_MEMBER_NOT_FOUND','Team member not found.')
    if contact.get('portal_user_id'):
        changed=await db.customer_contacts.update_one(
            {'id':contact_id,'customer_id':cid,'portal_user_id':contact['portal_user_id'],
             'record_version':contact.get('record_version',1)},
            {'$set':{'portal_enabled':False,'portal_access':'disabled','updated_at':now()},
             '$inc':{'record_version':1}})
        if not getattr(changed,'matched_count',getattr(changed,'modified_count',0)):
            fail(409,'VERSION_CONFLICT','This team member changed. Refresh and try again.')
        # Access is removed at the customer-contact boundary; do not revoke this
        # person's sessions for other customer accounts they may legitimately use.
    else:
        await db.customer_portal_invites.update_many({'customer_id':cid,'contact_id':contact_id,'status':'pending'},
            {'$set':{'status':'revoked','revoked_at':now(),'updated_at':now()},'$unset':{'token_hash':''}})
    await audit(user,'business.team_member_access_disabled','customer_contact',contact_id,
        after={'customer_id':cid,'portal_user_id':contact.get('portal_user_id')})
    return {'ok':True}
