import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_support_notice_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from customer360_notifications import create_support_ticket_reply_notice,support_ticket_reply_notice_document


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
