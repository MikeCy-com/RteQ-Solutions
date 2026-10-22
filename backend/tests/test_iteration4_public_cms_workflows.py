"""Iteration 4 regression tests: public v2, editorial review, SEO, payments/remote/file safety gates."""

import os
import uuid
import time
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient


def _read_env(path: str) -> dict:
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


FRONT_ENV = _read_env("/app/frontend/.env")
BACK_ENV = dotenv_values("/app/backend/.env")
BASE_URL = FRONT_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"
APP_ORIGIN = (BACK_ENV.get("APP_ORIGIN") or "").rstrip("/")
BOOTSTRAP_TOKEN = BACK_ENV.get("BOOTSTRAP_TOKEN") or ""
OWNER_EMAIL = (BACK_ENV.get("OWNER_EMAIL") or "").lower()


@pytest.fixture(scope="session")
def state():
    suffix = uuid.uuid4().hex[:8]
    return {
        "suffix": suffix,
        "owner_password": f"QaOwner!{uuid.uuid4().hex[:20]}",
        "owner_user_id": None,
        "owner_csrf": "",
        "customer_a": {},
        "customer_b": {},
        "created": {
            "articles": [],
            "products": [],
            "tickets": [],
            "devices": [],
            "entitlements": [],
            "remote": [],
            "file_orders": [],
            "file_services": [],
            "file_assets": [],
            "users": [],
            "customers": [],
            "wallets": [],
            "sessions": [],
            "auth_challenges": [],
        },
    }


@pytest.fixture(scope="session")
def owner_session(state):
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})

    setup_status = s.get(f"{API}/auth/setup-status", timeout=30)
    assert setup_status.status_code == 200
    assert setup_status.json()["setup_required"] is True

    setup_resp = s.post(
        f"{API}/auth/setup",
        json={"token": BOOTSTRAP_TOKEN, "name": "QA Owner Validation", "password": state["owner_password"]},
        timeout=30,
    )
    assert setup_resp.status_code == 200
    challenge = setup_resp.json()
    code = pyotp.TOTP(challenge["secret"]).now()
    mfa_resp = s.post(f"{API}/auth/mfa", json={"challenge": challenge["challenge"], "code": code}, timeout=30)
    assert mfa_resp.status_code == 200
    state["owner_csrf"] = mfa_resp.json()["csrf"]

    me = s.get(f"{API}/auth/me", timeout=30)
    assert me.status_code == 200
    user = me.json()["user"]
    assert user["email"] == OWNER_EMAIL
    state["owner_user_id"] = user["id"]

    # Collect owner/session records for cleanup.
    mongo = MongoClient(BACK_ENV["MONGO_URL"])
    db = mongo[BACK_ENV["DB_NAME"]]
    state["created"]["users"].append(user["id"])
    state["created"]["sessions"].extend([x["id"] for x in db.sessions.find({"user_id": user["id"]}, {"_id": 0, "id": 1})])
    state["created"]["auth_challenges"].extend([x["id"] for x in db.auth_challenges.find({"user_id": user["id"]}, {"_id": 0, "id": 1})])
    mongo.close()
    return s


def _mut_headers(csrf: str):
    return {"Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": APP_ORIGIN}


def _register_customer(email: str, password: str, language: str):
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    payload = {
        "name": "QA Customer",
        "email": email,
        "password": password,
        "business_name": "QA Business",
        "language": language,
    }
    r = None
    for _ in range(3):
        r = s.post(f"{API}/auth/register", json=payload, timeout=30)
        if r.status_code != 429:
            break
        time.sleep(3)
    assert r is not None
    if r.status_code == 429:
        pytest.skip("Registration rate-limited by backend; skipping customer-dependent checks in this run.")
    assert r.status_code == 200
    payload = r.json()
    s.headers.update({"X-CSRF-Token": payload["csrf"], "Origin": APP_ORIGIN})
    return s, payload


@pytest.fixture(scope="session")
def customers(state):
    suffix = state["suffix"]
    a_email = f"qa.iter4.a.{suffix}@example.com"
    b_email = f"qa.iter4.b.{suffix}@example.com"
    a_session, a_payload = _register_customer(a_email, f"QaCustA!{uuid.uuid4().hex[:16]}", "en")
    b_session, b_payload = _register_customer(b_email, f"QaCustB!{uuid.uuid4().hex[:16]}", "el")

    state["customer_a"] = {"session": a_session, "user": a_payload["user"]}
    state["customer_b"] = {"session": b_session, "user": b_payload["user"]}
    state["created"]["users"].extend([a_payload["user"]["id"], b_payload["user"]["id"]])
    state["created"]["customers"].extend([a_payload["user"]["customer_ids"][0], b_payload["user"]["customer_ids"][0]])
    state["created"]["wallets"].extend([a_payload["user"]["customer_ids"][0], b_payload["user"]["customer_ids"][0]])
    return state["customer_a"], state["customer_b"]


def test_public_shop_knowledge_and_seo_basics():
    health = requests.get(f"{BASE_URL}/api/health", timeout=30)
    assert health.status_code == 200

    for route in ["/", "/shop", "/knowledge", "/products", "/training", "/support"]:
        r = requests.get(f"{BASE_URL}{route}", timeout=30)
        assert r.status_code == 200

    cfg = requests.get(f"{API}/public/config", timeout=30)
    assert cfg.status_code == 200
    nav_ids = {n["id"] for n in cfg.json()["public_nav"] if n.get("visible")}
    assert "knowledge" in nav_ids
    assert "products" in nav_ids

    robots = requests.get(f"{BASE_URL}/robots.txt", timeout=30)
    assert robots.status_code == 200
    assert "Sitemap:" in robots.text

    sitemap = requests.get(f"{BASE_URL}/sitemap.xml", timeout=30)
    assert sitemap.status_code == 200
    assert "<urlset" in sitemap.text

    unknown = requests.get(f"{BASE_URL}/definitely-missing-iter4", timeout=30)
    assert unknown.status_code == 404
    assert "Page not found" in unknown.text or "Η σελίδα δεν βρέθηκε" in unknown.text


def test_legacy_cms_mutations_return_410(owner_session, state):
    h = _mut_headers(state["owner_csrf"])
    live = requests.get(f"{API}/public/config", timeout=30)
    assert live.status_code == 200
    cfg = live.json()
    payloads = {
        "/cms/config": {
            "version": cfg["version"],
            "brand": cfg["brand"],
            "content": cfg["content"],
            "labels": cfg["labels"],
            "public_nav": cfg["public_nav"],
            "admin_nav": cfg["admin_nav"],
            "portal_nav": cfg["portal_nav"],
            "categories": cfg["categories"],
            "public_services": cfg["public_services"],
        },
        "/cms/pages": {"title": {"en": "x", "el": "x"}, "slug": "x", "body": {"en": "x", "el": "x"}, "status": "draft", "image": "", "seo_title": {"en": "", "el": ""}, "seo_description": {"en": "", "el": ""}},
        "/cms/products": {"name": {"en": "x", "el": "x"}, "description": {"en": "x", "el": "x"}, "sku": "QA-SKU", "brand": "QA", "price_minor": 0, "image": "", "status": "draft"},
    }
    for endpoint in ["/cms/config", "/cms/pages", "/cms/products"]:
        method = owner_session.put if endpoint == "/cms/config" else owner_session.post
        r = method(f"{API}{endpoint}", json=payloads[endpoint], headers=h, timeout=30)
        assert r.status_code == 410


def test_editorial_article_publish_withdraw_visibility(owner_session, state):
    h = _mut_headers(state["owner_csrf"])
    slug = f"qa-iter4-article-{state['suffix']}"
    create = owner_session.post(
        f"{API}/cms/entries/articles",
        json={
            "title": {"en": "QA article", "el": "QA άρθρο"},
            "slug": slug,
            "description": {"en": "desc", "el": "περιγραφή"},
            "body": {"en": "body", "el": "κείμενο"},
            "image": "",
            "alt": {"en": "", "el": ""},
            "seo_title": {"en": "", "el": ""},
            "seo_description": {"en": "", "el": ""},
            "noindex": True,
            "category": "qa",
            "source_url": "https://rteqsolutions.com/",
            "price_minor": 0,
            "sku": "",
            "brand": "",
            "purchase_mode": "enquiry",
            "order": 1,
            "tags": ["qa"],
            "revision": 1,
        },
        headers=h,
        timeout=30,
    )
    assert create.status_code == 200
    row = create.json()
    state["created"]["articles"].append(row["id"])

    # Draft is not public.
    missing = requests.get(f"{API}/public/content/articles/{slug}", timeout=30)
    assert missing.status_code == 404

    submit = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "submit", "revision": row["revision"], "reason": "QA submit"},
        headers=h,
        timeout=30,
    )
    assert submit.status_code == 200
    in_review = submit.json()

    publish = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "publish", "revision": in_review["revision"], "reason": "QA publish"},
        headers=h,
        timeout=30,
    )
    assert publish.status_code == 200
    live = requests.get(f"{API}/public/content/articles/{slug}", timeout=30)
    assert live.status_code == 200
    assert live.json()["slug"] == slug

    withdraw = owner_session.post(
        f"{API}/cms/entries/articles/{row['id']}/review",
        json={"action": "withdraw", "revision": publish.json()["revision"], "reason": "QA withdraw"},
        headers=h,
        timeout=30,
    )
    assert withdraw.status_code == 200
    after_withdraw = requests.get(f"{API}/public/content/articles/{slug}", timeout=30)
    assert after_withdraw.status_code == 404


def test_product_quote_rules_and_checkout_gate(owner_session, state):
    h = _mut_headers(state["owner_csrf"])

    def create_product(slug: str, mode: str, price_minor: int):
        r = owner_session.post(
            f"{API}/cms/entries/products",
            json={
                "title": {"en": "QA Product", "el": "QA Προϊόν"},
                "slug": slug,
                "description": {"en": "desc", "el": "περιγραφή"},
                "body": {"en": "body", "el": "κείμενο"},
                "image": "",
                "alt": {"en": "", "el": ""},
                "seo_title": {"en": "", "el": ""},
                "seo_description": {"en": "", "el": ""},
                "noindex": False,
                "category": "qa",
                "source_url": "",
                "price_minor": price_minor,
                "sku": "",
                "brand": "topdon",
                "purchase_mode": mode,
                "order": 1,
                "tags": [],
                "revision": 1,
            },
            headers=h,
            timeout=30,
        )
        assert r.status_code == 200
        row = r.json()
        state["created"]["products"].append(row["id"])

        s1 = owner_session.post(
            f"{API}/cms/entries/products/{row['id']}/review",
            json={"action": "submit", "revision": row["revision"], "reason": "QA submit"},
            headers=h,
            timeout=30,
        )
        assert s1.status_code == 200
        s2 = owner_session.post(
            f"{API}/cms/entries/products/{row['id']}/review",
            json={"action": "publish", "revision": s1.json()["revision"], "reason": "QA publish"},
            headers=h,
            timeout=30,
        )
        assert s2.status_code == 200
        return row["id"]

    purchasable_id = create_product(f"qa-buy-{state['suffix']}", "purchase", 15000)
    enquiry_id = create_product(f"qa-enquiry-{state['suffix']}", "enquiry", 0)

    good_quote = requests.post(f"{API}/shop/quote", json={"items": [{"product_id": purchasable_id, "quantity": 1}]}, timeout=30)
    assert good_quote.status_code == 200
    assert good_quote.json()["subtotal_minor"] == 15000

    enquiry_quote = requests.post(f"{API}/shop/quote", json={"items": [{"product_id": enquiry_id, "quantity": 1}]}, timeout=30)
    assert enquiry_quote.status_code == 409
    assert enquiry_quote.json()["error"]["code"] == "ENQUIRY_ONLY"

    bad_qty = requests.post(f"{API}/shop/quote", json={"items": [{"product_id": purchasable_id, "quantity": 200}]}, timeout=30)
    assert bad_qty.status_code == 422

    checkout = requests.post(f"{API}/payments/checkout", json={"items": [{"product_id": purchasable_id, "quantity": 1}]}, timeout=30)
    assert checkout.status_code == 401

    webhook = requests.post(f"{BASE_URL}/api/stripe/webhook", data=b"{}", headers={"stripe-signature": "fake"}, timeout=30)
    assert webhook.status_code in (400, 503)


def test_remote_consent_authorize_and_gate(owner_session, customers, state):
    h_owner = _mut_headers(state["owner_csrf"])
    cust_a, cust_b = customers
    cust_a_id = cust_a["user"]["customer_ids"][0]

    start = datetime.now(timezone.utc) - timedelta(days=1)
    end = datetime.now(timezone.utc) + timedelta(days=30)
    ent = owner_session.post(
        f"{API}/customers/{cust_a_id}/records/entitlements",
        json={"name": "QA Entitlement", "starts_at": start.isoformat(), "ends_at": end.isoformat(), "status": "active", "tier": "gold"},
        headers=h_owner,
        timeout=30,
    )
    assert ent.status_code == 200
    state["created"]["entitlements"].append(ent.json()["id"])

    dev = owner_session.post(
        f"{API}/customers/{cust_a_id}/records/devices",
        json={"name": "QA Device", "platform": "windows", "teamviewer_id": "tv-qa"},
        headers=h_owner,
        timeout=30,
    )
    assert dev.status_code == 200
    device_id = dev.json()["id"]
    state["created"]["devices"].append(device_id)

    ticket = cust_a["session"].post(
        f"{API}/support/tickets",
        json={"subject": "QA remote issue", "description": "Need attended support", "category": "technical", "priority": "normal"},
        timeout=30,
    )
    assert ticket.status_code == 200
    ticket_id = ticket.json()["id"]
    state["created"]["tickets"].append(ticket_id)

    req = cust_a["session"].post(
        f"{API}/remote/requests",
        json={"ticket_id": ticket_id, "device_id": device_id, "mode": "attended", "purpose": "Investigate issue"},
        timeout=30,
    )
    assert req.status_code == 200
    req_id = req.json()["id"]
    state["created"]["remote"].append(req_id)

    # Wrong customer cannot consent.
    wrong = cust_b["session"].post(f"{API}/remote/requests/{req_id}/consent", json={"consent": True, "version": "remote-consent-v1"}, timeout=30)
    assert wrong.status_code in (403, 404)

    consent = cust_a["session"].post(f"{API}/remote/requests/{req_id}/consent", json={"consent": True, "version": "remote-consent-v1"}, timeout=30)
    assert consent.status_code == 200
    assert consent.json()["state"] == "ready"

    claim = owner_session.post(f"{API}/remote/requests/{req_id}/claim", headers=h_owner, timeout=30)
    assert claim.status_code == 200
    authz = owner_session.post(f"{API}/remote/requests/{req_id}/authorize", headers=h_owner, timeout=30)
    assert authz.status_code == 200
    start_blocked = owner_session.post(f"{API}/remote/requests/{req_id}/start", headers=h_owner, timeout=30)
    assert start_blocked.status_code == 503
    assert start_blocked.json()["error"]["code"] == "REMOTE_NOT_CONFIGURED"

    revoke = cust_a["session"].post(f"{API}/remote/requests/{req_id}/revoke", timeout=30)
    assert revoke.status_code == 200
    restart = owner_session.post(f"{API}/remote/requests/{req_id}/start", headers=h_owner, timeout=30)
    assert restart.status_code == 409

    unattended = cust_a["session"].post(
        f"{API}/remote/requests",
        json={"ticket_id": ticket_id, "device_id": device_id, "mode": "unattended", "purpose": "Attempt unattended"},
        timeout=30,
    )
    assert unattended.status_code == 409
    assert unattended.json()["error"]["code"] == "ENROLLMENT_REQUIRED"


def test_file_workflow_safety_gates(owner_session, customers, state):
    h_owner = _mut_headers(state["owner_csrf"])
    cust_a, cust_b = customers

    svc = owner_session.post(
        f"{API}/file-services",
        json={
            "name": {"en": "QA Tune", "el": "QA Tune"},
            "description": {"en": "desc", "el": "desc"},
            "token_price": 50,
            "category": "qa",
            "status": "active",
            "requires_file": False,
            "fields": [],
        },
        headers=h_owner,
        timeout=30,
    )
    assert svc.status_code == 200
    svc_id = svc.json()["id"]
    state["created"]["file_services"].append(svc_id)

    order = cust_a["session"].post(
        f"{API}/file-orders",
        json={"service_ids": [svc_id], "vehicle": "QA Vehicle", "ecu": "ECU", "notes": "draft cancel", "answers": {}},
        timeout=30,
    )
    assert order.status_code == 200
    order_id = order.json()["id"]
    state["created"]["file_orders"].append(order_id)

    question = owner_session.post(
        f"{API}/file-orders/{order_id}/messages",
        json={"kind": "information_request", "body": "Please confirm the ECU label."},
        headers=h_owner,
        timeout=30,
    )
    assert question.status_code == 200, question.text
    question_id = question.json()["id"]
    internal = owner_session.post(
        f"{API}/file-orders/{order_id}/messages",
        json={"kind": "internal_note", "body": "Internal QA note."},
        headers=h_owner,
        timeout=30,
    )
    assert internal.status_code == 200
    portal_thread = cust_a["session"].get(f"{API}/file-orders/{order_id}/messages", timeout=30)
    assert portal_thread.status_code == 200
    assert portal_thread.json()["action_required"] == 1
    assert [m["id"] for m in portal_thread.json()["messages"]] == [question_id]
    wrong_customer = cust_b["session"].get(f"{API}/file-orders/{order_id}/messages", timeout=30)
    assert wrong_customer.status_code in (403, 404)
    internal_attempt = cust_a["session"].post(
        f"{API}/file-orders/{order_id}/messages",
        json={"kind": "internal_note", "body": "Should not be allowed."},
        timeout=30,
    )
    assert internal_attempt.status_code == 403
    notices = cust_a["session"].get(f"{API}/portal/notifications", timeout=30)
    assert notices.status_code == 200
    assert any(n["kind"] == "file_order_question" and n["order_id"] == order_id for n in notices.json())
    reply = cust_a["session"].post(
        f"{API}/file-orders/{order_id}/messages",
        json={"kind": "reply", "reply_to_id": question_id, "body": "The ECU label is readable."},
        timeout=30,
    )
    assert reply.status_code == 200, reply.text
    answered_thread = cust_a["session"].get(f"{API}/file-orders/{order_id}/messages", timeout=30)
    assert answered_thread.status_code == 200
    assert answered_thread.json()["action_required"] == 0
    assert next(m for m in answered_thread.json()["messages"] if m["id"] == question_id)["answered"] is True
    duplicate_reply = cust_a["session"].post(
        f"{API}/file-orders/{order_id}/messages",
        json={"kind": "reply", "reply_to_id": question_id, "body": "A second answer."},
        timeout=30,
    )
    assert duplicate_reply.status_code == 409
    staff_thread = owner_session.get(f"{API}/file-orders/{order_id}/messages", headers=h_owner, timeout=30)
    assert staff_thread.status_code == 200
    assert any(m["kind"] == "internal_note" for m in staff_thread.json()["messages"])

    submit = cust_a["session"].post(f"{API}/file-orders/{order_id}/submit", json={}, timeout=30)
    assert submit.status_code == 409, submit.text
    assert submit.json()["error"]["code"] == "FITMENT_REVIEW_REQUIRED"

    cancel = cust_a["session"].post(f"{API}/file-orders/{order_id}/cancel", json={"reason": "No longer needed"}, timeout=30)
    assert cancel.status_code == 200

    bad_refund = cust_a["session"].post(
        f"{API}/file-orders/{order_id}/refunds",
        json={"item_id": "bad-item", "amount_tokens": 10, "reason": "Too much"},
        timeout=30,
    )
    assert bad_refund.status_code == 409


@pytest.fixture(scope="session", autouse=True)
def cleanup(state):
    yield
    mongo = MongoClient(BACK_ENV["MONGO_URL"])
    db = mongo[BACK_ENV["DB_NAME"]]
    created = state["created"]

    # A second registration can be rate-limited after the first succeeds. Track only
    # the exact identities generated by THIS run even if the fixture was interrupted.
    for letter in ('a', 'b'):
        email=f"qa.iter4.{letter}.{state['suffix']}@example.com"
        partial=db.users.find_one({'email':email,'name':'QA Customer'})
        if partial:
            created['users'].append(partial['id'])
            created['customers'].extend(partial.get('customer_ids',[]))
            created['wallets'].extend(partial.get('customer_ids',[]))

    if created["remote"]:
        db.remote_authorizations.delete_many({"id": {"$in": created["remote"]}})
        db.remote_session_events.delete_many({"remote_request_id": {"$in": created["remote"]}})
    if created["tickets"]:
        db.tickets.delete_many({"id": {"$in": created["tickets"]}})
        db.ticket_messages.delete_many({"ticket_id": {"$in": created["tickets"]}})
    if created["devices"]:
        db.devices.delete_many({"id": {"$in": created["devices"]}})
    if created["entitlements"]:
        db.entitlements.delete_many({"id": {"$in": created["entitlements"]}})

    if created["file_assets"]:
        db.file_assets.delete_many({"id": {"$in": created["file_assets"]}})
    if created["file_orders"]:
        db.file_order_messages.delete_many({"order_id": {"$in": created["file_orders"]}})
        db.notifications.delete_many({"order_id": {"$in": created["file_orders"]}})
        db.file_orders.delete_many({"id": {"$in": created["file_orders"]}})
    if created["file_services"]:
        db.file_services.delete_many({"id": {"$in": created["file_services"]}})

    if created["articles"]:
        db.articles.delete_many({"id": {"$in": created["articles"]}})
    if created["products"]:
        db.products.delete_many({"id": {"$in": created["products"]}})

    if created["sessions"]:
        db.sessions.delete_many({"id": {"$in": created["sessions"]}})
    if created["auth_challenges"]:
        db.auth_challenges.delete_many({"id": {"$in": created["auth_challenges"]}})
    if created["users"]:
        db.users.delete_many({"id": {"$in": created["users"]}})
    if created["customers"]:
        db.customers.delete_many({"id": {"$in": created["customers"]}})
    if created["wallets"]:
        db.wallets.delete_many({"customer_id": {"$in": created["wallets"]}})

    mongo.close()
