"""Mobile vehicle account discovery and customer vehicle write boundaries."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_mobile_vehicle_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import customer360_mobile
from customer360_records import preserve_staff_vehicle_notes


class Cursor:
    def __init__(self,rows):self.rows=rows;self.sort_spec=None;self.limit_value=None
    def sort(self,value):self.sort_spec=value;return self
    def limit(self,value):self.limit_value=value;return self
    async def to_list(self,length):return [dict(row) for row in self.rows[:length]]


class CustomerCollection:
    def __init__(self,rows):self.rows=rows;self.find_args=None;self.cursor=None;self.distinct_args=None
    def find(self,query,projection):
        self.find_args=(query,projection)
        fields={key for key,value in projection.items() if value==1}
        self.cursor=Cursor([{key:value for key,value in row.items() if key in fields} for row in self.rows])
        return self.cursor
    async def distinct(self,key,query):self.distinct_args=(key,query);return ['customer-2']


def test_mobile_vehicle_accounts_use_tools_scopes_and_mark_each_account_writable(monkeypatch):
    customers=CustomerCollection([
        {'id':'customer-1','business_name':'Read only','status':'active','email':'private@example.test'},
        {'id':'customer-2','business_name':'Workshop','status':'active','internal_notes':'private'},
    ])
    monkeypatch.setattr(customer360_mobile,'db',SimpleNamespace(customers=customers))
    seen=[]
    async def scope(_user,permission):
        seen.append(permission)
        return {'id':{'$in':['customer-1','customer-2']}} if permission=='tools.read' else {'id':{'$in':['customer-2']}}
    monkeypatch.setattr(customer360_mobile,'customer_scope',scope)
    user={'id':'portal-user','roles':['dealer'],'_session':{'client_type':'mobile'}}

    rows=asyncio.run(customer360_mobile.mobile_vehicle_accounts(user))

    common=[{'onboarding_state':{'$ne':'pending'}},{'portal_enabled':{'$ne':False}}]
    assert seen==['tools.read','tools.write']
    assert customers.find_args==({'$and':[{'id':{'$in':['customer-1','customer-2']}},*common]},
        {'_id':0,'id':1,'business_name':1,'name':1,'status':1})
    assert customers.cursor.sort_spec==[('business_name',1),('id',1)]
    assert customers.cursor.limit_value==1000
    assert customers.distinct_args==('id',{'$and':[{'id':{'$in':['customer-2']}},*common]})
    assert rows==[
        {'id':'customer-1','business_name':'Read only','status':'active','can_write':False},
        {'id':'customer-2','business_name':'Workshop','status':'active','can_write':True},
    ]


def test_mobile_vehicle_accounts_reject_web_sessions_before_scope_lookup(monkeypatch):
    async def unexpected_scope(*_args):raise AssertionError('web sessions must be rejected before scope lookup')
    monkeypatch.setattr(customer360_mobile,'customer_scope',unexpected_scope)
    with pytest.raises(HTTPException) as denied:
        asyncio.run(customer360_mobile.mobile_vehicle_accounts({'_session':{'client_type':'web'}}))
    assert denied.value.status_code==401


def test_customer_vehicle_writes_cannot_change_staff_only_notes():
    customer={'id':'customer','roles':['customer']}
    assert preserve_staff_vehicle_notes({'make':'BMW','internal_notes':'forged'},
        {'internal_notes':'staff-only'},customer)['internal_notes']=='staff-only'
    assert preserve_staff_vehicle_notes({'make':'BMW','internal_notes':'forged'},None,customer)['internal_notes']==''
    staff={'id':'staff','roles':['technician']}
    assert preserve_staff_vehicle_notes({'internal_notes':'updated by staff'},
        {'internal_notes':'old'},staff)['internal_notes']=='updated by staff'

