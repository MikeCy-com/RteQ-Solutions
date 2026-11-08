"""Revolut refunds are reconciled only after authoritative Merchant verification."""
import os,asyncio
from types import SimpleNamespace
from uuid import uuid4
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_revolut_refund_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import pytest
from fastapi import HTTPException
import payments

REFUND_ID=str(uuid4())
ORIGINAL_ID=str(uuid4())

def orig(refunded=50):
 return {'id':ORIGINAL_ID,'provider_type':'payment','provider_state':'completed',
         'refunded_amount':refunded,'amount_total':100,'currency':'eur','livemode':False,
         'client_reference_id':'order-1','metadata':{'customer_id':'customer-1'}}

def refund(status='completed'):
 return {'id':REFUND_ID,'provider_type':'refund','provider_state':status,
         'related_order_id':ORIGINAL_ID}

def test_revolut_refund_does_not_credit_before_completed_state(monkeypatch):
 class DB:
  def __getattr__(self,name):raise AssertionError('No database touches on pending refund')
 monkeypatch.setattr(payments,'db',DB())
 assert asyncio.run(payments.reconcile_revolut_refund_order(refund('processing'))) is False

def test_shop_refund_records_only_verified_provider_amount(monkeypatch):
 actions=[]
 class Orders:
  async def find_one(self,filter,projection):
   actions.append(('lookup',filter))
   return {'id':'order-1','customer_id':'customer-1','currency':'eur',
           'livemode':False,'amount_total_minor':100,'payment_status':'paid'}
  async def update_one(self,filter,update):
   actions.append(('update',filter,update))
 class Gateway:
  async def retrieve(self,session_id):
   assert session_id==ORIGINAL_ID
   return orig(refunded=50)
 monkeypatch.setattr(payments,'gateway',lambda name:Gateway())
 monkeypatch.setattr(payments,'db',SimpleNamespace(checkout_orders=Orders()))
 assert asyncio.run(payments.reconcile_revolut_refund_order(refund()))
 assert actions[-1][2]['$set']['refunded_minor']==50
 assert actions[-1][2]['$set']['payment_status']=='partially_refunded'
 assert actions[-1][1]['payment_status']['$in']==['paid','partially_refunded','refunded']

def test_provider_mismatch_does_not_record_refund(monkeypatch):
 class Orders:
  async def find_one(self,*args):return {
   'id':'order-1','customer_id':'another-account','currency':'eur',
   'livemode':False,'amount_total_minor':100,'payment_status':'paid'}
  async def update_one(self,*args):raise AssertionError('Refund must not be recorded')
 class Gateway:
  async def retrieve(self,_):return orig()
 monkeypatch.setattr(payments,'gateway',lambda name:Gateway())
 monkeypatch.setattr(payments,'db',SimpleNamespace(checkout_orders=Orders()))
 with pytest.raises(HTTPException) as error:
  asyncio.run(payments.reconcile_revolut_refund_order(refund()))
 assert error.value.status_code==409

def test_refund_exceeding_provider_original_amount_is_rejected(monkeypatch):
 class Gateway:
  async def retrieve(self,_):return orig(refunded=101)
 monkeypatch.setattr(payments,'gateway',lambda name:Gateway())
 with pytest.raises(HTTPException) as error:
  asyncio.run(payments.reconcile_revolut_refund_order(refund()))
 assert error.value.status_code==409
