import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_dealer_access_admin_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import dealer_access_admin as dealer


class Collection:
    def __init__(self,rows=()):self.rows=[dict(row) for row in rows]
    def matches(self,row,query):
        for key,value in query.items():
            actual=row.get(key)
            if isinstance(value,dict):
                if '$in' in value and actual not in value['$in']:return False
                if '$nin' in value and actual in value['$nin']:return False
                if '$ne' in value and actual==value['$ne']:return False
            elif actual!=value:return False
        return True
    async def find_one(self,query,_projection=None):
        return next((dict(row) for row in self.rows if self.matches(row,query)),None)
    async def insert_one(self,row):self.rows.append(dict(row));return SimpleNamespace(inserted_id=row.get('id'))
    async def update_one(self,query,update):
        row=next((row for row in self.rows if self.matches(row,query)),None)
        if not row:return SimpleNamespace(modified_count=0,matched_count=0)
        row.update(update.get('$set',{}))
        for key,value in update.get('$inc',{}).items():row[key]=row.get(key,0)+value
        for key,value in update.get('$push',{}).items():row.setdefault(key,[]).append(value)
        for key in update.get('$unset',{}):row.pop(key,None)
        return SimpleNamespace(modified_count=1,matched_count=1)
    async def update_many(self,query,update):
        count=0
        for row in self.rows:
            if self.matches(row,query):
                row.update(update.get('$set',{}))
                for key,value in update.get('$inc',{}).items():row[key]=row.get(key,0)+value
                for key,value in update.get('$push',{}).items():row.setdefault(key,[]).append(value)
                count+=1
        return SimpleNamespace(modified_count=count,matched_count=count)


async def no_error(*_args,**_kwargs):return None


def test_grant_schema_excludes_remote_finance_and_token_spending():
    assert 'file.write' not in dealer.GRANTABLE_PERMISSIONS
    for permission in ('remote.read','remote.start','finance.read','file.write','tuning.wallet.manage'):
        with pytest.raises(ValidationError):dealer.GrantCreate(contract_id='c',customer_id='u',permission=permission,
            ends_at='2030-01-01T00:00:00Z',evidence_reference='auth-1',reason='Approved scope')


def test_contract_draft_requires_timezone_and_increasing_dates():
    with pytest.raises(ValidationError):dealer.ContractDraft(dealer_org_id='dealer-1',reference='C-1',
        starts_at='2030-01-01T00:00:00',ends_at='2031-01-01T00:00:00Z',reason='Agreement review')
    with pytest.raises(ValidationError):dealer.ContractDraft(dealer_org_id='dealer-1',reference='C-1',
        starts_at='2031-01-01T00:00:00Z',ends_at='2030-01-01T00:00:00Z',reason='Agreement review')


def test_contract_is_created_as_draft_and_needs_independent_signed_evidence(monkeypatch):
    contracts=Collection()
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contracts))
    monkeypatch.setattr(dealer,'require',no_error)
    monkeypatch.setattr(dealer,'active_dealer',_active_dealer)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)
    body=dealer.ContractDraft(dealer_org_id='dealer-1',reference='Signed agreement 2026',
        starts_at='2029-01-01T00:00:00Z',ends_at='2031-01-01T00:00:00Z',reason='Record signed contract')
    result=asyncio.run(dealer.create_contract(body,{'id':'creator','name':'Creator'}))
    assert result['status']=='draft'
    assert contracts.rows[0]['status']=='draft'
    assert not contracts.rows[0]['evidence_reference']

    contract=contracts.rows[0]
    activate=dealer.ContractTransition(record_version=1,action='activate',reason='Verify signed agreement',evidence_reference='doc-2026-01')
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(dealer.transition_contract(contract['id'],activate,{'id':'creator','name':'Creator'}))
    assert rejected.value.status_code==403
    monkeypatch.setattr(dealer,'active_dealer',_active_dealer)
    asyncio.run(dealer.transition_contract(contract['id'],activate,{'id':'reviewer','name':'Reviewer'}))
    assert contract['status']=='active'
    assert contract['evidence_reference']=='doc-2026-01'


async def _active_dealer(*_args):return {'id':'dealer-1','name':'Dealer One'}


def test_grant_creation_is_explicit_and_contract_bounded(monkeypatch):
    end='2099-12-31T23:59:59+00:00'
    contracts=Collection([{'id':'contract-1','dealer_org_id':'dealer-1','status':'active',
        'starts_at':'2020-01-01T00:00:00+00:00','ends_at':end,'record_version':1}])
    grants=Collection()
    customers=Collection([{'id':'customer-1','status':'active'}])
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contracts,dealer_grants=grants,customers=customers))
    monkeypatch.setattr(dealer,'require',no_error)
    monkeypatch.setattr(dealer,'active_dealer',_active_dealer)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)
    body=dealer.GrantCreate(contract_id='contract-1',customer_id='customer-1',permission='support.read',
        ends_at='2099-06-01T00:00:00Z',evidence_reference='auth-2026-01',reason='Partner support access')
    result=asyncio.run(dealer.create_grant(body,{'id':'admin','name':'Admin'}))
    assert result['active'] is True
    assert grants.rows[0]['permissions']=='support.read'
    assert grants.rows[0]['ends_at']=='2099-06-01T00:00:00+00:00'
    assert contracts.rows[0]['record_version']==2

    overlong=body.model_copy(update={'ends_at':'2100-01-01T00:00:00+00:00'})
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(dealer.create_grant(overlong,{'id':'admin','name':'Admin'}))
    assert rejected.value.status_code==422


def test_customer_search_rejects_whitespace_only_query(monkeypatch):
    monkeypatch.setattr(dealer,'require',no_error)
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(dealer.find_customers('  ',{'id':'admin'}))
    assert rejected.value.status_code==422


def test_suspending_contract_revokes_each_active_customer_grant(monkeypatch):
    contract=Collection([{'id':'contract-1','dealer_org_id':'dealer-1','status':'active','created_by':'creator',
        'last_decision_by':'reviewer','starts_at':'2020-01-01T00:00:00+00:00','ends_at':'2099-01-01T00:00:00+00:00',
        'record_version':2,'history':[]}])
    grants=Collection([{'id':'grant-1','contract_id':'contract-1','active':True,'record_version':1}])
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contract,dealer_grants=grants))
    monkeypatch.setattr(dealer,'require',no_error)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)
    body=dealer.ContractTransition(record_version=2,action='suspend',reason='Dealer agreement paused')

    asyncio.run(dealer.transition_contract('contract-1',body,{'id':'reviewer-2','name':'Reviewer 2'}))

    assert contract.rows[0]['status']=='suspended'
    assert grants.rows[0]['active'] is False
    assert grants.rows[0]['record_version']==2
    assert grants.rows[0]['history'][-1]['action']=='contract_suspend'


def test_grant_reactivation_is_revision_locked_against_contract_closure(monkeypatch):
    end='2099-12-31T23:59:59+00:00'
    contract=Collection([{'id':'contract-1','dealer_org_id':'dealer-1','status':'active','starts_at':'2020-01-01T00:00:00+00:00',
        'ends_at':end,'record_version':4}])
    grants=Collection([{'id':'grant-1','dealer_org_id':'dealer-1','contract_id':'contract-1','customer_id':'customer-1',
        'permissions':'support.read','active':False,'ends_at':'2099-06-01T00:00:00+00:00','record_version':2,'history':[]}])
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contract,dealer_grants=grants))
    monkeypatch.setattr(dealer,'require',no_error)
    monkeypatch.setattr(dealer,'active_dealer',_active_dealer)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)

    result=asyncio.run(dealer.transition_grant('grant-1',dealer.GrantTransition(record_version=2,action='reactivate',reason='Renew customer authorization',evidence_reference='consent-2026-02'),
        {'id':'admin','name':'Admin'}))

    assert result['active'] is True
    assert contract.rows[0]['record_version']==5
    assert grants.rows[0]['record_version']==3


def test_grant_insert_is_revoked_if_contract_closes_during_save(monkeypatch):
    contracts=Collection([{'id':'contract-1','dealer_org_id':'dealer-1','status':'active','starts_at':'2020-01-01T00:00:00+00:00',
        'ends_at':'2099-12-31T23:59:59+00:00','record_version':1}])
    grants=Collection()
    customers=Collection([{'id':'customer-1','status':'active'}])
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contracts,dealer_grants=grants,customers=customers))
    monkeypatch.setattr(dealer,'require',no_error)
    async def close_during_save(_contract):contracts.rows[0]['status']='suspended'
    monkeypatch.setattr(dealer,'lock_effective_contract',close_during_save)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)
    body=dealer.GrantCreate(contract_id='contract-1',customer_id='customer-1',permission='support.read',
        ends_at='2099-06-01T00:00:00Z',evidence_reference='auth-2026-01',reason='Partner support access')

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(dealer.create_grant(body,{'id':'admin','name':'Admin'}))

    assert rejected.value.status_code==409
    assert grants.rows[0]['active'] is False
    assert grants.rows[0]['history'][-1]['action']=='contract_changed'


def test_expired_active_grant_can_be_renewed_with_new_evidence(monkeypatch):
    end='2099-12-31T23:59:59+00:00'
    contracts=Collection([{'id':'contract-1','dealer_org_id':'dealer-1','status':'active','starts_at':'2020-01-01T00:00:00+00:00',
        'ends_at':end,'record_version':3}])
    grants=Collection([{'id':'grant-1','dealer_org_id':'dealer-1','contract_id':'contract-1','customer_id':'customer-1',
        'permissions':'support.read','active':True,'ends_at':'2020-01-01T00:00:00+00:00','evidence_reference':'old-consent',
        'record_version':2,'history':[]}])
    customers=Collection([{'id':'customer-1','status':'active'}])
    monkeypatch.setattr(dealer,'db',SimpleNamespace(dealer_contracts=contracts,dealer_grants=grants,customers=customers))
    monkeypatch.setattr(dealer,'require',no_error)
    monkeypatch.setattr(dealer,'active_dealer',_active_dealer)
    async def audit(*_args,**_kwargs):return None
    monkeypatch.setattr(dealer,'audit',audit)
    body=dealer.GrantCreate(contract_id='contract-1',customer_id='customer-1',permission='support.read',
        ends_at='2099-06-01T00:00:00Z',evidence_reference='renewed-consent-2026',reason='Renew partner support access')

    result=asyncio.run(dealer.create_grant(body,{'id':'admin','name':'Admin'}))

    assert result['active'] is True
    assert grants.rows[0]['ends_at']=='2099-06-01T00:00:00+00:00'
    assert grants.rows[0]['evidence_reference']=='renewed-consent-2026'
    assert grants.rows[0]['history'][-1]['action']=='renewed'
