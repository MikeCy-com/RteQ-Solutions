"""Iteration10 preview API checks for AI gateway/readiness/knowledge foundation."""

import json
import subprocess
import time
from pathlib import Path

import pyotp
import pytest
import requests
from dotenv import dotenv_values


# AI gateway + structured data + knowledge read-path regression checks against preview.
FRONTEND_ENV = dotenv_values("/app/frontend/.env")
BACKEND_ENV = dotenv_values("/app/backend/.env")
BASE_URL = FRONTEND_ENV["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api/v1"
APP_ORIGIN = (BACKEND_ENV.get("APP_ORIGIN") or "").rstrip("/")
STATE_PATH = Path("/tmp/iteration10_ai_state.json")
_LAST_ADMIN_CODE = None


@pytest.fixture(scope="session")
def qa_state():
    subprocess.run(
        ["python", "/app/backend/tests/iteration10_ai_seed.py", "seed"],
        check=True,
        capture_output=True,
        text=True,
    )
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    yield state
    subprocess.run(
        ["python", "/app/backend/tests/iteration10_ai_seed.py", "cleanup"],
        check=True,
        capture_output=True,
        text=True,
    )


def _login_admin(state: dict) -> tuple[requests.Session, str]:
    global _LAST_ADMIN_CODE
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    first = s.post(
        f"{API}/auth/login",
        json={"email": state["admin"]["email"], "password": state["admin"]["password"]},
        timeout=30,
    )
    assert first.status_code == 200
    challenge = first.json().get("challenge")
    assert challenge
    totp = pyotp.TOTP(state["admin"]["totp_secret"])
    code = totp.now()
    if code == _LAST_ADMIN_CODE:
        # MFA replay protection rejects reused codes; wait for next time-slice.
        while True:
            time.sleep(1)
            code = totp.now()
            if code != _LAST_ADMIN_CODE:
                break
    _LAST_ADMIN_CODE = code
    second = s.post(f"{API}/auth/mfa", json={"challenge": challenge, "code": code}, timeout=30)
    assert second.status_code == 200
    csrf = second.json().get("csrf")
    assert isinstance(csrf, str) and csrf
    return s, csrf


def _login_customer(state: dict) -> tuple[requests.Session, str]:
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(
        f"{API}/auth/login",
        json={"email": state["customer"]["email"], "password": state["customer"]["password"]},
        timeout=30,
    )
    assert r.status_code == 200
    data = r.json()
    csrf = data.get("csrf")
    assert isinstance(csrf, str) and csrf
    return s, csrf


def test_ai_status_and_settings_redaction(qa_state):
    session, _ = _login_admin(qa_state)
    status = session.get(f"{API}/ai/status", timeout=30)
    assert status.status_code == 200
    body = status.json()
    assert body["phase"] == "knowledge_and_support"
    assert body["autonomous_actions"] is False

    settings = session.get(f"{API}/ai/settings", timeout=30)
    assert settings.status_code == 200
    data = settings.json()
    assert data["active_provider"] in {"openai", "anthropic", "gemini", "compatible", "emergent"}
    providers = data["providers"]
    assert any(p["id"] == "openai" for p in providers)
    for p in providers:
        assert "key_configured" in p
        assert "encrypted_key" not in p


def test_ai_disabled_blocks_generation(qa_state):
    session, csrf = _login_admin(qa_state)
    headers = {"X-CSRF-Token": csrf, "Origin": APP_ORIGIN, "Content-Type": "application/json"}
    created = session.post(
        f"{API}/ai/conversations",
        json={"customer_id": None, "tool_id": None, "language": "en"},
        headers=headers,
        timeout=30,
    )
    assert created.status_code == 200
    conversation_id = created.json()["id"]

    ask = session.post(
        f"{API}/ai/conversations/{conversation_id}/ask",
        json={"question": "Check support coverage", "request_id": "it10-ask-0001", "language": "en"},
        headers=headers,
        timeout=30,
    )
    assert ask.status_code == 503
    err = ask.json()["error"]
    assert err["code"] in {"AI_DISABLED", "AI_PROVIDER_NOT_READY"}


def test_customer_cannot_open_ai_settings(qa_state):
    customer, _ = _login_customer(qa_state)
    r = customer.get(f"{API}/ai/settings", timeout=30)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


def test_reserved_connector_read_is_closed(qa_state):
    session, _ = _login_admin(qa_state)
    r = session.get(f"{API}/ai/connectors/teamviewer/read/device_state", timeout=30)
    assert r.status_code == 501
    assert r.json()["error"]["code"] == "CONNECTOR_OPERATION_UNAVAILABLE"


def test_readiness_shows_not_auto_verified_fields(qa_state):
    session, _ = _login_admin(qa_state)
    cid = qa_state["customer"]["id"]
    r = session.get(f"{API}/ai/customers/{cid}/readiness", timeout=30)
    assert r.status_code == 200
    data = r.json()
    assert data["customer_id"] == cid
    assert data["overall_readiness"] == 0
    assert isinstance(data["identity_gaps"], list)
    assert len(data["identity_gaps"]) >= 1


def test_knowledge_draft_not_retrievable_until_approved(qa_state):
    session, csrf = _login_admin(qa_state)
    headers = {"X-CSRF-Token": csrf, "Origin": APP_ORIGIN, "Content-Type": "application/json"}
    marker = qa_state["run"]
    created = session.post(
        f"{API}/ai/knowledge",
        json={
            "title": f"QA AI Draft {marker}",
            "category": "support",
            "content": f"Only draft content {marker} for AI retrieval block check.",
            "tags": ["qa", "iteration10"],
            "language": "en",
            "visibility": "customer",
            "customer_id": None,
            "revision": 1,
        },
        headers=headers,
        timeout=30,
    )
    assert created.status_code == 200
    article = created.json()
    assert article["status"] == "draft"
    assert article["ai_approval"] is None

    search = session.get(f"{API}/ai/knowledge/search/approved?q={marker}", timeout=30)
    assert search.status_code == 200
    assert search.json() == []
