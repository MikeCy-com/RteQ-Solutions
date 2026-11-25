"""Pending registration intake: public acknowledgement, no session or CRM lookup."""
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
from pymongo.errors import DuplicateKeyError
import auth
import registration_review as review


class Session:
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
    async def with_transaction(self,callback):return await callback(self)


class Requests:
    def __init__(self,duplicate=False):
        self.duplicate=duplicate
        self.rows=[]
    async def insert_one(self,row,session=None):
        assert session
        if self.duplicate:raise DuplicateKeyError('duplicate')
        self.rows.append(row)
    async def find_one(self,query,projection):
        return {'id':'existing-pending'} if self.duplicate else None


def setup(monkeypatch,duplicate=False):
    requests=Requests(duplicate)
    notices=[]
    async def no_limit(*args,**kwargs):pass
    async def start_session():return Session()
    async def notify(kind,entity_id,session):
        assert session
        notices.append((kind,entity_id))
    monkeypatch.setattr(review,'rate_limit',no_limit)
    # Deliberately no users, customers, wallets, or sessions collections.
    monkeypatch.setattr(review,'db',SimpleNamespace(customer_registration_requests=requests))
    monkeypatch.setattr(review,'client',SimpleNamespace(start_session=start_session))
    monkeypatch.setattr(review,'event',notify)
    return requests,notices


def submit(body):
    response=Response()
    result=asyncio.run(auth.register(body,Request({'type':'http','client':('127.0.0.1',12345),'headers':[]}),response))
    assert 'set-cookie' not in response.headers
    assert result=={'ok':True,'registration_pending':True}
    return result


@pytest.mark.parametrize('email',['member@example.com','admin@example.com','new@example.com'])
def test_public_intake_never_queries_crm_or_creates_login(monkeypatch,email):
    requests,notices=setup(monkeypatch)
    submit(auth.Registration(name='Customer',email=email,password='legacy-password-not-stored'))
    row=requests.rows[0]
    assert row['status']=='pending'
    assert row['email']==email
    assert 'password' not in row and 'password_hash' not in row
    assert notices==[('registration.requested',row['id'])]


def test_duplicate_submission_is_same_ack_without_new_notification(monkeypatch):
    requests,notices=setup(monkeypatch,duplicate=True)
    submit(auth.Registration(name='Customer',email='member@example.com'))
    assert not requests.rows and not notices


def test_business_request_stores_normalized_vat_without_vies_network_lookup(monkeypatch):
    requests,_=setup(monkeypatch)
    submit(auth.Registration(name='Business Owner',email='business@example.com',
        account_type='business',business_name='Company',country_code='CY',vat_number='CY12345678X'))
    assert requests.rows[0]['vat_number']=='CY12345678X'


@pytest.mark.parametrize('role',['customer','dealer','technician','finance'])
def test_review_rejects_non_admin_even_with_explicit_grants(role):
    with pytest.raises(HTTPException) as err:
        asyncio.run(review.require_review({'id':'u1','roles':[role],
            'grants':['customer.read','customer.write','customer.settings.write']}))
    assert err.value.status_code==403
