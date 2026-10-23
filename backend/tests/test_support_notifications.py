import os
import pytest
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_support_notice_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from customer360_notifications import (
    create_staff_support_reply_notice,
    create_support_ticket_reply_notice,
    staff_support_reply_notice_document,
    support_ticket_reply_notice_document,
)


class Customers:
    def __init__(self,row):self.row=row
    async def find_one(self,*args,**kwargs):return self.row


class Notices:
    def __init__(self):self.rows={}
    async def update_one(self,query,update,upsert=False):
        self.rows.setdefault(query['dedupe_key'],update['$setOnInsert'])
    async def find_one(self,query,projection=None):return self.rows.get(query['dedupe_key'])


def test_support_reply_notice_contains_only_customer_visible_routing_fields():
    notice=support_ticket_reply_notice_document(
        {'id':'ticket-1','customer_id':'customer-1','ticket_no':'RT-123','subject':'ECU update'},
        {'id':'message-1','body':'private staff content','author_id':'staff-secret'},'in_app')
    assert notice['kind']=='support_ticket_reply'
    assert notice['ticket_id']=='ticket-1' and notice['ticket_no']=='RT-123'
    assert notice['subject']=='ECU update' and notice['channel']=='in_app'
    assert 'body' not in notice and 'author_id' not in notice
    assert notice['dedupe_key']=='support-ticket-reply:ticket-1:message-1'


def test_staff_support_notice_contains_no_customer_message_content():
    notice=staff_support_reply_notice_document(
        {'id':'ticket-1','customer_id':'customer-1','assigned_user_id':'tech-1'},
        {'id':'message-1','body':'private customer content','author_id':'customer-secret'},'tech-1')
    assert notice['kind']=='support_customer_reply'
    assert notice['recipient_user_id']=='tech-1' and notice['ticket_id']=='ticket-1'
    assert notice['message_id']=='message-1' and notice['channel']=='in_app'
    assert 'body' not in notice and 'author_id' not in notice
    assert notice['dedupe_key']=='support-customer-reply:ticket-1:message-1:tech-1'


def test_staff_support_notice_is_idempotent_and_skips_unassigned_tickets(monkeypatch):
    class StaffNotices:
        def __init__(self):self.rows={}
        async def update_one(self,query,update,upsert=False):
            self.rows.setdefault(query['dedupe_key'],update['$setOnInsert'])
    import asyncio
    import customer360_notifications
    notices=StaffNotices()
    monkeypatch.setattr(customer360_notifications,'db',SimpleNamespace(staff_notifications=notices))
    ticket={'id':'ticket-1','customer_id':'customer-1','assigned_user_id':'tech-1'}
    message={'id':'message-1','body':'customer response'}
    asyncio.run(create_staff_support_reply_notice(ticket,message))
    asyncio.run(create_staff_support_reply_notice(ticket,message))
    asyncio.run(create_staff_support_reply_notice({**ticket,'assigned_user_id':None},message))
    assert len(notices.rows)==1


def test_staff_cannot_read_support_notice_after_ticket_reassignment(monkeypatch):
    import asyncio
    import customer360_notifications
    from fastapi import HTTPException
    class StaffNotices:
        updated=[]
        async def find_one(self,*args,**kwargs):
            return {'id':'notice-1','customer_id':'customer-1','ticket_id':'ticket-1'}
        async def update_one(self,*args,**kwargs):self.updated.append((args,kwargs))
    class Customers:
        async def find_one(self,*args,**kwargs):return {'id':'customer-1'}
    class Tickets:
        async def find_one(self,*args,**kwargs):return None
    notices=StaffNotices()
    async def no_op(*args,**kwargs):return None
    async def scope(*args,**kwargs):return {'id':'customer-1'}
    monkeypatch.setattr(customer360_notifications,'db',SimpleNamespace(
        staff_notifications=notices,customers=Customers(),tickets=Tickets()))
    monkeypatch.setattr(customer360_notifications,'require',no_op)
    monkeypatch.setattr(customer360_notifications,'customer_scope',scope)
    user={'id':'tech-1','name':'Tech','roles':['technician'],'permissions':['support.read']}
    with pytest.raises(HTTPException):
        asyncio.run(customer360_notifications.staff_support_notification_read('notice-1',user))
    assert notices.updated==[]


def test_support_reply_notice_respects_disabled_customer_preferences(monkeypatch):
    notices=Notices()
    monkeypatch.setattr('customer360_notifications.db',SimpleNamespace(
        customers=Customers({'id':'customer-1','status':'active','portal_enabled':True,
            'notification_in_app':False,'notification_email':False}),notifications=notices))
    async def unexpected(*args,**kwargs):raise AssertionError('Email should remain disabled.')
    monkeypatch.setattr('customer360_notifications.queue_customer_notice_email',unexpected)
    import asyncio
    asyncio.run(create_support_ticket_reply_notice(
        {'id':'ticket-1','customer_id':'customer-1','ticket_no':'RT-123','subject':'ECU update'},
        {'id':'message-1','body':'visible reply'}))
    assert notices.rows=={}


def test_support_reply_notice_queues_email_only_when_in_app_is_disabled_and_email_enabled(monkeypatch):
    notices=Notices();queued=[]
    monkeypatch.setattr('customer360_notifications.db',SimpleNamespace(
        customers=Customers({'id':'customer-1','status':'active','portal_enabled':True,
            'notification_in_app':False,'notification_email':True}),notifications=notices))
    async def queue(notice,customer,session=None):queued.append((notice,customer))
    monkeypatch.setattr('customer360_notifications.queue_customer_notice_email',queue)
    import asyncio
    asyncio.run(create_support_ticket_reply_notice(
        {'id':'ticket-1','customer_id':'customer-1','ticket_no':'RT-123','subject':'ECU update'},
        {'id':'message-1','body':'visible reply'}))
    assert len(notices.rows)==1 and len(queued)==1
    assert queued[0][0]['channel']=='email'


def test_only_public_staff_replies_enqueue_customer_notices(monkeypatch):
    import asyncio
    import support
    from support import Message

    class Messages:
        async def insert_one(self,row):pass

    class Tickets:
        async def update_one(self,*args,**kwargs):return SimpleNamespace(modified_count=1)

    calls=[]
    ticket={'id':'ticket-1','customer_id':'customer-1','ticket_no':'RT-123','subject':'Sales question',
        'category':'sales','status':'open'}
    async def no_op(*args,**kwargs):return None
    async def get_ticket(*args,**kwargs):return ticket
    async def has_entitlement(*args,**kwargs):return True
    async def notify(*args,**kwargs):calls.append(args)
    monkeypatch.setattr(support,'db',SimpleNamespace(ticket_messages=Messages(),tickets=Tickets()))
    monkeypatch.setattr(support,'get_ticket',get_ticket)
    monkeypatch.setattr(support,'customer_record',no_op)
    monkeypatch.setattr(support,'require',no_op)
    monkeypatch.setattr(support,'entitlement',has_entitlement)
    monkeypatch.setattr(support,'rate_limit',no_op)
    monkeypatch.setattr(support,'audit',no_op)
    monkeypatch.setattr(support,'create_support_ticket_reply_notice',notify)
    user={'id':'staff-1','name':'Staff','roles':['customer_support'],'permissions':['support.write']}
    asyncio.run(support.ticket_message('ticket-1',Message(body='Internal note',internal=True),user))
    assert calls==[]
    asyncio.run(support.ticket_message('ticket-1',Message(body='Public answer',internal=False),user))
    assert len(calls)==1 and calls[0][0] is ticket


def test_only_public_customer_replies_enqueue_staff_notifications(monkeypatch):
    import asyncio
    import support
    from support import Message

    class Messages:
        async def insert_one(self,row):pass
    ticket={'id':'ticket-1','customer_id':'customer-1','assigned_user_id':'tech-1',
        'ticket_no':'RT-123','subject':'Sales question','category':'sales','status':'open'}
    async def no_op(*args,**kwargs):return None
    async def get_ticket(*args,**kwargs):return ticket
    calls=[]
    async def notify(*args,**kwargs):calls.append(args)
    monkeypatch.setattr(support,'db',SimpleNamespace(ticket_messages=Messages(),tickets=SimpleNamespace()))
    monkeypatch.setattr(support,'get_ticket',get_ticket)
    monkeypatch.setattr(support,'customer_record',no_op)
    monkeypatch.setattr(support,'require',no_op)
    monkeypatch.setattr(support,'entitlement',no_op)
    monkeypatch.setattr(support,'rate_limit',no_op)
    monkeypatch.setattr(support,'audit',no_op)
    monkeypatch.setattr(support,'create_staff_support_reply_notice',notify)
    staff_user={'id':'staff-1','name':'Staff','roles':['customer_support'],'permissions':['support.write']}
    asyncio.run(support.ticket_message('ticket-1',Message(body='Internal note',internal=True),staff_user))
    assert calls==[]
    customer={'id':'customer-user','name':'Customer','roles':['customer'],'permissions':[]}
    asyncio.run(support.ticket_message('ticket-1',Message(body='Customer reply',internal=False),customer))
    assert len(calls)==1 and calls[0][0] is ticket
