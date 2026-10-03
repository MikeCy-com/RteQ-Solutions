"""Iteration 8: remaining customer/profile coverage and security regression checks."""

# Modules covered: profile security (MFA/avatar/password/email), VIES evidence ownership, consent persistence.
import asyncio
import io
import os
import sys
import time
import uuid
from typing import Any

import pyotp
import pytest
import requests
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from PIL import Image
from pymongo import MongoClient

sys.path.append("/app/backend")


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

hasher = PasswordHasher()
crypto = Fernet((BACKEND_ENV.get("ENCRYPTION_KEY") or "").encode())


def _headers(csrf: str | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {}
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
    assert isinstance(payload.get("csrf"), str) and payload["csrf"]
    return payload


def _png_bytes() -> bytes:
    image = Image.new("RGB", (64, 64), color=(50, 150, 220))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def qa_state():
    """Exact-ID QA identities and tracked records for iteration8 only."""
    run = uuid.uuid4().hex[:8]
    mongo = MongoClient(MONGO_URL)
    db = mongo[DB_NAME]

    users: dict[str, dict[str, Any]] = {}
    passwords: dict[str, str] = {}
    secrets: dict[str, str] = {}
    user_ids: list[str] = []
    customer_ids: list[str] = []

    role_matrix = [
        ("staff_a", ["super_admin"], True),
        ("staff_b", ["admin"], True),
        ("customer_nonmfa", ["customer"], False),
        ("customer_other", ["customer"], False),
    ]

    for name, roles, mfa_enabled in role_matrix:
        user_id = f"qa-it8-user-{name}-{run}"
        email = f"qa.it8.{name}.{run}@example.com"
        password = f"Qa!It8{name[:4]}{run}Strong123"
        secret = pyotp.random_base32()

        customer_id = None
        if roles[0] == "customer":
            customer_id = f"qa-it8-customer-{name}-{run}"
            customer_ids.append(customer_id)
            db.customers.insert_one(
                {
                    "id": customer_id,
                    "created_at": "2026-02-01T00:00:00+00:00",
                    "updated_at": "2026-02-01T00:00:00+00:00",
                    "record_version": 1,
                    "business_name": f"QA IT8 {name} Biz",
                    "name": f"QA {name}",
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
                        "id": f"qa-it8-wallet-{name}-{run}",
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
            "name": f"QA IT8 {name}",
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
        users[name] = {"id": user_id, "email": email, "roles": roles, "customer_id": customer_id}
        passwords[name] = password
        secrets[name] = secret
        user_ids.append(user_id)

    state = {
        "run": run,
        "db": db,
        "mongo": mongo,
        "users": users,
        "passwords": passwords,
        "secrets": secrets,
        "used_codes": {k: set() for k in users.keys()},
        "created_customer_ids": [],
        "user_ids": user_ids,
        "customer_ids": customer_ids,
    }

    yield state

    db.sessions.delete_many({"user_id": {"$in": user_ids}})
    db.auth_challenges.delete_many({"user_id": {"$in": user_ids}})
    db.vies_checks.delete_many({"actor_id": {"$in": user_ids}})
    db.customer_consents.delete_many({"$or": [{"customer_id": {"$in": customer_ids}}, {"contact_user_id": {"$in": user_ids}}]})
    db.customers.delete_many({"id": {"$in": state["created_customer_ids"] + customer_ids}})
    db.wallets.delete_many({"customer_id": {"$in": state["created_customer_ids"] + customer_ids}})
    db.users.delete_many({"id": {"$in": user_ids}})
    mongo.close()


def test_ui_boundary_vies_evidence_rejects_wrong_actor(qa_state):
    """Lookup evidence is actor-owned and cannot be reused by another identity."""
    s1 = requests.Session()
    s2 = requests.Session()
    a = qa_state["users"]["staff_a"]
    b = qa_state["users"]["staff_b"]

    auth1 = _login(s1, a["email"], qa_state["passwords"]["staff_a"], qa_state["secrets"]["staff_a"], qa_state["used_codes"]["staff_a"])
    auth2 = _login(s2, b["email"], qa_state["passwords"]["staff_b"], qa_state["secrets"]["staff_b"], qa_state["used_codes"]["staff_b"])

    lookup = s1.post(
        f"{API}/crm/vies/lookup",
        json={"country_code": "CY", "vat_number": "123"},
        headers=_headers(auth1["csrf"]),
        timeout=30,
    )
    assert lookup.status_code == 200, lookup.text
    result = lookup.json()

    payload = {
        "business_name": "QA IT8 Wrong Actor",
        "name": "QA Contact",
        "email": f"qa.it8.wrongactor.{qa_state['run']}@example.com",
        "phone": "+35722009000",
        "country_code": "CY",
        "city": "Nicosia",
        "vat_number": result["full_vat_number"],
        "legal_name": "QA IT8 Wrong Actor Ltd",
        "address": "Addr",
        "postal_code": "1010",
        "customer_type": "business",
        "status": "active",
        "reason": "",
        "creation_method": "vies",
        "vies_lookup_id": result["id"],
        "vies_fallback_acknowledged": False,
    }
    forbidden = s2.post(f"{API}/customers", json=payload, headers=_headers(auth2["csrf"]), timeout=30)
    assert forbidden.status_code == 404
    assert forbidden.json()["error"]["code"] == "VIES_CHECK_NOT_FOUND"


def test_nonmfa_enable_then_disable_authenticator_and_login_challenge(qa_state):
    """Non-MFA customer can enable authenticator, then MFA challenge appears and can be disabled with OTP."""
    key = "customer_nonmfa"
    user = qa_state["users"][key]
    old_password = qa_state["passwords"][key]

    session = requests.Session()
    auth_payload = _login(session, user["email"], old_password, None, qa_state["used_codes"][key])
    csrf = auth_payload["csrf"]

    started = session.post(
        f"{API}/auth/profile/authenticator/start",
        json={"current_password": old_password, "current_code": ""},
        headers=_headers(csrf),
        timeout=30,
    )
    assert started.status_code == 200, started.text
    pending = started.json()
    secret = pending["secret"]
    new_used: set[str] = set()

    confirmed = session.post(
        f"{API}/auth/profile/authenticator/confirm",
        json={"challenge": pending["challenge"], "code": _totp_code(secret, new_used)},
        headers=_headers(csrf),
        timeout=30,
    )
    assert confirmed.status_code == 200, confirmed.text

    login_challenge = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": old_password},
        timeout=30,
    )
    assert login_challenge.status_code == 200
    assert login_challenge.json().get("mfa_required") is True

    relog = requests.Session()
    relogin = _login(relog, user["email"], old_password, secret, new_used)
    disabled = relog.post(
        f"{API}/auth/profile/authenticator/disable",
        json={"current_password": old_password, "current_code": _totp_code(secret, new_used)},
        headers=_headers(relogin["csrf"]),
        timeout=30,
    )
    assert disabled.status_code == 200, disabled.text


def test_nonmfa_password_change_no_otp_and_revokes_other_sessions(qa_state):
    """Non-MFA sensitive password update succeeds without OTP and revokes parallel session."""
    key = "customer_other"
    user = qa_state["users"][key]
    old_password = qa_state["passwords"][key]
    new_password = f"Qa!It8NewPassword{qa_state['run']}ZZ"

    s1 = requests.Session()
    s2 = requests.Session()
    p1 = _login(s1, user["email"], old_password, None, qa_state["used_codes"][key])
    _login(s2, user["email"], old_password, None, qa_state["used_codes"][key])

    changed = s1.post(
        f"{API}/auth/profile/password",
        json={
            "current_password": old_password,
            "current_code": "",
            "new_password": new_password,
            "confirm_password": new_password,
        },
        headers=_headers(p1["csrf"]),
        timeout=30,
    )
    assert changed.status_code == 200, changed.text

    revoked = s2.get(f"{API}/auth/me", timeout=30)
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] in {"SESSION_REVOKED", "AUTH_REQUIRED"}

    old_login = requests.post(f"{API}/auth/login", json={"email": user["email"], "password": old_password}, timeout=30)
    assert old_login.status_code == 401

    new_login = requests.post(f"{API}/auth/login", json={"email": user["email"], "password": new_password}, timeout=30)
    assert new_login.status_code == 200
    qa_state["passwords"][key] = new_password


def test_pending_login_mfa_challenge_invalid_after_security_version_change(qa_state):
    """MFA login challenge created before password change cannot be completed afterwards."""
    key = "staff_a"
    user = qa_state["users"][key]
    current_password = qa_state["passwords"][key]
    secret = qa_state["secrets"][key]
    new_password = f"Qa!It8StaffNewPass{qa_state['run']}"

    prelogin = requests.post(
        f"{API}/auth/login",
        json={"email": user["email"], "password": current_password},
        timeout=30,
    )
    assert prelogin.status_code == 200
    challenge = prelogin.json()["challenge"]

    session = requests.Session()
    auth_payload = _login(session, user["email"], current_password, secret, qa_state["used_codes"][key])
    changed = session.post(
        f"{API}/auth/profile/password",
        json={
            "current_password": current_password,
            "current_code": _totp_code(secret, qa_state["used_codes"][key]),
            "new_password": new_password,
            "confirm_password": new_password,
        },
        headers=_headers(auth_payload["csrf"]),
        timeout=30,
    )
    assert changed.status_code == 200, changed.text

    stale = requests.post(
        f"{API}/auth/mfa",
        json={"challenge": challenge, "code": _totp_code(secret, qa_state["used_codes"][key])},
        timeout=30,
    )
    assert stale.status_code == 401
    assert stale.json()["error"]["code"] in {"SESSION_REVOKED", "CHALLENGE_EXPIRED"}


def test_profile_marketing_consent_persists_and_profile_update_keeps_role(qa_state):
    """Customer can toggle marketing consent and keep role unchanged while editing profile fields."""
    key = "customer_nonmfa"
    user = qa_state["users"][key]
    session = requests.Session()
    auth_payload = _login(session, user["email"], qa_state["passwords"][key], None, qa_state["used_codes"][key])
    csrf = auth_payload["csrf"]

    profile = session.get(f"{API}/auth/profile", timeout=30)
    assert profile.status_code == 200
    profile_data = profile.json()
    customer_id = profile_data["marketing_customer_id"]
    assert customer_id == user["customer_id"]

    on = session.post(f"{API}/customers/{customer_id}/consent", json={"allowed": True}, headers=_headers(csrf), timeout=30)
    assert on.status_code == 200
    after_on = session.get(f"{API}/auth/profile", timeout=30)
    assert after_on.status_code == 200
    assert after_on.json()["marketing_consent"] is True

    off = session.post(f"{API}/customers/{customer_id}/consent", json={"allowed": False}, headers=_headers(csrf), timeout=30)
    assert off.status_code == 200
    after_off = session.get(f"{API}/auth/profile", timeout=30)
    assert after_off.status_code == 200
    assert after_off.json()["marketing_consent"] is False

    updated_name = f"QA IT8 Name {qa_state['run']}"
    patch = {
        "name": updated_name,
        "phone": "+35722001199",
        "job_title": "QA",
        "bio": "iteration8",
        "country_code": "CY",
        "city": "Nicosia",
        "address": "Road",
        "postal_code": "1010",
        "language": "en",
        "timezone": "Europe/Nicosia",
    }
    saved = session.patch(f"{API}/auth/profile", json=patch, headers=_headers(csrf), timeout=30)
    assert saved.status_code == 200, saved.text
    assert saved.json()["user"]["name"] == updated_name
    assert saved.json()["user"]["roles"] == ["customer"]


def test_avatar_png_upload_private_download_and_svg_rejected(qa_state):
    """Avatar flow: PNG upload converts to private WebP, anonymous/other blocked, SVG rejected and delete works."""
    owner_key = "customer_nonmfa"
    other_key = "customer_other"

    owner = requests.Session()
    owner_auth = _login(
        owner,
        qa_state["users"][owner_key]["email"],
        qa_state["passwords"][owner_key],
        None,
        qa_state["used_codes"][owner_key],
    )

    upload = owner.post(
        f"{API}/auth/profile/avatar",
        files={"file": ("avatar.png", _png_bytes(), "image/png")},
        headers=_headers(owner_auth["csrf"]),
        timeout=30,
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["user"].get("avatar_url")

    image = owner.get(f"{API}/auth/profile/avatar", timeout=30)
    assert image.status_code == 200
    assert image.headers.get("content-type") == "image/webp"
    assert image.content[:4] == b"RIFF"

    anon = requests.get(f"{API}/auth/profile/avatar", timeout=30)
    assert anon.status_code == 401

    other = requests.Session()
    _login(
        other,
        qa_state["users"][other_key]["email"],
        qa_state["passwords"][other_key],
        None,
        qa_state["used_codes"][other_key],
    )
    other_try = other.get(f"{API}/auth/profile/avatar", timeout=30)
    assert other_try.status_code == 404

    svg = owner.post(
        f"{API}/auth/profile/avatar",
        files={"file": ("avatar.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml")},
        headers=_headers(owner_auth["csrf"]),
        timeout=30,
    )
    assert svg.status_code == 422
    assert svg.json()["error"]["code"] == "INVALID_IMAGE"

    deleted = owner.delete(f"{API}/auth/profile/avatar", headers=_headers(owner_auth["csrf"]), timeout=30)
    assert deleted.status_code == 200
    missing = owner.get(f"{API}/auth/profile/avatar", timeout=30)
    assert missing.status_code == 404


def test_vies_adapter_rejects_synthetic_test_endpoint(monkeypatch):
    """TEST-ONLY/MOCKED boundary: production adapter rejects synthetic test-service endpoint."""
    import vies

    monkeypatch.setenv("VIES_API_URL", "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-test-service")
    result = asyncio.run(vies.check_provider("CY", "123"))
    assert result["state"] == "unavailable"
    assert result["error_code"] == "TEST_ENDPOINT_REJECTED"


def test_vies_adapter_maps_input_error_with_mocked_provider(monkeypatch):
    """TEST-ONLY/MOCKED boundary: provider INVALID_INPUT maps to input_error branch."""
    import vies

    class _FakeStream:
        def __init__(self):
            self.status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aiter_bytes(self):
            payload = b'{"actionSucceed":false,"errorWrappers":[{"error":"INVALID_INPUT"}]}'
            yield payload

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, *args, **kwargs):
            return _FakeStream()

    monkeypatch.setenv("VIES_API_URL", "https://official-vies.example.test/prod")
    monkeypatch.setattr(vies.httpx, "AsyncClient", lambda **kwargs: _FakeClient())

    result = asyncio.run(vies.check_provider("CY", "123"))
    assert result["state"] == "input_error"
    assert result["error_code"] == "INVALID_INPUT"
