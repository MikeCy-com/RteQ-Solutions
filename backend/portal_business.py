"""Account-scoped company applications. A submission never changes access."""
import os
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import EmailStr, Field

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


class BusinessTeamMemberInput(Input):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    position: str = Field(default='', max_length=120)
    language: Literal['en', 'el'] = 'en'
    role: Literal['technician', 'financial_advisor', 'employee']


class BusinessTeamMemberUpdate(Input):
    role: Literal['technician', 'financial_advisor', 'employee']
    enabled: bool = True


TEAM_PERMISSION_BUNDLES = {
    'technician': ['customer.read', 'tools.read', 'file.read', 'support.read', 'message.read'],
    'financial_advisor': ['customer.read', 'finance.read', 'customer.documents.read', 'message.read'],
    'employee': ['customer.read', 'support.read', 'message.read'],
}


async def require_business_owner(cid, user):
    member(user)
    if cid not in user.get('customer_ids', []):
        fail(403, 'BUSINESS_OWNER_REQUIRED', 'Only the verified business owner can manage this team.')
    row = await db.customers.find_one({
        'id': cid, 'customer_type': 'business', 'business_approval_state': 'approved',
        'business_application.user_id': user['id'], 'status': 'active',
        'portal_enabled': {'$ne': False}, 'onboarding_state': {'$in': [None, 'ready']},
    }, {'_id': 0, 'id': 1, 'business_name': 1, 'customer_type': 1,
        'business_approval_state': 1, 'business_application.user_id': 1})
    if not row:
        fail(403, 'BUSINESS_OWNER_REQUIRED', 'Only the verified business owner can manage this team.')
    await customer_record(user, cid, 'customer.read')
    return row


def business_team_view(row):
    return {key: row.get(key) for key in (
        'id', 'name', 'email', 'position', 'language', 'business_role',
        'portal_user_id', 'portal_enabled', 'portal_permissions', 'created_at',
        'updated_at', 'record_version'
    )}


@router.get('/profile/business/{cid}/team', response_model=Result)
async def business_team(cid: str, user=Depends(current_user)):
    company = await require_business_owner(cid, user)
    contacts = await db.customer_contacts.find(
        {'customer_id': cid, 'business_member': True},
        {'_id': 0, 'id': 1, 'name': 1, 'email': 1, 'position': 1, 'language': 1,
         'business_role': 1, 'portal_user_id': 1, 'portal_enabled': 1,
         'portal_permissions': 1, 'created_at': 1, 'updated_at': 1, 'record_version': 1}
    ).sort([('created_at', 1), ('id', 1)]).limit(100).to_list(100)
    invites = await db.customer_portal_invites.find(
        {'customer_id': cid, 'contact_id': {'$in': [row['id'] for row in contacts]}},
        {'_id': 0, 'id': 1, 'contact_id': 1, 'status': 1, 'delivery_status': 1,
         'expires_at': 1, 'sent_at': 1, 'accepted_at': 1}
    ).sort('created_at', -1).limit(200).to_list(200)
    latest = {}
    for invite in invites:
        latest.setdefault(invite['contact_id'], invite)
    from auth import _managed_mail_ready
    return {'company': company, 'members': [
        {**business_team_view(row), 'invitation': latest.get(row['id'])} for row in contacts
    ], 'delivery_available': await _managed_mail_ready(), 'member_limit': 50}


@router.post('/profile/business/{cid}/team', response_model=Result)
async def create_business_team_member(cid: str, body: BusinessTeamMemberInput,
                                      user=Depends(current_user)):
    await require_business_owner(cid, user)
    await rate_limit('business-team-create:' + user['id'], 20, 3600)
    email = str(body.email).strip().lower()
    if email == str(user.get('email', '')).strip().lower():
        fail(409, 'BUSINESS_OWNER_DUPLICATE', 'The business owner already has their own login.')
    count = await db.customer_contacts.count_documents({'customer_id': cid, 'business_member': True})
    if count >= 50:
        fail(409, 'BUSINESS_TEAM_LIMIT', 'This business has reached its team member limit.')
    if await db.customer_contacts.find_one({'customer_id': cid, 'email': email}, {'_id': 0, 'id': 1}):
        fail(409, 'BUSINESS_MEMBER_EXISTS', 'A contact with this email already exists for the business.')
    row = document(customer_id=cid, name=body.name, email=email, phone='', mobile='',
        position=body.position, language=body.language, primary=False, billing=False,
        technical=body.role == 'technician', transactional_email=True,
        business_member=True, business_role=body.role, portal_user_id=None,
        portal_enabled=True, portal_permissions=TEAM_PERMISSION_BUNDLES[body.role])
    await db.customer_contacts.insert_one(row.copy())
    await audit(user, 'business.team_member_created', 'customer_contact', row['id'],
                after={'customer_id': cid, 'business_role': body.role, 'email': email})
    return business_team_view(row)


@router.post('/profile/business/{cid}/team/{member_id}/invite', response_model=Result)
async def invite_business_team_member(cid: str, member_id: str, user=Depends(current_user)):
    await require_business_owner(cid, user)
    row = await db.customer_contacts.find_one(
        {'id': member_id, 'customer_id': cid, 'business_member': True,
         'portal_enabled': True, 'portal_user_id': None}, {'_id': 0, 'id': 1})
    if not row:
        fail(409, 'BUSINESS_MEMBER_NOT_INVITABLE', 'This member is already linked or disabled.')
    from customer_invites import IssueCustomerInvite, _issue
    return await _issue(cid, IssueCustomerInvite(contact_id=member_id), user, manual=False)


@router.patch('/profile/business/{cid}/team/{member_id}', response_model=Result)
async def update_business_team_member(cid: str, member_id: str, body: BusinessTeamMemberUpdate,
                                      user=Depends(current_user)):
    await require_business_owner(cid, user)
    row = await db.customer_contacts.find_one(
        {'id': member_id, 'customer_id': cid, 'business_member': True}, {'_id': 0})
    if not row:
        fail(404, 'NOT_FOUND', 'Business team member not found.')
    if row.get('portal_user_id') == user['id']:
        fail(403, 'BUSINESS_OWNER_PROTECTED', 'The business owner access cannot be changed here.')
    changes = {'business_role': body.role, 'portal_permissions': TEAM_PERMISSION_BUNDLES[body.role],
               'portal_enabled': body.enabled, 'technical': body.role == 'technician',
               'updated_at': now()}
    changed = await db.customer_contacts.update_one(
        {'id': member_id, 'customer_id': cid, 'business_member': True,
         'record_version': row.get('record_version', 1)},
        {'$set': changes, '$inc': {'record_version': 1}})
    if not changed.modified_count:
        fail(409, 'VERSION_CONFLICT', 'This team member changed. Refresh and try again.')
    if not body.enabled:
        pending = await db.customer_portal_invites.find(
            {'customer_id': cid, 'contact_id': member_id, 'status': 'pending'},
            {'_id': 0, 'id': 1}).to_list(20)
        ids = [invite['id'] for invite in pending]
        if ids:
            await db.customer_portal_invites.update_many(
                {'id': {'$in': ids}, 'status': 'pending'},
                {'$set': {'status': 'revoked', 'revoked_at': now()}, '$unset': {'token_hash': ''}})
            await db.account_email_outbox.update_many(
                {'kind': 'customer_invite', 'invite_id': {'$in': ids},
                 'state': {'$in': ['pending', 'retry', 'waiting']}},
                {'$set': {'state': 'cancelled', 'updated_at': now()},
                 '$unset': {'token_ciphertext': ''}})
    await audit(user, 'business.team_member_updated', 'customer_contact', member_id,
                before={'business_role': row.get('business_role'), 'portal_enabled': row.get('portal_enabled')},
                after={'business_role': body.role, 'portal_enabled': body.enabled})
    updated = await db.customer_contacts.find_one({'id': member_id, 'customer_id': cid}, {'_id': 0})
    return business_team_view(updated)
