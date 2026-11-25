"""New website accounts must be reviewed; decisions cannot merge financial data."""
import asyncio,os
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_registration_review_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import registration_review as reg


def signup_customer():
 return {'id':'new-customer','source':'website','business_name':'New Garage',
   'customer_type':'individual','email':'new@example.test','registration_review_state':'pending',
   'business_approval_state':'not_required','record_version':1,'status':'active',
   'created_at':'2026-11-25T09:00:00+00:00'}

class CustomerCollection:
 def __init__(self,row):self.row=row;self.updates=[]
 async def find_one(self,query,projection=None,**kwargs):
  if query.get('id')=='new-customer':return self.row.copy()
  return None
 async def update_one(self,query,changes,**kwargs):
  self.updates.append((query,changes))
  if query['registration_review_state']=='pending':
   assert query['record_version']==1
  else:
   assert query['registration_review_state'] in ('approved','rejected')
   assert query['record_version']==2
  return SimpleNamespace(modified_count=1)

class UserCollection:
 def __init__(self,verified=True):self.verified=verified;self.updates=[]
 def find(self,query,projection):
  self.last_query=query
  return self
 def limit(self,n):return self
 async def to_list(self,n):return [{
  'id':'signup-user','email_verified':self.verified,
  'customer_ids':['new-customer'],'registration_review_state':'pending',
  'account_type':'individual'
 }]
 async def update_one(self,query,update,**kwargs):
  self.updates.append((query,update))
  return SimpleNamespace(modified_count=1)

def configure(monkeypatch,verified=True):
 customers=CustomerCollection(signup_customer())
 users=UserCollection(verified)
 log=[];alerts=[]
 async def no_op(*args,**kwargs):log.append((args,kwargs))
 async def send(*args,**kwargs):alerts.append((args,kwargs))
 monkeypatch.setattr(reg,'db',SimpleNamespace(customers=customers,users=users))
 monkeypatch.setattr(reg,'require',no_op)
 monkeypatch.setattr(reg,'audit',no_op)
 monkeypatch.setattr(reg,'notify',send)
 return customers,users,alerts

admin_user={'id':'admin-1','roles':['admin'],'permissions':['customer.read',
    'customer.write','customer.settings.write']}


def test_new_individual_signup_is_explicitly_approved_and_alert_links_exact_registration(monkeypatch):
 customers,users,alerts=configure(monkeypatch)
 result=asyncio.run(reg.decide_registration('new-customer',
  reg.RegistrationDecision(action='approve',reason='Verified identity and account details.',
    record_version=1),admin_user))
 assert result=={'registration_id':'new-customer','state':'approved'}
 assert customers.updates[0][1]['$set']['registration_review_state']=='approved'
 assert users.updates[0][1]['$set']['registration_review_state']=='approved'
 assert users.updates[0][1]['$inc']['security_version']==1
 assert alerts[0][0][0]=='customer.registration_approved'
 assert alerts[0][0][1]=='new-customer'


def test_approval_requires_verified_email(monkeypatch):
 customers,users,alerts=configure(monkeypatch,False)
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg.decide_registration('new-customer',
   reg.RegistrationDecision(action='approve',reason='Identity has been checked.',
    record_version=1),admin_user))
 assert err.value.status_code==409
 assert customers.updates==[]
 assert users.updates==[]


def test_unverified_signup_can_be_rejected_but_not_linked(monkeypatch):
 customers,users,alerts=configure(monkeypatch,False)
 result=asyncio.run(reg.decide_registration('new-customer',
  reg.RegistrationDecision(action='reject',reason='Insufficient identity proof.',
   record_version=1),admin_user))
 assert result['state']=='rejected'
 assert customers.updates[0][1]['$set']['registration_review_state']=='rejected'


def test_nonadministrator_cannot_decide_registration(monkeypatch):
 customers,users,alerts=configure(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg.decide_registration('new-customer',
    reg.RegistrationDecision(action='approve',reason='Legitimate individual account.',
    record_version=1),{'id':'tech','roles':['technician']}))
 assert err.value.status_code==403
 assert customers.updates==[]


def test_stale_registration_version_fails_before_mutation(monkeypatch):
 customers,users,alerts=configure(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg.decide_registration('new-customer',
    reg.RegistrationDecision(action='reject',reason='Details could not be verified.',
    record_version=2),admin_user))
 assert err.value.status_code==409
 assert customers.updates==[]


def test_link_requires_explicit_identity_confirmation(monkeypatch):
 customers,users,alerts=configure(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg.decide_registration('new-customer',
    reg.RegistrationDecision(action='link',reason='Verified registered business owner.',
      record_version=1,target_customer_id='customer-existing',
      confirm_identity_verified=False),admin_user))
 assert err.value.status_code==422
 assert users.updates==[]


def test_link_refuses_standalone_database_before_reassigning_account(monkeypatch):
 class DB:
  async def command(self,command):return {}
 monkeypatch.setattr(reg,'client',SimpleNamespace(admin=DB()))
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg._link_identity_atomic(signup_customer(),
   {'id':'signup-user'}, {'id':'known-customer'},admin_user,
   'Confirmed identity documents and authority.'))
 assert err.value.status_code==503


def test_failed_signup_user_approval_compensates_review_state_and_returns_error(monkeypatch):
 customers,users,alerts=configure(monkeypatch)
 async def stale_user(query,changes,**kwargs):
  users.updates.append((query,changes))
  return SimpleNamespace(modified_count=0)
 users.update_one=stale_user
 with pytest.raises(HTTPException) as err:
  asyncio.run(reg.decide_registration('new-customer',
   reg.RegistrationDecision(action='approve',
    reason='Email confirmed and identity verified by administrator.',
    record_version=1),admin_user))
 assert err.value.status_code==409
 assert len(customers.updates)==2
 assert customers.updates[0][1]['$set']['registration_review_state']=='approved'
 rollback_query,rollback_changes=customers.updates[1]
 assert rollback_query['registration_review_state']=='approved'
 assert rollback_query['record_version']==2
 assert rollback_changes['$set']['registration_review_state']=='pending'
 assert users.updates[0][0]['registration_review_state']=='pending'
 assert alerts==[]
