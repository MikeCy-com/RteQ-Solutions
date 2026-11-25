"""Token-bound first login is separate from password reset and requires approval."""
import asyncio,os
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from starlette.requests import Request
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_first_login_invitation_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import auth

def request():
 return Request({'type':'http','method':'POST','path':'/api/v1/auth/first-login/complete',
  'headers':[],'client':('127.0.0.1',3570),'scheme':'https','server':('localhost',443)})

class Users:
 def __init__(self,exists=True,modified=1):
  self.exists=exists;self.modified=modified;self.query=None;self.changes=None
 async def find_one(self,q,projection=None):
  self.query=q
  return {'id':'invited-user','email':'new@example.test'} if self.exists else None
 async def update_one(self,q,update):
  self.changes=update
  return SimpleNamespace(modified_count=self.modified)

def prepare(monkeypatch,exists=True,modified=1):
 users=Users(exists,modified)
 monkeypatch.setattr(auth,'db',SimpleNamespace(users=users))
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(auth,'rate_limit',noop)
 monkeypatch.setattr(auth,'audit',noop)
 monkeypatch.setattr(auth,'hasher',SimpleNamespace(hash=lambda value:'irreversible-hash'))
 return users

def payload():
 return auth.FirstLoginComplete(token='T'*40,new_password='VerifiedLongPassword#199',
                                confirm_password='VerifiedLongPassword#199')

def test_invite_activation_sets_own_password_only_for_pending_account(monkeypatch):
 users=prepare(monkeypatch)
 done=asyncio.run(auth.first_login_complete(payload(),request()))
 assert done=={'ok':True}
 assert users.query['status']=='pending_activation'
 assert users.query['account_setup_pending'] is True
 assert users.changes['$set']['status']=='active'
 assert users.changes['$set']['account_setup_pending'] is False
 assert users.changes['$set']['password_hash']=='irreversible-hash'
 assert users.changes['$unset']=={'first_login':''}
 assert users.changes['$inc']['security_version']==1
 assert 'new_password' not in str(users.changes)

def test_invalid_invitation_fails_without_account_creation(monkeypatch):
 users=prepare(monkeypatch,exists=False)
 with pytest.raises(HTTPException) as err:
  asyncio.run(auth.first_login_complete(payload(),request()))
 assert err.value.status_code==400
 assert users.changes is None

def test_replayed_invitation_fails_closed(monkeypatch):
 users=prepare(monkeypatch,modified=0)
 with pytest.raises(HTTPException) as err:
  asyncio.run(auth.first_login_complete(payload(),request()))
 assert err.value.status_code==400

def test_password_confirmation_is_required_before_writing_account(monkeypatch):
 users=prepare(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(auth.first_login_complete(auth.FirstLoginComplete(
   token='T'*40,new_password='VerifiedLongPassword#199',
   confirm_password='AnotherLongPassword#199'),request()))
 assert err.value.status_code==422
 assert users.changes is None
