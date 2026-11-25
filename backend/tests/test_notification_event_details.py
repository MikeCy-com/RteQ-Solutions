"""A bell alert must resolve to the exact recipient-authorized event."""
import asyncio,os
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_notification_event_detail_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import notification_center as nc

class EventStore:
 def __init__(self):self.queries=[]
 async def find_one(self,query,projection=None):
  self.queries.append(query)
  if query.get('recipient_user_ids')!='authorized-admin':return None
  return {'id':'notice-paid','kind':'shop.order_paid',
      'entity_id':'specific-order','customer_id':'customer-id',
      'summary':'Paid order needs packing','created_at':'2026-11-25T11:00:00Z',
      'read_by':[]}

class LegacyStore:
 async def find_one(self,query,projection=None):return None

def setup(monkeypatch):
 events=EventStore()
 monkeypatch.setattr(nc,'db',SimpleNamespace(staff_event_notifications=events,
   staff_notifications=LegacyStore()))
 return events

def test_exact_paid_order_is_visible_to_intended_staff_only(monkeypatch):
 events=setup(monkeypatch)
 view=asyncio.run(nc.notification_detail('notice-paid',{
  'id':'authorized-admin','roles':['admin']}))
 assert view['entity_id']=='specific-order'
 assert view['kind']=='shop.order_paid'
 assert view['unread'] is True
 assert events.queries[0]=={'id':'notice-paid','recipient_user_ids':'authorized-admin'}
 assert 'read_by' not in view

def test_another_staff_user_cannot_see_the_notification(monkeypatch):
 setup(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(nc.notification_detail('notice-paid',{
    'id':'unrelated-agent','roles':['technician']}))
 assert err.value.status_code==404

def test_customer_cannot_open_staff_notification(monkeypatch):
 events=setup(monkeypatch)
 with pytest.raises(HTTPException) as err:
  asyncio.run(nc.notification_detail('notice-paid',{
    'id':'customer','roles':['customer']}))
 assert err.value.status_code==403
 assert events.queries==[]
