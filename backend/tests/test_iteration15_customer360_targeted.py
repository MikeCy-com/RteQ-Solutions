"""Iteration 15 targeted regressions: remote boundary hardening, dealer matrix, technician scope, notifications read-state."""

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


def _headers(csrf: str | None = None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if csrf:
        headers["X-CSRF-Token"] = csrf
        headers["Origin"] = APP_ORIGIN
    return headers


def _fresh_totp(secret: str) -> str:
    return pyotp.TOTP(secret).now()


def _login(session: requests.Session, email: str, password: str, secret: str | None = None) -> dict:
    for _ in range(3):
        login = session.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
        assert login.status_code == 200, login.text
        data = login.json()
        if data.get("mfa_required"):
            assert secret, "MFA-required account needs secret"
            for _attempt in range(4):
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
                error_code = body.get("error", {}).get("code")
                if error_code == "CODE_USED":
                    time.sleep(31)
                    continue
                if error_code == "CHALLENGE_EXPIRED":
                    break
                assert verify.status_code == 200, verify.text
            else:
                continue
            if not data.get("user"):
                continue
        assert data.get("user")
        assert isinstance(data.get("csrf"), str) and data["csrf"]
        return data
    raise AssertionError("Unable to authenticate after retry")


@pytest.fixture(scope="module")
def qa_state15():
    """Exact-ID fixture for iteration15 focused acceptance matrix."""
    env = dotenv_values("/app/backend/.env")
    mongo = MongoClient(env["MONGO_URL"])
    db = mongo[env["DB_NAME"]]
    run = uuid.uuid4().hex[:8]

    hasher = PasswordHasher()
    crypto = Fernet((env.get("ENCRYPTION_KEY") or "").encode())
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    future_60 = (now_dt + timedelta(days=60)).isoformat()
    past_1 = (now_dt - timedelta(days=1)).isoformat()

    customer_a = f"qa-it15-customer-a-{run}"
    customer_b = f"qa-it15-customer-b-{run}"
    for cid, idx in ((customer_a, "a"), (customer_b, "b")):
        db.customers.insert_one(
            {
                "id": cid,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "business_name": f"QA IT15 {idx.upper()} {run}",
                "name": f"QA IT15 {idx.upper()}",
                "email": f"qa.it15.{idx}.{run}@example.com",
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
                "id": f"qa-it15-wallet-{idx}-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": cid,
                "available": 0,
                "reserved": 0,
            }
        )

    dealer_org_id = f"qa-it15-dealer-org-{run}"
    db.organizations.insert_one(
        {
            "id": dealer_org_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA Dealer {run}",
            "type": "dealer",
            "status": "active",
        }
    )

    identities: dict[str, dict] = {}

    def create_user(role_key: str, roles: list[str], customer_ids: list[str], mfa_enabled: bool):
        user_id = f"qa-it15-user-{role_key}-{run}"
        email = f"qa.it15.{role_key}.{run}@example.com"
        password = f"Qa!It15{role_key[:3]}{run}Strong123"
        secret = pyotp.random_base32() if mfa_enabled else None
        user_doc = {
            "id": user_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "name": f"QA IT15 {role_key}",
            "email": email,
            "password_hash": hasher.hash(password),
            "roles": roles,
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": customer_ids,
            "organization_id": dealer_org_id if "dealer" in roles else (customer_ids[0] if customer_ids else "rteq"),
            "mfa_enabled": mfa_enabled,
            "security_version": 0,
        }
        if mfa_enabled:
            user_doc["mfa_secret"] = crypto.encrypt(secret.encode()).decode()
        db.users.insert_one(user_doc)
        identities[role_key] = {"id": user_id, "email": email, "password": password, "secret": secret}

    create_user("dealer", ["dealer"], [], False)
    create_user("technician", ["technician"], [], True)
    create_user("finance", ["finance"], [], True)
    create_user("customer_direct", ["customer"], [customer_a], False)
    create_user("customer_support_only", ["customer"], [customer_a], False)
    create_user("customer_peer", ["customer"], [customer_a], False)

    db.customer_contacts.insert_many(
        [
            {
                "id": f"qa-it15-contact-support-only-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "name": "Support Only Contact",
                "email": f"support.only.{run}@example.com",
                "portal_user_id": identities["customer_support_only"]["id"],
                "portal_enabled": True,
                "portal_permissions": ["customer.read", "support.read", "support.write"],
            },
            {
                "id": f"qa-it15-contact-peer-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "name": "Peer Contact",
                "email": f"peer.{run}@example.com",
                "portal_user_id": identities["customer_peer"]["id"],
                "portal_enabled": True,
                "portal_permissions": ["customer.read", "message.read"],
            },
        ]
    )

    tool_a_id = f"qa-it15-tool-a-{run}"
    tool_b_id = f"qa-it15-tool-b-{run}"
    endpoint_a_id = f"qa-it15-endpoint-a-{run}"
    endpoint_b_id = f"qa-it15-endpoint-b-{run}"
    db.customer_tools.insert_many(
        [
            {
                "id": tool_a_id,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "name": "QA IT15 Tool A",
                "brand": "TOPDON",
                "serial_number": f"IT15-A-{run}",
                "status": "active",
                "remote_endpoints": [
                    {
                        "id": endpoint_a_id,
                        "name": "A Endpoint",
                        "platform": "windows",
                        "teamviewer_id": "111222333",
                        "device_identifier": "A-ENDPOINT",
                        "enabled": True,
                    }
                ],
            },
            {
                "id": tool_b_id,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_b,
                "name": "QA IT15 Tool B",
                "brand": "TOPDON",
                "serial_number": f"IT15-B-{run}",
                "status": "active",
                "remote_endpoints": [
                    {
                        "id": endpoint_b_id,
                        "name": "B Endpoint",
                        "platform": "windows",
                        "teamviewer_id": "999888777",
                        "device_identifier": "B-ENDPOINT",
                        "enabled": True,
                    }
                ],
            },
        ]
    )

    db.entitlements.insert_many(
        [
            {
                "id": f"qa-it15-ent-a-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "name": "QA IT15 Support A",
                "type": "support",
                "status": "active",
                "tool_id": tool_a_id,
                "remote_eligible": True,
                "categories": ["technical", "remote"],
                "starts_at": past_1,
                "ends_at": future_60,
            },
            {
                "id": f"qa-it15-ent-b-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_b,
                "name": "QA IT15 Support B",
                "type": "support",
                "status": "active",
                "tool_id": tool_b_id,
                "remote_eligible": True,
                "categories": ["technical", "remote"],
                "starts_at": past_1,
                "ends_at": future_60,
            },
        ]
    )

    ticket_assigned_a = f"qa-it15-ticket-assigned-a-{run}"
    ticket_unassigned_a = f"qa-it15-ticket-unassigned-a-{run}"
    ticket_b = f"qa-it15-ticket-b-{run}"
    db.tickets.insert_many(
        [
            {
                "id": ticket_assigned_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "ticket_no": f"RT-{run.upper()}A1",
                "customer_id": customer_a,
                "subject": "Assigned A",
                "description": "Assigned ticket",
                "category": "technical",
                "priority": "normal",
                "status": "working",
                "assigned_user_id": identities["technician"]["id"],
                "tool_id": tool_a_id,
                "created_by": "qa-seed",
            },
            {
                "id": ticket_unassigned_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "ticket_no": f"RT-{run.upper()}A2",
                "customer_id": customer_a,
                "subject": "Unassigned A",
                "description": "Unassigned ticket",
                "category": "technical",
                "priority": "normal",
                "status": "open",
                "assigned_user_id": None,
                "tool_id": tool_a_id,
                "created_by": "qa-seed",
            },
            {
                "id": ticket_b,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "ticket_no": f"RT-{run.upper()}B1",
                "customer_id": customer_b,
                "subject": "Customer B Ticket",
                "description": "Cross customer isolation",
                "category": "technical",
                "priority": "normal",
                "status": "open",
                "assigned_user_id": None,
                "tool_id": tool_b_id,
                "created_by": "qa-seed",
            },
        ]
    )

    file_assigned_a = f"qa-it15-file-assigned-a-{run}"
    file_unassigned_a = f"qa-it15-file-unassigned-a-{run}"
    file_b = f"qa-it15-file-b-{run}"
    common_item = {
        "id": f"qa-it15-item-{run}",
        "service_id": f"qa-it15-service-{run}",
        "name": {"en": "QA Service", "el": "QA Service"},
        "token_price": 25,
        "schema_version": 1,
        "fields": [],
        "requires_file": False,
        "state": "draft",
    }
    db.file_orders.insert_many(
        [
            {
                "id": file_assigned_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "order_no": f"FS-{run[:8].upper()}1",
                "customer_id": customer_a,
                "customer_name": "QA A",
                "vehicle": "Vehicle A",
                "ecu": "ECU A",
                "notes": "",
                "answers": {},
                "items": [common_item],
                "token_total": 25,
                "status": "submitted",
                "assigned_user_id": identities["technician"]["id"],
                "created_by": "qa-seed",
            },
            {
                "id": file_unassigned_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "order_no": f"FS-{run[:8].upper()}2",
                "customer_id": customer_a,
                "customer_name": "QA A",
                "vehicle": "Vehicle A2",
                "ecu": "ECU A2",
                "notes": "",
                "answers": {},
                "items": [common_item],
                "token_total": 25,
                "status": "submitted",
                "assigned_user_id": None,
                "created_by": "qa-seed",
            },
            {
                "id": file_b,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "order_no": f"FS-{run[:8].upper()}3",
                "customer_id": customer_b,
                "customer_name": "QA B",
                "vehicle": "Vehicle B",
                "ecu": "ECU B",
                "notes": "",
                "answers": {},
                "items": [common_item],
                "token_total": 25,
                "status": "submitted",
                "assigned_user_id": None,
                "created_by": "qa-seed",
            },
        ]
    )

    remote_wait_a = f"qa-it15-remote-wait-a-{run}"
    remote_wait_b = f"qa-it15-remote-wait-b-{run}"
    remote_authorized_a = f"qa-it15-remote-auth-a-{run}"
    db.remote_authorizations.insert_many(
        [
            {
                "id": remote_wait_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "ticket_id": ticket_assigned_a,
                "ticket_no": f"RT-{run.upper()}A1",
                "device_id": endpoint_a_id,
                "device_name": "A Endpoint",
                "tool_id": tool_a_id,
                "tool_name": "QA IT15 Tool A",
                "teamviewer_id": "111222333",
                "platform": "windows",
                "mode": "attended",
                "purpose": "QA consent pending for A",
                "state": "awaiting_consent",
                "technician_id": identities["technician"]["id"],
                "created_by": "qa-seed",
                "provider": "teamviewer",
                "provider_session_id": None,
                "consent_version": None,
                "consented_by": None,
                "consented_at": None,
                "revoked_at": None,
            },
            {
                "id": remote_wait_b,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_b,
                "ticket_id": ticket_b,
                "ticket_no": f"RT-{run.upper()}B1",
                "device_id": endpoint_b_id,
                "device_name": "B Endpoint",
                "tool_id": tool_b_id,
                "tool_name": "QA IT15 Tool B",
                "teamviewer_id": "999888777",
                "platform": "windows",
                "mode": "attended",
                "purpose": "QA consent pending for B",
                "state": "awaiting_consent",
                "technician_id": identities["technician"]["id"],
                "created_by": "qa-seed",
                "provider": "teamviewer",
                "provider_session_id": None,
                "consent_version": None,
                "consented_by": None,
                "consented_at": None,
                "revoked_at": None,
            },
            {
                "id": remote_authorized_a,
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "customer_id": customer_a,
                "ticket_id": ticket_assigned_a,
                "ticket_no": f"RT-{run.upper()}A1",
                "device_id": endpoint_a_id,
                "device_name": "A Endpoint",
                "tool_id": tool_a_id,
                "tool_name": "QA IT15 Tool A",
                "teamviewer_id": "111222333",
                "platform": "windows",
                "mode": "attended",
                "purpose": "QA authorized session",
                "state": "authorized",
                "technician_id": identities["technician"]["id"],
                "created_by": "qa-seed",
                "provider": "teamviewer",
                "provider_session_id": None,
                "consent_version": "remote-consent-v1",
                "consented_by": identities["customer_direct"]["id"],
                "consented_at": now_iso,
                "authorized_by": identities["technician"]["id"],
                "authorized_at": now_iso,
                "expires_at": (now_dt + timedelta(minutes=5)).isoformat(),
                "revoked_at": None,
            },
        ]
    )

    document_b_id = f"qa-it15-doc-b-{run}"
    db.customer_documents.insert_one(
        {
            "id": document_b_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": customer_b,
            "name": "qa-it15-b.txt",
            "category": "support",
            "visibility": "customer",
            "status": "quarantined",
            "storage_path": f"private/{run}/qa-it15-b.txt",
            "created_by": "qa-seed",
        }
    )

    notice_id = f"qa-it15-notice-a-{run}"
    db.notifications.insert_one(
        {
            "id": notice_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "customer_id": customer_a,
            "kind": "license_expiry",
            "title": "QA notice",
            "days_remaining": 7,
            "license_id": f"qa-it15-license-{run}",
            "license_domain": "entitlements",
            "expires_at": future_60,
            "channel": "in_app",
            "status": "available",
            "read_by": [],
        }
    )

    contract_id = f"qa-it15-contract-{run}"
    db.dealer_contracts.insert_one(
        {
            "id": contract_id,
            "created_at": now_iso,
            "updated_at": now_iso,
            "record_version": 1,
            "dealer_org_id": dealer_org_id,
            "status": "active",
            "starts_at": past_1,
            "ends_at": future_60,
        }
    )
    for permission in ("customer.read", "tools.read", "support.read", "file.read", "message.read"):
        db.dealer_grants.insert_one(
            {
                "id": f"qa-it15-grant-{permission.replace('.', '-')}-{run}",
                "created_at": now_iso,
                "updated_at": now_iso,
                "record_version": 1,
                "dealer_org_id": dealer_org_id,
                "contract_id": contract_id,
                "customer_id": customer_a,
                "permissions": permission,
                "active": True,
                "ends_at": future_60,
            }
        )

    state = {
        "run": run,
        "mongo": mongo,
        "db": db,
        "customer_a": customer_a,
        "customer_b": customer_b,
        "dealer_org_id": dealer_org_id,
        "dealer_contract_id": contract_id,
        "users": identities,
        "ids": {
            "ticket_assigned_a": ticket_assigned_a,
            "ticket_unassigned_a": ticket_unassigned_a,
            "ticket_b": ticket_b,
            "file_assigned_a": file_assigned_a,
            "file_unassigned_a": file_unassigned_a,
            "file_b": file_b,
            "remote_wait_a": remote_wait_a,
            "remote_wait_b": remote_wait_b,
            "remote_authorized_a": remote_authorized_a,
            "document_b_id": document_b_id,
            "notice_id": notice_id,
        },
    }
    yield state

    ids_like = {"$regex": f"qa-it15-.*-{run}$"}
    email_like = {"$regex": f"qa\\.it15\\..*\\.{run}@example\\.com$"}
    for col in (
        "sessions",
        "auth_challenges",
        "mfa_replays",
        "customer_contacts",
        "customer_tools",
        "entitlements",
        "vehicles",
        "tickets",
        "ticket_messages",
        "file_orders",
        "file_assets",
        "remote_authorizations",
        "remote_session_events",
        "wallet_entries",
        "notifications",
        "customer_documents",
        "dealer_contracts",
        "dealer_grants",
    ):
        db[col].delete_many({"$or": [{"id": ids_like}, {"customer_id": {"$in": [customer_a, customer_b]}}]})
    db.users.delete_many({"$or": [{"id": ids_like}, {"email": email_like}]})
    db.wallets.delete_many({"customer_id": {"$in": [customer_a, customer_b]}})
    db.customers.delete_many({"id": {"$in": [customer_a, customer_b]}})
    db.organizations.delete_many({"id": dealer_org_id})
    mongo.close()


def _role_session(qa_state15, role: str):
    user = qa_state15["users"][role]
    s = requests.Session()
    payload = _login(s, user["email"], user["password"], user.get("secret"))
    return s, payload["csrf"], user


# remote_workflow.py + customer360.py: support-only/dealer cannot read remote endpoints/requests or grant consent.
def test_remote_permission_boundary_support_only_and_dealer_denied(qa_state15):
    cid = qa_state15["customer_a"]
    remote_wait_a = qa_state15["ids"]["remote_wait_a"]
    support_only_session, support_only_csrf, _ = _role_session(qa_state15, "customer_support_only")
    dealer_session, dealer_csrf, _ = _role_session(qa_state15, "dealer")

    allowed_support_linked = support_only_session.get(f"{API}/customers/{cid}/360/linked/support", timeout=30)
    assert allowed_support_linked.status_code == 200, allowed_support_linked.text

    for session, csrf in ((support_only_session, support_only_csrf), (dealer_session, dealer_csrf)):
        remote_list = session.get(f"{API}/customers/{cid}/360/linked/remote", timeout=30)
        assert remote_list.status_code == 404
        endpoints = session.get(f"{API}/customers/{cid}/360/endpoints", timeout=30)
        assert endpoints.status_code == 404
        consent = session.post(
            f"{API}/remote/requests/{remote_wait_a}/consent",
            json={"consent": True, "version": "remote-consent-v1"},
            headers=_headers(csrf),
            timeout=30,
        )
        assert consent.status_code == 404


# remote_workflow.py: ordinary customer can consent own request; cross-customer denied; staff remote.manage still required.
def test_remote_customer_consent_cross_customer_denied_and_finance_manage_denied(qa_state15):
    remote_wait_a = qa_state15["ids"]["remote_wait_a"]
    remote_wait_b = qa_state15["ids"]["remote_wait_b"]
    direct_session, direct_csrf, direct_user = _role_session(qa_state15, "customer_direct")

    own = direct_session.post(
        f"{API}/remote/requests/{remote_wait_a}/consent",
        json={"consent": True, "version": "remote-consent-v1"},
        headers=_headers(direct_csrf),
        timeout=30,
    )
    assert own.status_code == 200, own.text
    own_body = own.json()
    assert own_body["state"] == "ready"
    assert own_body["consented_by"] == direct_user["id"]

    cross = direct_session.post(
        f"{API}/remote/requests/{remote_wait_b}/consent",
        json={"consent": True, "version": "remote-consent-v1"},
        headers=_headers(direct_csrf),
        timeout=30,
    )
    assert cross.status_code == 404

    finance_session, finance_csrf, _ = _role_session(qa_state15, "finance")
    denied_revoke = finance_session.post(
        f"{API}/remote/requests/{remote_wait_a}/revoke", headers=_headers(finance_csrf), timeout=30
    )
    assert denied_revoke.status_code == 403


# remote_workflow.py: provider start remains deliberately blocked with 503 even when authorization exists.
def test_remote_start_keeps_provider_blocked_with_503(qa_state15):
    remote_authorized_a = qa_state15["ids"]["remote_authorized_a"]
    technician_session, technician_csrf, _ = _role_session(qa_state15, "technician")
    start = technician_session.post(
        f"{API}/remote/requests/{remote_authorized_a}/start", headers=_headers(technician_csrf), timeout=30
    )
    assert start.status_code == 503
    assert start.json()["error"]["code"] == "REMOTE_NOT_CONFIGURED"


# core.py dealer scope: active explicit grants allow A-only, while B inaccessible; revoke/expire deny immediately.
def test_dealer_matrix_grants_a_only_and_revoke_expire_take_effect_immediately(qa_state15):
    db = qa_state15["db"]
    cid_a = qa_state15["customer_a"]
    cid_b = qa_state15["customer_b"]
    ticket_b = qa_state15["ids"]["ticket_b"]
    file_b = qa_state15["ids"]["file_b"]
    doc_b = qa_state15["ids"]["document_b_id"]

    dealer_session, _, _ = _role_session(qa_state15, "dealer")
    customers = dealer_session.get(f"{API}/customers", timeout=30)
    assert customers.status_code == 200, customers.text
    ids = {row["id"] for row in customers.json()}
    assert cid_a in ids
    assert cid_b not in ids

    allowed_a = dealer_session.get(f"{API}/customers/{cid_a}/360", timeout=30)
    assert allowed_a.status_code == 200, allowed_a.text

    probes = [
        ("GET", f"{API}/customers/{cid_b}/360"),
        ("GET", f"{API}/customers/{cid_b}/360/finance"),
        ("GET", f"{API}/wallet/{cid_b}"),
        ("GET", f"{API}/customers/{cid_b}/records/tools"),
        ("GET", f"{API}/support/tickets/{ticket_b}"),
        ("GET", f"{API}/file-orders/{file_b}"),
        ("GET", f"{API}/customers/{cid_b}/360/documents/{doc_b}/download"),
    ]
    for method, url in probes:
        response = dealer_session.request(method, url, timeout=30)
        assert response.status_code in (403, 404), (url, response.status_code, response.text)

    db.dealer_grants.update_many({"customer_id": cid_a, "id": {"$regex": f"qa-it15-grant-.*-{qa_state15['run']}"}}, {"$set": {"active": False}})
    revoked = dealer_session.get(f"{API}/customers/{cid_a}/360", timeout=30)
    assert revoked.status_code == 404

    db.dealer_grants.update_many({"customer_id": cid_a, "id": {"$regex": f"qa-it15-grant-.*-{qa_state15['run']}"}}, {"$set": {"active": True}})
    db.dealer_contracts.update_one(
        {"id": qa_state15["dealer_contract_id"]},
        {"$set": {"ends_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}},
    )
    expired = dealer_session.get(f"{API}/customers/{cid_a}/360", timeout=30)
    assert expired.status_code == 404


# core.py/customer360.py/finance_files.py: technician sees assigned objects only; no finance summaries/actions.
def test_technician_assigned_only_scope_and_no_finance_access(qa_state15):
    cid_a = qa_state15["customer_a"]
    assigned_ticket = qa_state15["ids"]["ticket_assigned_a"]
    unassigned_ticket = qa_state15["ids"]["ticket_unassigned_a"]
    assigned_file = qa_state15["ids"]["file_assigned_a"]
    unassigned_file = qa_state15["ids"]["file_unassigned_a"]
    tech_session, _, _ = _role_session(qa_state15, "technician")

    tickets = tech_session.get(f"{API}/support/tickets", timeout=30)
    assert tickets.status_code == 200, tickets.text
    ticket_ids = {row["id"] for row in tickets.json() if row["customer_id"] == cid_a}
    assert assigned_ticket in ticket_ids
    assert unassigned_ticket not in ticket_ids

    files = tech_session.get(f"{API}/file-orders", timeout=30)
    assert files.status_code == 200, files.text
    file_ids = {row["id"] for row in files.json() if row["customer_id"] == cid_a}
    assert assigned_file in file_ids
    assert unassigned_file not in file_ids

    linked_support = tech_session.get(f"{API}/customers/{cid_a}/360/linked/support", timeout=30)
    assert linked_support.status_code == 200, linked_support.text
    linked_support_ids = {row["id"] for row in linked_support.json()}
    assert assigned_ticket in linked_support_ids
    assert unassigned_ticket not in linked_support_ids

    linked_files = tech_session.get(f"{API}/customers/{cid_a}/360/linked/files", timeout=30)
    assert linked_files.status_code == 200, linked_files.text
    linked_file_ids = {row["id"] for row in linked_files.json()}
    assert assigned_file in linked_file_ids
    assert unassigned_file not in linked_file_ids

    overview = tech_session.get(f"{API}/customers/{cid_a}/360", timeout=30)
    assert overview.status_code == 200, overview.text
    assert "accounting" not in overview.json().get("domains", [])

    finance = tech_session.get(f"{API}/customers/{cid_a}/360/finance", timeout=30)
    assert finance.status_code == 403


# customer360_notifications.py: read state remains per-user across separate sessions.
def test_notification_read_state_is_per_user_across_two_sessions(qa_state15):
    cid_a = qa_state15["customer_a"]
    notice_id = qa_state15["ids"]["notice_id"]
    user_a_session, user_a_csrf, user_a = _role_session(qa_state15, "customer_direct")
    user_b_session, _, user_b = _role_session(qa_state15, "customer_peer")

    before_a = user_a_session.get(f"{API}/customers/{cid_a}/360/notifications", timeout=30)
    before_b = user_b_session.get(f"{API}/customers/{cid_a}/360/notifications", timeout=30)
    assert before_a.status_code == 200, before_a.text
    assert before_b.status_code == 200, before_b.text
    portal_notices = user_a_session.get(f"{API}/portal/notifications", timeout=30)
    assert portal_notices.status_code == 200, portal_notices.text
    assert any(row['id'] == notice_id for row in portal_notices.json())

    mark = user_a_session.post(
        f"{API}/customers/{cid_a}/360/notifications/{notice_id}/read", headers=_headers(user_a_csrf), timeout=30
    )
    assert mark.status_code == 200, mark.text

    after_a = user_a_session.get(f"{API}/customers/{cid_a}/360/notifications", timeout=30).json()
    row_a = next(r for r in after_a if r["id"] == notice_id)
    assert user_a["id"] in row_a.get("read_by", [])

    after_b = user_b_session.get(f"{API}/customers/{cid_a}/360/notifications", timeout=30).json()
    row_b = next(r for r in after_b if r["id"] == notice_id)
    assert user_a["id"] in row_b.get("read_by", [])
    assert user_b["id"] not in row_b.get("read_by", [])
