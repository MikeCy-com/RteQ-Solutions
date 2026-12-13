import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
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
    assert all('self.read' in permissions for permissions in presets.values())
    assert 'finance.read' in presets['financial_advisor']
    assert 'finance.write' not in presets['financial_advisor']
    assert 'tools.write' in presets['technician']
    assert 'finance.read' not in presets['technician']
    assert 'finance.write' not in presets['financial_advisor']
    assert 'tools.write' not in presets['financial_advisor']
    assert 'finance.read' not in presets['operations']
    assert presets['viewer'] == ['customer.read']
