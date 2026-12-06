"""Customer wallet statements show refund status, never finance reviewer data."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_wallet_visibility_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import finance_files


class Cursor:
    def __init__(self,rows):
        self.rows=rows
        self.sort_calls=0
        self.limit_calls=0
    def sort(self,*args):
        self.sort_calls+=1
        return self
    def limit(self,*args):
        self.limit_calls+=1
        return self
    async def to_list(self,n):
        return [dict(x) for x in self.rows]


class Collection:
    def __init__(self,rows):
        self.rows=rows
        self.queries=[]
        self.projections=[]
    async def find_one(self,query,projection):
        self.queries.append(query)
        self.projections.append(projection)
        return dict(self.rows[0]) if self.rows else None
    def find(self,query,projection):
        self.queries.append(query)
        self.projections.append(projection)
        return Cursor(self.rows)


def test_wallet_customer_can_reconcile_refunds_without_private_notes(monkeypatch):
    wallets=Collection([{'customer_id':'account-a','available':30,'reserved':10}])
    entries=Collection([{'id':'entry-1','type':'refund','amount_tokens':15,'reference_id':'order-a','created_at':'2026-11-22',
        'created_by':'finance-1','reason':'Internal credit review'}])
    funding=Collection([{'id':'fund-1','amount_tokens':50,'method':'bank','reference':'bank-ref','status':'pending','created_at':'2026-11-22',
        'created_by':'other-user','receipt_reference':'private-bank-details'}])
    refunds=Collection([{'id':'refund-1','customer_id':'account-a','order_id':'order-a','item_id':'item-a','amount_tokens':15,
        'status':'approved','created_at':'2026-11-22','reviewed_by':'finance-1','decision_reason':'Private'}])
    async def customer_record(user,cid,permission):
        assert user['id']=='customer-a'
        assert cid=='account-a' and permission=='finance.read'
        return {'id':cid}

    db=SimpleNamespace(wallets=wallets,wallet_entries=entries,funding_requests=funding,refund_requests=refunds)
    monkeypatch.setattr(finance_files,'db',db)
    monkeypatch.setattr(finance_files,'customer_record',customer_record)
    monkeypatch.setattr(finance_files,'staff',lambda user:False)
    statement=asyncio.run(finance_files.wallet('account-a',{'id':'customer-a','roles':['customer']}))
    assert statement['available']==30 and statement['reserved']==10
    assert statement['refund_requests'][0]['order_id']=='order-a'
    assert 'created_by' not in statement['entries'][0]
    assert 'reason' not in statement['entries'][0]
    assert 'receipt_reference' not in statement['funding_requests'][0]
    assert refunds.queries==[{'customer_id':'account-a'}]
    assert 'reviewed_by' not in statement['refund_requests'][0]
    assert 'decision_reason' not in statement['refund_requests'][0]
    assert refunds.projections[0]=={'_id':0,'id':1,'order_id':1,'item_id':1,
        'amount_tokens':1,'status':1,'created_at':1,'reviewed_at':1}
