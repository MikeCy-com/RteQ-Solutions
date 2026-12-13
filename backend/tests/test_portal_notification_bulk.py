"""Portal bulk acknowledgement must be scoped to the authenticated member."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_portal_notification_bulk_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import customer360_notifications


def test_portal_read_all_only_marks_notifications_for_each_live_permission(monkeypatch):
    calls=[]
    class Customers:
        async def distinct(self,key,query):
            calls.append(('customer_scope',key,query))
            return ['customer-owned']
    class Notices:
        async def update_many(self,query,update):
            calls.append(('update',query,update))
            return SimpleNamespace(modified_count=3)
    async def scope(_user,permission):return {'owner_org_id':'organization-1','scope':permission}
    monkeypatch.setattr(customer360_notifications,'db',
        SimpleNamespace(customers=Customers(),notifications=Notices()))
    monkeypatch.setattr(customer360_notifications,'customer_scope',scope)
    async def notice_scope(_user,kind):
        permission={'file_order_status':'file.read','file_order_question':'file.read',
            'license_expiry':'licenses.read','shop_shipment_update':'shop.orders.view',
            'support_ticket_reply':'support.read'}.get(kind)
        return {'owner_org_id':'organization-1','scope':permission} if permission else None
    monkeypatch.setattr(customer360_notifications,'portal_notice_customer_scope',notice_scope)
    user={'id':'portal-user-1','roles':['customer'],'status':'active'}
    response=asyncio.run(customer360_notifications.portal_mark_all_notifications_read(user))
    assert response=={'ok':True,'marked':3}
    permissions=[call[2]['$and'][0]['scope'] for call in calls if call[0]=='customer_scope']
    assert permissions==['message.read','file.read','file.read','licenses.read','shop.orders.view','support.read']
    predicate=calls[-1][1]
    assert predicate['customer_id']=={'$in':['customer-owned']}
    assert predicate['channel']=='in_app'
    assert predicate['read_by']=={'$ne':'portal-user-1'}
    kinds={clause['kind'] for clause in predicate['$or']}
    assert kinds=={'file_order_status','file_order_question','license_expiry','shop_shipment_update','support_ticket_reply','abandoned_cart'}
    cart=next(clause for clause in predicate['$or'] if clause['kind']=='abandoned_cart')
    assert cart['recipient_user_id']=='portal-user-1'
    assert calls[-1][2]=={'$addToSet':{'read_by':'portal-user-1'}}


def test_portal_read_all_cannot_mark_staff_notifications(monkeypatch):
    user={'id':'staff-1','roles':['admin'],'status':'active'}
    with pytest.raises(HTTPException) as exc:
        asyncio.run(customer360_notifications.portal_mark_all_notifications_read(user))
    assert exc.value.status_code==403


def test_portal_read_all_respects_customer_opt_out(monkeypatch):
    class DenyDatabase:
        def __getattr__(self,key):raise AssertionError('Database should not be accessed')
    monkeypatch.setattr(customer360_notifications,'db',DenyDatabase())
    user={'id':'portal-user-1','roles':['customer'],'status':'active',
          'notification_preferences':{'in_app':False}}
    result=asyncio.run(customer360_notifications.portal_mark_all_notifications_read(user))
    assert result=={'ok':True,'marked':0}
