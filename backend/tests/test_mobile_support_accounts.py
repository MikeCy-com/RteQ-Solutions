"""Mobile support account discovery stays inside the support write scope."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_mobile_support_accounts_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import customer360_mobile


class Cursor:
    def __init__(self,rows):self.rows=rows;self.sort_spec=None;self.limit_value=None
    def sort(self,value):self.sort_spec=value;return self
    def limit(self,value):self.limit_value=value;return self
    async def to_list(self,length):return [dict(row) for row in self.rows[:length]]


class CustomerCollection:
    def __init__(self,rows):self.rows=rows;self.query=None;self.projection=None;self.cursor=None
    def find(self,query,projection):
        self.query=query;self.projection=projection
        fields={key for key,value in projection.items() if value==1}
        self.cursor=Cursor([{key:value for key,value in row.items() if key in fields} for row in self.rows])
        return self.cursor


def test_mobile_support_accounts_use_support_write_scope_and_hide_private_fields(monkeypatch):
    customers=CustomerCollection([{
        'id':'customer-1','business_name':'Authorized Workshop','status':'active',
        'support_enabled':True,'email':'private@example.test','internal_notes':'private',
    }])
    monkeypatch.setattr(customer360_mobile,'db',SimpleNamespace(customers=customers))
    permissions=[]

    async def scope(_user,permission):
        permissions.append(permission)
        return {'id':{'$in':['customer-1']}}

    monkeypatch.setattr(customer360_mobile,'customer_scope',scope)
    user={'id':'portal-user','roles':['customer'],'_session':{'client_type':'mobile'}}
    rows=asyncio.run(customer360_mobile.mobile_support_accounts(user))

    assert permissions==['support.write']
    assert customers.query['$and']==[
        {'id':{'$in':['customer-1']}},{'status':'active'},
        {'onboarding_state':{'$ne':'pending'}},{'portal_enabled':{'$ne':False}},
        {'support_enabled':{'$ne':False}},
    ]
    assert customers.projection=={'_id':0,'id':1,'business_name':1,'name':1,'status':1}
    assert customers.cursor.sort_spec==[('business_name',1),('id',1)]
    assert customers.cursor.limit_value==1000
    assert rows==[{'id':'customer-1','business_name':'Authorized Workshop','status':'active'}]


def test_mobile_support_accounts_reject_web_sessions_before_scope_lookup(monkeypatch):
    async def unexpected_scope(*_args):raise AssertionError('web sessions must be rejected before scope lookup')
    monkeypatch.setattr(customer360_mobile,'customer_scope',unexpected_scope)
    with pytest.raises(HTTPException) as denied:
        asyncio.run(customer360_mobile.mobile_support_accounts({'_session':{'client_type':'web'}}))
    assert denied.value.status_code==401

