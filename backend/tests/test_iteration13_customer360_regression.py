"""Iteration 13: Customer360 API regression focused on auth/session, permissions and core records."""

import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
import requests
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pymongo import MongoClient


def _read_env_file(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"')
    return values


FRONTEND_ENV = _read_env_file("/app/frontend/.env")
BACKEND_ENV = dotenv_values("/app/backend/.env")
BASE_URL = FRONTEND_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"
APP_ORIGIN = (BACKEND_ENV.get("APP_ORIGIN") or "").rstrip("/")


def _headers(csrf: str | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if csrf:
        headers["X-CSRF-Token"] = csrf
        headers["Origin"] = APP_ORIGIN
    if extra:
        headers.update(extra)
    return headers


def _fresh_totp(secret: str) -> str:
    return pyotp.TOTP(secret).now()


def _login(session: requests.Session, email: str, password: str, secret: str | None = None) -> dict:
    login = session.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert login.status_code == 200, login.text
    data = login.json()
    if data.get("mfa_required"):
        assert secret, "MFA-required account needs secret"
        for attempt in range(3):
            code = _fresh_totp(secret)
            verify = session.post(
                f"{API}/auth/mfa",
                json={"challenge": data["challenge"], "code": code},
                timeout=30,
            )
            if verify.status_code == 200:
                data = verify.json()
                break
            body = verify.json()
            if body.get("error", {}).get("code") == "CODE_USED" and attempt < 2:
                time.sleep(31)
                continue
            assert verify.status_code == 200, verify.text
    assert data.get("user")
    assert isinstance(data.get("csrf"), str) and data["csrf"]
    return data


@pytest.fixture(scope="module")
def qa_state():
    """Exact-ID seeded QA identities and customers for isolated Customer360 verification."""
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]
    run = uuid.uuid4().hex[:8]

    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())

    customer_a = f"qa-it13-customer-a-{run}"
    customer_b = f"qa-it13-customer-b-{run}"
    db.customers.insert_many(
        [
            {
                "id": customer_a,
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "business_name": f"QA IT13 A {run}",
                "name": "QA Customer A",
                "email": f"qa.it13.customer.a.{run}@example.com",
                "phone": "+35722001001",
                "country_code": "CY",
                "city": "Nicosia",
                "customer_type": "business",
                "status": "active",
                "owner_org_id": "rteq",
                "source": "qa_fixture",
                "vat_number": "",
                "marketing_consent": False,
                "onboarding_state": "ready",
                "portal_enabled": True,
                "support_enabled": True,
                "file_services_enabled": True,
                "wallet_enabled": True,
                "notification_in_app": True,
            },
            {
                "id": customer_b,
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "business_name": f"QA IT13 B {run}",
                "name": "QA Customer B",
                "email": f"qa.it13.customer.b.{run}@example.com",
                "phone": "+35722001002",
                "country_code": "CY",
                "city": "Limassol",
                "customer_type": "business",
                "status": "active",
                "owner_org_id": "rteq",
                "source": "qa_fixture",
                "vat_number": "",
                "marketing_consent": False,
                "onboarding_state": "ready",
                "portal_enabled": True,
                "support_enabled": True,
                "file_services_enabled": True,
                "wallet_enabled": True,
                "notification_in_app": True,
            },
        ]
    )
    db.wallets.insert_many(
        [
            {
                "id": f"qa-it13-wallet-a-{run}",
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "customer_id": customer_a,
                "available": 0,
                "reserved": 0,
            },
            {
                "id": f"qa-it13-wallet-b-{run}",
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "customer_id": customer_b,
                "available": 0,
                "reserved": 0,
            },
        ]
    )

    identities = {}
    for role in ("finance", "technician", "customer"):
        user_id = f"qa-it13-user-{role}-{run}"
        email = f"qa.it13.{role}.{run}@example.com"
        password = f"Qa!It13{role[:3]}{run}Strong123"
        secret = pyotp.random_base32()
        roles = ["customer"] if role == "customer" else [role]
        customer_ids = [customer_a] if role == "customer" else []

        user_doc = {
            "id": user_id,
            "created_at": "2026-02-01T00:00:00+00:00",
            "updated_at": "2026-02-01T00:00:00+00:00",
            "record_version": 1,
            "name": f"QA IT13 {role.title()} User",
            "email": email,
            "password_hash": hasher.hash(password),
            "roles": roles,
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": customer_ids,
            "organization_id": customer_ids[0] if customer_ids else "rteq",
            "mfa_enabled": role != "customer",
            "security_version": 0,
            "email_verified": False,
        }
        if role != "customer":
            user_doc["mfa_secret"] = crypto.encrypt(secret.encode()).decode()
        db.users.insert_one(user_doc)

        identities[role] = {
            "id": user_id,
            "email": email,
            "password": password,
            "secret": secret,
        }

    db.file_services.insert_one(
        {
            "id": f"qa-it13-service-{run}",
            "created_at": "2026-02-01T00:00:00+00:00",
            "updated_at": "2026-02-01T00:00:00+00:00",
            "record_version": 1,
            "name": {"en": "QA IT13 Dyno", "el": "QA IT13 Dyno"},
            "description": {"en": "QA service", "el": "QA service"},
            "token_price": 20,
            "category": "qa",
            "status": "active",
            "requires_file": False,
            "fields": [
                {"key": "fuel", "label": {"en": "Fuel", "el": "Fuel"}, "type": "text", "required": True}
            ],
            "created_by": "qa-it13-seed",
        }
    )

    state = {
        "run": run,
        "mongo": mongo,
        "db": db,
        "customer_a": customer_a,
        "customer_b": customer_b,
        "users": identities,
        "service_id": f"qa-it13-service-{run}",
    }

    yield state

    ids_like = {"$regex": f"qa-it13-.*-{run}$"}
    emails_like = {"$regex": f"qa\\.it13\\..*\\.{run}@example\\.com$"}

    db.sessions.delete_many({"user_id": ids_like})
    db.auth_challenges.delete_many({"user_id": ids_like})
    db.users.delete_many({"id": ids_like})
    db.customer_contacts.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.customer_tools.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.update_licenses.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.entitlements.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.subscriptions.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.customer_notes.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.vehicles.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.tickets.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.ticket_messages.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.file_orders.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.funding_requests.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.payments.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.invoices.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.wallet_entries.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.notifications.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.file_services.delete_many({"id": state["service_id"]})
    db.wallets.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.customers.delete_many({"id": {"$in": [customer_a, customer_b]}})
    db.users.delete_many({"email": emails_like})
    mongo.close()


@pytest.fixture(scope="module")
def superadmin_session():
    """Auth module coverage: reusable disposable superadmin login with CSRF."""
    state_path = "/tmp/iteration7_ui_state.json"
    with open(state_path, "r", encoding="utf-8") as handle:
        state = json.load(handle)
    email = "qa.it7.ui.superadmin.cd8121ec@example.com"
    password = "Qa!UIcd8121ecStrongPass123"
    secret = state["secret"]

    s = requests.Session()
    payload = _login(s, email, password, secret)
    return s, payload["csrf"]


def _role_session(qa_state, role: str):
    user = qa_state["users"][role]
    s = requests.Session()
    payload = _login(s, user["email"], user["password"], user.get("secret"))
    return s, payload["csrf"]


# Customer360 overview + domain/nav coverage.
def test_overview_returns_exact_15_domains_for_superadmin(superadmin_session, qa_state):
    session, _csrf = superadmin_session
    cid = qa_state["customer_a"]
    response = session.get(f"{API}/customers/{cid}/360", timeout=30)
    assert response.status_code == 200, response.text
    data = response.json()
    domains = data["domains"]
    assert len(domains) == 15
    assert len(set(domains)) == 15
    assert "tools" in domains and "licenses" in domains and "settings" in domains


# Tool register/edit/duplicate and remote endpoint validation coverage.
def test_tool_create_edit_and_duplicate_serial_protection(superadmin_session, qa_state):
    session, csrf = superadmin_session
    cid = qa_state["customer_a"]
    tool_url = f"{API}/customers/{cid}/360/records/tools"

    base = {
        "name": "TOPDON Phoenix",
        "brand": "TOPDON",
        "product_id": None,
        "sku": "",
        "internal_tool_id": "",
        "purchase_date": "",
        "purchase_reference": "",
        "selling_company": "RTEQ",
        "warranty_start": "",
        "warranty_end": "",
        "status": "active",
        "technician_group": "",
        "internal_notes": "",
    }
    first = {
        **base,
        "serial_number": f"IT13-SN-A-{qa_state['run']}",
        "remote_endpoints": [
            {
                "id": None,
                "name": "Laptop A",
                "platform": "windows",
                "teamviewer_id": "123 456 789",
                "device_identifier": "WIN-A",
                "preparation": "",
                "enabled": True,
            }
        ],
    }
    second = {
        **base,
        "serial_number": f"IT13-SN-B-{qa_state['run']}",
        "remote_endpoints": [
            {
                "id": None,
                "name": "Tablet B",
                "platform": "android",
                "teamviewer_id": "987 654 321",
                "device_identifier": "AND-B",
                "preparation": "",
                "enabled": True,
            }
        ],
    }

    create_1 = session.post(tool_url, json=first, headers=_headers(csrf), timeout=30)
    create_2 = session.post(tool_url, json=second, headers=_headers(csrf), timeout=30)
    assert create_1.status_code == 200, create_1.text
    assert create_2.status_code == 200, create_2.text
    tool_1 = create_1.json()
    tool_2 = create_2.json()
    assert tool_1["serial_number"] != tool_2["serial_number"]
    assert tool_1["remote_endpoints"][0]["platform"] == "windows"
    assert tool_2["remote_endpoints"][0]["platform"] == "android"

    dup = session.post(tool_url, json={**base, "serial_number": first["serial_number"], "remote_endpoints": []}, headers=_headers(csrf), timeout=30)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_TOOL"

    clean_endpoints = [
        {
            "id": ep.get("id"),
            "name": ep.get("name", "Endpoint"),
            "platform": ep.get("platform", "windows"),
            "teamviewer_id": ep.get("teamviewer_id", "123456"),
            "device_identifier": ep.get("device_identifier", ""),
            "preparation": ep.get("preparation", ""),
            "enabled": ep.get("enabled", True),
        }
        for ep in tool_1.get("remote_endpoints", [])
    ]

    edited = {
        "record_version": tool_1["record_version"],
        "name": tool_1["name"],
        "brand": tool_1["brand"],
        "product_id": tool_1.get("product_id"),
        "sku": tool_1.get("sku", ""),
        "serial_number": tool_1["serial_number"],
        "internal_tool_id": tool_1.get("internal_tool_id", ""),
        "purchase_date": tool_1.get("purchase_date", ""),
        "purchase_reference": tool_1.get("purchase_reference", ""),
        "selling_company": tool_1.get("selling_company", ""),
        "warranty_start": tool_1.get("warranty_start", ""),
        "warranty_end": tool_1.get("warranty_end", ""),
        "status": tool_1.get("status", "active"),
        "technician_group": tool_1.get("technician_group", ""),
        "internal_notes": "edited only tool 1",
        "remote_endpoints": clean_endpoints,
    }
    update = session.put(
        f"{tool_url}/{tool_1['id']}",
        json=edited,
        headers=_headers(csrf),
        timeout=30,
    )
    assert update.status_code == 200, update.text

    listing = session.get(tool_url, timeout=30)
    rows = listing.json()
    t1 = next(r for r in rows if r["id"] == tool_1["id"])
    t2 = next(r for r in rows if r["id"] == tool_2["id"])
    assert t1["internal_notes"] == "edited only tool 1"
    assert t2.get("internal_notes", "") != "edited only tool 1"


# License independence, lifecycle and duplicate-active prevention coverage.
def test_update_and_support_license_independence_and_duplicate_prevention(superadmin_session, qa_state):
    session, csrf = superadmin_session
    cid = qa_state["customer_a"]
    tools = session.get(f"{API}/customers/{cid}/360/records/tools", timeout=30).json()
    tool_id = tools[0]["id"]

    now_dt = datetime.now(timezone.utc)
    past_start = (now_dt - timedelta(days=90)).isoformat()
    past_end = (now_dt - timedelta(days=1)).isoformat()
    future_start = (now_dt - timedelta(days=2)).isoformat()
    future_end = (now_dt + timedelta(days=40)).isoformat()

    update_payload = {
        "name": "Topdon Update",
        "tool_id": tool_id,
        "license_type": "standard",
        "activation_reference": "UA-IT13-1",
        "starts_at": past_start,
        "ends_at": past_end,
        "renewal_date": "",
        "status": "expired",
        "renewal_price_minor": 1000,
        "currency": "EUR",
        "purchase_reference": "",
        "internal_notes": "",
        "categories": ["technical"],
        "remote_eligible": False,
        "conditions": "",
        "provider": "",
        "billing_frequency": "annual",
        "cancellation_details": "",
        "alert_days": [30, 14, 7],
    }
    support_payload = {
        **update_payload,
        "name": "Support Plan A",
        "activation_reference": "SA-IT13-1",
        "starts_at": future_start,
        "ends_at": future_end,
        "status": "active",
        "categories": ["technical", "remote"],
        "remote_eligible": True,
    }

    up = session.post(
        f"{API}/customers/{cid}/360/records/updates",
        json=update_payload,
        headers=_headers(csrf),
        timeout=30,
    )
    sp = session.post(
        f"{API}/customers/{cid}/360/records/support-licenses",
        json=support_payload,
        headers=_headers(csrf),
        timeout=30,
    )
    assert up.status_code == 200, up.text
    assert sp.status_code == 200, sp.text

    updates = session.get(f"{API}/customers/{cid}/360/records/updates", timeout=30).json()
    supports = session.get(f"{API}/customers/{cid}/360/records/support-licenses", timeout=30).json()
    assert any(r["effective_status"] == "expired" for r in updates)
    assert any(r["effective_status"] == "active" for r in supports)

    active_update = {
        **update_payload,
        "name": "Topdon Update Active",
        "activation_reference": "UA-IT13-2",
        "starts_at": future_start,
        "ends_at": (now_dt + timedelta(days=20)).isoformat(),
        "status": "active",
    }
    create_active = session.post(
        f"{API}/customers/{cid}/360/records/updates",
        json=active_update,
        headers=_headers(csrf),
        timeout=30,
    )
    assert create_active.status_code == 200, create_active.text

    dup_active = session.post(
        f"{API}/customers/{cid}/360/records/updates",
        json={**active_update, "activation_reference": "UA-IT13-3"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert dup_active.status_code == 409
    assert dup_active.json()["error"]["code"] == "DUPLICATE_LICENSE"


# Support entitlement gate and sales exemption coverage.
def test_ticket_entitlement_gate_blocks_technical_and_allows_sales(superadmin_session, qa_state):
    session, csrf = superadmin_session
    cid = qa_state["customer_b"]
    technical = session.post(
        f"{API}/support/tickets",
        json={
            "customer_id": cid,
            "subject": "Technical blocked",
            "description": "Need technical help",
            "category": "technical",
            "priority": "normal",
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert technical.status_code == 409
    assert technical.json()["error"]["code"] == "ENTITLEMENT_REQUIRED"

    sales = session.post(
        f"{API}/support/tickets",
        json={
            "customer_id": cid,
            "subject": "Sales question",
            "description": "Need quote",
            "category": "sales",
            "priority": "normal",
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert sales.status_code == 200, sales.text
    assert sales.json()["category"] == "sales"


# Notes isolation and portal/staff boundary coverage.
def test_private_notes_denied_for_customer_and_cross_customer_isolation(superadmin_session, qa_state):
    admin_session, admin_csrf = superadmin_session
    cid = qa_state["customer_a"]
    note = admin_session.post(
        f"{API}/customers/{cid}/360/records/notes",
        json={"text": "Private IT13 note", "category": "qa", "priority": "normal", "pinned": True},
        headers=_headers(admin_csrf),
        timeout=30,
    )
    assert note.status_code == 200, note.text

    customer_session, _customer_csrf = _role_session(qa_state, "customer")
    own_notes = customer_session.get(f"{API}/customers/{qa_state['customer_a']}/360/records/notes", timeout=30)
    assert own_notes.status_code in (403, 404)

    other_customer = customer_session.get(f"{API}/customers/{qa_state['customer_b']}/360", timeout=30)
    assert other_customer.status_code == 404


# Vehicle ownership checks when linking to ticket/file-order coverage.
def test_foreign_vehicle_id_rejected_for_ticket_and_file_order(superadmin_session, qa_state):
    session, csrf = superadmin_session
    vehicle = session.post(
        f"{API}/customers/{qa_state['customer_a']}/360/records/vehicles",
        json={
            "make": "VW",
            "model": "Golf",
            "year": 2020,
            "engine": "2.0",
            "fuel_type": "diesel",
            "vin": "WVWZZZ1KZ6W000001",
            "technical_details": "",
            "internal_notes": "",
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert vehicle.status_code == 200, vehicle.text
    foreign_vehicle_id = vehicle.json()["id"]

    bad_ticket = session.post(
        f"{API}/support/tickets",
        json={
            "customer_id": qa_state["customer_b"],
            "subject": "Bad vehicle relation",
            "description": "vehicle mismatch",
            "category": "sales",
            "priority": "normal",
            "vehicle_id": foreign_vehicle_id,
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert bad_ticket.status_code == 404

    bad_order = session.post(
        f"{API}/file-orders",
        json={
            "customer_id": qa_state["customer_b"],
            "vehicle_id": foreign_vehicle_id,
            "vehicle": "VW Golf",
            "ecu": "EDC17",
            "notes": "",
            "service_ids": [qa_state["service_id"]],
            "answers": {f"{qa_state['service_id']}:fuel": "diesel"},
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert bad_order.status_code == 404
    assert bad_order.json()["error"]["code"] == "NOT_FOUND"


# Finance RBAC and idempotent request handling coverage.
def test_finance_permissions_and_idempotency_rules(superadmin_session, qa_state):
    technician_session, tech_csrf = _role_session(qa_state, "technician")
    tech_read = technician_session.get(f"{API}/customers/{qa_state['customer_a']}/360/finance", timeout=30)
    assert tech_read.status_code == 403

    customer_session, customer_csrf = _role_session(qa_state, "customer")
    customer_write = customer_session.post(
        f"{API}/customers/{qa_state['customer_a']}/360/finance/wallet-requests",
        json={
            "amount_tokens": 10,
            "payment_source": "customer_payment",
            "method": "bank",
            "reference": "CUST-BLOCKED-001",
            "transaction_date": datetime.now(timezone.utc).isoformat(),
            "reason": "blocked",
            "notes": "",
            "invoice_decision": "skip",
            "invoice_id": None,
            "payment_id": None,
        },
        headers=_headers(customer_csrf, {"Idempotency-Key": f"it13-customer-block-{qa_state['run']}"}),
        timeout=30,
    )
    assert customer_write.status_code == 403

    finance_session, finance_csrf = _role_session(qa_state, "finance")

    payment_body = {
        "amount_minor": 5000,
        "currency": "EUR",
        "payment_date": datetime.now(timezone.utc).isoformat(),
        "method": "bank",
        "reference": "FIN-IT13-001",
        "invoice_id": None,
        "notes": "pending verification",
    }
    idem = f"it13-payment-{qa_state['run']}"
    first = finance_session.post(
        f"{API}/customers/{qa_state['customer_a']}/360/finance/payments",
        json=payment_body,
        headers=_headers(finance_csrf, {"Idempotency-Key": idem}),
        timeout=30,
    )
    assert first.status_code == 200, first.text
    first_data = first.json()
    assert first_data["status"] == "pending_verification"

    replay = finance_session.post(
        f"{API}/customers/{qa_state['customer_a']}/360/finance/payments",
        json=payment_body,
        headers=_headers(finance_csrf, {"Idempotency-Key": idem}),
        timeout=30,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first_data["id"]

    conflict = finance_session.post(
        f"{API}/customers/{qa_state['customer_a']}/360/finance/payments",
        json={**payment_body, "amount_minor": 7777},
        headers=_headers(finance_csrf, {"Idempotency-Key": idem}),
        timeout=30,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "REQUEST_CONFLICT"

    wallet = finance_session.get(f"{API}/customers/{qa_state['customer_a']}/360/finance", timeout=30)
    assert wallet.status_code == 200, wallet.text
    assert wallet.json()["wallet"]["available"] == 0


# Scheduled expiry webhook auth/envelope and dedupe behavior coverage.
def test_customer_expiry_cron_auth_and_dedupe():
    secret = BACKEND_ENV.get("WEBHOOK_CRON_SECRET")
    assert secret

    bad = requests.post(
        f"{API}/cron/customer-expiry",
        json={"event": "schedule.triggered", "run_id": "it13-bad", "data": None},
        timeout=30,
    )
    assert bad.status_code == 401

    run_id = f"it13-run-{uuid.uuid4().hex[:8]}"
    headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
    good = requests.post(
        f"{API}/cron/customer-expiry",
        json={"event": "schedule.triggered", "run_id": run_id, "data": None},
        headers=headers,
        timeout=30,
    )
    assert good.status_code == 200, good.text
    assert good.json()["accepted"] is True

    duplicate = requests.post(
        f"{API}/cron/customer-expiry",
        json={"event": "schedule.triggered", "run_id": run_id, "data": None},
        headers=headers,
        timeout=30,
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json().get("duplicate") is True
