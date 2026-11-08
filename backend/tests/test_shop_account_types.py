"""Contract checks for the personal/business sign-up and Shop favourites slice."""
import asyncio
import os
from types import SimpleNamespace

from cryptography.fernet import Fernet
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://localhost:27017')
os.environ.setdefault('DB_NAME','rteq_shop_accounts_tests')
os.environ.setdefault('APP_ORIGIN','https://example.test')
os.environ.setdefault('ENCRYPTION_KEY',Fernet.generate_key().decode())

from auth import Registration, safe_user
import auth
import shop_favorites


def test_registration_defaults_to_personal_without_business_fields():
    body=Registration(name='Shop Customer',email='shop@example.test',password='Password!Test2026')
    assert body.account_type=='individual'
    assert body.business_name==''
    assert body.vat_number==''


def test_business_registration_payload_requires_explicit_type():
    body=Registration(name='Workshop Owner',email='shop@example.test',password='Password!Test2026',
                      account_type='business',business_name='Garage Limited',
                      country_code='CY',vat_number='CY12345678X')
    assert body.account_type=='business'
    assert body.country_code=='CY'


def test_safe_user_exposes_approval_without_private_vat_details():
    view=safe_user({'id':'u1','name':'Owner','email':'owner@example.test',
                    'roles':['customer'],'account_type':'business',
                    'business_approval_state':'pending','customer_ids':['c1'],
                    'vat_number':'CY12345678X'})
    assert view['business_approval_state']=='pending'
    assert view['account_type']=='business'
    assert 'vat_number' not in view


def test_public_vies_preview_never_mints_valid_evidence_without_provider(monkeypatch):
    async def limit(*_args,**_kwargs):return None
    monkeypatch.setattr(auth,'rate_limit',limit)
    monkeypatch.delenv('VIES_API_URL',raising=False)
    result=asyncio.run(auth.registration_vies_check(
        auth.RegistrationVatCheck(country_code='CY',vat_number='CY12345678X'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert result['state']=='unavailable'
    assert result['vat_number']=='CY12345678X'


def test_favourites_are_owner_scoped_and_publication_checked(monkeypatch):
    class FakeProducts:
        async def find_one(self,q,fields):
            return {'id':q['id']} if q['id']=='p1' and q['status']=='published' else None
        def find(self,q,fields):
            return SimpleNamespace(to_list=lambda count: async_list(
                [{'id':'p1'}] if 'p1' in q['id']['$in'] else []))
    class FakeUsers:
        async def update_one(self,q,u):
            assert q=={'id':'u1'}
            return SimpleNamespace(modified_count=1)
    async def async_list(rows):return rows
    monkeypatch.setattr(shop_favorites,'db',SimpleNamespace(products=FakeProducts(),users=FakeUsers()))
    user={'id':'u1','roles':['customer'],'favorite_product_ids':[]}
    saved=asyncio.run(shop_favorites.favorite_add('p1',user))
    assert saved=={'ids':['p1']}
    user['favorite_product_ids']=['p1']
    removed=asyncio.run(shop_favorites.favorite_remove('p1',user))
    assert removed=={'ids':[]}
    try:
        asyncio.run(shop_favorites.favorite_add('unpublished',user))
        raise AssertionError('Expected unpublished item to be rejected')
    except HTTPException as exc:
        assert exc.status_code==404
