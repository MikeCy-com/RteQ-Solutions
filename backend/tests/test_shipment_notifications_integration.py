"""Shipment visibility and delivery against disposable CI MongoDB.

Uses the real customer/contact and Shop order policies. Only external delivery
adapters are stubbed. The database is randomly named, loopback-only and removed.
"""
import asyncio
from contextlib import asynccontextmanager
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shipment_integration_bootstrap')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')


@asynccontextmanager
async def fixture(monkeypatch, role):
    uri = os.environ.get('RTEQ_TEST_MONGO_URI', '')
    if not uri:
        pytest.skip('Requires disposable CI MongoDB')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri
    import auth
    import core
    import customer360_policy
    import customer360_notifications as notices
    import mobile_push as push
    import shop_policy

    client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=5000)
    db = client['rteq_shipment_access_' + uuid4().hex]
    for module in (auth, core, customer360_policy, notices, push, shop_policy):
        monkeypatch.setattr(module, 'db', db)
    monkeypatch.setenv('EXPO_PUSH_ENABLED', 'true')
    monkeypatch.setenv('EXPO_PUSH_ACCESS_TOKEN', 'fixture-no-real-provider')
    monkeypatch.setattr(notices, '_smtp_delivery_ready', AsyncMock(return_value=True))
    sender = AsyncMock(return_value={'ok': True, 'ticket_id': 'fixture-ticket'})
    monkeypatch.setattr(push, 'send_expo_payload', sender)
    try:
        # Precreate transactional outboxes so outside reads do not wait on a
        # collection-creation lock held by the uncommitted fixture transaction.
        await db.mobile_push_jobs.create_index('dedupe_key', unique=True)
        await db.notification_deliveries.create_index('delivery_key', unique=True)
        await db.account_email_outbox.create_index('delivery_key', unique=True)
        user = dict(id='member', roles=[role], status='active', email_verified=True,
                    email='member@example.test', customer_ids=['shared'], grants=['shop.orders.view'],
                    organization_id='dealer-1' if role == 'dealer' else None,
                    notification_preferences={'in_app': True, 'email': True, 'push': True})
        customer = dict(id='shared', status='active', portal_enabled=True,
                        notification_in_app=True, notification_email=True)
        await db.users.insert_one(dict(user))
        await db.customers.insert_one(dict(customer))
        await db.customer_contacts.insert_one(dict(id='contact', customer_id='shared', portal_user_id='member',
            portal_enabled=True, transactional_email=True,
            portal_permissions=['message.read', 'finance.read', 'file.read', 'licenses.read', 'support.read']))
        # Missing, null and empty buyer IDs must all use the canonical customer.
        orders = [dict(id='retail', customer_id='shared', dealer_org_id=None),
                  dict(id='dealer-own', customer_id='shared', buyer_customer_id='shared', dealer_org_id='dealer-1'),
                  dict(id='dealer-other', customer_id='shared', buyer_customer_id='shared', dealer_org_id='dealer-2')]
        await db.checkout_orders.insert_many([dict(row) for row in orders])
        rows = [core.document(id='notice-' + row['id'], customer_id='shared', order_id=row['id'],
                             kind='shop_shipment_update', channel='in_app', status='available', read_by=[])
                for row in orders]
        rows.append(core.document(id='orphan', customer_id='shared', order_id='deleted-order',
                                  kind='shop_shipment_update', channel='in_app', read_by=[]))
        await db.notifications.insert_many([dict(row) for row in rows])
        await db.mobile_push_devices.insert_one(dict(id='device', user_id='member', active=True,
            token_ciphertext=auth.crypto.encrypt(b'ExpoPushToken[fixture-no-real-provider]').decode()))
        expected = 'dealer-own' if role == 'dealer' else 'retail'
        notice = next(row for row in rows if row.get('order_id') == expected)
        yield SimpleNamespace(db=db, client=client, user=user, customer=customer, notices=notices,
                              push=push, auth=auth, sender=sender, rows=rows, notice=notice, expected=expected)
    finally:
        await client.drop_database(db.name)
        client.close()


@pytest.mark.parametrize('role', ['customer', 'dealer'])
def test_shipment_channels_use_real_order_and_contact_queries(monkeypatch, role):
    async def run():
        async with fixture(monkeypatch, role) as s:
            for rows in (await s.notices.portal_notifications(s.user),
                         await s.notices.mobile_portal_notifications(s.user),
                         await s.notices.notifications('shared', s.user)):
                assert [row['id'] for row in rows] == [s.notice['id']]
            for row in s.rows:
                if row['id'] == s.notice['id']:
                    continue
                for read in (s.notices.mobile_mark_notification_read(row['id'], s.user),
                             s.notices.mark_read('shared', row['id'], s.user)):
                    with pytest.raises(HTTPException) as error:
                        await read
                    assert error.value.status_code == 404
            assert (await s.notices.portal_mark_all_notifications_read(s.user))['marked'] == 1
            assert await s.db.notifications.count_documents({'read_by': 'member'}) == 1
            await s.db.notifications.update_many({}, {'$set': {'read_by': []}})
            assert await s.notices.mobile_mark_notification_read(s.notice['id'], s.user) == {'ok': True}
            assert await s.notices.mark_read('shared', s.notice['id'], s.user) == {'ok': True}
            await s.db.notifications.update_many({}, {'$set': {'read_by': []}})
            for row in s.rows:
                assert await s.push.queue_notice_push(row, 'shared') == int(row['id'] == s.notice['id'])
                await s.notices.queue_customer_notice_email(row, s.customer)
            assert await s.db.mobile_push_jobs.count_documents({}) == 1
            assert await s.db.account_email_outbox.count_documents({}) == 1
            email_job = await s.db.account_email_outbox.find_one({})
            assert email_job['notification_id'] == s.notice['id']
            assert (await s.auth.notification_email_context(email_job))['id'] == 'member'
            assert await s.push.process_one() is True
            assert (await s.db.mobile_push_jobs.find_one({}))['state'] == 'accepted'
            s.sender.assert_awaited_once()
            assert s.sender.await_args.args[0]['data']['target_id'] == s.expected
            # Verify actual MongoDB null/empty/missing matching, not a query double.
            for buyer in (None, ''):
                await s.db.checkout_orders.update_one({'id': s.expected}, {'$set': {'buyer_customer_id': buyer}})
                assert [r['id'] for r in await s.notices.portal_notifications(s.user)] == [s.notice['id']]
    asyncio.run(run())


@pytest.mark.parametrize('role', ['customer', 'dealer'])
@pytest.mark.parametrize('change', ['reassigned', 'deleted', 'contact', 'finance_denied',
                                    'message_denied', 'shop_denied', 'disabled', 'pending', 'blocked'])
def test_queued_delivery_rechecks_live_mongodb_access(monkeypatch, role, change):
    async def run():
        async with fixture(monkeypatch, role) as s:
            assert await s.push.queue_notice_push(s.notice, 'shared') == 1
            await s.notices.queue_customer_notice_email(s.notice, s.customer)
            job = await s.db.account_email_outbox.find_one({})
            assert job and await s.auth.notification_email_context(job)
            if change == 'reassigned':
                await s.db.checkout_orders.update_one({'id': s.expected}, {'$set': {'dealer_org_id': 'dealer-2'}})
            elif change == 'deleted':
                await s.db.checkout_orders.delete_one({'id': s.expected})
            elif change == 'contact':
                await s.db.customer_contacts.update_one({'id': 'contact'}, {'$pull': {'portal_permissions': 'finance.read'}})
            elif change.endswith('_denied'):
                permission = {'finance_denied': 'finance.read', 'message_denied': 'message.read',
                              'shop_denied': 'shop.orders.view'}[change]
                await s.db.users.update_one({'id': 'member'}, {'$set': {'denials': [permission]}})
            elif change == 'disabled':
                await s.db.customers.update_one({'id': 'shared'}, {'$set': {'portal_enabled': False}})
            elif change == 'pending':
                await s.db.customers.update_one({'id': 'shared'}, {'$set': {'onboarding_state': 'pending'}})
            elif change == 'blocked':
                await s.db.customers.update_one({'id': 'shared'}, {'$set': {'status': 'blocked'}})
            assert await s.auth.notification_email_context(job) is None
            assert await s.push.process_one() is True
            saved = await s.db.mobile_push_jobs.find_one({})
            assert saved['state'] == 'cancelled' and 'lease_id' not in saved
            s.sender.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize('role', ['customer', 'dealer'])
def test_shipment_queue_uses_uncommitted_order_in_same_transaction(monkeypatch, role):
    async def run():
        async with fixture(monkeypatch, role) as s:
            notice = {**s.notice, 'id': 'transaction-notice', 'order_id': 'transaction-order'}
            order = dict(id='transaction-order', customer_id='shared',
                         dealer_org_id='dealer-1' if role == 'dealer' else None)
            async with await s.client.start_session() as session:
                async with session.start_transaction():
                    await s.db.checkout_orders.insert_one(order, session=session)
                    await s.db.notifications.insert_one(dict(notice), session=session)
                    assert await s.push.queue_notice_push(notice, 'shared', session) == 1
                    await s.notices.queue_customer_notice_email(notice, s.customer, session)
                    # No uncommitted outbox entries may escape the transaction.
                    assert await s.db.mobile_push_jobs.count_documents({}) == 0
                    assert await s.db.account_email_outbox.count_documents({}) == 0
            assert await s.db.mobile_push_jobs.count_documents({}) == 1
            assert await s.db.account_email_outbox.count_documents({}) == 1
            job = await s.db.account_email_outbox.find_one({})
            assert (await s.auth.notification_email_context(job))['id'] == 'member'
    asyncio.run(run())
