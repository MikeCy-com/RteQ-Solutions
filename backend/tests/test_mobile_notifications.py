"""Mobile portal notifications enforce customer scope and redact read receipts."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_mobile_notification_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import customer360_notifications as notifications


class CustomerCollection:
    def __init__(self):
        self.query = None
        self.queries = []

    async def distinct(self, field, query):
        self.query = (field, query)
        self.queries.append((field, query))
        return ['customer-1']


class NotificationCollection:
    def __init__(self, rows):
        self.rows = rows
        self.list_query = None
        self.projection = None
        self.read_query = None
        self.update = None

    def find(self, query, projection):
        self.list_query = query
        self.projection = projection
        return NoticeCursor(self.rows)

    async def find_one(self, query, projection):
        self.read_query = query
        if any(row['id'] == query['id'] and row['customer_id'] in query['customer_id']['$in'] for row in self.rows):
            return {'id': query['id']}
        return None

    async def update_one(self, query, update):
        self.update = (query, update)


class NoticeCursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *_args):
        return self

    def limit(self, _limit):
        return self

    async def to_list(self, _length):
        return [dict(row) for row in self.rows]


def test_mobile_portal_notifications_are_scoped_and_project_read_as_a_boolean(monkeypatch):
    rows = [{
        'id': 'notice-1', 'customer_id': 'customer-1', 'kind': 'file_order_status', 'title': 'FS-1',
        'order_id': 'order-1', 'to_status': 'working', 'customer_message': 'Work started.',
        'created_at': '2026-10-24T10:00:00+00:00', 'read_by': ['customer-user-1', 'another-person'],
        'dedupe_key': 'private-dedupe', 'internal_note': 'must not be returned', 'other_user_ids': ['staff-1'],
    }]
    customers = CustomerCollection()
    notices = NotificationCollection(rows)
    monkeypatch.setattr(notifications, 'db', SimpleNamespace(customers=customers, notifications=notices))
    monkeypatch.setattr(notifications, 'staff', lambda _user: False)
    monkeypatch.setattr(notifications, 'notification_preferences', lambda _user: {'in_app': True, 'email': False})

    async def scope(_user, permission):
        return {'portal_user_id': 'customer-user-1'}

    monkeypatch.setattr(notifications, 'customer_scope', scope)
    async def notice_scope(_user,kind):
        permission={'file_order_status':'file.read','file_order_question':'file.read',
            'license_expiry':'licenses.read','shop_shipment_update':'shop.orders.view',
            'support_ticket_reply':'support.read'}.get(kind)
        if permission == 'licenses.read':return None
        return {'portal_user_id':'customer-user-1'} if permission else None
    monkeypatch.setattr(notifications,'portal_notice_customer_scope',notice_scope)
    user = {'id': 'customer-user-1', 'roles': ['customer'], 'denials': ['licenses.read']}
    result = asyncio.run(notifications.mobile_portal_notifications(user))

    assert ('id', {'$and': [{'portal_user_id': 'customer-user-1'}, {'status': 'active'}]}) in customers.queries
    assert notices.list_query['customer_id'] == {'$in': ['customer-1']}
    assert notices.list_query['kind']['$in'] == list(notifications.MOBILE_PORTAL_NOTIFICATION_KINDS)
    assert result == [{
        'id': 'notice-1', 'customer_id': 'customer-1', 'kind': 'file_order_status', 'title': 'FS-1',
        'order_id': 'order-1', 'to_status': 'working', 'customer_message': 'Work started.',
        'created_at': '2026-10-24T10:00:00+00:00', 'read': True,
    }]
    assert 'read_by' not in result[0] and 'dedupe_key' not in result[0]
    assert 'internal_note' not in notices.projection
    assert {'kind': 'file_order_status', 'customer_id': {'$in': ['customer-1']}} in notices.list_query['$or']
    assert {'kind': 'support_ticket_reply', 'customer_id': {'$in': ['customer-1']}} in notices.list_query['$or']
    assert {'kind': 'abandoned_cart', 'customer_id': {'$in': ['customer-1']}, 'recipient_user_id': 'customer-user-1'} in notices.list_query['$or']
    assert not any(clause.get('kind') == 'license_expiry' for clause in notices.list_query['$or'])
    web = asyncio.run(notifications.portal_notifications(user))
    expected = dict(result[0])
    del expected['read']
    assert web == [{**expected, 'read_by': ['customer-user-1']}]
    assert {'kind': 'file_order_status', 'customer_id': {'$in': ['customer-1']}} in notices.list_query['$or']


def test_mobile_mark_read_rejects_out_of_scope_ids_and_only_updates_scoped_notice(monkeypatch):
    customers = CustomerCollection()
    notices = NotificationCollection([{'id': 'notice-1', 'customer_id': 'customer-1'}])
    monkeypatch.setattr(notifications, 'db', SimpleNamespace(customers=customers, notifications=notices))
    monkeypatch.setattr(notifications, 'staff', lambda _user: False)

    async def scope(_user, _permission):
        return {'portal_user_id': 'customer-user-1'}

    monkeypatch.setattr(notifications, 'customer_scope', scope)
    async def notice_scope(_user,kind):
        permission={'file_order_status':'file.read','file_order_question':'file.read',
            'license_expiry':'licenses.read','shop_shipment_update':'shop.orders.view',
            'support_ticket_reply':'support.read'}.get(kind)
        return {'portal_user_id':'customer-user-1'} if permission else None
    monkeypatch.setattr(notifications,'portal_notice_customer_scope',notice_scope)
    user = {'id': 'customer-user-1', 'roles': ['customer']}

    async def run():
        assert await notifications.mobile_mark_notification_read('notice-1', user) == {'ok': True}
        assert notices.read_query['customer_id'] == {'$in': ['customer-1']}
        assert notices.update[0]['customer_id'] == {'$in': ['customer-1']}
        assert notices.update[1] == {'$addToSet': {'read_by': 'customer-user-1'}}
        with pytest.raises(HTTPException) as missing:
            await notifications.mobile_mark_notification_read('other-customer-notice', user)
        assert missing.value.status_code == 404

    asyncio.run(run())


def test_mobile_notifications_follow_the_saved_in_app_preference(monkeypatch):
    customers = CustomerCollection()
    notices = NotificationCollection([])
    monkeypatch.setattr(notifications, 'db', SimpleNamespace(customers=customers, notifications=notices))
    monkeypatch.setattr(notifications, 'staff', lambda _user: False)
    monkeypatch.setattr(notifications, 'notification_preferences', lambda _user: {'in_app': False, 'email': False})

    assert asyncio.run(notifications.mobile_portal_notifications({'id': 'customer-user-1'})) == []
    assert customers.query is None


def test_notification_filter_respects_each_team_role_permission(monkeypatch):
    class ScopedCustomers:
        async def distinct(self, field, query):
            permission = query['$and'][0]['permission']
            if permission in ('file.read', 'support.read'):
                return ['company-1']
            return []

    async def scoped(_user, permission):
        return {'permission': permission}

    monkeypatch.setattr(notifications, 'db', SimpleNamespace(customers=ScopedCustomers()))
    async def notice_scope(_user,kind):
        permission={'file_order_status':'file.read','file_order_question':'file.read',
            'license_expiry':'licenses.read','shop_shipment_update':'shop.orders.view',
            'support_ticket_reply':'support.read'}.get(kind)
        return {'permission':permission} if permission else None
    monkeypatch.setattr(notifications, 'portal_notice_customer_scope', notice_scope)
    user = {'id': 'technician-1', 'roles': ['customer'], 'denials': []}
    clauses = asyncio.run(notifications.portal_notice_filter(user, ['company-1']))['$or']
    kinds = {clause['kind'] for clause in clauses}
    assert kinds == {'file_order_status', 'file_order_question', 'support_ticket_reply', 'abandoned_cart'}
    cart_clause = next(clause for clause in clauses if clause['kind'] == 'abandoned_cart')
    assert cart_clause['recipient_user_id'] == 'technician-1'


def test_shop_shipment_notice_uses_the_shop_order_capability():
    assert notifications.portal_notice_permission('shop_shipment_update') == 'shop.orders.view'
