import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from typing import get_args

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_business_team_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from customer360_models import Contact
from fastapi import HTTPException

import portal_business


def test_business_team_management_is_restricted_to_verified_owner(monkeypatch):
    row = {
        'id': 'company-1',
        'status': 'active',
        'portal_enabled': True,
        'customer_type': 'business',
        'business_approval_state': 'approved',
        'business_application': {'user_id': 'owner-1'},
    }

    async def find_one(query, projection=None):
        owner_id = query.get('business_application.user_id')
        return row if owner_id == row['business_application']['user_id'] else None

    monkeypatch.setattr(portal_business, 'db', SimpleNamespace(
        customers=SimpleNamespace(find_one=AsyncMock(side_effect=find_one))
    ))

    async def run():
        owner = {'id': 'owner-1', 'roles': ['customer'], 'customer_ids': ['company-1']}
        assert await portal_business.business_owner_customer(owner, 'company-1') == row

        other_member = {'id': 'member-2', 'roles': ['customer'], 'customer_ids': ['company-1']}
        with pytest.raises(HTTPException) as denied:
            await portal_business.business_owner_customer(other_member, 'company-1')
        assert denied.value.status_code == 403
        assert denied.value.detail['code'] == 'BUSINESS_OWNER_REQUIRED'

        staff = {'id': 'admin-1', 'roles': ['admin'], 'customer_ids': ['company-1']}
        with pytest.raises(HTTPException) as staff_denied:
            await portal_business.business_owner_customer(staff, 'company-1')
        assert staff_denied.value.status_code == 403

    asyncio.run(run())


def test_business_team_role_presets_are_least_privilege():
    presets = portal_business.TEAM_ROLE_PERMISSIONS
    allowed = set(get_args(get_args(Contact.model_fields['portal_permissions'].annotation)[0]))
    assert all('customer.read' in permissions for permissions in presets.values())
    assert all(set(permissions).issubset(allowed) for permissions in presets.values())
    assert 'customer.activity.read' in presets['financial_advisor']
    assert 'finance.read' in presets['financial_advisor']
    assert 'finance.write' not in presets['financial_advisor']
    assert 'tools.write' in presets['technician']
    assert 'finance.read' not in presets['technician']
    assert 'finance.write' not in presets['financial_advisor']
    assert 'tools.write' not in presets['financial_advisor']
    assert 'finance.read' not in presets['operations']
    assert presets['viewer'] == ['customer.read']



def test_business_team_role_change_replaces_old_permissions_and_checks_revision(monkeypatch):
    contact = {
        'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 4,
        'team_role': 'technician', 'portal_permissions': portal_business.TEAM_ROLE_PERMISSIONS['technician'],
    }
    updates = []

    async def find_one(query, projection=None):
        assert query == {'id': 'contact-1', 'customer_id': 'company-1'}
        return contact

    async def update_one(query, change):
        updates.append((query, change))
        return SimpleNamespace(modified_count=1)

    monkeypatch.setattr(portal_business, 'business_owner_customer', AsyncMock(return_value={'id': 'company-1'}))
    monkeypatch.setattr(portal_business, 'db', SimpleNamespace(customer_contacts=SimpleNamespace(
        find_one=AsyncMock(side_effect=find_one), update_one=AsyncMock(side_effect=update_one),
    )))
    monkeypatch.setattr(portal_business, 'audit', AsyncMock())

    async def run():
        result = await portal_business.change_business_team_role(
            'company-1', 'contact-1',
            portal_business.TeamRoleChange(role='viewer', record_version=4),
            {'id': 'owner-1', 'roles': ['customer'], 'customer_ids': ['company-1']},
        )
        assert result['team_role'] == 'viewer'
        assert result['portal_permissions'] == ['customer.read']
        query, change = updates[0]
        assert query == {'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 4}
        assert change['$set']['portal_permissions'] == ['customer.read']
        assert change['$inc'] == {'record_version': 1}
        assert 'tools.write' not in result['portal_permissions']
        assert 'finance.read' not in result['portal_permissions']

    asyncio.run(run())


def test_business_team_role_change_rejects_stale_contact_revision(monkeypatch):
    contact = {'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 5, 'team_role': 'viewer'}
    update = AsyncMock()
    monkeypatch.setattr(portal_business, 'business_owner_customer', AsyncMock(return_value={'id': 'company-1'}))
    monkeypatch.setattr(portal_business, 'db', SimpleNamespace(customer_contacts=SimpleNamespace(
        find_one=AsyncMock(return_value=contact), update_one=update,
    )))

    async def run():
        with pytest.raises(HTTPException) as stale:
            await portal_business.change_business_team_role(
                'company-1', 'contact-1',
                portal_business.TeamRoleChange(role='technician', record_version=4),
                {'id': 'owner-1', 'roles': ['customer'], 'customer_ids': ['company-1']},
            )
        assert stale.value.status_code == 409
        assert stale.value.detail['code'] == 'VERSION_CONFLICT'
        update.assert_not_awaited()

    asyncio.run(run())


def test_business_team_disable_revokes_only_the_selected_customer_contact(monkeypatch):
    contact = {
        'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 7,
        'portal_user_id': 'member-1', 'portal_enabled': True, 'portal_access': 'active',
    }
    updates = []

    async def update_one(query, change):
        updates.append((query, change))
        return SimpleNamespace(modified_count=1)

    monkeypatch.setattr(portal_business, 'business_owner_customer', AsyncMock(return_value={'id': 'company-1'}))
    monkeypatch.setattr(portal_business, 'db', SimpleNamespace(customer_contacts=SimpleNamespace(
        find_one=AsyncMock(return_value=contact), update_one=AsyncMock(side_effect=update_one),
    )))
    monkeypatch.setattr(portal_business, 'audit', AsyncMock())

    async def run():
        result = await portal_business.disable_business_team_member(
            'company-1', 'contact-1',
            {'id': 'owner-1', 'roles': ['customer'], 'customer_ids': ['company-1']},
        )
        assert result == {'ok': True}
        query, change = updates[0]
        assert query == {'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 7}
        assert change['$set']['portal_enabled'] is False
        assert change['$set']['portal_access'] == 'disabled'
        assert change['$inc'] == {'record_version': 1}
        # Revocation is contact/account scoped; the member's unrelated sessions are untouched.

    asyncio.run(run())



def test_business_team_disable_rejects_concurrent_contact_change(monkeypatch):
    contact = {
        'id': 'contact-1', 'customer_id': 'company-1', 'record_version': 7,
        'portal_user_id': 'member-1', 'portal_enabled': True, 'portal_access': 'active',
    }
    update = AsyncMock(return_value=SimpleNamespace(matched_count=0, modified_count=0))
    monkeypatch.setattr(portal_business, 'business_owner_customer', AsyncMock(return_value={'id': 'company-1'}))
    monkeypatch.setattr(portal_business, 'db', SimpleNamespace(customer_contacts=SimpleNamespace(
        find_one=AsyncMock(return_value=contact), update_one=update,
    )))
    monkeypatch.setattr(portal_business, 'audit', AsyncMock())

    async def run():
        with pytest.raises(HTTPException) as stale:
            await portal_business.disable_business_team_member(
                'company-1', 'contact-1',
                {'id': 'owner-1', 'roles': ['customer'], 'customer_ids': ['company-1']},
            )
        assert stale.value.status_code == 409
        assert stale.value.detail['code'] == 'VERSION_CONFLICT'
        update.assert_awaited_once()

    asyncio.run(run())



def test_business_team_invitation_uses_existing_customer_invite_workflow(monkeypatch):
    import customer_invites
    contact = {'id':'contact-1','customer_id':'company-1','email':'tech@example.test',
               'portal_user_id':None,'team_role':'technician'}
    issue = AsyncMock(return_value={'ok':True,'delivery_queued':True})
    monkeypatch.setattr(portal_business,'business_owner_customer',AsyncMock(return_value={'id':'company-1'}))
    monkeypatch.setattr(portal_business.db if hasattr(portal_business,'db') else SimpleNamespace(),
                        'customer_contacts', SimpleNamespace(find_one=AsyncMock(return_value=contact)),
                        raising=False)
    monkeypatch.setattr(customer_invites,'_issue',issue)
    monkeypatch.setattr(portal_business,'audit',AsyncMock())

    async def run():
        result = await portal_business.invite_business_team_member(
            'company-1','contact-1',
            {'id':'owner-1','roles':['customer'],'customer_ids':['company-1']},
        )
        assert result == {'ok':True,'delivery_queued':True}
        issue.assert_awaited_once()
        args,kwargs=issue.await_args
        assert args[0]=='company-1'
        assert args[1].contact_id=='contact-1'
        assert args[2]['id']=='owner-1'
        assert kwargs['manual'] is False

    asyncio.run(run())


def test_business_team_profile_update_is_contact_and_revision_scoped(monkeypatch):
    contact={'id':'contact-1','customer_id':'company-1','record_version':2,
             'name':'Old name','phone':'111','language':'en'}
    updates=[]
    async def update_one(query,change):
        updates.append((query,change))
        return SimpleNamespace(modified_count=1)
    monkeypatch.setattr(portal_business,'business_owner_customer',AsyncMock(return_value={'id':'company-1'}))
    monkeypatch.setattr(portal_business,'db',SimpleNamespace(customer_contacts=SimpleNamespace(
        find_one=AsyncMock(return_value=contact),update_one=AsyncMock(side_effect=update_one))))
    monkeypatch.setattr(portal_business,'audit',AsyncMock())

    async def run():
        result=await portal_business.update_business_team_member(
            'company-1','contact-1',
            portal_business.TeamMemberUpdate(name='Updated name',phone='222',language='el',record_version=2),
            {'id':'owner-1','roles':['customer'],'customer_ids':['company-1']},
        )
        assert result=={'ok':True}
        query,change=updates[0]
        assert query=={'id':'contact-1','customer_id':'company-1','record_version':2}
        assert change['$set']['name']=='Updated name'
        assert change['$set']['phone']=='222'
        assert change['$set']['language']=='el'
        assert change['$inc']=={'record_version':1}

    asyncio.run(run())
