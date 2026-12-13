import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

import shop_policy
import shop_licenses
import shop_management
from shop_order_licences import activation_filter, order_progress


def order():
    return {'customer_id':'customer','payment_status':'paid','license_auto_review_required':True,
            'license_grants':[{'key':'internal','name':'Annual','kind':'updates','definition_id':'def',
                               'requires_tool':True,'eligible_product_ids':['tool'],'renewal_behavior':'extend'},
                              {'key':'scope','name':'Support','kind':'support','requires_tool':False}],
            'license_fulfilments':[{'grant_key':'scope','license_id':'secret','renew_license_id':'prior',
                                     'previous_coverage':{'activation_reference':'sensitive'},
                                     'fulfilled_at':'2026-02-01','ends_at':'2027-02-01'}]}


def test_order_view_limits_customer_and_dealer_receipts(monkeypatch):
    monkeypatch.setattr(shop_policy,'staff',lambda user:user=='staff')
    monkeypatch.setattr(shop_policy,'permissions',lambda user:set())
    for user in ['customer','dealer']:
        view=shop_policy.order_projection(order(),user)
        progress=view['licence_progress']
        assert progress['state']=='partial'
        assert [e['state'] for e in progress['entries']]==['pending','renewed']
        assert progress['entries'][1]['ends_at'].startswith('2027-02-01')
        assert not any(term in str(view) for term in ('internal','secret','sensitive','review_required','prior','grant_key'))
    assert 'licence_progress' not in shop_policy.order_projection(order(),'staff')
    monkeypatch.setattr(shop_policy,'permissions',lambda user:{'shop.licenses.view'})
    assert shop_policy.order_projection(order(),'staff')['licence_review_required']
    assert 'previous_coverage' not in shop_licenses._receipt_view(order()['license_fulfilments'][0])


def test_payment_and_refund_override_receipts():
    assert not order_progress({})
    data=order()
    data['license_fulfilments'].append({'grant_key':'internal','ends_at':'private'})
    assert order_progress(data)['state']=='complete'
    assert order_progress(data)['entries'][0]['ends_at'] is None
    for status,state in [('pending','payment'),('expired','unpaid'),('partially_refunded','refund'),('refunded','refund')]:
        progress=order_progress(dict(data,payment_status=status))
        assert progress['state']==state
        assert all(e['state']==state and 'ends_at' not in e for e in progress['entries'])
    adjusted=order_progress(dict(data,payment_status='refunded',license_refund_corrections=[
        {'grant_key':'scope','corrected_by':'secret','corrected_at':'2026-03-01'}]))
    assert adjusted['entries'][1]['state']=='corrected' and 'secret' not in str(adjusted)


def test_scoped_paid_activation_queue(monkeypatch):
    scope={'assigned_user_id':'operator'}
    monkeypatch.setattr(shop_management,'order_scope',AsyncMock(return_value=scope))
    monkeypatch.setattr(shop_management,'staff',lambda user:user['staff'])
    permission=AsyncMock()
    monkeypatch.setattr(shop_management,'action',permission)
    orders=MagicMock()
    orders.count_documents=AsyncMock(return_value=0)
    orders.find.return_value.sort.return_value.skip.return_value.limit.return_value.to_list=AsyncMock(return_value=[])
    monkeypatch.setattr(shop_management,'db',SimpleNamespace(checkout_orders=orders))
    async def run(staff):
        return await shop_management.orders(q='',customer_id='',dealer_org_id='',product_id='',assigned_user_id='',
            brand_id='',category_id='',page=1,page_size=25,user={'staff':staff},activation='review')
    with pytest.raises(HTTPException) as exc:
        asyncio.run(run(False))
    assert exc.value.status_code==403
    orders.count_documents.assert_not_called()
    asyncio.run(run(True))
    permission.assert_awaited_once_with({'staff':True},'shop.licenses.view')
    query=orders.count_documents.call_args.args[0]
    assert scope in query['$and'][0]['$and']
    assert query['$and'][1]==activation_filter('review')
    assert query['$and'][1]['license_auto_review_required']
    assert activation_filter('pending')['payment_status']=='paid'
    assert activation_filter('complete')['license_fulfilment_status']=='completed'


def test_scoped_choices_require_live_matching_device_and_explicit_renewal(monkeypatch):
    data=order()
    scope={'assigned_user_id':'operator'}
    user={'id':'operator'}
    orders=SimpleNamespace(find_one=AsyncMock(return_value=data))
    tools=MagicMock()
    tools.find_one=AsyncMock(return_value=None)
    tools.find.return_value.sort.return_value.limit.return_value.to_list=AsyncMock(return_value=[{'id':i} for i in range(51)])
    records=MagicMock()
    records.find_one=AsyncMock(return_value={'id':'current'})
    records.find.return_value.sort.return_value.limit.return_value.to_list=AsyncMock(return_value=[
        {'id':'current','ends_at':'2028-01-02T00:00:00Z','internal_notes':'secret'}])
    db=MagicMock()
    db.checkout_orders=orders
    db.customer_tools=tools
    db.__getitem__.return_value=records
    monkeypatch.setattr(shop_licenses,'db',db)
    authorize=AsyncMock()
    monkeypatch.setattr(shop_licenses,'authorize',authorize)
    monkeypatch.setattr(shop_licenses,'order_scope',AsyncMock(return_value=scope))
    def options(tool):
        return asyncio.run(shop_licenses.grant_options('order','internal',tool,'A.1',user))
    result=options(None)
    assert len(result['tools'])==50 and result['more']
    assert orders.find_one.call_args.args[0]=={'$and':[scope,{'id':'order'}]}
    authorize.assert_awaited_with(user,'customer','licenses.write')
    query=tools.find.call_args.args[0]
    assert query['customer_id']=='customer' and query['product_id']=={'$in':['tool']}
    assert not query['$or'][0]['name'].search('AB1')
    with pytest.raises(HTTPException) as exc:
        options('foreign')
    assert exc.value.status_code==404
    records.find.assert_not_called()
    tools.find_one.return_value={'id':'owned'}
    result=options('owned')
    assert result['requires_renewal'] and result['renewals'][0]['id']=='current'
    assert 'secret' not in str(result)
    match=records.find.call_args.args[0]
    assert match['customer_id']=='customer' and match['tool_id']=='owned' and match['license_definition_id']=='def'
    data['payment_status']='refunded'
    with pytest.raises(HTTPException) as exc:
        options('owned')
    assert exc.value.status_code==409
