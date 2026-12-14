"""Shipment notices must use live Shop order ownership on every portal channel.

The fake collections evaluate predicates and apply inclusion projections: merely
returning a fixed user/order can hide both authorization and projection defects.
No external email, push service or production database is contacted.
"""
import asyncio
import copy
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shipment_notice_access_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import auth
import customer360_notifications as notices
import mobile_push
import notification_policy as policy
import shop_policy


_MISSING = object()


def _equals(actual, expected):
    if actual is _MISSING:
        return expected is None
    if isinstance(actual, list) and not isinstance(expected, list):
        return expected in actual
    return actual == expected


def _matches(row, query):
    for key, value in query.items():
        if key in ('$and', '$or'):
            assert value, 'MongoDB does not accept an empty logical expression'
            outcomes = [_matches(row, clause) for clause in value]
            if not (all(outcomes) if key == '$and' else any(outcomes)):
                return False
            continue
        actual = row.get(key, _MISSING)
        if not isinstance(value, dict):
            if not _equals(actual, value):
                return False
            continue
        for operator, expected in value.items():
            if operator == '$in':
                accepted = any(_equals(actual, item) for item in expected)
            elif operator == '$nin':
                accepted = not any(_equals(actual, item) for item in expected)
            elif operator == '$ne':
                accepted = not _equals(actual, expected)
            elif operator == '$exists':
                accepted = (actual is not _MISSING) == expected
            else:
                raise AssertionError(f'Unsupported fixture operator: {operator}')
            if not accepted:
                return False
    return True


def _project(row, projection):
    if not projection:
        return copy.deepcopy(row)
    included = {key for key, value in projection.items() if value and key != '_id'}
    if included:
        return {key: copy.deepcopy(row[key]) for key in included if key in row}
    return {key: copy.deepcopy(value) for key, value in row.items() if projection.get(key, 1)}


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, key, direction):
        self.rows.sort(key=lambda row: row.get(key, ''), reverse=direction < 0)
        return self

    def limit(self, count):
        self.rows = self.rows[:count]
        return self

    async def to_list(self, count):
        return self.rows[:count]


class Collection:
    def __init__(self, rows=()):
        self.rows = copy.deepcopy(list(rows))
        self.calls = []

    def find(self, query, projection=None, **kwargs):
        self.calls.append(('find', copy.deepcopy(query), kwargs))
        return Cursor([_project(row, projection) for row in self.rows if _matches(row, query)])

    async def find_one(self, query, projection=None, **kwargs):
        rows = await self.find(query, projection, **kwargs).to_list(1)
        return rows[0] if rows else None

    async def distinct(self, field, query, **kwargs):
        self.calls.append(('distinct', copy.deepcopy(query), kwargs))
        result = []
        for row in self.rows:
            if _matches(row, query) and field in row and row[field] not in result:
                result.append(row[field])
        return result

    async def update_many(self, query, update, **kwargs):
        self.calls.append(('update_many', copy.deepcopy(query), kwargs))
        matched = modified = 0
        for row in self.rows:
            if not _matches(row, query):
                continue
            matched += 1
            before = copy.deepcopy(row)
            row.update(copy.deepcopy(update.get('$set', {})))
            for key, value in update.get('$addToSet', {}).items():
                values = row.setdefault(key, [])
                if value not in values:
                    values.append(value)
            for key in update.get('$unset', {}):
                row.pop(key, None)
            modified += row != before
        return SimpleNamespace(matched_count=matched, modified_count=modified)

    async def update_one(self, query, update, upsert=False, **kwargs):
        # All update_one predicates in these paths contain a unique ID/key.
        result = await self.update_many(query, update, **kwargs)
        assert result.matched_count <= 1
        if not result.matched_count and upsert:
            self.rows.append(copy.deepcopy(update.get('$setOnInsert', {})))
        return result


@pytest.fixture(params=['customer', 'dealer'])
def setup(request, monkeypatch):
    role = request.param
    user = {'id': 'portal-1', 'status': 'active', 'roles': [role],
            'email_verified': True, 'email': 'member@example.test', 'language': 'en',
            'customer_ids': ['shared', 'second'], 'organization_id': 'dealer-1' if role == 'dealer' else None,
            'grants': ['shop.orders.view'], 'denials': [],
            'notification_preferences': {'in_app': True, 'email': True, 'push': True}}
    orders = [
        {'id': 'retail', 'customer_id': 'shared', 'dealer_org_id': None},
        {'id': 'dealer-own', 'customer_id': 'shared', 'buyer_customer_id': 'shared', 'dealer_org_id': 'dealer-1'},
        {'id': 'dealer-other', 'customer_id': 'shared', 'buyer_customer_id': 'shared', 'dealer_org_id': 'dealer-2'},
    ]
    rows = [{'id': f'notice-{order["id"]}', 'kind': 'shop_shipment_update',
             'customer_id': 'shared', 'order_id': order['id'], 'channel': 'in_app',
             'created_at': '2026-12-14T00:00:00+00:00', 'read_by': []} for order in orders]
    rows.append({'id': 'orphan', 'kind': 'shop_shipment_update', 'customer_id': 'shared',
                 'order_id': 'deleted-order', 'channel': 'in_app', 'read_by': []})
    db = SimpleNamespace(
        users=Collection([user]),
        customers=Collection([{'id': cid, 'status': 'active', 'portal_enabled': True,
                               'notification_email': True, 'notification_in_app': True} for cid in ['shared', 'second']]),
        customer_contacts=Collection(), checkout_orders=Collection(orders), notifications=Collection(rows),
        mobile_push_devices=Collection([{'id': 'device-1', 'user_id': user['id'], 'active': True,
                                         'token_ciphertext': 'fixture-encrypted-token'}]),
        mobile_push_jobs=Collection(),
    )
    access = {'finance.read': True, 'message.read': True}

    async def customer_scope(principal, permission):
        if permission in principal.get('denials', []):
            raise HTTPException(403, 'Denied')
        return {'id': {'$in': principal.get('customer_ids', []) if access.get(permission, True) else []}}

    async def authorize(principal, cid, permission):
        scope = await customer_scope(principal, permission)
        if not await db.customers.find_one({'$and': [scope, {'id': cid}]}):
            raise HTTPException(404, 'Not found')

    for module in (auth, notices, mobile_push, shop_policy):
        monkeypatch.setattr(module, 'db', db)
        monkeypatch.setattr(module, 'customer_scope', customer_scope)
    monkeypatch.setattr(policy, 'customer_scope', customer_scope)
    monkeypatch.setattr(notices, 'authorize', authorize)
    monkeypatch.setenv('EXPO_PUSH_ENABLED', 'true')
    monkeypatch.setenv('EXPO_PUSH_ACCESS_TOKEN', 'fixture-access-token')
    monkeypatch.setattr(mobile_push, 'crypto', SimpleNamespace(decrypt=lambda _: b'ExpoPushToken[fixture-token]'))
    sent = []
    queued_emails = []

    async def send(payload):
        sent.append(payload)
        return {'ok': True, 'ticket_id': 'provider-ticket'}

    async def ready():
        return True

    async def queue_email(user_id, customer_id, notice_id, session=None):
        queued_emails.append((user_id, customer_id, notice_id, session))

    monkeypatch.setattr(mobile_push, 'send_expo_payload', send)
    monkeypatch.setattr(notices, '_smtp_delivery_ready', ready)
    monkeypatch.setattr(notices, 'queue_notification_email', queue_email)
    expected = 'dealer-own' if role == 'dealer' else 'retail'
    expected_notice = next(row for row in db.notifications.rows if row.get('order_id') == expected)
    return SimpleNamespace(user=db.users.rows[0], db=db, access=access, expected=expected,
                           notice=expected_notice, sent=sent, queued_emails=queued_emails)


@pytest.mark.parametrize('surface', ['portal', 'mobile', 'customer360'])
def test_shipment_listing_isolates_dealer_orders_on_same_customer(setup, surface):
    s = setup
    if surface == 'portal':
        rows = asyncio.run(notices.portal_notifications(s.user))
    elif surface == 'mobile':
        rows = asyncio.run(notices.mobile_portal_notifications(s.user))
    else:
        rows = asyncio.run(notices.notifications('shared', s.user))
    assert [row['id'] for row in rows] == [s.notice['id']]


def test_bulk_read_only_marks_currently_visible_orders(setup):
    s = setup
    result = asyncio.run(notices.portal_mark_all_notifications_read(s.user))
    assert result == {'ok': True, 'marked': 1}
    assert [row['id'] for row in s.db.notifications.rows if s.user['id'] in row['read_by']] == [s.notice['id']]


@pytest.mark.parametrize('surface', ['mobile', 'customer360'])
def test_single_read_rejects_foreign_or_missing_order(setup, surface):
    s = setup
    for row in s.db.notifications.rows:
        if row['id'] == s.notice['id']:
            continue
        with pytest.raises(HTTPException) as error:
            if surface == 'mobile':
                asyncio.run(notices.mobile_mark_notification_read(row['id'], s.user))
            else:
                asyncio.run(notices.mark_read('shared', row['id'], s.user))
        assert error.value.status_code == 404
        assert row['read_by'] == []


@pytest.mark.parametrize('surface', ['mobile', 'customer360'])
def test_single_read_allows_owned_order(setup, surface):
    s = setup
    result = asyncio.run(notices.mobile_mark_notification_read(s.notice['id'], s.user) if surface == 'mobile'
                         else notices.mark_read('shared', s.notice['id'], s.user))
    assert result == {'ok': True}
    assert s.notice['read_by'] == [s.user['id']]


def test_push_queue_checks_each_order_and_preserves_transaction_session(setup):
    s = setup
    session = object()
    for row in s.db.notifications.rows:
        count = asyncio.run(mobile_push.queue_notice_push(row, 'shared', session))
        assert count == int(row['id'] == s.notice['id'])
    assert [row['notice_id'] for row in s.db.mobile_push_jobs.rows] == [s.notice['id']]
    order_reads = [call for call in s.db.checkout_orders.calls if call[0] == 'find']
    assert order_reads and all(call[2]['session'] is session for call in order_reads)


def test_email_queue_checks_each_order_and_preserves_transaction_session(setup):
    s = setup
    session = object()
    for row in s.db.notifications.rows:
        asyncio.run(notices.queue_customer_notice_email(row, s.db.customers.rows[0], session))
    assert s.queued_emails == [(s.user['id'], 'shared', s.notice['id'], session)]
    order_reads = [call for call in s.db.checkout_orders.calls if call[0] == 'find']
    assert order_reads and all(call[2]['session'] is session for call in order_reads)


def test_email_context_fetches_fields_required_for_eligible_recipient(setup):
    s = setup
    for row in s.db.notifications.rows:
        result = asyncio.run(auth.notification_email_context(
            {'user_id': s.user['id'], 'customer_id': 'shared', 'notification_id': row['id']}))
        if row['id'] == s.notice['id']:
            assert result is not None
            assert result['status'] == 'active' and result['email_verified'] is True
        else:
            assert result is None


def _revoke(s, mode):
    order = next(row for row in s.db.checkout_orders.rows if row['id'] == s.expected)
    if mode == 'reassigned':
        order['dealer_org_id'] = 'another-dealer'
    elif mode == 'deleted':
        s.db.checkout_orders.rows.remove(order)
    elif mode == 'permission':
        s.user['grants'] = []
    elif mode in ('finance.read', 'message.read'):
        s.user['denials'] = [mode]
    elif mode == 'contact':
        s.access['finance.read'] = False
    elif mode == 'blocked':
        s.db.customers.rows[0]['status'] = 'blocked'
    elif mode == 'pending':
        s.db.customers.rows[0]['onboarding_state'] = 'pending'
    elif mode == 'disabled':
        s.db.customers.rows[0]['portal_enabled'] = False
    else:
        raise AssertionError(mode)


@pytest.mark.parametrize('mode', ['reassigned', 'deleted', 'permission', 'finance.read', 'message.read',
                                  'contact', 'blocked', 'pending', 'disabled'])
def test_queued_push_is_cancelled_after_live_access_changes(setup, monkeypatch, mode):
    s = setup
    assert asyncio.run(mobile_push.queue_notice_push(s.notice, 'shared')) == 1
    job = s.db.mobile_push_jobs.rows[0]
    job.update(state='leased', lease_id='lease-1')

    async def claim():
        return copy.deepcopy(job)

    monkeypatch.setattr(mobile_push, 'claim_job', claim)
    _revoke(s, mode)
    assert asyncio.run(mobile_push.process_one()) is True
    assert job['state'] == 'cancelled'
    assert 'lease_id' not in job
    assert not s.sent


@pytest.mark.parametrize('mode', ['reassigned', 'deleted', 'permission', 'finance.read', 'message.read',
                                  'contact', 'blocked', 'pending', 'disabled'])
def test_queued_email_is_rejected_after_live_access_changes(setup, mode):
    s = setup
    job = {'user_id': s.user['id'], 'customer_id': 'shared', 'notification_id': s.notice['id']}
    assert asyncio.run(auth.notification_email_context(job)) is not None
    _revoke(s, mode)
    assert asyncio.run(auth.notification_email_context(job)) is None


def test_owned_push_is_accepted_by_provider_adapter(setup, monkeypatch):
    s = setup
    assert asyncio.run(mobile_push.queue_notice_push(s.notice, 'shared')) == 1
    job = s.db.mobile_push_jobs.rows[0]
    job.update(state='leased', lease_id='lease-1')

    async def claim():
        return copy.deepcopy(job)

    monkeypatch.setattr(mobile_push, 'claim_job', claim)
    assert asyncio.run(mobile_push.process_one()) is True
    assert job['state'] == 'accepted'
    assert len(s.sent) == 1
    assert s.sent[0]['data']['target_id'] == s.expected


def test_customer_and_order_must_remain_bound_together(setup):
    s = setup
    order = next(row for row in s.db.checkout_orders.rows if row['id'] == s.expected)
    order['buyer_customer_id'] = 'second'
    assert asyncio.run(policy.portal_notice_record_allowed(s.user, s.notice, database=s.db)) is False
    assert asyncio.run(notices.portal_notifications(s.user)) == []


@pytest.mark.parametrize('field,value', [('order_id', None), ('order_id', ''), ('order_id', {'$ne': None}),
                                         ('customer_id', None), ('customer_id', {'$ne': None})])
def test_malformed_shipment_identifiers_fail_closed(setup, field, value):
    s = setup
    notice = {**s.notice, field: value}
    assert asyncio.run(policy.portal_notice_record_allowed(s.user, notice, database=s.db)) is False


def test_no_customer_scope_returns_valid_nonmatching_query(setup):
    query = asyncio.run(notices.portal_notice_filter(setup.user, []))
    assert query['$or']
    assert not any(_matches(row, query) for row in setup.db.notifications.rows)


@pytest.mark.parametrize('roles,organization', [(['admin'], 'rteq'), (['customer', 'admin'], 'rteq'),
                                               (['dealer'], None), ([], None)])
def test_nonportal_and_organizationless_principals_fail_closed(setup, roles, organization):
    s = setup
    user = {**s.user, 'roles': roles, 'organization_id': organization}
    assert asyncio.run(policy.portal_notice_record_allowed(user, s.notice, database=s.db)) is False


def test_order_lookup_error_is_not_treated_as_authorization(setup, monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise RuntimeError('fixture database unavailable')
    monkeypatch.setattr(setup.db.checkout_orders, 'find_one', unavailable)
    with pytest.raises(RuntimeError, match='fixture database unavailable'):
        asyncio.run(policy.portal_notice_record_allowed(setup.user, setup.notice, database=setup.db))


def test_nonshipment_categories_keep_existing_account_policy(setup):
    assert asyncio.run(policy.portal_notice_record_allowed(
        setup.user, {'kind': 'license_expiry'}, database=SimpleNamespace())) is True
