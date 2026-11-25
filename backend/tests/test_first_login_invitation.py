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
 assert users.changes['$unset']=={'first_login':'','email_verification':''}
 assert users.changes['$set']['email_verified'] is True
 assert users.changes['$set']['email_verification_status']=='verified'
 assert users.changes['$set']['email_verified_at']
 assert users.query['registration_review_state']=={
     '$nin':['pending','rejected','linked']}
 assert 'customer_ids' not in users.changes['$set']
 assert 'organization_id' not in users.changes['$set']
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


def test_unactivated_invitee_is_denied_on_browser_and_mobile_login(monkeypatch):
 class InvitedUsers:
  async def find_one(self,q,projection=None):
   return {'id':'pending-user','email':'new@example.test',
           'roles':['customer'],'status':'pending_activation',
           'account_setup_pending':True}
 monkeypatch.setattr(auth,'db',SimpleNamespace(users=InvitedUsers()))
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(auth,'rate_limit',noop)
 monkeypatch.setattr(auth,'audit',noop)
 monkeypatch.setattr(auth,'hasher',SimpleNamespace(
  verify=lambda value,password:False,hash=lambda value:'hashed'))
 from starlette.responses import Response
 login=auth.Credentials(email='new@example.test',password='ExamplePassword#1')
 with pytest.raises(HTTPException) as browser:
  asyncio.run(auth.login(login,request(),Response()))
 assert browser.value.status_code==401
 mobile=auth.MobileCredentials(email='new@example.test',password='ExamplePassword#1')
 with pytest.raises(HTTPException) as mobile_err:
  asyncio.run(auth.mobile_login(mobile,request(),Response()))
 assert mobile_err.value.status_code==401
