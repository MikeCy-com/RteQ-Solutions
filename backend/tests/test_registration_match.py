"""Existing customer matching never duplicates CRM or grants access from VAT alone."""
import asyncio,os
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_registration_match_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import registration_match as match

class Cursor:
 def __init__(self,values):self.values=values
 def limit(self,n):self.values=self.values[:n];return self
 async def to_list(self,n):return self.values[:n]

class Collection:
 def __init__(self,rows=()):self.rows=list(rows);self.queries=[];self.inserted=[]
 def find(self,query,projection=None):
  self.queries.append(query)
  return Cursor(self.rows)
 async def find_one(self,query,projection=None,**kwargs):
  self.queries.append(query)
  return next((r for r in self.rows if r.get('id')==query.get('id')),None)
 async def insert_one(self,row,**kwargs):
  self.inserted.append(row)
  self.rows.append(row)
  return SimpleNamespace(inserted_id=row['id'])

def test_customer_email_and_vat_match_are_explicit_internal_candidates(monkeypatch):
 customers=Collection([
  {'id':'profile-email','email':'existing@example.test','vat_number':'CY555'},
  {'id':'profile-vat','email':'other@example.test','vat_number':'CY123'}])
 contacts=Collection([{'customer_id':'profile-contact'}])
 monkeypatch.setattr(match,'db',SimpleNamespace(customers=customers,customer_contacts=contacts))
 out=asyncio.run(match.find_crm_matches('Existing@Example.Test','CY123'))
 by_id={r['customer_id']:r for r in out}
 assert by_id['profile-email']['email_match'] is True
 assert by_id['profile-vat']['vat_match'] is True
 assert by_id['profile-contact']['email_match'] is True
 assert len(out)==3
 assert all('email' not in c and 'vat_number' not in c for c in out)
 assert customers.queries[0]['$or']==[
  {'email':{'$regex':r'^existing@example\.test$','$options':'i'}},
  {'vat_number':'CY123'}]

def test_match_request_lodges_one_review_without_customer_creation(monkeypatch):
 requests=Collection()
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=requests))
 notified=[];queued=[]
 async def queue(row):queued.append(row['id']);return True
 async def announce(*args,**kwargs):notified.append((args,kwargs))
 monkeypatch.setattr(match,'queue_match_verification',queue)
 import notification_center as nc
 monkeypatch.setattr(nc,'notify',announce)
 cases=[{'customer_id':'existing-profile','email_match':True,'vat_match':True}]
 response=asyncio.run(match.receive_existing_match('New Person','new@example.test',
    'business',cases,'CY123','en'))
 assert response=={'registration_status':'existing_profile_review'}
 assert len(requests.inserted)==1
 assert requests.inserted[0]['candidate_customer_ids']==['existing-profile']
 assert requests.inserted[0]['email_verified'] is False
 assert requests.inserted[0]['state']=='pending'
 assert queued==[requests.inserted[0]['id']]
 assert notified[0][0][0]=='customer.registration_match'
 assert notified[0][0][1]==requests.inserted[0]['id']


def test_public_response_never_contains_customer_ids_or_other_people_emails(monkeypatch):
 requests=Collection()
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=requests))
 async def queue(row):return True
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'queue_match_verification',queue)
 import notification_center as nc
 monkeypatch.setattr(nc,'notify',noop)
 result=asyncio.run(match.receive_existing_match('Client','applicant@example.test',
   'individual',[{'customer_id':'customer-with-private-invoices',
    'email_match':False,'vat_match':True}],'CY123'))
 assert result=={'registration_status':'existing_profile_review'}
 assert 'customer-with-private-invoices' not in str(result)


def test_approve_vat_only_match_requires_email_proof_and_identity_attestation(monkeypatch):
 async def require(user,permission):return None
 async def audit(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',require)
 monkeypatch.setattr(match,'audit',audit)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':False}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 admin={'id':'admin','roles':['admin']}
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='target-1',
      confirm_identity_verified=True,reason='Identity documented by RTEQ staff.'),admin))
 assert err.value.status_code==409


def test_approve_without_attestation_is_rejected(monkeypatch):
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',noop)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':True}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='target-1',
      confirm_identity_verified=False,reason='Identity has not been verified.'),{
      'id':'admin','roles':['admin']}))
 assert err.value.status_code==409


def test_candidate_must_be_one_of_server_matched_customer_ids(monkeypatch):
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',noop)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':True}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='another-customer',
      confirm_identity_verified=True,reason='Even a chosen target must be matched.'),{
      'id':'admin','roles':['admin']}))
 assert err.value.status_code==422
,'$options':'i'}},
  {'vat_number':'CY123'}]


def test_match_request_lodges_one_review_without_customer_creation(monkeypatch):
 requests=Collection()
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=requests))
 notified=[];queued=[]
 async def queue(row):queued.append(row['id']);return True
 async def announce(*args,**kwargs):notified.append((args,kwargs))
 monkeypatch.setattr(match,'queue_match_verification',queue)
 import notification_center as nc
 monkeypatch.setattr(nc,'notify',announce)
 cases=[{'customer_id':'existing-profile','email_match':True,'vat_match':True}]
 response=asyncio.run(match.receive_existing_match('New Person','new@example.test',
    'business',cases,'CY123','en'))
 assert response=={'registration_status':'existing_profile_review'}
 assert len(requests.inserted)==1
 assert requests.inserted[0]['candidate_customer_ids']==['existing-profile']
 assert requests.inserted[0]['email_verified'] is False
 assert requests.inserted[0]['state']=='pending'
 assert queued==[requests.inserted[0]['id']]
 assert notified[0][0][0]=='customer.registration_match'
 assert notified[0][0][1]==requests.inserted[0]['id']


def test_public_response_never_contains_customer_ids_or_other_people_emails(monkeypatch):
 requests=Collection()
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=requests))
 async def queue(row):return True
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'queue_match_verification',queue)
 import notification_center as nc
 monkeypatch.setattr(nc,'notify',noop)
 result=asyncio.run(match.receive_existing_match('Client','applicant@example.test',
   'individual',[{'customer_id':'customer-with-private-invoices',
    'email_match':False,'vat_match':True}],'CY123'))
 assert result=={'registration_status':'existing_profile_review'}
 assert 'customer-with-private-invoices' not in str(result)


def test_approve_vat_only_match_requires_email_proof_and_identity_attestation(monkeypatch):
 async def require(user,permission):return None
 async def audit(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',require)
 monkeypatch.setattr(match,'audit',audit)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':False}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 admin={'id':'admin','roles':['admin']}
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='target-1',
      confirm_identity_verified=True,reason='Identity documented by RTEQ staff.'),admin))
 assert err.value.status_code==409


def test_approve_without_attestation_is_rejected(monkeypatch):
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',noop)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':True}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='target-1',
      confirm_identity_verified=False,reason='Identity has not been verified.'),{
      'id':'admin','roles':['admin']}))
 assert err.value.status_code==409


def test_candidate_must_be_one_of_server_matched_customer_ids(monkeypatch):
 async def noop(*args,**kwargs):return None
 monkeypatch.setattr(match,'require',noop)
 req={'id':'match-1','state':'pending','record_version':1,'email':'x@example.test',
  'candidate_customer_ids':['target-1'],'email_verified':True}
 class Req:
  async def find_one(self,q,projection=None):return req
 monkeypatch.setattr(match,'db',SimpleNamespace(registration_match_requests=Req()))
 with pytest.raises(HTTPException) as err:
  asyncio.run(match.decide_match('match-1',match.MatchDecision(
      action='approve',record_version=1,target_customer_id='another-customer',
      confirm_identity_verified=True,reason='Even a chosen target must be matched.'),{
      'id':'admin','roles':['admin']}))
 assert err.value.status_code==422
