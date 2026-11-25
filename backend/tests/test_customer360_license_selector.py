"""Customer 360 licence tool choices are customer-scoped and disclose no remote secrets."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_customer360_license_selector_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import asyncio
from types import SimpleNamespace

import customer360 as c360


def configure(monkeypatch,allow_tools=False,allow_licenses=True):
    async def customer_record(user,cid,*args,**kwargs):
        assert cid=='customer-1'
        return {'id':cid}
    async def allowed(user,cid,perm):
        return (perm=='tools.read' and allow_tools) or (
            perm=='licenses.read' and allow_licenses)
    monkeypatch.setattr(c360,'customer_record',customer_record)
    monkeypatch.setattr(c360,'allowed',allowed)
    class Collection:
        query=None
        projection=None
        def find(self,query,projection):
            self.query=query
            self.projection=projection
            return self
        def sort(self,*args):return self
        def limit(self,n):assert n<=1000;return self
        async def to_list(self,n):
            return [{'id':'tool-1','name':'Autotuner','serial_number':'AT-01','status':'active'}]
    collection=Collection()
    class Products:
        def find(self,*args,**kwargs):
            raise AssertionError('Product catalogue must not be disclosed to licences-only operator')
    monkeypatch.setattr(c360,'db',SimpleNamespace(
        customer_tools=collection,products=Products()))
    return collection


def test_licences_only_operator_gets_minimal_scoped_purchased_tool_choices(monkeypatch):
    collection=configure(monkeypatch)
    result=asyncio.run(c360.options('customer-1',
        {'id':'operator','roles':['customer'],'permissions':['licenses.read']}))
    assert result['tools']==[{
        'id':'tool-1','name':'Autotuner','serial_number':'AT-01','status':'active'}]
    assert collection.query=={'customer_id':'customer-1'}
    assert collection.projection=={'_id':0,'id':1,'name':1,'serial_number':1,'status':1}
    assert result['products']==[]
    assert all('teamviewer' not in str(tool).lower() for tool in result['tools'])


def test_no_tools_or_licenses_access_returns_no_tool_selector(monkeypatch):
    collection=configure(monkeypatch,allow_licenses=False)
    result=asyncio.run(c360.options('customer-1',
        {'id':'restricted','roles':['customer'],'permissions':[]}))
    assert result['tools']==[]
    assert collection.query is None
