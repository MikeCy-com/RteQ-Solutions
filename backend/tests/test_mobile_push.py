"""Opt-in mobile push registration, privacy and Expo receipt handling."""
import asyncio
import json
import os
from types import SimpleNamespace

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:27017")
os.environ.setdefault("DB_NAME", "rteq_mobile_push_tests")
os.environ.setdefault("APP_ORIGIN", "http://localhost")
os.environ.setdefault("ENCRYPTION_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")

import pytest
from fastapi import HTTPException

import mobile_push
import notification_policy
import profile
from auth import crypto


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *_args):
        return self

    def limit(self, _count):
        return self

    async def to_list(self, _count):
        return list(self.rows)


class DeviceCollection:
    def __init__(self):
        self.update = None
        self.find_one_calls = []

    async def find_one(self, query, _projection=None):
        self.find_one_calls.append(query)
        if "token_hash" in query:
            return {"id": "device-1", "user_id": "customer-1", "installation_id": "rteq-install-0001"}
        return None

    async def update_one(self, query, update, **kwargs):
        self.update = (query, update, kwargs)
        return SimpleNamespace(modified_count=1)

    async def update_many(self, query, update):
        self.update = (query, update)
        return SimpleNamespace(modified_count=1)


class JobCollection:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.upsert = None
        self.update = None

    def find(self, query, projection):
        self.query = (query, projection)
        return Cursor(self.rows)

    async def update_one(self, query, update, **kwargs):
        self.upsert = (query, update, kwargs)
        return SimpleNamespace(modified_count=1)


def active_user():
    return {
        "id": "portal-user-1",
        "status": "active",
        "roles": ["customer"],
        "customer_ids": ["customer-1"],
        "language": "en",
        "notification_preferences": {"in_app": True, "push": True},
        "_session": {"client_type": "mobile"},
    }


def configured(monkeypatch):
    monkeypatch.setenv("EXPO_PUSH_ENABLED", "true")
    monkeypatch.setenv("EXPO_PUSH_ACCESS_TOKEN", "test-access-token")


def test_push_is_disabled_without_explicit_service_configuration(monkeypatch):
    monkeypatch.delenv("EXPO_PUSH_ENABLED", raising=False)
    monkeypatch.delenv("EXPO_PUSH_ACCESS_TOKEN", raising=False)
    assert mobile_push.push_configured() is False


def test_device_registration_encrypts_token_and_does_not_return_it(monkeypatch):
    configured(monkeypatch)
    devices = DeviceCollection()
    monkeypatch.setattr(mobile_push, "db", SimpleNamespace(mobile_push_devices=devices))

    async def no_limit(*_args):
        return None

    async def record_audit(*_args, **_kwargs):
        return None

    monkeypatch.setattr(mobile_push, "rate_limit", no_limit)
    monkeypatch.setattr(mobile_push, "audit", record_audit)
    body = mobile_push.PushDeviceRegistration(
        token="ExponentPushToken[12345678901234567890]",
        installation_id="rteq-install-0001",
        platform="android",
    )
    result = asyncio.run(mobile_push.register_push_device(body, active_user()))

    saved = devices.update[1]["$set"]
    assert result == {"ok": True}
    assert saved["token_hash"] == mobile_push.digest(body.token)
    assert crypto.decrypt(saved["token_ciphertext"].encode()).decode() == body.token
    assert all(body.token not in json.dumps(value, default=str) for value in [devices.update[0], devices.update[1]])


def test_device_registration_updates_token_hash_when_installation_rotates(monkeypatch):
    configured(monkeypatch)

    class RotatingDeviceCollection:
        def __init__(self):
            self.update = None
            self.lookup = 0

        async def find_one(self, query, _projection=None):
            self.lookup += 1
            if self.lookup == 1:
                return None  # The new Expo token is not registered yet.
            if query.get("user_id") == "portal-user-1":
                return {"id": "device-1", "token_hash": "old-token-hash"}
            return {"id": "device-1"}  # Verify the newly saved token hash.

        async def update_one(self, query, update, **kwargs):
            self.update = (query, update, kwargs)
            return SimpleNamespace(modified_count=1)

    devices = RotatingDeviceCollection()
    monkeypatch.setattr(mobile_push, "db", SimpleNamespace(mobile_push_devices=devices))

    async def no_limit(*_args):
        return None

    async def record_audit(*_args, **_kwargs):
        return None

    monkeypatch.setattr(mobile_push, "rate_limit", no_limit)
    monkeypatch.setattr(mobile_push, "audit", record_audit)
    body = mobile_push.PushDeviceRegistration(
        token="ExpoPushToken[abcdefghijklmnopqrstuv]",
        installation_id="rteq-install-0001",
        platform="android",
    )
    result = asyncio.run(mobile_push.register_push_device(body, active_user()))

    saved = devices.update[1]["$set"]
    assert result == {"ok": True}
    assert devices.update[0] == {"id": "device-1"}
    assert saved["token_hash"] == mobile_push.digest(body.token)
    assert crypto.decrypt(saved["token_ciphertext"].encode()).decode() == body.token


def test_staff_and_browser_sessions_cannot_register_push(monkeypatch):
    configured(monkeypatch)
    body = mobile_push.PushDeviceRegistration(
        token="ExponentPushToken[12345678901234567890]",
        installation_id="rteq-install-0001",
        platform="ios",
    )
    for user in [
        {**active_user(), "roles": ["admin"]},
        {**active_user(), "_session": {"client_type": "web"}},
    ]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(mobile_push.register_push_device(body, user))
        assert error.value.status_code == 403


def test_push_preference_cannot_be_enabled_from_browser_or_without_in_app(monkeypatch):
    configured(monkeypatch)

    async def no_limit(*_args):
        return None

    monkeypatch.setattr(profile, "rate_limit", no_limit)
    browser = {**active_user(), "_session": {"client_type": "web"}}
    body = profile.NotificationPreferenceChange(push=True)
    with pytest.raises(HTTPException) as browser_error:
        asyncio.run(profile.update_notification_preferences(body, browser))
    assert browser_error.value.status_code == 403

    body = profile.NotificationPreferenceChange(in_app=False, push=True)
    with pytest.raises(HTTPException) as preference_error:
        asyncio.run(profile.update_notification_preferences(body, active_user()))
    assert preference_error.value.status_code == 422


def test_push_payload_contains_only_generic_lock_screen_copy_and_notice_id():
    payload = mobile_push.expo_payload(
        "ExponentPushToken[12345678901234567890]", "en", "private-notice-id"
    )
    assert payload["title"] == "RTEQ · New update"
    assert payload["body"] == "Sign in to view your update."
    assert payload["data"] == {"screen": "notifications", "notice_id": "private-notice-id"}
    assert "customer_message" not in payload and "customer_id" not in payload


def test_notice_push_jobs_are_durable_idempotent_and_content_free(monkeypatch):
    configured(monkeypatch)
    user = active_user()
    devices = DeviceCollection()
    devices.find = lambda *_args, **_kwargs: Cursor([{"id": "device-1"}])
    jobs = JobCollection()
    customers = SimpleNamespace(find_one=lambda *_args, **_kwargs: asyncio.sleep(0, result={"id": "customer-1"}))
    contacts = SimpleNamespace(distinct=lambda *_args, **_kwargs: asyncio.sleep(0, result=[]))
    user_queries = []
    def find_users(query, *_args, **_kwargs):
        user_queries.append(query)
        return Cursor([user])
    users = SimpleNamespace(find=find_users)
    db = SimpleNamespace(
        customers=customers,
        customer_contacts=contacts,
        users=users,
        mobile_push_devices=devices,
        mobile_push_jobs=jobs,
    )
    monkeypatch.setattr(mobile_push, "db", db)

    async def allowed_scope(_user, _permission):
        return {"id": "customer-1"}

    async def accessible(*_args, **_kwargs):
        return {"id": "customer-1"}

    customers.find_one = accessible
    monkeypatch.setattr(mobile_push, "customer_scope", allowed_scope)
    monkeypatch.setattr(notification_policy, "customer_scope", allowed_scope)
    count = asyncio.run(mobile_push.queue_notice_push(
        {"id": "notice-1", "kind": "abandoned_cart", "recipient_user_id": "portal-user-1",
         "customer_message": "Private work details"}, "customer-1"
    ))
    assert user_queries[0]["id"] == "portal-user-1"
    query, update, options = jobs.upsert
    job = update["$setOnInsert"]
    assert count == 1
    assert query["dedupe_key"] == "push:notice-1:portal-user-1:device-1"
    assert options["upsert"] is True
    assert job["state"] == "queued" and job["notice_id"] == "notice-1"
    assert "customer_message" not in job


def test_push_receipt_deactivates_unregistered_device(monkeypatch):
    jobs = JobCollection([{
        "id": "job-1", "provider_ticket_id": "ticket-1", "device_id": "device-1", "receipt_checks": 0,
    }])
    devices = DeviceCollection()
    monkeypatch.setattr(mobile_push, "db", SimpleNamespace(mobile_push_jobs=jobs, mobile_push_devices=devices))

    async def receipts(_ids):
        return {"ok": True, "receipts": {"ticket-1": {"status": "error", "details": {"error": "DeviceNotRegistered"}}}}

    monkeypatch.setattr(mobile_push, "send_expo_receipts", receipts)
    assert asyncio.run(mobile_push.process_receipts()) is True
    assert devices.update[0] == {"id": "device-1", "active": True}
    assert devices.update[1]["$set"]["active"] is False
    assert jobs.upsert[1]["$set"]["state"] == "failed"
    assert jobs.upsert[1]["$set"]["error_code"] == "DeviceNotRegistered"



def test_push_payload_routes_only_with_opaque_scoped_record_ids():
    token = "ExponentPushToken[12345678901234567890]"
    order = mobile_push.expo_payload(token, "en", "n1", {
        "kind": "shop_shipment_update", "order_id": "order-1",
        "customer_message": "Private message must not be copied",
        "customer_id": "customer-1",
    })
    assert order["data"] == {
        "screen": "notifications", "notice_id": "n1",
        "target_screen": "shop_order", "target_id": "order-1",
    }
    cart = mobile_push.expo_payload(token, "en", "n2", {"kind": "abandoned_cart"})
    assert cart["data"] == {
        "screen": "notifications", "notice_id": "n2", "target_screen": "shop_cart",
    }
    support = mobile_push.expo_payload(token, "en", "n3", {
        "kind": "support_ticket_reply", "ticket_id": "ticket-3",
    })
    assert support["data"]["target_screen"] == "support_ticket"
    assert support["data"]["target_id"] == "ticket-3"
    assert "customer_message" not in str(order["data"])
    assert "customer_id" not in order["data"]



def test_shop_shipment_notification_uses_shop_customer_scope(monkeypatch):
    import shop_policy

    calls = []

    async def scoped_customer_access(user, permission):
        calls.append((user["id"], permission))
        return {"id": {"$in": ["customer-1"]}}

    monkeypatch.setattr(shop_policy, "portal_order_customer_scope", scoped_customer_access)
    user = {**active_user(), "grants": ["shop.orders.view"]}
    scope = asyncio.run(notification_policy.portal_notice_customer_scope(user, "shop_shipment_update"))

    assert calls == [("portal-user-1", "shop.orders.view")]
    assert scope == {"id": {"$in": ["customer-1"]}}


def test_abandoned_cart_notification_scope_remains_message_access_and_owner_only(monkeypatch):
    calls = []

    async def scoped_message_access(user, permission):
        calls.append((user["id"], permission))
        return {"id": {"$in": ["customer-1"]}}

    monkeypatch.setattr(notification_policy, "customer_scope", scoped_message_access)
    scope = asyncio.run(notification_policy.portal_notice_customer_scope(active_user(), "abandoned_cart"))

    assert calls == [("portal-user-1", "message.read")]
    assert scope == {"id": {"$in": ["customer-1"]}}



def test_push_worker_cancels_queued_shop_notice_after_order_permission_revocation(monkeypatch):
    user = active_user()
    user.update({"grants": [], "denials": [], "notification_preferences": {"in_app": True, "push": True}})
    device = {"id": "device-1", "user_id": user["id"], "token_ciphertext": "not-used"}
    notice = {"id": "notice-1", "customer_id": "customer-1",
              "kind": "shop_shipment_update", "order_id": "order-1"}
    updates = []
    customer_lookups = []

    class Customers:
        async def find_one(self, query, projection):
            customer_lookups.append(query)
            # The broad message capability still grants account access; the
            # Shop-specific capability is revoked and must stop delivery.
            return {"id": "customer-1"} if len(customer_lookups) == 1 else None

    class Jobs:
        async def update_one(self, query, update):
            updates.append((query, update))

    async def claim():
        return {"id": "job-1", "device_id": "device-1", "user_id": user["id"],
                "notice_id": notice["id"], "lease_id": "lease-1"}

    async def customer_access(_user, _permission):
        return {"id": "customer-1"}

    async def revoked_scope(_user, kind):
        assert kind == "shop_shipment_update"
        return None

    async def must_not_send(_payload):
        raise AssertionError("Push must not be sent after permission revocation")

    monkeypatch.setattr(mobile_push, "claim_job", claim)
    monkeypatch.setattr(mobile_push, "customer_scope", customer_access)
    monkeypatch.setattr(mobile_push, "portal_notice_customer_scope", revoked_scope)
    monkeypatch.setattr(mobile_push, "send_expo_payload", must_not_send)
    monkeypatch.setattr(mobile_push, "db", SimpleNamespace(
        mobile_push_devices=SimpleNamespace(find_one=lambda *_args, **_kwargs: asyncio.sleep(0, result=device)),
        users=SimpleNamespace(find_one=lambda *_args, **_kwargs: asyncio.sleep(0, result=user)),
        notifications=SimpleNamespace(find_one=lambda *_args, **_kwargs: asyncio.sleep(0, result=notice)),
        customers=Customers(),
        mobile_push_jobs=Jobs(),
    ))

    assert asyncio.run(mobile_push.process_one()) is True
    assert len(customer_lookups) == 1
    assert updates[0][1]["$set"]["state"] == "cancelled"


@pytest.mark.parametrize("denied", ["shop.orders.view", "finance.read"])
def test_shipment_customer_scope_fails_closed_after_permission_revocation(monkeypatch, denied):
    import shop_policy

    async def must_not_query(*_args):
        raise AssertionError("Revoked permissions must stop before customer lookup")

    monkeypatch.setattr(shop_policy, "portal_order_customer_scope", must_not_query)
    user = {**active_user(), "grants": ["shop.orders.view"], "denials": [denied]}
    assert asyncio.run(notification_policy.portal_notice_customer_scope(user, "shop_shipment_update")) is None


def test_abandoned_cart_scope_fails_closed_when_messages_are_denied(monkeypatch):
    async def must_not_query(*_args):
        raise AssertionError("Explicit denials must not enter the delivery worker's query path")

    monkeypatch.setattr(notification_policy, "customer_scope", must_not_query)
    user = {**active_user(), "denials": ["message.read"]}
    assert notification_policy.portal_notice_permission("abandoned_cart") == "message.read"
    assert asyncio.run(notification_policy.portal_notice_customer_scope(user, "abandoned_cart")) is None


@pytest.mark.parametrize("roles,organization_id", [(["customer"], None), (["dealer"], "dealer-org-1")])
def test_shipment_scope_and_shop_orders_share_live_financial_customer_filter(monkeypatch, roles, organization_id):
    import shop_policy

    calls = []
    customer_queries = []
    live_scope = {"id": {"$in": ["customer-1"]}}

    async def live_customer_scope(user, permission):
        calls.append((user["id"], permission))
        return live_scope

    async def distinct_customers(field, query):
        assert field == "id"
        customer_queries.append(query)
        return ["customer-1"]

    monkeypatch.setattr(shop_policy, "customer_scope", live_customer_scope)
    monkeypatch.setattr(shop_policy, "db", SimpleNamespace(customers=SimpleNamespace(distinct=distinct_customers)))
    user = {**active_user(), "roles": roles, "organization_id": organization_id,
            "customer_ids": ["customer-1", "stale-customer"], "grants": ["shop.orders.view"]}
    notice_scope = asyncio.run(notification_policy.portal_notice_customer_scope(user, "shop_shipment_update"))
    order_scope = asyncio.run(shop_policy.order_scope(user))

    assert calls == [(user["id"], "finance.read"), (user["id"], "finance.read")]
    assert notice_scope == customer_queries[0]
    assert notice_scope == {"$and": [live_scope, {
        "id": {"$in": ["customer-1", "stale-customer"]},
        "onboarding_state": {"$ne": "pending"}, "portal_enabled": {"$ne": False},
        "status": {"$nin": ["blocked", "suspended", "archived"]},
    }]}
    if "dealer" in roles:
        assert order_scope == {"dealer_org_id": organization_id, "$or": [
            {"buyer_customer_id": {"$in": ["customer-1"]}},
            {"customer_id": {"$in": ["customer-1"]}},
        ]}
    else:
        assert order_scope == {"customer_id": {"$in": ["customer-1"]}, "dealer_org_id": None}


@pytest.mark.parametrize("roles", [["dealer"], ["admin"], ["customer", "admin"]])
def test_portal_order_customer_scope_rejects_missing_dealer_org_and_staff(monkeypatch, roles):
    import shop_policy

    async def must_not_query(*_args):
        raise AssertionError("Non-portal principals must not receive a portal customer scope")

    monkeypatch.setattr(shop_policy, "customer_scope", must_not_query)
    user = {**active_user(), "roles": roles, "grants": ["shop.orders.view"]}
    assert asyncio.run(shop_policy.portal_order_customer_scope(user)) == {"id": {"$in": []}}


def test_shop_return_customer_scope_still_requires_financial_write_access(monkeypatch):
    import shop_policy

    permissions_seen = []

    async def live_customer_scope(_user, permission):
        permissions_seen.append(permission)
        return {"id": {"$in": ["customer-1"]}}

    monkeypatch.setattr(shop_policy, "customer_scope", live_customer_scope)
    user = {**active_user(), "grants": ["shop.returns.create"]}
    asyncio.run(shop_policy.portal_order_customer_scope(user, "shop.returns.create"))
    assert permissions_seen == ["finance.write"]
