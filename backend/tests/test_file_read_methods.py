"""Managed File Services read-method catalogue, permissions and order snapshot gates."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_read_methods_unit_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import core
import finance_files
from finance_files import FileReadMethod,FileOrder,resolve_file_order_read_method,validate_other_read_tool

def method(**overrides):
    return {'code':'pcmflash','name':{'en':'PCM Flash','el':'PCM Flash'},
            'status':'active','sort_order':10,**overrides}

def test_read_methods_require_stable_codes_and_two_localizations():
    item=FileReadMethod(**method())
    assert item.code=='pcmflash'
    assert item.name=={'en':'PCM Flash','el':'PCM Flash'}
    for bad in [method(code='Bad Code'),method(code='a'),
                method(name={'en':'Missing translation'}),
                method(name={'en':'','el':'Ελληνικά'}),
                method(status='deleted')]:
        with pytest.raises(ValidationError):
            FileReadMethod(**bad)

def test_customer_report_can_capture_technical_identifiers_without_changing_file_order_contract():
    order=FileOrder(service_ids=['svc-1'],vehicle='VW Golf',
        technical_intake={'vehicle':{
            'hardware_number':' 03G906021AB ','software_number':'0030',
            'ecu_type':'EDC17CP09','license_plate':'BD51 SMR',
            'read_method_id':'readmethod-1'}})
    report=order.technical_intake.vehicle
    assert report.hardware_number=='03G906021AB'
    assert report.software_number=='0030'
    assert report.ecu_type=='EDC17CP09'
    assert report.license_plate=='BD51 SMR'
    assert report.read_method_id=='readmethod-1'
    assert FileOrder(service_ids=['svc-1'],vehicle='VW Golf').technical_intake.vehicle.read_method_id==''

def test_selected_read_method_must_be_currently_active_and_snapshotted(monkeypatch):
    class Collection:
        async def find_one(self,query,projection):
            assert projection=={'_id':0,'id':1,'code':1,'name':1}
            if query=={'id':'active-1','status':'active'}:
                return {'id':'active-1','code':'flex','name':{'en':'FLEX','el':'FLEX'}}
            return None
    monkeypatch.setattr(finance_files,'db',SimpleNamespace(file_read_methods=Collection()))
    snapshot=asyncio.run(resolve_file_order_read_method('active-1'))
    assert snapshot['name']['en']=='FLEX'
    assert asyncio.run(resolve_file_order_read_method('')) is None
    with pytest.raises(HTTPException) as exc:
        asyncio.run(resolve_file_order_read_method('retired-1'))
    assert exc.value.status_code==422

def test_only_catalog_managers_can_view_inactive_methods(monkeypatch):
    class Cursor:
        def sort(self,keys):
            assert keys==[('sort_order',1),('code',1)]
            return self
        async def to_list(self,limit):
            assert limit==200
            return [method()]
    class Collection:
        def __init__(self):self.queries=[]
        def find(self,query,projection):
            self.queries.append(query)
            assert projection=={'_id':0}
            return Cursor()
    methods=Collection()
    monkeypatch.setattr(finance_files,'db',SimpleNamespace(file_read_methods=methods))
    monkeypatch.setattr(core,'permissions',lambda user:set(user.get('permissions',[])))
    asyncio.run(finance_files.list_file_read_methods({'permissions':[]}))
    asyncio.run(finance_files.list_file_read_methods({'permissions':['catalog.write']}))
    assert methods.queries==[{'status':'active'},{}]


def test_other_tool_requires_description_and_rejects_stale_freeform_data():
    with pytest.raises(HTTPException) as missing:
        validate_other_read_tool({'code':'other-tool'},'')
    assert missing.value.status_code==422
    assert missing.value.detail['code']=='READ_TOOL_NAME_REQUIRED'
    with pytest.raises(HTTPException) as unexpected:
        validate_other_read_tool({'code':'flex'},'Unknown tool')
    assert unexpected.value.status_code==422
    assert unexpected.value.detail['code']=='READ_TOOL_NAME_UNEXPECTED'
    assert validate_other_read_tool({'code':'other-tool'},'My programmer') is None
    assert validate_other_read_tool({'code':'alientech'},'') is None


def test_customer_order_projection_hides_internal_sla_targets():
    original={'id':'order-1','status':'working','items':[{
        'id':'item-1','service_id':'service-1','state':'working',
        'sla_due_at':'2026-11-24T20:00:00+00:00',
        'turnaround_target_hours':4,'token_price':120}],
        'status_history':[]}
    portal=finance_files.visible_file_order(original,{'roles':['customer'],'permissions':[]})
    item=portal['items'][0]
    assert 'sla_due_at' not in item
    assert 'turnaround_target_hours' not in item
    assert item['token_price']==120
    # Never mutate the underlying order when producing a customer view.
    assert 'sla_due_at' in original['items'][0]
    staff_view=finance_files.visible_file_order(original,{
        'roles':['tuning_manager'],'permissions':['tuning.orders.manage']})
    assert staff_view['items'][0]['sla_due_at']==original['items'][0]['sla_due_at']
