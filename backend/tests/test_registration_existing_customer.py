"""Registration cannot duplicate an existing imported customer or linked CRM contact."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_registration_guard_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
os.environ.setdefault('OWNER_EMAIL','admin@example.com')

import pytest
from fastapi import HTTPException,Request,Response
import auth


class Finding:
    def __init__(self,kind):
        self.kind=kind
    async def find_one(self,query,projection=None):
        if self.kind=='linked_lead' and query.get('email_key')=='member@example.com':
            return {'id':'linked-crm-contact'}
        if self.kind=='vat' and query.get('vat_number')=='CY12345678':
            return {'id':'original-business'}
        if self.kind=='imported_email' and query.get('email')=='member@example.com':
            return {'id':'original-customer'}
        return None


def make_request():
    return Request({'type':'http','client':('127.0.0.1',12345),'headers':[]})


def protect(monkeypatch,source):
    async def no_limit(*args,**kwargs):return None
    monkeypatch.setattr(auth,'rate_limit',no_limit)
    monkeypatch.setattr(auth,'db',SimpleNamespace(
        users=Finding(''),
        customers=Finding('vat' if source=='vat' else 'imported_email' if source=='email' else ''),
        customer_contacts=Finding(''),
        crm_contacts=Finding('linked_lead' if source=='lead' else '')))


def test_linked_crm_lead_email_cannot_create_second_customer(monkeypatch):
    protect(monkeypatch,'lead')
    body=auth.Registration(name='Existing Member',email='member@example.com',
        password='a unique password for existing customer 2027')
    with pytest.raises(HTTPException) as err:
        asyncio.run(auth.register(body,make_request(),Response()))
    assert err.value.status_code==409
    assert err.value.detail['code']=='REGISTRATION_UNAVAILABLE'


def test_imported_customer_email_requires_invitation(monkeypatch):
    protect(monkeypatch,'email')
    body=auth.Registration(name='Existing Member',email='member@example.com',
        password='a unique password for existing customer 2027')
    with pytest.raises(HTTPException) as err:
        asyncio.run(auth.register(body,make_request(),Response()))
    assert err.value.detail['code']=='REGISTRATION_UNAVAILABLE'


def test_business_vat_duplicate_is_rejected_before_provider_check(monkeypatch):
    protect(monkeypatch,'vat')
    body=auth.Registration(name='Other Contact',email='other@example.com',
        account_type='business',business_name='Original Ltd',country_code='CY',
        vat_number='CY12345678',password='a unique business password for 2027')
    with pytest.raises(HTTPException) as err:
        asyncio.run(auth.register(body,make_request(),Response()))
    assert err.value.status_code==409
    assert err.value.detail['code']=='CUSTOMER_VAT_EXISTS'
