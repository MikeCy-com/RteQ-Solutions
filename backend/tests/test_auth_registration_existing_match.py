"""Registering with a matching CRM email/VAT cannot create duplicate customer wallets."""
import asyncio,os
from types import SimpleNamespace
from starlette.requests import Request
from starlette.responses import Response
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_auth_existing_match_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('OWNER_EMAIL','rteq-owner@example.test')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import auth,registration_match as match

class NeverInsert:
 async def insert_one(self,*args,**kwargs):
  raise AssertionError('Matched registration attempted to create duplicate customer or wallet')

def req():
 return Request({'type':'http','method':'POST','path':'/api/v1/auth/register',
  'headers':[],'client':('127.0.0.1',3021),'scheme':'https','server':('localhost',443)})

async def noop(*args,**kwargs):return None

def user_stub(found=None):
 class Users:
  async def find_one(self,query,projection=None):return found
 return Users()

def body(account='individual'):
 return auth.Registration(name='New Applicant',email='existing@example.test',
  password='LongSecurePassword!992',account_type=account,
  business_name='Existing Garage' if account=='business' else '',
  country_code='CY',vat_number='CY12345678' if account=='business' else '')

def test_existing_login_returns_guidance_without_creating_any_record(monkeypatch):
 monkeypatch.setattr(auth,'rate_limit',noop)
 monkeypatch.setattr(auth,'_managed_mail_ready',lambda:ready())
 async def ready():return True
 monkeypatch.setattr(auth,'db',SimpleNamespace(
  users=user_stub({'id':'existing-user','status':'active'}),
  customers=NeverInsert(),wallets=NeverInsert()))
 result=asyncio.run(auth.register(body(),req(),Response()))
 assert result['registration_status']=='existing_profile_review'
 assert 'user' not in result
 assert result['delivery_available'] is True

def test_existing_crm_record_creates_only_match_request_not_customer_or_wallet(monkeypatch):
 monkeypatch.setattr(auth,'rate_limit',noop)
 async def ready():return True
 monkeypatch.setattr(auth,'_managed_mail_ready',ready)
 monkeypatch.setattr(auth,'db',SimpleNamespace(
  users=user_stub(),customers=NeverInsert(),wallets=NeverInsert()))
 async def candidates(email,vat):
  assert email=='existing@example.test'
  return [{'customer_id':'crm-existing','email_match':True,'vat_match':False}]
 called=[]
 async def proposal(name,email,account_type,rows,vat,language):
  called.append((name,email,account_type,rows,vat,language))
  return {'registration_status':'existing_profile_review'}
 monkeypatch.setattr(match,'find_crm_matches',candidates)
 monkeypatch.setattr(match,'receive_existing_match',proposal)
 result=asyncio.run(auth.register(body(),req(),Response()))
 assert result['registration_status']=='existing_profile_review'
 assert len(called)==1
 assert called[0][3][0]['customer_id']=='crm-existing'
 assert 'user' not in result

def test_business_vat_match_is_checked_on_registration_after_normalization(monkeypatch):
 monkeypatch.setattr(auth,'rate_limit',noop)
 async def ready():return False
 monkeypatch.setattr(auth,'_managed_mail_ready',ready)
 monkeypatch.setattr(auth,'db',SimpleNamespace(
  users=user_stub(),customers=NeverInsert(),wallets=NeverInsert()))
 from vies import normalize_vat
 async def check_matches(email,vat):
  assert vat==normalize_vat('CY','CY12345678')[0]+normalize_vat('CY','CY12345678')[1]
  return [{'customer_id':'existing-vat','email_match':False,'vat_match':True}]
 async def match_proposal(*args,**kwargs):
  return {'registration_status':'existing_profile_review'}
 monkeypatch.setattr(match,'find_crm_matches',check_matches)
 monkeypatch.setattr(match,'receive_existing_match',match_proposal)
 import vies
 async def provider(*args,**kwargs):return {'state':'unavailable'}
 monkeypatch.setattr(vies,'check_provider',provider)
 result=asyncio.run(auth.register(body('business'),req(),Response()))
 assert result['registration_status']=='existing_profile_review'
 assert result['delivery_available'] is False


def test_existing_unactivated_customer_login_triggers_secure_invitation_not_a_duplicate(monkeypatch):
    monkeypatch.setattr(auth,'rate_limit',noop)
    async def ready():return True
    monkeypatch.setattr(auth,'_managed_mail_ready',ready)
    called=[]
    async def invite(user):
        called.append(user['id'])
        return True
    monkeypatch.setattr(auth,'maybe_queue_unactivated_invitation',invite)
    monkeypatch.setattr(auth,'db',SimpleNamespace(
        users=user_stub({'id':'awaiting-activation','email':'existing@example.test',
          'status':'pending_activation','account_setup_pending':True,
          'registration_review_state':'approved','roles':['customer']}),
        customers=NeverInsert(),wallets=NeverInsert()))
    result=asyncio.run(auth.register(body(),req(),Response()))
    assert result=={'registration_status':'existing_profile_review','delivery_available':True}
    assert called==['awaiting-activation']
    assert 'user' not in result
