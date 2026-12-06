"""Financial approvals cannot succeed if the corresponding wallet credit is missing."""
import asyncio
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_wallet_approval_gates')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import finance_files
import file_workflow


class Store:
    def __init__(self,row):
        self.row=row
        self.updates=0
    async def find_one(self,*args,**kwargs):return dict(self.row)
    async def update_one(self,*args,**kwargs):
        self.updates+=1
        return SimpleNamespace(matched_count=0,modified_count=0)
    async def insert_one(self,*args,**kwargs):
        raise AssertionError('No ledger entry should be inserted for an uncredited wallet.')


async def permitted(*args,**kwargs):return None
async def as_transaction(commit):return await commit(None)


def test_pending_funding_cannot_be_approved_without_wallet(monkeypatch):
    request={'id':'f-1','customer_id':'c-1','status':'pending','amount_tokens':25,'created_by':'original-customer'}
    funding=Store(request);wallet=Store({})
    monkeypatch.setattr(finance_files,'db',SimpleNamespace(funding_requests=funding,wallets=wallet,
        wallet_entries=Store({})))
    async def scoped_rows(*args,**kwargs):return [request]
    monkeypatch.setattr(finance_files,'scoped_rows',scoped_rows)
    monkeypatch.setattr(finance_files,'require',permitted)
    monkeypatch.setattr(finance_files,'transaction',as_transaction)
    actor={'id':'finance-reviewer','_session':{'mfa_verified':True}}
    with pytest.raises(HTTPException) as err:
        asyncio.run(finance_files.approve('f-1',finance_files.Approval(reference='BANK-TRACE-123'),actor))
    assert err.value.status_code==409
    assert err.value.detail['code']=='WALLET_MISSING'
    assert wallet.updates==1 and funding.updates==0


def test_pending_token_refund_cannot_be_approved_without_wallet(monkeypatch):
    refund={'id':'r-1','order_id':'order-1','item_id':'item-1','customer_id':'c-1',
        'amount_tokens':20,'status':'pending','created_by':'original-customer'}
    order={'id':'order-1','customer_id':'c-1','record_version':1,
        'items':[{'id':'item-1','state':'fulfilled','captured_tokens':25,'refunded_tokens':0}]}
    refund_store=Store(refund);order_store=Store(order);wallet=Store({})
    monkeypatch.setattr(file_workflow,'db',SimpleNamespace(refund_requests=refund_store,
        file_orders=order_store,wallets=wallet,wallet_entries=Store({})))
    async def scoped_rows(*args,**kwargs):return [refund]
    monkeypatch.setattr(file_workflow,'scoped_rows',scoped_rows)
    monkeypatch.setattr(file_workflow,'require',permitted)
    monkeypatch.setattr(file_workflow,'transaction',as_transaction)
    actor={'id':'finance-reviewer','_session':{'mfa_verified':True}}
    with pytest.raises(HTTPException) as err:
        asyncio.run(file_workflow.decide_refund('r-1',file_workflow.RefundDecision(action='approve',reason='Verified credit'),actor))
    assert err.value.status_code==409
    assert err.value.detail['code']=='WALLET_MISSING'
    assert wallet.updates==1 and refund_store.updates==0
