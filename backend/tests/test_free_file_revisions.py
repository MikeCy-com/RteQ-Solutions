"""Post-delivery file problems reopen the original QA-approved order for free."""
import asyncio
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
import file_workflow as wf
from finance_files import visible_file_assets,customer_approved_delivery_ids
from file_revision_policy import customer_revision_request_is_open


def delivered_order():
    return {'id':'order-1','customer_id':'customer-1','status':'fulfilled',
        'closed_at':'2026-11-24T14:00:00+00:00','record_version':4,
        'assigned_user_id':'technician-1',
        'items':[{'id':'item-1','state':'fulfilled','service_id':'svc-1',
                  'token_price':125,'captured_tokens':125,'refunded_tokens':0,
                  'delivery_asset_id':'asset-approved','revision_count':0,
                  'customer_revision_requests':[]}]}


def approved_asset():
    return {'id':'asset-approved','order_id':'order-1',
        'customer_id':'customer-1','item_id':'item-1','version_no':1,
        'role':'output','status':'clean','category':'return_file',
        'is_deleted':False}


def configure_fake_services(monkeypatch,order):
    async def order_detail(*args):return order
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(wf,'order_detail',order_detail)
    monkeypatch.setattr(wf,'customer_record',allow)
    monkeypatch.setattr(wf,'audit',allow)
    monkeypatch.setattr(wf,'event',allow)
    monkeypatch.setattr(wf,'create_file_order_status_notice',allow)
    class Assets:
        async def find_one(self,*args,**kwargs):return approved_asset()
    class Refunds:
        async def find_one(self,*args,**kwargs):return None
    class Orders:
        query=None
        changes=None
        async def update_one(self,query,changes):
            self.query=query
            self.changes=changes
            return SimpleNamespace(modified_count=1)
    orders=Orders()
    monkeypatch.setattr(wf,'db',SimpleNamespace(
        file_orders=orders,file_assets=Assets(),refund_requests=Refunds()))
    return orders


def test_customer_reopens_delivered_file_without_another_token_charge(monkeypatch):
    order=delivered_order()
    saved=configure_fake_services(monkeypatch,order)
    user={'id':'customer-user','roles':['customer']}
    result=asyncio.run(wf.request_customer_revision('order-1','item-1',
        wf.CustomerRevisionRequest(
            reason='The delivered ECU file has a reproducible drivability issue.',
            issue_type='performance'),user))
    assert result['status']=='approved'
    assert result['order_status']=='revision_requested'
    assert result['additional_charge_tokens']==0
    assert result['included'] is True
    assert saved.changes['$unset']=={'closed_at':''}
    updated=saved.changes['$set']['items'][0]
    assert updated['state']=='revision_requested'
    assert updated['review_asset_id'] is None
    assert updated['revision_count']==1
    assert updated['delivery_asset_id']=='asset-approved'
    claim=updated['customer_revision_requests'][-1]
    assert claim['status']=='approved'
    assert claim['kind']=='delivered_file_problem'
    assert claim['issue_type']=='performance'
    assert claim['billing_status']=='included'
    assert claim['additional_charge_tokens']==0
    assert customer_revision_request_is_open(updated)
    capture=wf.quality_approval_capture_plan(updated,125)
    assert capture=={
        'additional_charge_tokens':0,'captured_tokens':125,'refunded_tokens':0}
    assert 'wallet' not in str(saved.changes).lower()
    assert 'quote' not in str(saved.changes).lower()


def test_previous_approved_output_is_still_accessible_after_reopening():
    order=delivered_order()
    order['items'][0]['state']='revision_requested'
    assets=[approved_asset(),
            {**approved_asset(),'id':'asset-unreviewed','version_no':2}]
    view=visible_file_assets(assets,order,{'id':'customer-user',
        'roles':['customer'],'permissions':['file.read']})
    assert [row['id'] for row in view]==['asset-approved']


def test_duplicate_free_revision_is_blocked(monkeypatch):
    order=delivered_order()
    order['items'][0]['customer_revision_requests']=[{
        'id':'req-1','status':'approved','kind':'delivered_file_problem',
        'included':True,'billing_status':'included'}]
    configure_fake_services(monkeypatch,order)
    user={'id':'customer-user','roles':['customer']}
    with pytest.raises(HTTPException) as err:
        asyncio.run(wf.request_customer_revision('order-1','item-1',
            wf.CustomerRevisionRequest(reason='The same fault is still present.'),user))
    assert err.value.status_code==409


def test_order_only_closes_after_every_service_passes_quality_control():
    assert wf.order_status_after_items([{'state':'fulfilled'}])=='fulfilled'
    assert wf.order_status_after_items([
        {'state':'fulfilled'},{'state':'quality_review'}])=='quality_review'
    assert wf.order_status_after_items([
        {'state':'fulfilled'},{'state':'revision_requested'}])=='revision_requested'


def test_problem_category_rejects_unsupported_values():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        wf.CustomerRevisionRequest(reason='The problem persists in the file.',
                                    issue_type='charge_extra_tokens')


def test_historical_revision_versions_include_only_previous_qa_approved_outputs():
    order=delivered_order()
    order['items'][0].update(state='fulfilled',delivery_asset_id='asset-v3',
        customer_revision_requests=[
            {'id':'req-1','status':'completed','output_asset_id':'asset-approved',
             'completed_asset_id':'asset-v2','billing_status':'included'},
            {'id':'req-2','status':'completed','output_asset_id':'asset-v2',
             'completed_asset_id':'asset-v3','billing_status':'included'},
        ])
    approved=customer_approved_delivery_ids(order)
    assert approved=={'asset-approved','asset-v2','asset-v3'}
    clean_versions=[
        approved_asset(),
        {**approved_asset(),'id':'asset-v2','version_no':2},
        {**approved_asset(),'id':'asset-v3','version_no':3},
        {**approved_asset(),'id':'asset-unreviewed','version_no':4}
    ]
    visible=visible_file_assets(clean_versions,order,{
        'roles':['customer'],'permissions':['file.read']})
    assert {asset['id'] for asset in visible}==approved


def test_customer_approved_delivery_ids_ignore_random_unreviewed_review_files():
    order=delivered_order()
    order['items'][0].update(review_asset_id='asset-unreviewed',
        quality_review={'asset_id':'asset-unreviewed'})
    assert customer_approved_delivery_ids(order)=={'asset-approved'}


def test_free_aftercare_requires_meaningful_description():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        wf.CustomerRevisionRequest(reason='bad')
    assert wf.CustomerRevisionRequest(
        reason='The delivered file causes a repeatable engine fault.'
    ).issue_type=='other'
