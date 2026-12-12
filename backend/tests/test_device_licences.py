import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
import shop_catalog
from customer360_records import public_licence_events
from device_coverage import add_device_coverage, support_state, technical_query


def test_device_support_matches_ticket_coverage_and_prefers_latest_active():
    rows=[{'id':i} for i in ('a','b','c','d')]+[{'id':'e','status':'transferred'}]
    class Entitlements:
        async def find(self,query,fields):
            assert query==technical_query('account',{'$in':['a','b','c','d']})
            assert query['issuer']=={'$ne':'manufacturer'}
            assert query['migrated_to']=={'$exists':False}
            assert query['$or']==[{'categories':{'$exists':False}},{'categories':'technical'}]
            for tool,status,start,end in [
                ('a','active','2025','2029'),('a','expired','2020','2024'),
                ('a','active','2025','2027'),('b','active','2028','2029'),
                ('b','suspended','2025','2027'),('c','active','2020','2026'),
                ('d','cancelled','2025','2028'),(None,'active','2025','2030')
            ]:
                yield {'tool_id':tool,'status':status,'starts_at':start,'ends_at':end}
    asyncio.run(add_device_coverage(SimpleNamespace(entitlements=Entitlements()),'account',rows,'2026'))
    assert [r['support_license_status'] for r in rows]==['active','scheduled','expired','missing','unavailable']
    assert rows[0]['support_until']=='2029'
    assert support_state({'status':'active','ends_at':'2030'},'2026')=='missing'


def test_licence_timeline_omits_staff_fields_and_free_text():
    history=[dict(action='renew',actor_id='staff',reason='private',actor_name='staff',
                  at='2026-10-12',new_expiration='2027-10-12',old_expiration='sensitive'),
             dict(action='internal',at='2026-10-12'),dict(action='cancel',at='invalid')]
    assert public_licence_events({'history':history})==[
        {'action':'renew','at':'2026-10-12T00:00:00','new_expiration':'2027-10-12T00:00:00'}]


def test_publication_rechecks_tools_and_all_required_definitions(monkeypatch):
    class Products:
        async def count_documents(self,q):
            assert q['status']=={'$nin':['archived','discontinued']}
            assert q['id']['$ne']=='licence'
            return int('tool' in q['id']['$in'])
    monkeypatch.setattr(shop_catalog,'db',SimpleNamespace(products=Products()))
    product={'id':'licence','product_type':'update_license'}
    definition={'requires_tool':True,'eligible_product_ids':['tool','gone']}
    for ids,defs in [([], [definition]),(['gone'], [definition]),
                     (['tool'], [definition,dict(definition,eligible_product_ids=['other'])])]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(shop_catalog.validate_licence_targets(dict(product,eligible_tool_ids=ids),defs))
        assert exc.value.status_code==422
    asyncio.run(shop_catalog.validate_licence_targets(dict(product,eligible_tool_ids=['tool']),[definition]))
    asyncio.run(shop_catalog.validate_licence_targets({'product_type':'support_license','support_scope':'customer'},[]))


def test_catalogue_continuation_returns_lightweight_tools_in_stable_order(monkeypatch):
    class Products:
        def find(self,query,fields):
            assert query['status']=={'$nin':['archived','discontinued']}
            assert query['id']=={'$gt':'cursor'}
            assert 'physical' in query['product_type']['$in']
            assert 'variants' not in fields and 'sku' in fields
            return self
        def sort(self,key,direction):
            assert (key,direction)==('id',1)
            return self
        def limit(self,size):
            assert size==500
            return self
        async def to_list(self,size):
            return [{'id':'next'}]
    monkeypatch.setattr(shop_catalog,'db',SimpleNamespace(products=Products()))
    monkeypatch.setattr(shop_catalog,'permissions',lambda user:{'shop.products.view'})
    assert asyncio.run(shop_catalog.selectors({},after='cursor'))==[{'id':'next'}]
