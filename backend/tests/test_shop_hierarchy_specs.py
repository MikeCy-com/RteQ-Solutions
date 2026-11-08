"""Pure service-contract tests for category navigation and specification catalogue."""
import asyncio,os
from types import SimpleNamespace
from cryptography.fernet import Fernet
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://localhost:27017')
os.environ.setdefault('DB_NAME','rteq_shop_structure_tests')
os.environ.setdefault('APP_ORIGIN','https://example.com')
os.environ.setdefault('ENCRYPTION_KEY',Fernet.generate_key().decode())

import shop_category_tree
import shop_specifications
import shop_media


def test_category_hierarchy_filters_archived_and_orphaned_descendants():
    rows=[
        {'id':'main','title':{'en':'Diagnostics'},'status':'active','parent_id':None,'order':0},
        {'id':'sub','title':{'en':'Integrated tools'},'status':'active','parent_id':'main','order':0},
        {'id':'leaf','title':{'en':'ADAS'},'status':'active','parent_id':'sub','order':0},
        {'id':'archived','title':{'en':'Old'},'status':'archived','parent_id':'main','order':0},
        {'id':'orphan','title':{'en':'Hidden'},'status':'active','parent_id':'archived','order':0},
    ]
    visible=shop_category_tree._visible_category_rows(rows)
    assert {row['id'] for row in visible}=={'main','sub','leaf'}
    tree=shop_category_tree.nested_categories(visible)
    assert tree[0]['id']=='main'
    assert tree[0]['children'][0]['id']=='sub'
    assert tree[0]['children'][0]['children'][0]['id']=='leaf'


def test_category_cycle_does_not_leak_into_public_tree():
    rows=[
        {'id':'a','status':'active','parent_id':'b'},
        {'id':'b','status':'active','parent_id':'a'},
    ]
    assert shop_category_tree._visible_category_rows(rows)==[]


def test_descendant_filter_contains_multiple_levels(monkeypatch):
    rows=[
        {'id':'root','parent_id':None},
        {'id':'sub','parent_id':'root'},
        {'id':'leaf','parent_id':'sub'},
        {'id':'other','parent_id':None},
    ]
    async def active():return rows
    monkeypatch.setattr(shop_category_tree,'active_categories',active)
    assert asyncio.run(shop_category_tree.descendants_of('root'))==['root','sub','leaf']
    assert asyncio.run(shop_category_tree.descendants_of('unknown'))==[]


def test_saved_specs_require_bilingual_names_and_values():
    good={'en':'Battery voltage','el':'Τάση μπαταρίας'}
    assert shop_specifications.translations(good)==good
    try:
        shop_specifications.translations({'en':'Battery voltage'})
    except HTTPException as exc:
        assert exc.status_code==422
    else:
        raise AssertionError('Missing Greek translation should fail')


def test_shop_media_requires_staff_even_if_customer_has_granted_capability():
    user={'id':'customer-1','roles':['customer'],'grants':['shop.products.edit']}
    try:
        asyncio.run(shop_media.media_permission(user,True))
    except HTTPException as exc:
        assert exc.status_code==403
    else:
        raise AssertionError('Portal customer must not upload Shop media')


def test_category_landing_detail_includes_ancestors_and_visible_children():
    rows=[
        {'id':'main','slug':'diagnostics','title':{'en':'Diagnostics'},'parent_id':None,'order':0},
        {'id':'sub','slug':'integrated','title':{'en':'Integrated'},'parent_id':'main','order':0},
        {'id':'leaf','slug':'adas','title':{'en':'ADAS'},'parent_id':'sub','order':0},
    ]
    detail=shop_category_tree.category_by_slug(rows,'integrated')
    assert detail['category']['id']=='sub'
    assert [item['id'] for item in detail['ancestors']]==['main']
    assert [item['id'] for item in detail['children']]==['leaf']
    assert shop_category_tree.category_by_slug(rows,'missing') is None


def test_reordering_siblings_rejects_stale_incomplete_and_duplicate_requests():
    siblings=[{'id':'a','revision':2},{'id':'b','revision':3},{'id':'c','revision':1}]
    good=[{'id':'c','revision':1},{'id':'b','revision':3},{'id':'a','revision':2}]
    assert shop_category_tree.validate_category_reorder(siblings,good)
    assert not shop_category_tree.validate_category_reorder(siblings,good[:2])
    assert not shop_category_tree.validate_category_reorder(siblings,[*good[:2],good[0]])
    assert not shop_category_tree.validate_category_reorder(siblings,[good[0],{'id':'b','revision':4},good[2]])
