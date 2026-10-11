"""Iteration 14: Customer360 extensions (migration/notifications/privacy/documents/legacy restrictions)."""

import json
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


def _headers(csrf: str | None = None, extra: dict[str, str] | None = None, json_content: bool = True) -> dict[str, str]:
    headers: dict[str, str] = {}
    if json_content:
        headers["Content-Type"] = "application/json"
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
def qa_state14():
    """Seed isolated iteration14 fixtures for migration/privacy/document tests."""
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]
    run = uuid.uuid4().hex[:8]
    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())

    customer_a = f"qa-it14-customer-a-{run}"
    customer_b = f"qa-it14-customer-b-{run}"
    for cid, idx in [(customer_a, "01"), (customer_b, "02")]:
        db.customers.insert_one(
            {
                "id": cid,
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "business_name": f"QA IT14 {idx} {run}",
                "name": f"QA IT14 {idx}",
                "email": f"qa.it14.customer.{idx}.{run}@example.com",
                "phone": "+35722001000",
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
            }
        )
        db.wallets.insert_one(
            {
                "id": f"qa-it14-wallet-{idx}-{run}",
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-01T00:00:00+00:00",
                "record_version": 1,
                "customer_id": cid,
                "available": 0,
                "reserved": 0,
            }
        )

    identities = {}
    for role, cid in (("finance", None), ("technician", None), ("customer_a", customer_a), ("customer_b", customer_b)):
        user_id = f"qa-it14-user-{role}-{run}"
        email = f"qa.it14.{role}.{run}@example.com"
        password = f"Qa!It14{role[:3]}{run}Strong123"
        secret = pyotp.random_base32()
        roles = ["customer"] if role.startswith("customer") else [role]
        customer_ids = [cid] if cid else []
        user_doc = {
            "id": user_id,
            "created_at": "2026-02-01T00:00:00+00:00",
            "updated_at": "2026-02-01T00:00:00+00:00",
            "record_version": 1,
            "name": f"QA IT14 {role}",
            "email": email,
            "password_hash": hasher.hash(password),
            "roles": roles,
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": customer_ids,
            "organization_id": customer_ids[0] if customer_ids else "rteq",
            "mfa_enabled": not role.startswith("customer"),
            "security_version": 0,
        }
        if not role.startswith("customer"):
            user_doc["mfa_secret"] = crypto.encrypt(secret.encode()).decode()
        db.users.insert_one(user_doc)
        identities[role] = {"id": user_id, "email": email, "password": password, "secret": secret}

    state = {
        "run": run,
        "mongo": mongo,
        "db": db,
        "customer_a": customer_a,
        "customer_b": customer_b,
        "users": identities,
    }
    yield state

    ids_like = {"$regex": f"qa-it14-.*-{run}$"}
    email_like = {"$regex": f"qa\\.it14\\..*\\.{run}@example\\.com$"}
    for col in (
        "sessions",
        "auth_challenges",
        "mfa_replays",
        "customer_contacts",
        "customer_tools",
        "update_licenses",
        "entitlements",
        "subscriptions",
        "customer_notes",
        "vehicles",
        "tickets",
        "ticket_messages",
        "file_orders",
        "funding_requests",
        "payments",
        "invoices",
        "wallet_entries",
        "notifications",
        "customer_documents",
        "customer_migration_review",
        "devices",
        "cron_runs",
        "remote_authorizations",
    ):
        db[col].delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.users.delete_many({"id": ids_like})
    db.users.delete_many({"email": email_like})
    db.wallets.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.customers.delete_many({"id": {"$in": [customer_a, customer_b]}})
    mongo.close()


@pytest.fixture(scope="module")
def superadmin_session14():
    """Reusable disposable superadmin login with CSRF/session cookies."""
    with open("/tmp/iteration7_ui_state.json", "r", encoding="utf-8") as handle:
        state = json.load(handle)
    email = "qa.it7.ui.superadmin.cd8121ec@example.com"
    password = "Qa!UIcd8121ecStrongPass123"
    secret = state["secret"]
    s = requests.Session()
    payload = _login(s, email, password, secret)
    return s, payload["csrf"]


def _role_session(qa_state14, role: str):
    user = qa_state14["users"][role]
    s = requests.Session()
    payload = _login(s, user["email"], user["password"], user.get("secret"))
    return s, payload["csrf"], user


# customer360_review.py: legacy-device-to-tool explicit mapping and conflict gates.
def test_migration_device_mapping_success_idempotency_and_cross_customer_rejection(superadmin_session14, qa_state14):
    session, csrf = superadmin_session14
    db = qa_state14["db"]
    cid = qa_state14["customer_a"]
    other_cid = qa_state14["customer_b"]
    run = qa_state14["run"]

    for tool_name, serial, customer_id in (("Tool A", f"IT14-SN-A-{run}", cid), ("Tool B", f"IT14-SN-B-{run}", cid), ("Tool C", f"IT14-SN-C-{run}", other_cid)):
        created = session.post(
            f"{API}/customers/{customer_id}/360/records/tools",
            json={
                "name": tool_name,
                "brand": "TOPDON",
                "product_id": None,
                "sku": "",
                "serial_number": serial,
                "internal_tool_id": "",
                "purchase_date": "",
                "purchase_reference": "",
                "selling_company": "RTEQ",
                "warranty_start": "",
                "warranty_end": "",
                "status": "active",
                "technician_group": "",
                "internal_notes": "",
                "remote_endpoints": [],
            },
            headers=_headers(csrf),
            timeout=30,
        )
        assert created.status_code == 200, created.text

    tools_a = session.get(f"{API}/customers/{cid}/360/records/tools", timeout=30).json()
    tools_b = session.get(f"{API}/customers/{other_cid}/360/records/tools", timeout=30).json()
    tool_a = tools_a[0]
    tool_b = tools_a[1]
    foreign_tool = tools_b[0]

    device_id = f"qa-it14-device-{run}"
    db.devices.insert_one({"id": device_id, "customer_id": cid, "name": "Legacy Host", "platform": "windows", "teamviewer_id": "123 456 789"})
    db.customer_migration_review.insert_one({"id": f"device:{device_id}", "customer_id": cid, "kind": "device", "source_id": device_id, "state": "pending", "reason": "legacy endpoint"})

    mapped = session.post(
        f"{API}/customers/{cid}/360/migration/devices/{device_id}",
        json={
            "tool_id": tool_a["id"],
            "reason": "Owner approved exact source mapping",
            "endpoint": {
                "id": device_id,
                "name": "Legacy Host",
                "platform": "windows",
                "teamviewer_id": "123 456 789",
                "device_identifier": "WIN-LEGACY",
                "preparation": "Approved",
                "enabled": True,
            },
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["endpoint_id"] == device_id

    listing = session.get(f"{API}/customers/{cid}/360/records/tools", timeout=30).json()
    mapped_tool = next(r for r in listing if r["id"] == tool_a["id"])
    endpoint = next(e for e in mapped_tool["remote_endpoints"] if e["id"] == device_id)
    assert endpoint["teamviewer_id"] == "123456789"

    retry = session.post(
        f"{API}/customers/{cid}/360/migration/devices/{device_id}",
        json={
            "tool_id": tool_a["id"],
            "reason": "Retry same approved mapping",
            "endpoint": {
                "id": device_id,
                "name": "Legacy Host",
                "platform": "windows",
                "teamviewer_id": "123456789",
                "device_identifier": "WIN-LEGACY",
                "preparation": "Approved",
                "enabled": True,
            },
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert retry.status_code == 200, retry.text
    assert retry.json().get("already_mapped") is True

    conflict = session.post(
        f"{API}/customers/{cid}/360/migration/devices/{device_id}",
        json={
            "tool_id": tool_b["id"],
            "reason": "Try mapping to another local tool",
            "endpoint": {
                "id": device_id,
                "name": "Legacy Host",
                "platform": "windows",
                "teamviewer_id": "123456789",
                "device_identifier": "WIN-LEGACY",
                "preparation": "Approved",
                "enabled": True,
            },
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "ALREADY_MAPPED"

    foreign = session.post(
        f"{API}/customers/{cid}/360/migration/devices/{device_id}",
        json={
            "tool_id": foreign_tool["id"],
            "reason": "Cross-customer mapping must fail",
            "endpoint": {
                "id": device_id,
                "name": "Legacy Host",
                "platform": "windows",
                "teamviewer_id": "123456789",
                "device_identifier": "WIN-LEGACY",
                "preparation": "Approved",
                "enabled": True,
            },
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert foreign.status_code == 404


# customer360_review.py: mapping endpoint is staff-only through settings/tools/remote permissions.
def test_migration_mapping_staff_only(qa_state14):
    customer_session, customer_csrf, _user = _role_session(qa_state14, "customer_a")
    cid = qa_state14["customer_a"]
    denied = customer_session.post(
        f"{API}/customers/{cid}/360/migration/devices/not-real",
        json={
            "tool_id": "nope",
            "reason": "Non staff attempt",
            "endpoint": {
                "id": "not-real",
                "name": "Legacy",
                "platform": "windows",
                "teamviewer_id": "123456789",
                "device_identifier": "",
                "preparation": "",
                "enabled": True,
            },
        },
        headers=_headers(customer_csrf),
        timeout=30,
    )
    assert denied.status_code == 403


# customer360_notifications.py: scheduled expiry auth/envelope, generation dedupe and read actions.
def test_expiry_notifications_generation_dedupe_and_read(superadmin_session14, qa_state14):
    session, csrf = superadmin_session14
    db = qa_state14["db"]
    cid = qa_state14["customer_a"]
    run = qa_state14["run"]
    now_dt = datetime.now(timezone.utc)

    tool = session.post(
        f"{API}/customers/{cid}/360/records/tools",
        json={
            "name": "Notify Tool",
            "brand": "Launch",
            "product_id": None,
            "sku": "",
            "serial_number": f"IT14-NOTIFY-{run}",
            "internal_tool_id": "",
            "purchase_date": "",
            "purchase_reference": "",
            "selling_company": "RTEQ",
            "warranty_start": "",
            "warranty_end": "",
            "status": "active",
            "technician_group": "",
            "internal_notes": "",
            "remote_endpoints": [],
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert tool.status_code == 200, tool.text

    starts = (now_dt - timedelta(days=10)).isoformat()
    ends = (now_dt + timedelta(days=7)).isoformat()
    support = session.post(
        f"{API}/customers/{cid}/360/records/support-licenses",
        json={
            "name": "Support Notify",
            "tool_id": tool.json()["id"],
            "license_type": "standard",
            "activation_reference": f"IT14-ALERT-{run}",
            "starts_at": starts,
            "ends_at": ends,
            "renewal_date": "",
            "status": "active",
            "renewal_price_minor": 0,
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
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert support.status_code == 200, support.text

    secret = BACKEND_ENV.get("WEBHOOK_CRON_SECRET")
    bad_auth = requests.post(
        f"{API}/cron/customer-expiry",
        json={"event": "schedule.triggered", "run_id": f"bad-{run}", "data": None},
        timeout=30,
    )
    assert bad_auth.status_code == 401

    bad_envelope = requests.post(
        f"{API}/cron/customer-expiry",
        json={"event": "bad.event", "run_id": f"bad-envelope-{run}", "data": None},
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        timeout=30,
    )
    assert bad_envelope.status_code == 400

    run1 = f"it14-notify-run1-{run}"
    run2 = f"it14-notify-run2-{run}"
    for run_id in (run1, run2):
        sent = requests.post(
            f"{API}/cron/customer-expiry",
            json={"event": "schedule.triggered", "run_id": run_id, "data": None},
            headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json", "x-webhook-id": run_id},
            timeout=30,
        )
        assert sent.status_code == 200, sent.text
        time.sleep(1.3)

    notices = session.get(f"{API}/customers/{cid}/360/notifications", timeout=30)
    assert notices.status_code == 200, notices.text
    rows = [r for r in notices.json() if r.get("license_id") == support.json()["id"] and r.get("days_remaining") == 7]
    assert len(rows) == 1

    notice_id = rows[0]["id"]
    read = session.post(
        f"{API}/customers/{cid}/360/notifications/{notice_id}/read",
        headers=_headers(csrf),
        timeout=30,
    )
    assert read.status_code == 200, read.text
    after = session.get(f"{API}/customers/{cid}/360/notifications", timeout=30).json()
    marked = next(r for r in after if r["id"] == notice_id)
    assert marked.get("read_by") and len(marked["read_by"]) >= 1


# customer360_finance.py: nonstaff finance view excludes internal draft/request/private fields.
def test_finance_privacy_boundary_for_customer_reads(superadmin_session14, qa_state14):
    admin_session, admin_csrf = superadmin_session14
    customer_session, _customer_csrf, _ = _role_session(qa_state14, "customer_a")
    cid = qa_state14["customer_a"]
    run = qa_state14["run"]

    draft = admin_session.post(
        f"{API}/customers/{cid}/360/finance/invoices",
        json={"currency": "EUR", "due_date": "", "notes": "admin-draft", "lines": [{"description": "L1", "quantity": 1, "unit_price_minor": 100, "discount_minor": 0, "tax_treatment": "pending_review"}]},
        headers=_headers(admin_csrf, {"Idempotency-Key": f"it14-invoice-{run}"}),
        timeout=30,
    )
    assert draft.status_code == 200, draft.text

    db = qa_state14["db"]
    db.invoices.update_one({"id": draft.json()["id"]}, {"$set": {"status": "issued", "amount_total_minor": 100, "internal_notes": "secret-admin", "notes": "customer-facing"}})
    db.invoices.insert_one(
        {
            "id": f"qa-it14-draft-hidden-{run}",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "record_version": 1,
            "customer_id": cid,
            "status": "draft",
            "currency": "EUR",
            "lines": [],
            "subtotal_minor": 0,
            "amount_total_minor": 0,
            "invoice_no": None,
            "notes": "internal-draft",
            "internal_notes": "secret",
        }
    )
    db.payments.insert_one(
        {
            "id": f"qa-it14-payment-pending-{run}",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "record_version": 1,
            "customer_id": cid,
            "status": "pending_verification",
            "amount_minor": 1234,
            "currency": "EUR",
            "notes": "pending-secret",
            "internal_notes": "pending-secret",
        }
    )
    db.funding_requests.insert_one(
        {
            "id": f"qa-it14-funding-{run}",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "record_version": 1,
            "customer_id": cid,
            "status": "awaiting_policy_review",
            "amount_tokens": 20,
            "method": "bank",
            "reference": "HIDDEN",
            "reason": "hidden",
        }
    )

    finance = customer_session.get(f"{API}/customers/{cid}/360/finance", timeout=30)
    assert finance.status_code == 200, finance.text
    body = finance.json()
    assert all(row.get("status") != "draft" for row in body["invoices"])
    assert all(row.get("status") in ("posted", "confirmed") for row in body["payments"])
    assert body["funding_requests"] == []
    for collection in ("invoices", "payments", "credit_notes", "wallet_entries"):
        for row in body[collection]:
            assert "internal_notes" not in row
            assert "reason" not in row
            assert "reviewed_by" not in row


# customer360_finance.py + policy: nonstaff cannot call finance mutations.
def test_finance_mutation_denied_for_customer_and_technician(qa_state14):
    cid = qa_state14["customer_a"]
    now_iso = datetime.now(timezone.utc).isoformat()
    for role in ("customer_a", "technician"):
        s, csrf, _ = _role_session(qa_state14, role)
        denied = s.post(
            f"{API}/customers/{cid}/360/finance/wallet-requests",
            json={
                "amount_tokens": 3,
                "payment_source": "customer_payment",
                "method": "bank",
                "reference": f"it14-denied-{role}",
                "transaction_date": now_iso,
                "reason": "deny",
                "notes": "",
                "invoice_decision": "skip",
                "invoice_id": None,
                "payment_id": None,
            },
            headers=_headers(csrf, {"Idempotency-Key": f"it14-denied-{role}-{qa_state14['run']}"}),
            timeout=30,
        )
        assert denied.status_code == 403


# customer360_documents.py: upload quarantine/download block + customer/finance scoping.
def test_document_upload_quarantine_and_visibility_rules(superadmin_session14, qa_state14):
    admin_session, admin_csrf = superadmin_session14
    customer_session, _customer_csrf, _ = _role_session(qa_state14, "customer_a")
    customer_b_session, _customer_b_csrf, _ = _role_session(qa_state14, "customer_b")
    finance_session, _finance_csrf, _ = _role_session(qa_state14, "finance")

    cid = qa_state14["customer_a"]
    payload = b"Iteration14 quarantine test file"
    upload = admin_session.post(
        f"{API}/customers/{cid}/360/documents",
        data={"category": "support", "visibility": "customer"},
        files={"file": ("it14.txt", payload, "text/plain")},
        headers=_headers(admin_csrf, json_content=False),
        timeout=60,
    )
    assert upload.status_code == 200, upload.text
    doc = upload.json()
    assert doc["status"] == "quarantined"

    download = admin_session.get(f"{API}/customers/{cid}/360/documents/{doc['id']}/download", timeout=30)
    assert download.status_code == 403
    assert download.json()["error"]["code"] == "DOCUMENT_QUARANTINED"

    customer_list = customer_session.get(f"{API}/customers/{cid}/360/documents", timeout=30)
    assert customer_list.status_code == 200, customer_list.text
    assert any(r["id"] == doc["id"] for r in customer_list.json())

    finance_list = finance_session.get(f"{API}/customers/{cid}/360/documents", timeout=30)
    assert finance_list.status_code == 200, finance_list.text
    assert all(r["category"] in ("invoice", "credit_note", "agreement", "payment") for r in finance_list.json())

    other_customer_access = customer_b_session.get(f"{API}/customers/{cid}/360/documents/{doc['id']}/download", timeout=30)
    assert other_customer_access.status_code in (403, 404)


# crm.py + ai_data.py: legacy paths delegated/blocked as required.
def test_legacy_and_unified_customer_paths(superadmin_session14, qa_state14):
    session, csrf = superadmin_session14
    cid = qa_state14["customer_a"]
    run = qa_state14["run"]

    legacy_device_post = session.post(
        f"{API}/customers/{cid}/records/devices",
        json={"name": "Legacy", "platform": "Windows", "teamviewer_id": "123456789"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert legacy_device_post.status_code == 410

    ai_create = session.post(
        f"{API}/ai/customers/{cid}/assets/tools",
        json={"brand": "B", "model": "M", "serial_number": f"IT14-AI-{run}", "purchase_date": "", "warranty_date": "", "support_status": "unknown", "technician_group": ""},
        headers=_headers(csrf),
        timeout=30,
    )
    assert ai_create.status_code == 410

    ai_update = session.put(
        f"{API}/ai/customers/{cid}/assets/tools/any",
        json={"brand": "B", "model": "M", "serial_number": f"IT14-AIU-{run}", "purchase_date": "", "warranty_date": "", "support_status": "unknown", "technician_group": ""},
        headers=_headers(csrf),
        timeout=30,
    )
    assert ai_update.status_code == 410

    tools = session.get(f"{API}/customers/{cid}/records/tools", timeout=30)
    assert tools.status_code == 200


# customer360_records.py contact portal permissions/disable boundary.
def test_contact_portal_restrictions_and_disable_access(superadmin_session14, qa_state14):
    admin_session, admin_csrf = superadmin_session14
    cid = qa_state14["customer_a"]
    customer_session, _customer_csrf, customer_user = _role_session(qa_state14, "customer_a")

    created = admin_session.post(
        f"{API}/customers/{cid}/360/records/contacts",
        json={
            "name": "Portal Contact",
            "first_name": "Portal",
            "last_name": "User",
            "email": f"portal.contact.{qa_state14['run']}@example.com",
            "phone": "",
            "mobile": "",
            "position": "",
            "language": "en",
            "primary": True,
            "billing": False,
            "technical": False,
            "transactional_email": True,
            "portal_user_id": customer_user["id"],
            "portal_enabled": True,
            "portal_permissions": ["customer.read", "message.read"],
        },
        headers=_headers(admin_csrf),
        timeout=30,
    )
    assert created.status_code == 200, created.text

    support_denied = customer_session.get(f"{API}/customers/{cid}/360/linked/support", timeout=30)
    assert support_denied.status_code in (403, 404)
    finance_denied = customer_session.get(f"{API}/customers/{cid}/360/finance", timeout=30)
    assert finance_denied.status_code in (403, 404)

    updated = admin_session.put(
        f"{API}/customers/{cid}/360/records/contacts/{created.json()['id']}",
        json={
            **{k: created.json().get(k) for k in ("name", "first_name", "last_name", "email", "phone", "mobile", "position", "language", "primary", "billing", "technical", "transactional_email", "portal_user_id", "portal_permissions")},
            "portal_enabled": False,
            "record_version": created.json()["record_version"],
        },
        headers=_headers(admin_csrf),
        timeout=30,
    )
    assert updated.status_code == 200, updated.text

    blocked = customer_session.get(f"{API}/customers/{cid}/360", timeout=30)
    assert blocked.status_code == 403
