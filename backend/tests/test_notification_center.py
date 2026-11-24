"""Staff notification API must enforce permissions again after dispatch."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_notifications_inbox_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import notification_center


class Cursor:
    def __init__(self,items):self.items=items
    def sort(self,*args):return self
    def limit(self,*args):return self
    async def to_list(self,count):return self.items[:count]


class Collection:
    def __init__(self,items):self.items=items;self.updates=[]
    def find(self,*args,**kwargs):return Cursor(self.items)
    async def update_one(self,query,update,**kwargs):
        self.updates.append((query,update))
        return SimpleNamespace(matched_count=1,modified_count=1)
    async def find_one(self,query,projection=None):return self.items[0] if self.items else None


def user(role='technician',**kwargs):
    return {'id':'tech-1','status':'active','roles':[role],
            '_session':{'mfa_verified':True},**kwargs}


def make_db(assignment='tech-1',customer=True):
    events=Collection([
        {'id':'event-1','kind':'support.ticket.assigned','entity_id':'ticket-1',
         'customer_id':'customer-1','assigned_user_id':'tech-1',
         'recipient_roles':['customer_support','technician','admin','super_admin'],
         'summary':'New support assignment','created_at':'2026-11-24T08:00:00+00:00',
         'read_by':[],'recipient_user_ids':['tech-1']},
        {'id':'event-2','kind':'finance.payment.succeeded','entity_id':'payment-1',
         'recipient_roles':['finance','finance_manager','super_admin'],
         'summary':'Private finance event','created_at':'2026-11-24T08:01:00+00:00',
         'read_by':[],'recipient_user_ids':['tech-1']},
    ])
    notices=Collection([])
    tickets=Collection([{'assigned_user_id':assignment}] if assignment else [])
    customers=Collection([{'id':'customer-1'}] if customer else [])
    return SimpleNamespace(staff_event_notifications=events,
      staff_notifications=notices,tickets=tickets,customers=customers,
      file_orders=Collection([]),remote_sessions=Collection([]),
      users=Collection([]))


def test_staff_feed_filters_stale_recipient_roles_and_private_fields(monkeypatch):
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    response=asyncio.run(notification_center.my_notifications(user()))
    assert response['unread']==1
    assert len(response['items'])==1
    item=response['items'][0]
    assert item['id']=='event-1'
    assert item['category']=='support'
    assert 'recipient_user_ids' not in item
    assert 'customer_id' not in item


def test_reassigned_ticket_is_not_visible_or_readable_to_old_technician(monkeypatch):
    data=make_db(assignment='technician-2')
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    response=asyncio.run(notification_center.my_notifications(user()))
    assert response['unread']==0
    with pytest.raises(HTTPException) as exc:
        asyncio.run(notification_center.mark_read('event-1',user()))
    assert exc.value.status_code==404
    assert not data.staff_event_notifications.updates


def test_revoked_customer_scope_cannot_read_previously_delivered_notice(monkeypatch):
    data=make_db(customer=False)
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    assert asyncio.run(notification_center.my_notifications(user()))['items']==[]


def test_mark_all_only_touches_visible_authorized_notifications(monkeypatch):
    async def no_rate(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'rate_limit',no_rate)
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    result=asyncio.run(notification_center.mark_all_read(user()))
    assert result['marked']==1
    assert len(data.staff_event_notifications.updates)==1
    assert data.staff_event_notifications.updates[0][0]['id']=='event-1'


def test_staff_categories_update_never_allows_critical_or_other_role_preferences(monkeypatch):
    async def no_rate(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'rate_limit',no_rate)
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def no_audit(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'audit',no_audit)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(notification_center.update_staff_notification_preferences(
            notification_center.StaffNotificationSettings(categories={'finance':False}),user()))
    assert exc.value.status_code==422
    with pytest.raises(HTTPException):
        asyncio.run(notification_center.update_staff_notification_preferences(
            notification_center.StaffNotificationSettings(categories={'critical':False}),user()))
    updated=asyncio.run(notification_center.update_staff_notification_preferences(
        notification_center.StaffNotificationSettings(categories={'support':False}),user()))
    assert updated['categories']['support'] is False
    assert data.users.updates[0][0]=={'id':'tech-1','status':'active'}


def test_custom_sales_role_is_selected_by_its_authorized_scope_profile(monkeypatch):
    import auth
    recipients=[{'id':'custom-staff-1','status':'active','roles':['regional_sales'],
       'notification_preferences':{'in_app':True}}]
    class Roles:
        def find(self,query,projection):
            assert 'sales_rep' in query['scope_profile']['$in']
            return Cursor([{'key':'regional_sales'}])
    class Users:
        def find(self,query,projection):
            assert 'regional_sales' in query['roles']['$in']
            return Cursor(recipients)
    stored=[]
    class Events:
        async def insert_one(self,row):stored.append(row)
    async def attach(recipient,database=None):
        return {**recipient,
            '_role_scope_profiles':['sales_rep'],
            '_role_capability_overrides':{'regional_sales':{'sales.view'}}}
    monkeypatch.setattr(auth,'attach_role_capability_overrides',attach)
    class Opportunities:
        async def find_one(self,query,projection):
            assert query['id']=='opportunity-1'
            return {'owner_user_id':'custom-staff-1'}
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(
        users=Users(),roles=Roles(),staff_event_notifications=Events(),
        sales_opportunities=Opportunities()))
    result=asyncio.run(notification_center.notify('sales.opportunity.created',
        entity_id='opportunity-1'))
    assert result==stored[0]['id']
    assert stored[0]['recipient_user_ids']==['custom-staff-1']
    assert 'regional_sales' not in stored[0]['recipient_roles']
    assert 'sales_rep' in stored[0]['recipient_roles']
