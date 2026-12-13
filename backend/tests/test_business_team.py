"""Business owner team-management authorization and permission-bundle contracts."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_business_team_tests')
os.environ.setdefault('APP_ORIGIN','https://example.test')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import portal_business as business


def test_business_role_bundles_are_restrictive_and_role_specific():
    assert set(business.TEAM_PERMISSION_BUNDLES['technician']) == {
        'customer.read','tools.read','file.read','support.read','message.read'
    }
    assert set(business.TEAM_PERMISSION_BUNDLES['financial_advisor']) == {
        'customer.read','finance.read','customer.documents.read','message.read'
    }
    assert 'finance.read' not in business.TEAM_PERMISSION_BUNDLES['technician']
    assert 'file.write' not in business.TEAM_PERMISSION_BUNDLES['technician']
    assert 'finance.write' not in business.TEAM_PERMISSION_BUNDLES['financial_advisor']
    assert 'customer.write' not in business.TEAM_PERMISSION_BUNDLES['employee']


def test_only_verified_business_application_owner_can_manage_team(monkeypatch):
    row={'id':'company-1','business_name':'Workshop Ltd','customer_type':'business',
         'business_approval_state':'approved','business_application':{'user_id':'owner-1'},
         'status':'active','portal_enabled':True,'onboarding_state':'ready'}

    class Customers:
        async def find_one(self,query,projection):
            return row if query.get('business_application.user_id')==row['business_application']['user_id'] else None

    async def no_op(*_args,**_kwargs):
        return None

    monkeypatch.setattr(business,'db',SimpleNamespace(customers=Customers()))
    monkeypatch.setattr(business,'member',lambda _user:None)
    monkeypatch.setattr(business,'customer_record',no_op)

    owner={'id':'owner-1','roles':['customer'],'customer_ids':['company-1']}
    result=asyncio.run(business.require_business_owner('company-1',owner))
    assert result['id']=='company-1'

    with pytest.raises(HTTPException) as wrong_customer:
        asyncio.run(business.require_business_owner('other-company',owner))
    assert wrong_customer.value.status_code==403

    with pytest.raises(HTTPException) as wrong_owner:
        asyncio.run(business.require_business_owner('company-1',{'id':'other-user','roles':['customer'],'customer_ids':['company-1']}))
    assert wrong_owner.value.status_code==403


def test_team_member_response_does_not_expose_invitation_tokens_or_private_contact_data():
    row={'id':'member-1','name':'Technician','email':'tech@example.test','position':'Technician',
         'language':'en','business_role':'technician','portal_user_id':'user-2','portal_enabled':True,
         'portal_permissions':business.TEAM_PERMISSION_BUNDLES['technician'],
         'record_version':2,'token_hash':'secret','private_notes':'internal'}
    result=business.business_team_view(row)
    assert result['id']=='member-1'
    assert result['portal_permissions']==business.TEAM_PERMISSION_BUNDLES['technician']
    assert 'token_hash' not in result and 'private_notes' not in result
