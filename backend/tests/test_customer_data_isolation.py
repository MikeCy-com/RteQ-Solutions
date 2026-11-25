"""Customer isolation regressions; no live database or object store."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_customer_isolation_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import core
import storage
import shop_policy

USER={'id':'member-1','roles':['customer'],'customer_ids':['allowed','revoked','blocked']}


def test_customer_scope_filters_lifecycle_and_contact_denials(monkeypatch):
    async def eligible(field,query):
        assert field=='id'
        assert query['portal_enabled']=={'$ne':False}
        assert query['onboarding_state']=={'$ne':'pending'}
        assert 'blocked' in query['status']['$nin']
        return ['allowed','revoked']
    async def denied(field,query):
        assert field=='customer_id'
        assert query['portal_user_id']=='member-1'
        assert query['$or']==[{'portal_enabled':{'$ne':True}},
                              {'portal_permissions':{'$ne':'finance.read'}}]
        return ['revoked']
    monkeypatch.setattr(core,'db',SimpleNamespace(
        customers=SimpleNamespace(distinct=eligible),
        customer_contacts=SimpleNamespace(distinct=denied)))
    assert asyncio.run(core.customer_scope(USER,'finance.read'))=={'id':{'$in':['allowed']}}


def test_extra_filters_cannot_replace_customer_scope(monkeypatch):
    async def scope(*args):return {'id':{'$in':['allowed']}}
    async def ids(*args):return ['allowed']
    class Rows:
        def find(self,query,projection):
            assert query=={'$and':[{'customer_id':{'$in':['allowed']}},{'customer_id':'foreign'}]}
            return self
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return []
    class DB:
        customers=SimpleNamespace(distinct=ids)
        def __getitem__(self,name):return Rows()
    monkeypatch.setattr(core,'customer_scope',scope)
    monkeypatch.setattr(core,'db',DB())
    assert asyncio.run(core.scoped_rows(USER,'invoices','finance.read',{'customer_id':'foreign'}))==[]


@pytest.mark.parametrize('permission,domain',[('shop.orders.view','finance.read'),('shop.returns.create','finance.write')])
def test_shop_rechecks_live_customer_scope(monkeypatch,permission,domain):
    async def action(*args):pass
    async def scope(user,actual):assert actual==domain;return {'id':{'$in':['allowed']}}
    async def ids(field,query):
        assert query['$and'][0]=={'id':{'$in':['allowed']}}
        assert query['$and'][1]['id']=={'$in':USER['customer_ids']}
        return ['allowed']
    monkeypatch.setattr(shop_policy,'action',action)
    monkeypatch.setattr(shop_policy,'customer_scope',scope)
    monkeypatch.setattr(shop_policy,'db',SimpleNamespace(customers=SimpleNamespace(distinct=ids)))
    assert asyncio.run(shop_policy.order_scope(USER,permission))=={'customer_id':{'$in':['allowed']},'dealer_org_id':None}


def test_shop_response_strips_internal_provider_and_item_fields():
    row={'id':'order','checkout_url':'private','provider_session_id':'private','internal_note':'staff',
         'items':[{'title':'Tool','price_minor':200,'price_rule_id':'private','price_source':'internal',
                   'pricing_trace':{'cost':10},'cost_minor':10}]}
    view=shop_policy.order_projection(row,USER)
    assert not {'checkout_url','provider_session_id','internal_note'} & view.keys()
    assert view['items']==[{'title':'Tool','price_minor':200}]


def test_read_only_file_access_cannot_upload(monkeypatch):
    monkeypatch.setattr(storage,'rate_limit',AsyncMock())
    monkeypatch.setattr(storage,'order_detail',AsyncMock(return_value={'id':'order','customer_id':'allowed','items':[],'status':'draft'}))
    async def denied(user,cid,permission):
        assert permission=='file.write'
        core.fail(404,'NOT_FOUND','Record not found.')
    monkeypatch.setattr(storage,'customer_record',denied)
    file=SimpleNamespace(read=AsyncMock())
    with pytest.raises(HTTPException) as err:
        asyncio.run(storage.upload('order',file,role='input',category=None,item_id=None,user=USER))
    assert err.value.status_code==404
    file.read.assert_not_awaited()


def test_foreign_file_metadata_does_not_reach_storage(monkeypatch):
    monkeypatch.setattr(storage,'db',SimpleNamespace(file_assets=SimpleNamespace(
        find_one=AsyncMock(return_value={'id':'asset','order_id':'order','customer_id':'foreign','status':'clean','role':'input'}))))
    monkeypatch.setattr(storage,'order_detail',AsyncMock(return_value={'id':'order','customer_id':'allowed'}))
    get=AsyncMock()
    monkeypatch.setattr(storage,'get_object',get)
    with pytest.raises(HTTPException) as err:
        asyncio.run(storage.download_file('asset',USER))
    assert err.value.status_code==404
    assert not get.called
