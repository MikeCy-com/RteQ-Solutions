"""Iteration 7: customer onboarding + profile/security regression tests against preview API."""

import os
import time
import uuid
from hashlib import sha256
from typing import Any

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
MONGO_URL = BACKEND_ENV["MONGO_URL"]
DB_NAME = BACKEND_ENV["DB_NAME"]
VIES_TEST_URL = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-test-service"

hasher = PasswordHasher()
crypto = Fernet((BACKEND_ENV.get("ENCRYPTION_KEY") or "").encode())


def _headers(csrf: str | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if csrf:
        headers["X-CSRF-Token"] = csrf
        headers["Origin"] = APP_ORIGIN
    if extra:
        headers.update(extra)
    return headers


def _totp_code(secret: str, used: set[str]) -> str:
    totp = pyotp.TOTP(secret)
    now_ts = int(time.time())
    current = totp.at(now_ts)
    previous = totp.at(now_ts - 30)
    for code in (current, previous):
        if code not in used:
            used.add(code)
            return code
    # wait to next 30s window only when both acceptable windows were consumed
    sleep_for = 31 - (now_ts % 30)
    time.sleep(max(1, sleep_for))
    code = totp.now()
    used.add(code)
    return code


def _login(session: requests.Session, email: str, password: str, secret: str | None, used_codes: set[str]) -> dict[str, Any]:
    login = session.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert login.status_code == 200, login.text
    payload = login.json()
    if payload.get("mfa_required"):
        assert secret, "MFA-required user missing secret"
        code = _totp_code(secret, used_codes)
        verify = session.post(
            f"{API}/auth/mfa",
            json={"challenge": payload["challenge"], "code": code},
            timeout=30,
        )
        assert verify.status_code == 200, verify.text
        payload = verify.json()
    assert payload.get("user")
    assert isinstance(payload.get("csrf"), str) and payload["csrf"]
    return payload


@pytest.fixture(scope="module")
def qa_state():
    """QA fixtures: exact-id test users/customers and tracked artifacts for cleanup."""
    run = uuid.uuid4().hex[:8]
    mongo = MongoClient(MONGO_URL)
    db = mongo[DB_NAME]

    role_matrix = [
        ("super_admin", ["super_admin"], True),
        ("admin", ["admin"], True),
        ("finance", ["finance"], True),
        ("technician", ["technician"], True),
        ("marketing", ["marketing"], True),
        ("dealer", ["dealer"], True),
        ("customer", ["customer"], False),
        ("customer_mfa", ["customer"], True),
        ("session", ["super_admin"], True),
        ("authswap", ["super_admin"], True),
    ]

    users: dict[str, dict[str, Any]] = {}
    customer_ids: list[str] = []
    user_ids: list[str] = []
    passwords: dict[str, str] = {}
    secrets: dict[str, str] = {}

    for name, roles, mfa_enabled in role_matrix:
        user_id = f"qa-it7-user-{name}-{run}"
        email = f"qa.it7.{name}.{run}@example.com"
        password = f"Qa!It7{name[:3]}{run}Strong123"
        secret = pyotp.random_base32()
        customer_id = None
        if roles[0] in ("customer", "dealer"):
            customer_id = f"qa-it7-customer-{name}-{run}"
            customer_ids.append(customer_id)
            db.customers.insert_one(
                {
                    "id": customer_id,
                    "created_at": "2026-02-01T00:00:00+00:00",
                    "updated_at": "2026-02-01T00:00:00+00:00",
                    "record_version": 1,
                    "business_name": f"QA IT7 {name} Biz",
                    "name": f"QA {name.title()}",
                    "email": email,
                    "phone": "+35722000000",
                    "country_code": "CY",
                    "city": "Nicosia",
                    "customer_type": "business",
                    "status": "active",
                    "owner_org_id": "rteq",
                    "source": "qa_fixture",
                    "vat_number": "",
                    "marketing_consent": False,
                    "onboarding_state": "ready",
                }
            )
            db.wallets.update_one(
                {"customer_id": customer_id},
                {
                    "$setOnInsert": {
                        "id": f"qa-it7-wallet-{name}-{run}",
                        "created_at": "2026-02-01T00:00:00+00:00",
                        "updated_at": "2026-02-01T00:00:00+00:00",
                        "record_version": 1,
                        "customer_id": customer_id,
                        "available": 0,
                        "reserved": 0,
                    }
                },
                upsert=True,
            )

        user_doc = {
            "id": user_id,
            "created_at": "2026-02-01T00:00:00+00:00",
            "updated_at": "2026-02-01T00:00:00+00:00",
            "record_version": 1,
            "name": f"QA {name.title()} User",
            "email": email,
            "password_hash": hasher.hash(password),
            "roles": roles,
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [customer_id] if customer_id else [],
            "organization_id": customer_id or "rteq",
            "mfa_enabled": bool(mfa_enabled),
            "security_version": 0,
            "email_verified": False,
        }
        if mfa_enabled:
            user_doc["mfa_secret"] = crypto.encrypt(secret.encode()).decode()

        db.users.insert_one(user_doc)
        users[name] = {"id": user_id, "email": email, "roles": roles}
        user_ids.append(user_id)
        passwords[name] = password
        secrets[name] = secret

    state = {
        "run": run,
        "db": db,
        "mongo": mongo,
        "users": users,
        "passwords": passwords,
        "secrets": secrets,
        "used_codes": {k: set() for k in users},
        "created_customer_ids": [],
        "created_vies_checks": [],
        "changed_passwords": {},
        "changed_emails": {},
        "sessions": [],
        "auth_challenges": [],
        "customer_ids": customer_ids,
        "user_ids": user_ids,
    }

    yield state

    # targeted cleanup only for exact IDs created in this run
    db.sessions.delete_many({"user_id": {"$in": user_ids}})
    db.trusted_devices.delete_many({"user_id": {"$in": user_ids}})
    db.auth_challenges.delete_many({"user_id": {"$in": user_ids}})
    db.vies_checks.delete_many({"actor_id": {"$in": user_ids}})
    db.customers.delete_many({"id": {"$in": state["created_customer_ids"] + customer_ids}})
    db.wallets.delete_many({"customer_id": {"$in": state["created_customer_ids"] + customer_ids}})
    db.users.delete_many({"id": {"$in": user_ids}})
    mongo.close()


def test_trusted_device_opt_in_revoke_and_staff_policy(qa_state):
    """Opt-in portal trust skips the next OTP, is hashed/revocable, and never applies to staff."""
    user = qa_state["users"]["customer_mfa"]
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json", "User-Agent": "RTEQ trusted-device QA"})
    login = session.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": qa_state["passwords"]["customer_mfa"]},
        timeout=30,
    )
    assert login.status_code == 200, login.text
    challenge = login.json()
    assert challenge.get("mfa_required") is True
    assert challenge.get("remember_device_allowed") is True

    verified = session.post(
        f"{API}/auth/mfa",
        json={
            "challenge": challenge["challenge"],
            "code": _totp_code(qa_state["secrets"]["customer_mfa"], qa_state["used_codes"]["customer_mfa"]),
            "remember_device_days": 30,
        },
        timeout=30,
    )
    assert verified.status_code == 200, verified.text
    assert verified.json().get("trusted_device_saved") is True
    csrf = verified.json()["csrf"]
    raw_token = session.cookies.get("__Host-rteq-device")
    assert raw_token
    cookie_header = verified.headers.get("Set-Cookie", "")
    assert "__Host-rteq-device=" in cookie_header and "Secure" in cookie_header and "HttpOnly" in cookie_header

    db = qa_state["db"]
    token_hash = sha256(raw_token.encode()).hexdigest()
    device = db.trusted_devices.find_one({"user_id": user["id"], "token_hash": token_hash})
    assert device and device["token_hash"] != raw_token
    assert device["created_by"] == "user_opt_in"
    assert device["security_version"] == 0

    listed = session.get(f"{API}/auth/profile/trusted-devices", timeout=30)
    assert listed.status_code == 200, listed.text
    listed_rows = listed.json()
    assert any(row["id"] == device["id"] and row["current"] for row in listed_rows)
    assert all("token_hash" not in row for row in listed_rows)

    trusted_session = requests.Session()
    trusted_session.headers.update({"Content-Type": "application/json"})
    trusted_session.cookies.set("__Host-rteq-device", raw_token)
    trusted_login = trusted_session.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": qa_state["passwords"]["customer_mfa"]},
        timeout=30,
    )
    assert trusted_login.status_code == 200, trusted_login.text
    assert not trusted_login.json().get("mfa_required")
    latest_trusted_session = db.sessions.find_one(
        {"user_id": user["id"], "trusted_device_id": device["id"], "revoked": False},
        sort=[("created_at", -1)],
    )
    assert latest_trusted_session and latest_trusted_session["mfa_verified"] is True

    revoked = session.delete(
        f"{API}/auth/profile/trusted-devices/{device['id']}",
        headers=_headers(csrf),
        timeout=30,
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["current_session_preserved"] is True
    assert db.trusted_devices.find_one({"id": device["id"]})["revoked"] is True
    assert session.get(f"{API}/auth/me", timeout=30).status_code == 200
    assert trusted_session.get(f"{API}/auth/me", timeout=30).status_code == 401

    stale_session = requests.Session()
    stale_session.cookies.set("__Host-rteq-device", raw_token)
    stale_login = stale_session.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": qa_state["passwords"]["customer_mfa"]},
        timeout=30,
    )
    assert stale_login.status_code == 200, stale_login.text
    assert stale_login.json().get("mfa_required") is True

    staff = qa_state["users"]["super_admin"]
    staff_session = requests.Session()
    staff_login = staff_session.post(
        f"{API}/auth/login",
        json={"email": staff["email"], "password": qa_state["passwords"]["super_admin"]},
        timeout=30,
    )
    assert staff_login.status_code == 200 and staff_login.json().get("mfa_required")
    assert staff_login.json().get("remember_device_allowed") is False
    staff_opt_in = staff_session.post(
        f"{API}/auth/mfa",
        json={
            "challenge": staff_login.json()["challenge"],
            "code": _totp_code(qa_state["secrets"]["super_admin"], qa_state["used_codes"]["super_admin"]),
            "remember_device_days": 30,
        },
        timeout=30,
    )
    assert staff_opt_in.status_code == 403
    assert staff_opt_in.json()["error"]["code"] == "TRUSTED_DEVICE_FORBIDDEN"
    assert db.trusted_devices.count_documents({"user_id": staff["id"]}) == 0


@pytest.fixture
def staff_session(qa_state):
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    payload = _login(
        s,
        qa_state["users"]["super_admin"]["email"],
        qa_state["passwords"]["super_admin"],
        qa_state["secrets"]["super_admin"],
        qa_state["used_codes"]["super_admin"],
    )
    return s, payload["csrf"]


def test_live_vies_test_service_smoke_once():
    """External provider smoke: official synthetic endpoint only once (CY/100)."""
    response = requests.post(
        VIES_TEST_URL,
        json={"countryCode": "CY", "vatNumber": "100"},
        headers={"Accept": "application/json"},
        timeout=20,
    )
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data.get("valid"), bool)


def test_customer_onboarding_manual_create_and_persistence(staff_session, qa_state):
    """Customer create path: manual flow, suspended reason validation, persistence and wallet zero."""
    session, csrf = staff_session

    bad = {
        "business_name": "QA IT7 Missing Reason",
        "name": "QA Contact",
        "email": f"qa.it7.bad.{qa_state['run']}@example.com",
        "phone": "+35722001111",
        "country_code": "cy",
        "city": "Nicosia",
        "vat_number": "12345678",
        "legal_name": "QA IT7 Missing Reason Ltd",
        "address": "QA Street 1",
        "postal_code": "1010",
        "customer_type": "business",
        "status": "suspended",
        "reason": "",
        "creation_method": "manual",
        "vies_lookup_id": None,
        "vies_fallback_acknowledged": False,
    }
    bad_resp = session.post(f"{API}/customers", json=bad, headers=_headers(csrf), timeout=30)
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error"]["code"] == "REASON_REQUIRED"

    payload = {
        **bad,
        "business_name": "QA IT7 New Customer",
        "legal_name": "QA IT7 New Customer Ltd",
        "email": f"qa.it7.customer.create.{qa_state['run']}@example.com",
        "status": "active",
        "reason": "",
        "country_code": "gr",
        "vat_number": f"{qa_state['run'].upper()}A12",
    }
    idem = str(uuid.uuid4())
    created = session.post(
        f"{API}/customers",
        json=payload,
        headers=_headers(csrf, {"Idempotency-Key": idem}),
        timeout=30,
    )
    assert created.status_code == 200, created.text
    row = created.json()
    qa_state["created_customer_ids"].append(row["id"])
    assert row["country_code"] == "GR"
    assert row["vat_number"].startswith("EL")
    assert row["onboarding_state"] == "ready"

    duplicate = session.post(
        f"{API}/customers",
        json=payload,
        headers=_headers(csrf, {"Idempotency-Key": idem}),
        timeout=30,
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == row["id"]

    listed = session.get(f"{API}/customers?search=qa.it7.customer.create", timeout=30)
    assert listed.status_code == 200
    items = listed.json()
    assert any(c["id"] == row["id"] for c in items)

    detail = session.get(f"{API}/customers/{row['id']}", timeout=30)
    assert detail.status_code == 200
    d = detail.json()
    assert d["email"] == payload["email"].lower()

    wallet = session.get(f"{API}/wallet/{row['id']}", timeout=30)
    assert wallet.status_code == 200
    w = wallet.json()
    assert w["available"] == 0 and w["reserved"] == 0


def test_customer_individual_and_manual_unverified_vat(staff_session, qa_state):
    """Individual manual customer can be created and remains unverified for VAT."""
    session, csrf = staff_session
    payload = {
        "business_name": "ignored",
        "name": "QA Individual",
        "email": f"qa.it7.individual.{qa_state['run']}@example.com",
        "phone": "+35722002222",
        "country_code": "CY",
        "city": "Larnaca",
        "vat_number": "",
        "legal_name": "",
        "address": "Road 2",
        "postal_code": "6020",
        "customer_type": "individual",
        "status": "active",
        "reason": "",
        "creation_method": "manual",
        "vies_lookup_id": None,
        "vies_fallback_acknowledged": False,
    }
    resp = session.post(f"{API}/customers", json=payload, headers=_headers(csrf), timeout=30)
    assert resp.status_code == 200
    row = resp.json()
    qa_state["created_customer_ids"].append(row["id"])
    assert row["name"] == "QA Individual"
    assert row["vat_validation"]["state"] == "unverified"


def test_vies_gr_el_xi_and_invalid_unavailable_distinction(staff_session):
    """VIES lookup normalizes GR/EL, rejects GB, supports XI and distinguishes invalid/unavailable."""
    session, csrf = staff_session

    gb = session.post(
        f"{API}/crm/vies/lookup",
        json={"country_code": "GB", "vat_number": "123"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert gb.status_code == 422
    assert gb.json()["error"]["code"] == "VIES_COUNTRY_UNSUPPORTED"

    xi = session.post(
        f"{API}/crm/vies/lookup",
        json={"country_code": "XI", "vat_number": "123"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert xi.status_code == 200
    xi_payload = xi.json()
    assert xi_payload["country_code"] == "XI"
    assert xi_payload["crm_country_code"] == "GB"
    assert xi_payload["state"] in {"valid", "invalid", "unavailable", "input_error"}

    gr = session.post(
        f"{API}/crm/vies/lookup",
        json={"country_code": "GR", "vat_number": "GR123456789"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert gr.status_code == 200
    gr_payload = gr.json()
    assert gr_payload["country_code"] == "EL"
    assert gr_payload["full_vat_number"].startswith("EL")
    assert gr_payload["state"] in {"valid", "invalid", "unavailable", "input_error"}


def test_vies_evidence_cannot_be_forged_or_reused_by_other_actor(qa_state):
    """Customer save rejects foreign/stale/forged evidence and manual fallback stays unverified."""
    super_s = requests.Session()
    super_s.headers.update({"Content-Type": "application/json"})
    super_auth = _login(
        super_s,
        qa_state["users"]["super_admin"]["email"],
        qa_state["passwords"]["super_admin"],
        qa_state["secrets"]["super_admin"],
        qa_state["used_codes"]["super_admin"],
    )
    super_csrf = super_auth["csrf"]

    admin_s = requests.Session()
    admin_s.headers.update({"Content-Type": "application/json"})
    admin_auth = _login(
        admin_s,
        qa_state["users"]["admin"]["email"],
        qa_state["passwords"]["admin"],
        qa_state["secrets"]["admin"],
        qa_state["used_codes"]["admin"],
    )
    admin_csrf = admin_auth["csrf"]

    check = super_s.post(
        f"{API}/crm/vies/lookup",
        json={"country_code": "CY", "vat_number": "123"},
        headers=_headers(super_csrf),
        timeout=30,
    )
    assert check.status_code == 200
    lookup = check.json()

    foreign_payload = {
        "business_name": "QA IT7 Foreign Evidence",
        "name": "QA Contact",
        "email": f"qa.it7.foreign.{qa_state['run']}@example.com",
        "phone": "+35722003333",
        "country_code": "CY",
        "city": "Nicosia",
        "vat_number": lookup["full_vat_number"],
        "legal_name": "QA IT7 Foreign Evidence Ltd",
        "address": "Addr",
        "postal_code": "1011",
        "customer_type": "business",
        "status": "active",
        "reason": "",
        "creation_method": "vies",
        "vies_lookup_id": lookup["id"],
        "vies_fallback_acknowledged": False,
    }
    foreign = admin_s.post(f"{API}/customers", json=foreign_payload, headers=_headers(admin_csrf), timeout=30)
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "VIES_CHECK_NOT_FOUND"

    changed_vat = {**foreign_payload, "email": f"qa.it7.changed.{qa_state['run']}@example.com", "vat_number": "CY999"}
    changed = super_s.post(f"{API}/customers", json=changed_vat, headers=_headers(super_csrf), timeout=30)
    assert changed.status_code == 422
    assert changed.json()["error"]["code"] == "VIES_DETAILS_CHANGED"

    manual_no_ack = {**foreign_payload, "email": f"qa.it7.manual.noack.{qa_state['run']}@example.com", "creation_method": "manual", "vies_fallback_acknowledged": False}
    no_ack = super_s.post(f"{API}/customers", json=manual_no_ack, headers=_headers(super_csrf), timeout=30)
    assert no_ack.status_code == 422
    assert no_ack.json()["error"]["code"] == "MANUAL_FALLBACK_ACKNOWLEDGEMENT"

    manual_ack = {**manual_no_ack, "email": f"qa.it7.manual.ack.{qa_state['run']}@example.com", "vies_fallback_acknowledged": True}
    ok_manual = super_s.post(f"{API}/customers", json=manual_ack, headers=_headers(super_csrf), timeout=30)
    assert ok_manual.status_code == 200
    row = ok_manual.json()
    qa_state["created_customer_ids"].append(row["id"])
    assert row["vat_validation"]["state"] == "unverified"
    assert row["vat_validation"]["source"] == "manual"


def test_all_roles_can_get_and_patch_own_profile_and_cannot_inject(qa_state):
    """Every role can edit own profile; injection of protected fields is rejected."""
    for name, user in qa_state["users"].items():
        session = requests.Session()
        session.headers.update({"Content-Type": "application/json"})
        secret = qa_state["secrets"][name] if name != "customer" else None
        auth_payload = _login(
            session,
            user["email"],
            qa_state["passwords"][name],
            secret,
            qa_state["used_codes"][name],
        )
        csrf = auth_payload["csrf"]

        profile = session.get(f"{API}/auth/profile", timeout=30)
        assert profile.status_code == 200
        details = profile.json()["details"]

        updated_name = f"QA {name} Updated"
        patch = {
            "name": updated_name,
            "phone": "+35722004444",
            "job_title": "QA",
            "bio": f"Iteration7 role={name}",
            "country_code": "CY",
            "city": "Nicosia",
            "address": "QA address",
            "postal_code": "1100",
            "language": "en",
            "timezone": details.get("timezone") or "Europe/Nicosia",
        }
        save = session.patch(f"{API}/auth/profile", json=patch, headers=_headers(csrf), timeout=30)
        assert save.status_code == 200, save.text
        assert save.json()["user"]["name"] == updated_name

        bad = {**patch, "roles": ["super_admin"], "user_id": "x", "securityVersion": 999}
        rejected = session.patch(f"{API}/auth/profile", json=bad, headers=_headers(csrf), timeout=30)
        assert rejected.status_code == 422


def test_non_mfa_customer_sensitive_requires_password_not_otp(qa_state):
    """Non-MFA customer: details save without OTP; password/email require current password and reject wrong password."""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    user = qa_state["users"]["customer"]
    auth_payload = _login(session, user["email"], qa_state["passwords"]["customer"], None, qa_state["used_codes"]["customer"])
    csrf = auth_payload["csrf"]

    patch = {
        "name": "QA Customer NoMFA",
        "phone": "+35722005555",
        "job_title": "Owner",
        "bio": "No MFA customer",
        "country_code": "CY",
        "city": "Nicosia",
        "address": "Addr",
        "postal_code": "1111",
        "language": "en",
        "timezone": "Europe/Nicosia",
    }
    save = session.patch(f"{API}/auth/profile", json=patch, headers=_headers(csrf), timeout=30)
    assert save.status_code == 200

    bad_password = session.post(
        f"{API}/auth/profile/password",
        json={"current_password": "WrongPass123!!!!", "current_code": "", "new_password": "Qa!CustUpdatedPassword123", "confirm_password": "Qa!CustUpdatedPassword123"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert bad_password.status_code == 401
    assert bad_password.json()["error"]["code"] == "CURRENT_PASSWORD_INVALID"

    email_without_ack = session.post(
        f"{API}/auth/profile/email",
        json={"current_password": qa_state["passwords"]["customer"], "current_code": "", "email": f"qa.it7.customer.new.{qa_state['run']}@example.com", "confirm_unverified": False},
        headers=_headers(csrf),
        timeout=30,
    )
    assert email_without_ack.status_code == 422
    assert email_without_ack.json()["error"]["code"] == "EMAIL_ACKNOWLEDGEMENT_REQUIRED"


def test_mfa_user_sensitive_requires_fresh_password_and_otp(qa_state):
    """MFA user: sensitive changes require valid password + fresh OTP and rotate login email."""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    user = qa_state["users"]["customer_mfa"]
    auth_payload = _login(
        session,
        user["email"],
        qa_state["passwords"]["customer_mfa"],
        qa_state["secrets"]["customer_mfa"],
        qa_state["used_codes"]["customer_mfa"],
    )
    csrf = auth_payload["csrf"]

    no_code = session.post(
        f"{API}/auth/profile/password",
        json={"current_password": qa_state["passwords"]["customer_mfa"], "current_code": "", "new_password": "Qa!MfaCustomerNewPass123", "confirm_password": "Qa!MfaCustomerNewPass123"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert no_code.status_code == 401
    assert no_code.json()["error"]["code"] == "INVALID_CODE"

    fresh_code = _totp_code(qa_state["secrets"]["customer_mfa"], qa_state["used_codes"]["customer_mfa"])
    new_password = "Qa!MfaCustomerNewPass123"
    changed = session.post(
        f"{API}/auth/profile/password",
        json={
            "current_password": qa_state["passwords"]["customer_mfa"],
            "current_code": fresh_code,
            "new_password": new_password,
            "confirm_password": new_password,
        },
        headers=_headers(csrf),
        timeout=30,
    )
    assert changed.status_code == 200, changed.text
    qa_state["changed_passwords"]["customer_mfa"] = new_password

    old_login = requests.Session()
    old_login.headers.update({"Content-Type": "application/json"})
    old_resp = old_login.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": qa_state["passwords"]["customer_mfa"]},
        timeout=30,
    )
    assert old_resp.status_code == 401


def test_email_change_revokes_other_session_and_old_email_stops(qa_state):
    """Sensitive email change revokes other sessions, and old email login stops immediately."""
    user = qa_state["users"]["session"]
    password = qa_state["passwords"]["session"]
    secret = qa_state["secrets"]["session"]

    s1 = requests.Session()
    s1.headers.update({"Content-Type": "application/json"})
    auth1 = _login(s1, user["email"], password, secret, qa_state["used_codes"]["session"])
    csrf1 = auth1["csrf"]

    s2 = requests.Session()
    s2.headers.update({"Content-Type": "application/json"})
    auth2 = _login(s2, user["email"], password, secret, qa_state["used_codes"]["session"])
    csrf2 = auth2["csrf"]

    new_email = f"qa.it7.session.renamed.{qa_state['run']}@example.com"
    step_code = _totp_code(secret, qa_state["used_codes"]["session"])
    change = s1.post(
        f"{API}/auth/profile/email",
        json={
            "current_password": password,
            "current_code": step_code,
            "email": new_email,
            "confirm_unverified": True,
        },
        headers=_headers(csrf1),
        timeout=30,
    )
    assert change.status_code == 200, change.text
    qa_state["changed_emails"]["session"] = new_email

    revoked = s2.get(f"{API}/auth/me", timeout=30)
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] in {"SESSION_REVOKED", "AUTH_REQUIRED"}

    old_login = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": password},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert old_login.status_code == 401

    new_login = requests.post(
        f"{API}/auth/login",
        json={"email": new_email, "password": password},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert new_login.status_code == 200
    assert new_login.json().get("mfa_required") is True

    still_valid = s1.get(f"{API}/auth/me", timeout=30)
    assert still_valid.status_code == 200
    assert still_valid.json()["user"]["email"] == new_email


def test_mfa_replacement_cancel_confirm_and_reuse_guard(qa_state):
    """Authenticator replacement keeps old factor until confirm, supports cancel, then swaps atomically."""
    user = qa_state["users"]["authswap"]
    password = qa_state["passwords"]["authswap"]
    old_secret = qa_state["secrets"]["authswap"]

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    auth_payload = _login(session, user["email"], password, old_secret, qa_state["used_codes"]["authswap"])
    csrf = auth_payload["csrf"]

    wrong_start = session.post(
        f"{API}/auth/profile/authenticator/start",
        json={"current_password": password, "current_code": "000000"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert wrong_start.status_code == 401

    start_code = _totp_code(old_secret, qa_state["used_codes"]["authswap"])
    started = session.post(
        f"{API}/auth/profile/authenticator/start",
        json={"current_password": password, "current_code": start_code},
        headers=_headers(csrf),
        timeout=30,
    )
    assert started.status_code == 200, started.text
    pending = started.json()

    # old factor remains active until confirm
    old_login = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": password},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert old_login.status_code == 200 and old_login.json().get("mfa_required")
    challenge = old_login.json()["challenge"]
    old_code = _totp_code(old_secret, qa_state["used_codes"]["authswap"])
    old_mfa = requests.post(
        f"{API}/auth/mfa",
        json={"challenge": challenge, "code": old_code},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert old_mfa.status_code == 200

    cancelled = session.delete(f"{API}/auth/profile/authenticator/pending", headers=_headers(csrf), timeout=30)
    assert cancelled.status_code == 200

    # restart and confirm with new secret
    restart_code = _totp_code(old_secret, qa_state["used_codes"]["authswap"])
    restarted = session.post(
        f"{API}/auth/profile/authenticator/start",
        json={"current_password": password, "current_code": restart_code},
        headers=_headers(csrf),
        timeout=30,
    )
    assert restarted.status_code == 200
    pending2 = restarted.json()
    new_secret = pending2["secret"]
    new_used_codes: set[str] = set()

    bad_confirm = session.post(
        f"{API}/auth/profile/authenticator/confirm",
        json={"challenge": pending2["challenge"], "code": "000000"},
        headers=_headers(csrf),
        timeout=30,
    )
    assert bad_confirm.status_code == 401

    good_code = _totp_code(new_secret, new_used_codes)
    confirm = session.post(
        f"{API}/auth/profile/authenticator/confirm",
        json={"challenge": pending2["challenge"], "code": good_code},
        headers=_headers(csrf),
        timeout=30,
    )
    assert confirm.status_code == 200, confirm.text

    reused = session.post(
        f"{API}/auth/profile/authenticator/confirm",
        json={"challenge": pending2["challenge"], "code": good_code},
        headers=_headers(csrf),
        timeout=30,
    )
    assert reused.status_code in {401, 403, 409}

    # new factor works; old one should fail on fresh challenge
    new_login = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": password},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert new_login.status_code == 200 and new_login.json().get("mfa_required")
    challenge2 = new_login.json()["challenge"]
    new_ok = requests.post(
        f"{API}/auth/mfa",
        json={"challenge": challenge2, "code": _totp_code(new_secret, new_used_codes)},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert new_ok.status_code == 200

    another = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": password},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    bad_old = requests.post(
        f"{API}/auth/mfa",
        json={"challenge": another.json()["challenge"], "code": _totp_code(old_secret, qa_state["used_codes"]["authswap"])},
        headers={"Content-Type": "application/json"},
        timeout=30,
    )
    assert bad_old.status_code == 401


def test_staff_cannot_disable_authenticator(qa_state):
    """Staff role MFA disable is forbidden by policy."""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    auth_payload = _login(
        session,
        qa_state["users"]["admin"]["email"],
        qa_state["passwords"]["admin"],
        qa_state["secrets"]["admin"],
        qa_state["used_codes"]["admin"],
    )
    csrf = auth_payload["csrf"]
    code = _totp_code(qa_state["secrets"]["admin"], qa_state["used_codes"]["admin"])
    disable = session.post(
        f"{API}/auth/profile/authenticator/disable",
        json={"current_password": qa_state["passwords"]["admin"], "current_code": code},
        headers=_headers(csrf),
        timeout=30,
    )
    assert disable.status_code == 403
    assert disable.json()["error"]["code"] == "MFA_POLICY_REQUIRED"


def test_no_sensitive_data_in_public_auth_responses(qa_state):
    """Session/profile payloads do not expose secrets/hashes/pending MFA internals."""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    auth_payload = _login(
        session,
        qa_state["users"]["super_admin"]["email"],
        qa_state["passwords"]["super_admin"],
        qa_state["secrets"]["super_admin"],
        qa_state["used_codes"]["super_admin"],
    )
    me = session.get(f"{API}/auth/me", timeout=30)
    assert me.status_code == 200
    body = me.json()["user"]
    for forbidden in ["password_hash", "mfa_secret", "pending_mfa", "token_hash", "csrf"]:
        assert forbidden not in body

    profile = session.get(f"{API}/auth/profile", timeout=30)
    assert profile.status_code == 200
    p = profile.json()
    assert "pending_mfa" not in p.get("user", {})
    assert isinstance(auth_payload["csrf"], str) and len(auth_payload["csrf"]) > 8
