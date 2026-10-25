"""Customer ticket creation replays safely and rejects changed retry payloads."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_support_ticket_idempotency_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import support
from support import Ticket


class TicketCollection:
    def __init__(self):self.rows={};self.insert_count=0
    async def find_one(self,query,projection):
        row=self.rows.get(query.get('ai_request_key'))
        if not row or ('customer_id' in query and row.get('customer_id')!=query['customer_id']):return None
        return dict(row)
    async def insert_one(self,row):
        self.insert_count+=1
        self.rows[row['ai_request_key']]=dict(row)


class PolicyCollection:
    async def find_one(self,*_args,**_kwargs):return None


def test_customer_ticket_creation_replays_same_request_and_rejects_changed_details(monkeypatch):
    tickets=TicketCollection()
    audit_rows=[]
    events=[]
    database=SimpleNamespace(tickets=tickets,support_sla_policies=PolicyCollection())
    user={'id':'customer-user-1','name':'Workshop','roles':['customer']}

    async def allow(*_args,**_kwargs):return None
    async def customer(*_args,**_kwargs):return {'id':'customer-1','business_name':'Workshop','status':'active'}
    async def route(*_args,**_kwargs):return {'assigned_user_id':None,'routing_state':'unmatched'}
    async def audit(*args,**_kwargs):audit_rows.append(args)
    async def event(*args,**kwargs):events.append(args)

    monkeypatch.setattr(support,'db',database)
    monkeypatch.setattr(support,'rate_limit',allow)
    monkeypatch.setattr(support,'customer_record',customer)
    monkeypatch.setattr(support,'_route_support_ticket',route)
    monkeypatch.setattr(support,'audit',audit)
    monkeypatch.setattr(support,'event',event)

    body=Ticket(customer_id='customer-1',subject='Shop opening hours',
        description='Please confirm the support desk opening hours.',category='sales')

    async def run():
        first=await support.create_ticket(body,user,idempotency_key='mobile-ticket-001')
        replay=await support.create_ticket(body,user,idempotency_key='mobile-ticket-001')
        assert first['id']==replay['id']
        assert not {'ai_request_key','ai_request_hash','ai_run_id','source'} & set(first)
        with pytest.raises(HTTPException) as conflict:
            await support.create_ticket(body.model_copy(update={'description':'Different request details.'}),
                user,idempotency_key='mobile-ticket-001')
        assert conflict.value.status_code==409
        with pytest.raises(HTTPException) as invalid_key:
            await support.create_ticket(body,user,idempotency_key='short')
        assert invalid_key.value.status_code==422

    asyncio.run(run())

    assert tickets.insert_count==1
    assert len(audit_rows)==1
    assert len(events)==1


def test_staff_cannot_create_a_support_request_for_a_customer():
    user={'id':'staff-user-1','name':'Support agent','roles':['customer_support']}
    body=Ticket(customer_id='customer-1',subject='Request for customer',
        description='Trying to open a request for a customer.',category='sales')

    async def run():
        with pytest.raises(HTTPException) as denied:
            await support.create_ticket(body,user,idempotency_key=None)
        assert denied.value.status_code==403
        assert denied.value.detail['code']=='CUSTOMER_INITIATED'

    asyncio.run(run())


def test_reviewed_inbound_ticket_idempotency_is_shared_across_staff(monkeypatch):
    tickets=TicketCollection()
    database=SimpleNamespace(tickets=tickets,support_sla_policies=PolicyCollection())
    users=[{'id':'support-1','name':'Support one','roles':['customer_support']},
        {'id':'support-2','name':'Support two','roles':['customer_support']}]
    events=[]

    async def allow(*_args,**_kwargs):return None
    async def customer(_user,cid,*_args,**_kwargs):return {'id':cid,'business_name':'Workshop','status':'active'}
    async def route(*_args,**_kwargs):return {'assigned_user_id':None,'routing_state':'unmatched'}
    async def audit(*_args,**_kwargs):return None
    async def event(*args,**kwargs):events.append(args)

    monkeypatch.setattr(support,'db',database)
    monkeypatch.setattr(support,'rate_limit',allow)
    monkeypatch.setattr(support,'customer_record',customer)
    monkeypatch.setattr(support,'_route_support_ticket',route)
    monkeypatch.setattr(support,'audit',audit)
    monkeypatch.setattr(support,'event',event)
    body=Ticket(customer_id='customer-1',subject='Email support request',
        description='Customer email: please help with the scanner.',category='sales')

    async def run():
        first=await support.open_ticket(body,users[0],idempotency_key='inbound-email:one',
            source='inbound_email',staff_origin=True,idempotency_scope='inbound-support')
        replay=await support.open_ticket(body,users[1],idempotency_key='inbound-email:one',
            source='inbound_email',staff_origin=True,idempotency_scope='inbound-support')
        assert first['id']==replay['id']
        assert first['source']=='inbound_email'
        with pytest.raises(HTTPException) as changed:
            await support.open_ticket(body.model_copy(update={'customer_id':'customer-2'}),users[1],
                idempotency_key='inbound-email:one',source='inbound_email',staff_origin=True,
                idempotency_scope='inbound-support')
        assert changed.value.status_code==409

    asyncio.run(run())
    assert tickets.insert_count==1
    assert len(events)==1
