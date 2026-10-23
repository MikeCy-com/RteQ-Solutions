"""Partner lifecycle profiles linked to the existing organization records."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator

from auth import current_user
from core import db, Input, Result, document, now, fail, require, audit


router = APIRouter(prefix='/sales/partners')
PARTNER_TYPES = {'distributor', 'reseller', 'workshop', 'affiliate', 'regional_agent', 'enterprise_fleet'}
PARTNER_STATUSES = {'application', 'pending_approval', 'active', 'suspended', 'rejected', 'terminated'}


class PartnerProfileInput(Input):
    partner_type: Literal['distributor', 'reseller', 'workshop', 'affiliate', 'regional_agent', 'enterprise_fleet']
    account_manager_user_id: str | None = None
    territory: list[str] = Field(default_factory=list, max_length=50)
    approved_product_ids: list[str] = Field(default_factory=list, max_length=200)
    tier: str = Field(default='', max_length=80)
    price_list_id: str | None = Field(default=None, max_length=100)
    target_minor: int = Field(default=0, ge=0, le=10_000_000_000)
    target_currency: str = Field(default='EUR', pattern=r'^[A-Z]{3}$')
    payment_terms: str = Field(default='', max_length=500)
    contract_starts_at: str | None = None
    contract_ends_at: str | None = None

    @field_validator('territory')
    @classmethod
    def clean_territory(cls, values):
        cleaned = [value.strip() for value in values if value and value.strip()]
        if any(len(value) > 100 for value in cleaned):
            raise ValueError('Territory labels must be at most 100 characters.')
        return list(dict.fromkeys(cleaned))

    @field_validator('approved_product_ids')
    @classmethod
    def clean_products(cls, values):
        cleaned = [value.strip() for value in values if value and value.strip()]
        if len(cleaned) != len(set(cleaned)):
            raise ValueError('Approved products must be unique.')
        return cleaned

    @field_validator('contract_starts_at', 'contract_ends_at')
    @classmethod
    def timezone_required(cls, value):
        if value is None or value == '':
            return None
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError as exc:
            raise ValueError('Use an ISO-8601 timestamp.') from exc
        if parsed.tzinfo is None:
            raise ValueError('Contract timestamps must include a timezone.')
        return parsed.isoformat()


class PartnerCreate(PartnerProfileInput):
    organization_id: str = Field(min_length=1, max_length=100)


class PartnerProfileEdit(PartnerProfileInput):
    revision: int = Field(ge=1)


class PartnerDecision(Input):
    revision: int = Field(ge=1)
    action: Literal['submit', 'approve', 'reject', 'suspend', 'reinstate', 'terminate']
    reason: str = Field(min_length=5, max_length=500)


def partner_transition(current, action):
    transitions = {
        ('application', 'submit'): 'pending_approval',
        ('pending_approval', 'approve'): 'active',
        ('pending_approval', 'reject'): 'rejected',
        ('active', 'suspend'): 'suspended',
        ('suspended', 'reinstate'): 'pending_approval',
    }
    if action == 'terminate' and current in {'application', 'pending_approval', 'active', 'suspended'}:
        return 'terminated'
    result = transitions.get((current, action))
    if not result:
        raise ValueError('This partner status transition is not allowed.')
    return result


def partner_view(row, organization_name=''):
    return {
        'id': row['id'], 'organization_id': row['organization_id'], 'organization_name': organization_name,
        'partner_type': row['partner_type'], 'status': row['status'], 'account_manager_user_id': row.get('account_manager_user_id'),
        'territory': row.get('territory', []), 'approved_product_ids': row.get('approved_product_ids', []),
        'tier': row.get('tier', ''), 'price_list_id': row.get('price_list_id'),
        'target_minor': row.get('target_minor', 0), 'target_currency': row.get('target_currency', 'EUR'),
        'payment_terms': row.get('payment_terms', ''), 'contract_starts_at': row.get('contract_starts_at'),
        'contract_ends_at': row.get('contract_ends_at'), 'revision': row.get('revision', 1),
        'created_at': row.get('created_at'), 'updated_at': row.get('updated_at'),
    }


async def validate_profile_links(body, organization_id):
    organization = await db.organizations.find_one({'id': organization_id}, {'_id': 0, 'id': 1, 'name': 1, 'type': 1})
    if not organization or organization.get('type') == 'rteq':
        fail(404, 'ORGANIZATION_NOT_FOUND', 'Choose an existing partner organization.')
    if body.account_manager_user_id:
        manager = await db.users.find_one({'id': body.account_manager_user_id, 'status': 'active'}, {'_id': 0, 'id': 1})
        if not manager:
            fail(422, 'ACCOUNT_MANAGER_NOT_FOUND', 'Choose an active account manager.')
    if body.approved_product_ids:
        products = await db.products.find({
            'id': {'$in': body.approved_product_ids}, 'status': 'published',
            '$or': [{'channels': 'dealer'}, {'channels': {'$exists': False}}],
        }, {'_id': 0, 'id': 1}).to_list(len(body.approved_product_ids))
        if {product['id'] for product in products} != set(body.approved_product_ids):
            fail(422, 'PARTNER_PRODUCT_NOT_ELIGIBLE', 'Only published products eligible for the dealer channel can be approved.')
    if body.contract_starts_at and body.contract_ends_at:
        if datetime.fromisoformat(body.contract_ends_at) <= datetime.fromisoformat(body.contract_starts_at):
            fail(422, 'INVALID_CONTRACT_DATES', 'The contract end must be after the start.')
    return organization


@router.get('', response_model=list[Result])
async def list_partners(status: str = '', partner_type: str = '', q: str = Query('', max_length=100), user=Depends(current_user)):
    await require(user, 'sales.partners.view')
    query = {}
    if status:
        if status not in PARTNER_STATUSES:
            fail(422, 'INVALID_PARTNER_STATUS', 'Choose a valid partner status.')
        query['status'] = status
    if partner_type:
        if partner_type not in PARTNER_TYPES:
            fail(422, 'INVALID_PARTNER_TYPE', 'Choose a valid partner type.')
        query['partner_type'] = partner_type
    rows = await db.partner_profiles.find(query, {'_id': 0}).sort([('updated_at', -1), ('id', 1)]).limit(500).to_list(500)
    if not rows:
        return []
    organizations = await db.organizations.find({'id': {'$in': [row['organization_id'] for row in rows]}},
        {'_id': 0, 'id': 1, 'name': 1}).to_list(500)
    names = {organization['id']: organization.get('name', '') for organization in organizations}
    results = [partner_view(row, names.get(row['organization_id'], '')) for row in rows]
    term = q.strip().casefold()
    return [row for row in results if term in (row['organization_name'] + ' ' + row['organization_id'] + ' ' + row['tier']).casefold()] if term else results


@router.post('', response_model=Result)
async def create_partner(body: PartnerCreate, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    organization = await validate_profile_links(body, body.organization_id)
    if await db.partner_profiles.find_one({'organization_id': organization['id']}, {'_id': 0, 'id': 1}):
        fail(409, 'PARTNER_PROFILE_EXISTS', 'This organization already has a partner profile.')
    row = document(**body.model_dump(exclude={'organization_id'}), organization_id=organization['id'], status='application', revision=1,
        created_by=user['id'], submitted_by=None, decision_history=[])
    await db.partner_profiles.insert_one(row.copy())
    await audit(user, 'sales.partner_application_created', 'partner_profile', row['id'], after={'organization_id': organization['id'], 'partner_type': body.partner_type})
    return partner_view(row, organization.get('name', ''))


@router.put('/{partner_id}', response_model=Result)
async def edit_partner(partner_id: str, body: PartnerProfileEdit, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    old = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    if not old:
        fail(404, 'PARTNER_NOT_FOUND', 'Partner profile not found.')
    if old['status'] in {'rejected', 'terminated'}:
        fail(409, 'PARTNER_PROFILE_CLOSED', 'A rejected or terminated partner profile is read-only.')
    if old['status'] == 'active':
        fail(409, 'SUSPEND_BEFORE_PARTNER_EDIT', 'Suspend the active partner before changing its commercial profile, then submit it for independent reactivation review.')
    await validate_profile_links(body, old['organization_id'])
    values = body.model_dump(exclude={'revision'})
    if old['status'] == 'pending_approval':
        values['submitted_by'] = user['id']
    result = await db.partner_profiles.update_one({'id': partner_id, 'revision': body.revision},
        {'$set': {**values, 'updated_at': now(), 'updated_by': user['id']}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Partner profile changed. Reload the current version.')
    await audit(user, 'sales.partner_profile_updated', 'partner_profile', partner_id,
        before={'partner_type': old['partner_type'], 'tier': old.get('tier', ''), 'territory': old.get('territory', [])},
        after={'partner_type': body.partner_type, 'tier': body.tier, 'territory': body.territory})
    updated = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    org = await db.organizations.find_one({'id': updated['organization_id']}, {'_id': 0, 'name': 1})
    return partner_view(updated, org.get('name', '') if org else '')


@router.post('/{partner_id}/decision', response_model=Result)
async def decide_partner(partner_id: str, body: PartnerDecision, user=Depends(current_user)):
    await require(user, 'sales.partners.manage')
    row = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_NOT_FOUND', 'Partner profile not found.')
    try:
        next_status = partner_transition(row['status'], body.action)
    except ValueError as exc:
        fail(409, 'PARTNER_TRANSITION_NOT_ALLOWED', str(exc))
    if body.action in {'approve', 'reject', 'reinstate'} and row.get('submitted_by') == user['id']:
        fail(409, 'INDEPENDENT_REVIEW_REQUIRED', 'A different manager must review this partner application.')
    history = {'action': body.action, 'from_status': row['status'], 'to_status': next_status,
        'reason': body.reason.strip(), 'actor_id': user['id'], 'at': now()}
    update = {'status': next_status, 'updated_at': now(), 'updated_by': user['id']}
    if body.action in {'submit', 'reinstate'}:
        update['submitted_by'] = user['id']
    result = await db.partner_profiles.update_one({'id': partner_id, 'revision': body.revision},
        {'$set': update, '$push': {'decision_history': history}, '$inc': {'revision': 1}})
    if not result.modified_count:
        fail(409, 'VERSION_CONFLICT', 'Partner profile changed. Reload the current version.')
    await audit(user, 'sales.partner_status_changed', 'partner_profile', partner_id,
        before={'status': row['status']}, after={'status': next_status, 'action': body.action, 'reason': body.reason.strip()})
    refreshed = await db.partner_profiles.find_one({'id': partner_id}, {'_id': 0})
    organization = await db.organizations.find_one({'id': row['organization_id']}, {'_id': 0, 'name': 1})
    return {**partner_view(refreshed, organization.get('name', '') if organization else ''), 'decision_history': refreshed.get('decision_history', [])}


@router.get('/portal', response_model=Result)
async def partner_portal(user=Depends(current_user)):
    await require(user, 'partner.portal')
    if 'dealer' not in user.get('roles', []) or not user.get('organization_id'):
        fail(403, 'PARTNER_ORGANIZATION_REQUIRED', 'This account is not linked to a partner organization.')
    row = await db.partner_profiles.find_one({'organization_id': user['organization_id']}, {'_id': 0})
    if not row:
        fail(404, 'PARTNER_PROFILE_NOT_FOUND', 'A partner profile has not been set up for this organization.')
    organization = await db.organizations.find_one({'id': row['organization_id']}, {'_id': 0, 'name': 1})
    return partner_view(row, organization.get('name', '') if organization else '')

