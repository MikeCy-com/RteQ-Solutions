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
