"""Durable optional staff emails must be generic and revalidate roles before send."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_staff_notification_email_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
import auth
import notification_center
from email_delivery import account_email_content


@pytest.fixture(autouse=True)
def stub_role_policy_lookup(monkeypatch):
    async def loaded(principal,database=None):return principal
    monkeypatch.setattr(auth,'attach_role_capability_overrides',loaded)


class Cursor:
    def __init__(self,rows):self.rows=rows
    def limit(self,n):return self
    async def to_list(self,n):return self.rows

class Users:
    def __init__(self,rows):self.rows=rows
    def find(self,*args,**kwargs):return Cursor(self.rows)
    async def find_one(self,query,projection):
        for row in self.rows:
            if row['id']==query.get('id'):return row
        return None

class Events:
    def __init__(self):self.items={}
    async def insert_one(self,row):self.items[row['id']]=row
    async def find_one(self,query,projection):
        for row in self.items.values():
            if row['id']==query.get('id') and query.get('recipient_user_ids') in row['recipient_user_ids']:
                return row
        return None


def person(role='finance',**props):
    return {'id':'staff-1','roles':[role],'status':'active','name':'Staff member',
      'email':'staff@example.test','email_verified':True,'notification_preferences':{'in_app':False,'email':True},
      **props}


def test_email_only_staff_recipient_is_durably_queued_without_private_details(monkeypatch):
    users=Users([person()])
    events=Events()
    queued=[]
    async def queue(id,recipients,strict=False):queued.append((id,recipients,strict))
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(users=users,staff_event_notifications=events))
    monkeypatch.setattr(notification_center,'_queue_staff_email_notices',queue)
    event_id=asyncio.run(notification_center.notify('payment.received',customer_id=None,entity_id='payment-1'))
    assert event_id in events.items
    notice=events.items[event_id]
    assert notice['recipient_user_ids']==['staff-1']
    assert queued==[(event_id,{'staff-1'},False)]
    assert notice['summary']=='payment received'
    assert 'email' not in notice and 'password' not in notice


def test_email_context_cancels_if_role_was_revoked_before_delivery(monkeypatch):
    recipient=person(denials=['finance.read'])
    event=Events()
    event.items['notice-1']={
      'id':'notice-1','recipient_user_ids':['staff-1'],'read_by':[],
      'kind':'payment.received','recipient_roles':['finance','finance_manager'],
      'assigned_user_id':None,'customer_id':None,
    }
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(users=Users([recipient]),
       staff_event_notifications=event))
    job={'user_id':'staff-1','notification_id':'notice-1'}
    assert asyncio.run(notification_center.staff_event_email_context(job)) is None


def test_email_context_cancels_if_opted_out_or_read_already(monkeypatch):
    recipient=person()
    event=Events()
    event.items['notice-1']={
      'id':'notice-1','recipient_user_ids':['staff-1'],'read_by':[],
      'kind':'payment.received','recipient_roles':['finance','finance_manager'],
      'assigned_user_id':None,'customer_id':None,
    }
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(users=Users([recipient]),
        staff_event_notifications=event))
    job={'user_id':'staff-1','notification_id':'notice-1'}
    assert asyncio.run(notification_center.staff_event_email_context(job))['id']=='staff-1'
    event.items['notice-1']['read_by']=['staff-1']
    assert asyncio.run(notification_center.staff_event_email_context(job)) is None
    event.items['notice-1']['read_by']=[]
    recipients=Users([person(notification_preferences={'in_app':True,'email':False})])
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(users=recipients,
        staff_event_notifications=event))
    assert asyncio.run(notification_center.staff_event_email_context(job)) is None


def test_staff_email_templates_have_no_resource_payload_and_use_workspace_link():
    for lang in ('en','el'):
        subject,text,html=account_email_content('staff_event','Test User',
            'https://rteq.example/workspace',lang)
        assert subject and html and 'https://rteq.example/workspace' in text
        assert 'customer' not in subject.lower()
        assert 'private invoice content' not in text
        assert '\\n' not in text


def test_portal_notification_email_rechecks_live_category_permission_and_cart_owner(monkeypatch):
    user={'id':'portal-user-1','roles':['customer'],'status':'active','email_verified':True,
          'email':'portal@example.test','name':'Portal user','customer_ids':['customer-1'],
          'notification_preferences':{'email':True,'in_app':True},'grants':['shop.orders.view'],'denials':['shop.orders.view']}
    calls=[]
    class PortalUsers:
        async def find_one(self,query,projection): return user
    class PortalCustomers:
        async def find_one(self,query,projection):
            calls.append(query)
            return {'id':'customer-1'}
    class PortalContacts:
        async def find_one(self,query,projection): return None
    class PortalNotices:
        def __init__(self,kind,recipient='portal-user-1'):
            self.kind=kind;self.recipient=recipient
        async def find_one(self,query,projection):
            return {'id':'notice-1','kind':self.kind,'customer_id':'customer-1','order_id':'order-1',
                    'recipient_user_id':self.recipient,'read_by':[]}
    async def scope(_user,permission):
        calls.append(permission)
        return {'permission':permission}
    monkeypatch.setattr(auth,'customer_scope',scope)
    async def notice_scope(principal,kind):
        permission={'shop_shipment_update':'shop.orders.view'}.get(kind)
        if permission in principal.get('denials',[]):return None
        if permission:calls.append(permission)
        return {'permission':permission} if permission else None
    monkeypatch.setattr(auth,'portal_notice_customer_scope',notice_scope)
    import shop_policy
    async def order_scope(principal,permission):
        assert principal is user and permission=='shop.orders.view'
        return {'id':'order-1','dealer_org_id':None}
    monkeypatch.setattr(shop_policy,'order_scope',order_scope)
    class PortalOrders:
        async def find_one(self,query,projection,session=None):
            assert query['$and'][0]=={'id':'order-1','dealer_org_id':None}
            assert query['$and'][1]=={'id':'order-1'}
            calls.append('order_record')
            return {'id':'order-1'}
    monkeypatch.setattr(auth,'db',SimpleNamespace(users=PortalUsers(),customers=PortalCustomers(),
        customer_contacts=PortalContacts(),notifications=PortalNotices('shop_shipment_update'),
        checkout_orders=PortalOrders()))
    job={'user_id':'portal-user-1','customer_id':'customer-1','notification_id':'notice-1'}
    assert asyncio.run(auth.notification_email_context(job)) is None
    assert 'shop.orders.view' not in calls and 'order_record' not in calls

    user['denials']=[]
    calls.clear()
    result=asyncio.run(auth.notification_email_context(job))
    assert result is user and result['_notification_kind']=='shop_shipment_update'
    assert 'shop.orders.view' in calls and 'order_record' in calls

    monkeypatch.setattr(auth,'db',SimpleNamespace(users=PortalUsers(),customers=PortalCustomers(),
        customer_contacts=PortalContacts(),notifications=PortalNotices('abandoned_cart','another-user')))
    assert asyncio.run(auth.notification_email_context(job)) is None


@pytest.fixture
def scoped_staff_email(monkeypatch):
    """Keep the real resource policy/worker; isolate database and SMTP boundaries."""
    import copy
    from unittest.mock import AsyncMock

    recipient=person(notification_preferences={'in_app':True,'email':True},
                     _session={'mfa_verified':True})
    state=SimpleNamespace(scope_error=None,record_error=None,exists=True,
                          scope_calls=0,record_calls=0)

    class FeedCursor(Cursor):
        def sort(self,*args):return self

    class FeedEvents(Events):
        def __init__(self):
            super().__init__()
            self.updates=[]
        def find(self,query,projection):
            rows=[copy.deepcopy(row) for row in self.items.values()
                  if query.get('recipient_user_ids') in row['recipient_user_ids']]
            return FeedCursor(rows)
        async def update_one(self,query,update):
            self.updates.append((query,update))
            row=await self.find_one(query,{})
            if row:
                for key,value in update.get('$addToSet',{}).items():
                    if value not in row.setdefault(key,[]):row[key].append(value)
            return SimpleNamespace(matched_count=int(bool(row)),modified_count=int(bool(row)))

    class Customers:
        async def find_one(self,query,projection):
            state.record_calls+=1
            assert query=={'$and':[{'id':'customer-1'},{'id':'customer-1'}]}
            assert projection=={'_id':0,'id':1}
            if state.record_error is not None:raise state.record_error
            return {'id':'customer-1'} if state.exists else None

    async def scope(principal,permission):
        state.scope_calls+=1
        assert principal['id']=='staff-1' and permission=='finance.read'
        if state.scope_error is not None:raise state.scope_error
        return {'id':'customer-1'}

    events=FeedEvents()
    events.items['notice-1']={
        'id':'notice-1','kind':'payment.received','entity_id':'payment-1',
        'customer_id':'customer-1','recipient_roles':['finance','finance_manager'],
        'recipient_user_ids':['staff-1'],'assigned_user_id':None,'read_by':[],
        'summary':'Payment received','created_at':'2026-12-14T00:00:00+00:00',
    }
    database=SimpleNamespace(users=Users([recipient]),customers=Customers(),
        staff_event_notifications=events,staff_notifications=FeedEvents())
    monkeypatch.setattr(notification_center,'db',database)
    monkeypatch.setattr(notification_center,'customer_scope',scope)
    monkeypatch.setattr(notification_center,'rate_limit',AsyncMock())
    monkeypatch.setattr(auth,'db',database)
    return SimpleNamespace(user=recipient,notice=events.items['notice-1'],db=database,
        state=state,job={'user_id':'staff-1','notification_id':'notice-1'})


def lookup_failure(kind):
    from fastapi import HTTPException
    from pymongo.errors import AutoReconnect,ServerSelectionTimeoutError,ExecutionTimeout
    return {
        'reconnect':lambda:AutoReconnect('isolated scope lookup'),
        'selection_timeout':lambda:ServerSelectionTimeoutError('isolated scope lookup'),
        'execution_timeout':lambda:ExecutionTimeout('isolated scope lookup',code=50),
        'service_unavailable':lambda:HTTPException(503,'isolated scope lookup'),
        'unexpected':lambda:RuntimeError('isolated scope lookup'),
    }[kind]()


@pytest.mark.parametrize('boundary',['scope','record'])
@pytest.mark.parametrize('failure',['reconnect','selection_timeout','execution_timeout',
                                    'service_unavailable','unexpected'])
def test_customer_access_failures_propagate_without_caching_a_denial(scoped_staff_email,boundary,failure):
    s=scoped_staff_email
    error=lookup_failure(failure)
    setattr(s.state,boundary+'_error',error)
    cache={}
    with pytest.raises(type(error)) as raised:
        asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,cache))
    assert raised.value is error
    key=('scope','finance.read') if boundary=='scope' else ('customer','finance.read','customer-1')
    assert key not in cache
    setattr(s.state,boundary+'_error',None)
    assert asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,cache)) is True
    assert asyncio.run(notification_center.staff_event_email_context(s.job))['id']=='staff-1'


def test_customer_scope_forbidden_remains_a_request_local_cached_denial(scoped_staff_email):
    from fastapi import HTTPException
    s=scoped_staff_email
    s.state.scope_error=HTTPException(403,'Denied')
    cache={}
    assert asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,cache)) is False
    assert s.state.record_calls==0
    s.state.scope_error=None
    assert asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,cache)) is False
    assert s.state.scope_calls==1
    assert asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,{})) is True


def test_customer_scope_task_cancellation_is_not_permission_denial(scoped_staff_email):
    s=scoped_staff_email
    s.state.scope_error=asyncio.CancelledError()
    cache={}
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(notification_center._resource_currently_accessible(s.user,s.notice,cache))
    assert cache=={} and s.state.record_calls==0


@pytest.mark.parametrize('operation',['feed','read','read_all','detail'])
def test_staff_notification_endpoints_do_not_acknowledge_during_scope_outage(scoped_staff_email,operation):
    s=scoped_staff_email
    error=lookup_failure('reconnect')
    s.state.scope_error=error
    async def invoke():
        if operation=='feed':return await notification_center.my_notifications(s.user)
        if operation=='read':return await notification_center.mark_read('notice-1',s.user)
        if operation=='read_all':return await notification_center.mark_all_read(s.user)
        return await notification_center.notification_detail('notice-1',s.user)
    with pytest.raises(type(error)):
        asyncio.run(invoke())
    assert s.notice['read_by']==[]
    assert s.db.staff_event_notifications.updates==[]
    assert s.db.staff_notifications.updates==[]
    s.state.scope_error=None
    assert asyncio.run(notification_center.my_notifications(s.user))['unread']==1


@pytest.fixture
def scoped_staff_worker(monkeypatch,scoped_staff_email):
    """Exercise account_email_worker and its actual retry function, including leases."""
    import copy
    from unittest.mock import AsyncMock
    import customer_invites
    import delivery_settings

    s=scoped_staff_email
    clock={'now':auth.now()}
    control=SimpleNamespace(on_retry=None,states=[])

    class Outbox:
        def __init__(self):
            self.row={'id':'email-1','kind':'staff_event',**s.job,'state':'pending',
                'attempts':0,'token_expires_at':'2099-01-01T00:00:00+00:00',
                'next_attempt_at':clock['now'],'created_at':clock['now']}
        async def find_one_and_update(self,query,update,**kwargs):
            if self.row['state'] in ('sent','cancelled','dead'):
                raise asyncio.CancelledError()
            if 'token_expires_at' in query:return None
            assert '$or' in query and self.row['state'] in ('pending','retry')
            assert self.row['next_attempt_at']<=clock['now']
            assert self.row['attempts']<2,'Unexpected extra worker iteration'
            self.row.update(copy.deepcopy(update['$set']))
            self.row['attempts']+=update['$inc']['attempts']
            return copy.deepcopy(self.row)
        async def update_many(self,query,update):
            assert query['kind']=={'$in':['shop_invoice','shop_credit_note']}
            return SimpleNamespace(modified_count=0)
        async def update_one(self,query,update):
            assert query=={'id':'email-1','state':'sending','lease_token':self.row['lease_token']}
            self.row.update(copy.deepcopy(update.get('$set',{})))
            for key in update.get('$unset',{}):self.row.pop(key,None)
            control.states.append(self.row['state'])
            return SimpleNamespace(matched_count=1,modified_count=1)

    outbox=Outbox()
    s.db.account_email_outbox=outbox
    sender=AsyncMock()
    monkeypatch.setattr(auth,'send_account_email',sender)
    monkeypatch.setattr(auth,'public_app_url',lambda:'https://rteq.example')
    monkeypatch.setattr(auth,'now',lambda:clock['now'])
    monkeypatch.setattr(customer_invites,'expire_old_invitations',AsyncMock())
    monkeypatch.setattr(delivery_settings,'smtp_delivery_ready',AsyncMock(return_value=True))

    async def advance_retry(_seconds):
        assert outbox.row['state']=='retry'
        assert outbox.row['next_attempt_at']>clock['now']
        assert 'lease_token' not in outbox.row and 'lease_expires_at' not in outbox.row
        sender.assert_not_awaited()
        assert control.on_retry is not None
        control.on_retry()
        clock['now']=outbox.row['next_attempt_at']

    # Replace only auth's asyncio facade, not the shared event-loop implementation.
    monkeypatch.setattr(auth,'asyncio',SimpleNamespace(
        get_running_loop=asyncio.get_running_loop,CancelledError=asyncio.CancelledError,sleep=advance_retry))

    def run():
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(auth.account_email_worker())

    return SimpleNamespace(case=s,outbox=outbox,sender=sender,control=control,run=run)


@pytest.mark.parametrize('boundary',['scope','record'])
@pytest.mark.parametrize('recovery',['restored','revoked','deleted'])
def test_email_worker_retries_access_lookup_and_rechecks_before_sending(scoped_staff_worker,boundary,recovery):
    w=scoped_staff_worker
    s=w.case
    error=lookup_failure('reconnect')
    setattr(s.state,boundary+'_error',error)

    def recover():
        setattr(s.state,boundary+'_error',None)
        if recovery=='revoked':s.user['denials']=['finance.read']
        if recovery=='deleted':s.state.exists=False

    w.control.on_retry=recover
    w.run()
    expected='sent' if recovery=='restored' else 'cancelled'
    assert w.control.states==['retry',expected]
    assert w.outbox.row['state']==expected and w.outbox.row['attempts']==2
    assert 'lease_token' not in w.outbox.row and 'lease_expires_at' not in w.outbox.row
    if recovery=='restored':
        w.sender.assert_awaited_once()
        assert w.sender.await_args.args[0]=='staff@example.test'
        assert 'last_error' not in w.outbox.row
    else:
        w.sender.assert_not_awaited()


@pytest.mark.parametrize('reason',['forbidden','missing','revoked'])
def test_email_worker_still_cancels_verified_access_denials_without_retry(scoped_staff_worker,reason):
    from fastapi import HTTPException
    w=scoped_staff_worker
    if reason=='forbidden':w.case.state.scope_error=HTTPException(403,'Denied')
    if reason=='missing':w.case.state.exists=False
    if reason=='revoked':w.case.user['denials']=['finance.read']
    w.run()
    assert w.control.states==['cancelled']
    assert w.outbox.row['state']=='cancelled' and w.outbox.row['attempts']==1
    assert 'lease_token' not in w.outbox.row and 'lease_expires_at' not in w.outbox.row
    w.sender.assert_not_awaited()
