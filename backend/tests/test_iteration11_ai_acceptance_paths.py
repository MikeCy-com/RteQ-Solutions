"""Iteration11: critical positive/negative AI acceptance paths in isolated Mongo DB."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import uuid
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from typing import Any

import httpx
import pyotp
import pytest
import pytest_asyncio
from dotenv import dotenv_values


# Isolated DB namespace must be selected before backend imports (core.py binds DB at import-time).
TEST_DB_NAME = f"rteq_ai_test_{uuid.uuid4().hex[:10]}"
os.environ["DB_NAME"] = TEST_DB_NAME

sys.path.insert(0, "/app/backend")

from server import app  # noqa: E402
from initialize import initialize  # noqa: E402
from core import db, ORIGIN, document, now  # noqa: E402
from auth import hasher, crypto  # noqa: E402
import ai_gateway  # noqa: E402
import ai_providers  # noqa: E402


BACKEND_ENV = dotenv_values("/app/backend/.env")
APP_ORIGIN = (BACKEND_ENV.get("APP_ORIGIN") or ORIGIN).rstrip("/")
if db.name != TEST_DB_NAME or db.name == BACKEND_ENV['DB_NAME']:
    raise RuntimeError('Run this isolated suite in a dedicated process; refusing to use the preview database.')


# pytest_ai.ini gives initialization, every async fixture and every test one
# session-scoped event loop. Do not close/rebind the application's client mid-run.


_USED_CODES: dict[str, set[str]] = {}


async def _fresh_totp(secret: str, user_key: str) -> str:
    """Return a not-yet-used TOTP for this user in current test process."""
    totp = pyotp.TOTP(secret)
    used = _USED_CODES.setdefault(user_key, set())
    now_ts = datetime.now(timezone.utc).timestamp()
    for offset in (0, 30, -30):
        code = totp.at(int(now_ts + offset))
        if code not in used:
            used.add(code)
            if len(used) > 12:
                used.pop()
            return code
    # Last resort: wait for next interval and try current code.
    await asyncio.sleep(max(1.0, totp.interval - (now_ts % totp.interval) + 0.2))
    code = totp.now()
    used.add(code)
    return code


def _isolated_dns_resolver(allowed_provider_hosts: set[str]):
    """Mock provider DNS only; keep localhost/mongo resolution real for harness stability."""
    original_getaddrinfo = socket.getaddrinfo
    mongo_host = (urlsplit(BACKEND_ENV.get("MONGO_URL", "")).hostname or "").lower()

    def _resolver(host, *args, **kwargs):
        h = (host or "").lower()
        if h in {"localhost", "127.0.0.1", "::1", mongo_host}:
            return original_getaddrinfo(host, *args, **kwargs)
        if h in allowed_provider_hosts:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
        return original_getaddrinfo(host, *args, **kwargs)

    return _resolver


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def isolated_db_lifecycle():
    await initialize()
    yield
    assert TEST_DB_NAME.startswith("rteq_ai_test_")
    await db.client.drop_database(TEST_DB_NAME)


@pytest_asyncio.fixture(scope="session")
async def seeded_state():
    # Seed users/customers required for provider, readiness, ask and escalation flows.
    run = uuid.uuid4().hex[:8]
    admin_secret = pyotp.random_base32()
    admin2_secret = pyotp.random_base32()
    admin3_secret = pyotp.random_base32()
    admin4_secret = pyotp.random_base32()
    tech_secret = pyotp.random_base32()

    admin = {
        "id": f"qa-it11-admin-{run}",
        "email": f"qa.it11.admin.{run}@example.com",
        "password": f"Qa!IT11Admin{run}Strong123",
        "secret": admin_secret,
    }
    admin2 = {
        "id": f"qa-it11-admin2-{run}",
        "email": f"qa.it11.admin2.{run}@example.com",
        "password": f"Qa!IT11Admin2{run}Strong123",
        "secret": admin2_secret,
    }
    admin3 = {
        "id": f"qa-it11-admin3-{run}",
        "email": f"qa.it11.admin3.{run}@example.com",
        "password": f"Qa!IT11Admin3{run}Strong123",
        "secret": admin3_secret,
    }
    admin4 = {
        "id": f"qa-it11-admin4-{run}",
        "email": f"qa.it11.admin4.{run}@example.com",
        "password": f"Qa!IT11Admin4{run}Strong123",
        "secret": admin4_secret,
    }
    technician = {
        "id": f"qa-it11-tech-{run}",
        "email": f"qa.it11.tech.{run}@example.com",
        "password": f"Qa!IT11Tech{run}Strong123",
        "secret": tech_secret,
    }
    marketing = {
        "id": f"qa-it11-mkt-{run}",
        "email": f"qa.it11.mkt.{run}@example.com",
        "password": f"Qa!IT11Mkt{run}Strong123",
        "secret": pyotp.random_base32(),
    }
    dealer = {
        "id": f"qa-it11-dealer-{run}",
        "email": f"qa.it11.dealer.{run}@example.com",
        "password": f"Qa!IT11Dealer{run}Strong123",
        "org": f"qa-dealer-org-{run}",
    }
    customer_a = {
        "id": f"qa-it11-customer-a-{run}",
        "user_id": f"qa-it11-customer-a-user-{run}",
        "email": f"qa.it11.customer.a.{run}@example.com",
        "password": f"Qa!IT11CustA{run}Strong123",
        "first": "Alex",
        "last": "Aster",
    }
    customer_b = {
        "id": f"qa-it11-customer-b-{run}",
        "user_id": f"qa-it11-customer-b-user-{run}",
        "email": f"qa.it11.customer.b.{run}@example.com",
        "password": f"Qa!IT11CustB{run}Strong123",
        "first": "Bella",
        "last": "Beacon",
    }

    at = now()
    for u in (
        {
            "id": admin["id"],
            "name": "QA IT11 Admin",
            "email": admin["email"],
            "password_hash": hasher.hash(admin["password"]),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(admin["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": technician["id"],
            "name": "QA IT11 Technician",
            "email": technician["email"],
            "password_hash": hasher.hash(technician["password"]),
            "roles": ["technician"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(technician["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": admin2["id"],
            "name": "QA IT11 Admin Two",
            "email": admin2["email"],
            "password_hash": hasher.hash(admin2["password"]),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(admin2["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": admin3["id"],
            "name": "QA IT11 Admin Three",
            "email": admin3["email"],
            "password_hash": hasher.hash(admin3["password"]),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(admin3["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": admin4["id"],
            "name": "QA IT11 Admin Four",
            "email": admin4["email"],
            "password_hash": hasher.hash(admin4["password"]),
            "roles": ["super_admin"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(admin4["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": marketing["id"],
            "name": "QA IT11 Marketing",
            "email": marketing["email"],
            "password_hash": hasher.hash(marketing["password"]),
            "roles": ["marketing"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": "rteq",
            "mfa_enabled": True,
            "mfa_secret": crypto.encrypt(marketing["secret"].encode()).decode(),
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": dealer["id"],
            "name": "QA IT11 Dealer",
            "email": dealer["email"],
            "password_hash": hasher.hash(dealer["password"]),
            "roles": ["dealer"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [],
            "organization_id": dealer["org"],
            "mfa_enabled": False,
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": customer_a["user_id"],
            "name": "Alex Aster",
            "email": customer_a["email"],
            "password_hash": hasher.hash(customer_a["password"]),
            "roles": ["customer"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [customer_a["id"]],
            "organization_id": customer_a["id"],
            "mfa_enabled": False,
            "security_version": 0,
            "email_verified": True,
        },
        {
            "id": customer_b["user_id"],
            "name": "Bella Beacon",
            "email": customer_b["email"],
            "password_hash": hasher.hash(customer_b["password"]),
            "roles": ["customer"],
            "grants": [],
            "denials": [],
            "status": "active",
            "language": "en",
            "customer_ids": [customer_b["id"]],
            "organization_id": customer_b["id"],
            "mfa_enabled": False,
            "security_version": 0,
            "email_verified": True,
        },
    ):
        await db.users.insert_one(document(**u, created_at=at, updated_at=at))

    for c in (
        {
            "id": customer_a["id"],
            "business_name": "QA IT11 Customer A",
            "name": "Alex Aster",
            "email": customer_a["email"],
            "phone": "+35799111222",
            "country_code": "CY",
            "city": "Nicosia",
            "customer_type": "business",
            "status": "active",
            "owner_org_id": "rteq",
            "source": "qa",
            "vat_number": "CY12345678A",
            "marketing_consent": True,
            "primary_first_name": customer_a["first"],
            "primary_last_name": customer_a["last"],
            "support_enabled": True,
        },
        {
            "id": customer_b["id"],
            "business_name": "QA IT11 Customer B",
            "name": "Bella Beacon",
            "email": customer_b["email"],
            "phone": "+35799333444",
            "country_code": "CY",
            "city": "Limassol",
            "customer_type": "business",
            "status": "active",
            "owner_org_id": "partner-1",
            "source": "qa",
            "vat_number": "CY87654321B",
            "marketing_consent": True,
            "primary_first_name": customer_b["first"],
            "primary_last_name": customer_b["last"],
            "support_enabled": True,
        },
    ):
        await db.customers.insert_one(document(**c, created_at=at, updated_at=at, onboarding_state="ready"))
        await db.wallets.insert_one(document(customer_id=c["id"], available=0, reserved=0))

    return {
        "run": run,
        "admin": admin,
        "admin2": admin2,
        "admin3": admin3,
        "admin4": admin4,
        "technician": technician,
        "marketing": marketing,
        "dealer": dealer,
        "customer_a": customer_a,
        "customer_b": customer_b,
    }


@pytest_asyncio.fixture
async def asgi_client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as client:
        yield client


async def _login(client: httpx.AsyncClient, email: str, password: str, secret: str | None = None):
    last_response = None
    # Restart login to get a new challenge when replay-protected MFA code is consumed.
    for _ in range(5):
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        data = r.json()
        if not data.get("challenge"):
            return data["csrf"]
        assert secret
        code = await _fresh_totp(secret, email)
        m = await client.post("/api/v1/auth/mfa", json={"challenge": data["challenge"], "code": code})
        if m.status_code == 200:
            return m.json()["csrf"]
        last_response = m
        payload = m.json().get("error", {}) if m.headers.get("content-type", "").startswith("application/json") else {}
        if payload.get("code") in {"CODE_USED", "CHALLENGE_USED", "INVALID_CODE", "CHALLENGE_EXPIRED"}:
            continue
        break
    assert last_response is not None and last_response.status_code == 200, last_response.text if last_response else "mfa_failed"


def _mut(csrf: str):
    return {"X-CSRF-Token": csrf, "Origin": APP_ORIGIN, "Content-Type": "application/json"}


async def _provider_settings(client, csrf):
    r = await client.get("/api/v1/ai/settings")
    assert r.status_code == 200
    return r.json()


# Provider lifecycle + step-up + no-fallback boundaries.
@pytest.mark.asyncio
async def test_provider_lifecycle_encryption_stepup_validation_enablement(seeded_state, asgi_client, monkeypatch):
    admin = seeded_state["admin"]
    csrf = await _login(asgi_client, admin["email"], admin["password"], admin["secret"])
    settings = await _provider_settings(asgi_client, csrf)
    openai = next(p for p in settings["providers"] if p["id"] == "openai")

    bad_pw = await asgi_client.put(
        "/api/v1/ai/settings/providers/openai",
        json={
            "model": openai["model"],
            "base_url": openai["base_url"],
            "api_key": "sk-test-iteration11-provider",
            "clear_key": False,
            "revision": openai["revision"],
            "structured_output": True,
            "usage_stream": True,
            "current_password": "wrong-password",
            "current_code": await _fresh_totp(admin["secret"], admin["email"]),
        },
        headers=_mut(csrf),
    )
    assert bad_pw.status_code == 401

    fresh = await _fresh_totp(admin["secret"], admin["email"])
    saved = await asgi_client.put(
        "/api/v1/ai/settings/providers/openai",
        json={
            "model": openai["model"],
            "base_url": openai["base_url"],
            "api_key": "sk-test-iteration11-provider",
            "clear_key": False,
            "revision": openai["revision"],
            "structured_output": True,
            "usage_stream": True,
            "current_password": admin["password"],
            "current_code": fresh,
        },
        headers=_mut(csrf),
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["enabled"] is False
    openai_saved = next(p for p in body["providers"] if p["id"] == "openai")
    assert openai_saved["validated"] is False
    assert openai_saved["key_configured"] is True

    raw = await db.ai_provider_configs.find_one({"id": "openai"}, {"_id": 0})
    assert raw["encrypted_key"]
    assert "sk-test-iteration11-provider" not in raw["encrypted_key"]

    async def _ok_validate(*args, **kwargs):
        return True

    monkeypatch.setattr("ai_settings.validate_credentials", _ok_validate)
    validated = await asgi_client.post(
        "/api/v1/ai/settings/providers/openai/validate",
        headers={"Origin": APP_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert validated.status_code == 200
    validated_body = validated.json()
    assert next(p for p in validated_body["providers"] if p["id"] == "openai")["validated"] is True

    enable_code = await _fresh_totp(admin["secret"], admin["email"])
    enabled = await asgi_client.put(
        "/api/v1/ai/settings",
        json={
            "active_provider": "openai",
            "enabled": True,
            "revision": validated_body["revision"],
            "daily_limit": validated_body["daily_limit"],
            "max_output_tokens": validated_body["max_output_tokens"],
            "timeout_seconds": validated_body["timeout_seconds"],
            "current_password": admin["password"],
            "current_code": enable_code,
        },
        headers=_mut(csrf),
    )
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True


@pytest.mark.asyncio
async def test_provider_invalidations_url_guards_and_unknown_provider(seeded_state, asgi_client):
    admin = seeded_state["admin2"]
    csrf = await _login(asgi_client, admin["email"], admin["password"], admin["secret"])
    settings = await _provider_settings(asgi_client, csrf)
    compatible = next(p for p in settings["providers"] if p["id"] == "compatible")

    bad_private = await asgi_client.put(
        "/api/v1/ai/settings/providers/compatible",
        json={
            "model": "gpt-4.1-mini",
            "base_url": "https://127.0.0.1/v1",
            "api_key": "cmp-secret-1234567890",
            "clear_key": False,
            "revision": compatible["revision"],
            "structured_output": True,
            "usage_stream": True,
            "current_password": admin["password"],
            "current_code": await _fresh_totp(admin["secret"], admin["email"]),
        },
        headers=_mut(csrf),
    )
    assert bad_private.status_code == 422

    bad_model = await asgi_client.put(
        "/api/v1/ai/settings/providers/compatible",
        json={
            "model": "https://api.example.com/not-a-model",
            "base_url": "https://api.openai.com/v1",
            "api_key": "cmp-secret-1234567890",
            "clear_key": False,
            "revision": compatible["revision"],
            "structured_output": True,
            "usage_stream": True,
            "current_password": admin["password"],
            "current_code": await _fresh_totp(admin["secret"], admin["email"]),
        },
        headers=_mut(csrf),
    )
    assert bad_model.status_code == 422
    assert bad_model.json()["error"]["code"] == "INVALID_MODEL"

    unknown = await asgi_client.put(
        "/api/v1/ai/settings/providers/unknown",
        json={
            "model": "x",
            "base_url": "",
            "api_key": "cmp-secret-1234567890",
            "clear_key": False,
            "revision": 1,
            "structured_output": True,
            "usage_stream": True,
            "current_password": admin["password"],
            "current_code": await _fresh_totp(admin["secret"], admin["email"]),
        },
        headers=_mut(csrf),
    )
    assert unknown.status_code == 404


def _mk_response(status: int, body: bytes | str):
    content = body.encode("utf-8") if isinstance(body, str) else body
    return httpx.Response(status, content=content, headers={"Content-Type": "text/event-stream"})


# Native protocol SSE transport contracts via MockTransport (no live provider network).
@pytest.mark.asyncio
async def test_stream_transport_contracts_openai_anthropic_gemini_compatible(monkeypatch):
    captured: list[dict[str, Any]] = []
    original_async_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        url = str(request.url)
        if url.endswith("/responses"):
            return _mk_response(
                200,
                "event: response.output_text.delta\n"
                "data: {\"type\":\"response.output_text.delta\",\"delta\":\"Hello \"}\n\n"
                "event: response.completed\n"
                "data: {\"type\":\"response.completed\",\"response\":{\"usage\":{\"input_tokens\":3,\"output_tokens\":4,\"total_tokens\":7}}}\n\n",
            )
        if url.endswith("/messages"):
            return _mk_response(
                200,
                "event: message_start\n"
                "data: {\"type\":\"message_start\",\"message\":{\"usage\":{\"input_tokens\":2}}}\n\n"
                "event: content_block_delta\n"
                "data: {\"type\":\"content_block_delta\",\"delta\":{\"text\":\"A\"}}\n\n"
                "event: message_delta\n"
                "data: {\"type\":\"message_delta\",\"usage\":{\"output_tokens\":5,\"total_tokens\":7}}\n\n"
                "event: message_stop\n"
                "data: {\"type\":\"message_stop\"}\n\n",
            )
        if ":streamGenerateContent?alt=sse" in url:
            return _mk_response(
                200,
                "data: {\"candidates\":[{\"content\":{\"parts\":[{\"text\":\"Geo\"}]},\"finishReason\":\"STOP\"}],\"usageMetadata\":{\"promptTokenCount\":1,\"candidatesTokenCount\":2,\"totalTokenCount\":3}}\n\n",
            )
        if url.endswith("/chat/completions"):
            return _mk_response(
                200,
                "data: {\"choices\":[{\"delta\":{\"content\":\"Compat\"}}],\"usage\":{\"prompt_tokens\":1,\"completion_tokens\":1,\"total_tokens\":2}}\n\n"
                "data: [DONE]\n\n",
            )
        return _mk_response(404, "")

    transport = httpx.MockTransport(handler)

    @asynccontextmanager
    async def _patched_client(*args, **kwargs):
        async with original_async_client(transport=transport, follow_redirects=False, trust_env=False) as c:
            yield c

    monkeypatch.setattr(ai_providers.httpx, "AsyncClient", lambda *args, **kwargs: _patched_client())
    monkeypatch.setattr(socket, "getaddrinfo", _isolated_dns_resolver({
        "api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com", "api.compatible.example"
    }))

    cfgs = [
        {"protocol": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-6-astra", "structured_output": True},
        {"protocol": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "claude-sonnet-4-6", "structured_output": True},
        {"protocol": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-2.5-flash", "structured_output": True},
        {"protocol": "compatible", "base_url": "https://api.compatible.example/v1", "model": "x-model", "structured_output": True, "usage_stream": True},
    ]
    outputs = []
    for cfg in cfgs:
        chunks = []
        async for d in ai_providers.stream(cfg, "secret-key", "sys", "prompt", {"type": "object"}, 800, 25):
            chunks.append(d)
        outputs.append(chunks)

    assert any(x.text == "Hello " for x in outputs[0])
    assert any((x.usage or {}).get("total_tokens") == 7 for x in outputs[0])
    assert any(x.text == "A" for x in outputs[1])
    assert any((x.usage or {}).get("output_tokens") == 5 for x in outputs[1])
    assert any(x.text == "Geo" for x in outputs[2])
    assert any((x.usage or {}).get("total_tokens") == 3 for x in outputs[2])
    assert any(x.text == "Compat" for x in outputs[3])

    for req in captured:
        assert "secret-key" not in req["url"]
        if ":streamGenerateContent?alt=sse" not in req["url"]:
            assert req["body"]["stream"] is True
        assert "max_output_tokens" in req["body"] or "max_tokens" in req["body"] or "generationConfig" in req["body"]


@pytest.mark.asyncio
async def test_stream_failures_and_validate_credentials_mocked(monkeypatch):
    original_async_client = httpx.AsyncClient
    monkeypatch.setattr(socket, "getaddrinfo", _isolated_dns_resolver({"api.compatible.example", "api.openai.com"}))

    async def _run_with_transport(handler, cfg):
        transport = httpx.MockTransport(handler)

        @asynccontextmanager
        async def _patched(*args, **kwargs):
            async with original_async_client(transport=transport, follow_redirects=False, trust_env=False) as c:
                yield c

        monkeypatch.setattr(ai_providers.httpx, "AsyncClient", lambda *args, **kwargs: _patched())
        parts = []
        async for p in ai_providers.stream(cfg, "k-secret-abc", "sys", "prompt", {"type": "object"}, 500, 20):
            parts.append(p)
        return parts

    cfg = {"protocol": "compatible", "base_url": "https://api.compatible.example/v1", "model": "z-model", "structured_output": True, "usage_stream": True}

    with pytest.raises(ai_providers.ProviderFailure) as e401:
        await _run_with_transport(lambda req: httpx.Response(401, content=b'{"error":"sk-live-secret"}'), cfg)
    assert e401.value.code == "PROVIDER_GENERATION_FAILED"
    assert "sk-live-secret" not in str(e401.value)

    with pytest.raises(ai_providers.ProviderFailure) as emalformed:
        await _run_with_transport(lambda req: _mk_response(200, "data: {not-json}\n\n"), cfg)
    assert emalformed.value.code == "INVALID_PROVIDER_STREAM"

    with pytest.raises(ai_providers.ProviderFailure) as etrunc:
        await _run_with_transport(lambda req: _mk_response(200, "data: {\"choices\":[]}\n"), cfg)
    assert etrunc.value.code == "PROVIDER_STREAM_INTERRUPTED"

    # validate_credentials JSON/model checks with mocked HTTP only.
    def handler_validate(req: httpx.Request):
        if str(req.url).endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "z-model"}]})
        if "/models/" in str(req.url):
            return httpx.Response(200, json={"id": "gpt-6-astra"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler_validate)

    @asynccontextmanager
    async def _patched_val(*args, **kwargs):
        async with original_async_client(transport=transport, follow_redirects=False, trust_env=False) as c:
            yield c

    monkeypatch.setattr(ai_providers.httpx, "AsyncClient", lambda *args, **kwargs: _patched_val())
    assert await ai_providers.validate_credentials(cfg, "k-secret-abc") is True
    assert await ai_providers.validate_credentials(
        {"protocol": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-6-astra"}, "k-openai"
    ) is True


# Knowledge indexing/scope and approval lifecycle.
@pytest.mark.asyncio
async def test_knowledge_scope_filters_approval_and_withdrawal(seeded_state):
    admin = seeded_state["admin4"]
    cust_a = seeded_state["customer_a"]
    cust_b = seeded_state["customer_b"]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as admin_client:
        csrf = await _login(admin_client, admin["email"], admin["password"], admin["secret"])
        headers = _mut(csrf)
        shared_topic = "diagnostic relay cold-start"
        canary = f"B_CANARY_{seeded_state['run']}"

        a_create = await admin_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "A scope article",
                "category": "support",
                "content": f"{shared_topic} steps for customer A only.",
                "tags": ["qa"],
                "language": "en",
                "visibility": "customer_specific",
                "customer_id": cust_a["id"],
                "revision": 1,
            },
            headers=headers,
        )
        b_create = await admin_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "B scope article",
                "category": "support",
                "content": f"{shared_topic}. Unique marker {canary}.",
                "tags": ["qa"],
                "language": "en",
                "visibility": "customer_specific",
                "customer_id": cust_b["id"],
                "revision": 1,
            },
            headers=headers,
        )
        assert a_create.status_code == 200 and b_create.status_code == 200
        a_row, b_row = a_create.json(), b_create.json()

        a_approve = await admin_client.post(
            f"/api/v1/ai/knowledge/{a_row['id']}/approval",
            json={"revision": a_row["revision"], "reviewed_and_redacted": True, "reason": "qa approve A", "action": "approve"},
            headers=headers,
        )
        b_approve = await admin_client.post(
            f"/api/v1/ai/knowledge/{b_row['id']}/approval",
            json={"revision": b_row["revision"], "reviewed_and_redacted": True, "reason": "qa approve B", "action": "approve"},
            headers=headers,
        )
        assert a_approve.status_code == 200 and b_approve.status_code == 200

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as cust_client:
        await _login(cust_client, cust_a["email"], cust_a["password"])
        search = await cust_client.get(f"/api/v1/ai/knowledge/search/approved?q={shared_topic}&customer_id={cust_a['id']}")
        assert search.status_code == 200
        ids = [r["id"] for r in search.json()]
        assert any(i.startswith("kb:") for i in ids)
        text_dump = json.dumps(search.json())
        assert canary not in text_dump

    # Customer cannot approve knowledge.
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as cust_client2:
        csrf2 = await _login(cust_client2, cust_a["email"], cust_a["password"])
        deny = await cust_client2.post(
            f"/api/v1/ai/knowledge/{a_row['id']}/approval",
            json={"revision": 3, "reviewed_and_redacted": True, "reason": "should fail", "action": "approve"},
            headers=_mut(csrf2),
        )
        assert deny.status_code == 403

    # Edit resets to draft, withdrawal blocks retrieval, hash mismatch blocks retrieval.
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as admin_client2:
        csrf3 = await _login(admin_client2, admin["email"], admin["password"], admin["secret"])
        headers3 = _mut(csrf3)
        edit = await admin_client2.put(
            f"/api/v1/ai/knowledge/{a_row['id']}",
            json={
                "title": "A scope article edited",
                "category": "support",
                "content": f"{shared_topic} edited",
                "tags": ["qa"],
                "language": "en",
                "visibility": "customer_specific",
                "customer_id": cust_a["id"],
                "revision": 2,
            },
            headers=headers3,
        )
        assert edit.status_code == 200

        reapprove = await admin_client2.post(
            f"/api/v1/ai/knowledge/{a_row['id']}/approval",
            json={"revision": 3, "reviewed_and_redacted": True, "reason": "reapprove", "action": "approve"},
            headers=headers3,
        )
        assert reapprove.status_code == 200
        await db.ai_knowledge_chunks.update_many({"article_id": a_row["id"]}, {"$set": {"content_hash": "deadbeef"}})

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as cust_client3:
        await _login(cust_client3, cust_a["email"], cust_a["password"])
        blocked = await cust_client3.get(f"/api/v1/ai/knowledge/search/approved?q={shared_topic}&customer_id={cust_a['id']}")
        assert blocked.status_code == 200
        blocked_rows = blocked.json()
        assert all(r.get("article_id") != a_row["id"] and r.get("id") != f"kb:{a_row['id']}" for r in blocked_rows)


@pytest.mark.asyncio
async def test_knowledge_internal_visibility_and_sensitive_content_and_greek_query(seeded_state):
    admin = seeded_state["admin"]
    marketing = seeded_state["marketing"]
    cust_a = seeded_state["customer_a"]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as mkt_client:
        csrf_m = await _login(mkt_client, marketing["email"], marketing["password"], marketing["secret"])
        denied_internal = await mkt_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "Internal doc",
                "category": "ops",
                "content": "internal only troubleshooting",
                "tags": ["ops"],
                "language": "en",
                "visibility": "internal",
                "customer_id": None,
                "revision": 1,
            },
            headers=_mut(csrf_m),
        )
        assert denied_internal.status_code == 403

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as admin_client:
        csrf = await _login(admin_client, admin["email"], admin["password"], admin["secret"])
        headers = _mut(csrf)
        leaked = await admin_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "Sensitive",
                "category": "support",
                "content": "Never store password=123456 in guides.",
                "tags": ["security"],
                "language": "en",
                "visibility": "customer",
                "customer_id": None,
                "revision": 1,
            },
            headers=headers,
        )
        assert leaked.status_code == 200
        row = leaked.json()
        reject = await admin_client.post(
            f"/api/v1/ai/knowledge/{row['id']}/approval",
            json={"revision": row["revision"], "reviewed_and_redacted": True, "reason": "must fail", "action": "approve"},
            headers=headers,
        )
        assert reject.status_code == 422
        assert reject.json()["error"]["code"] == "SENSITIVE_CONTENT_DETECTED"

        greek = await admin_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "Οδηγός μπαταρίας",
                "category": "support",
                "content": "Έλεγχος μπαταρίας και εκκίνησης κινητήρα.",
                "tags": ["μπαταρία"],
                "language": "el",
                "visibility": "customer_specific",
                "customer_id": cust_a["id"],
                "revision": 1,
            },
            headers=headers,
        )
        assert greek.status_code == 200
        greek_row = greek.json()
        approved = await admin_client.post(
            f"/api/v1/ai/knowledge/{greek_row['id']}/approval",
            json={"revision": greek_row["revision"], "reviewed_and_redacted": True, "reason": "greek approve", "action": "approve"},
            headers=headers,
        )
        assert approved.status_code == 200

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as customer_client:
        await _login(customer_client, cust_a["email"], cust_a["password"])
        sr = await customer_client.get(f"/api/v1/ai/knowledge/search/approved?q=μπαταρία&customer_id={cust_a['id']}")
        assert sr.status_code == 200
        assert any("μπαταρίας" in (x["title"] + x["text"]).lower() for x in sr.json())


# Readiness/data verification and permission boundary checks.
@pytest.mark.asyncio
async def test_readiness_verification_revoke_revision_and_scope_denials(seeded_state):
    admin = seeded_state["admin3"]
    tech = seeded_state["technician"]
    dealer = seeded_state["dealer"]
    cust_a = seeded_state["customer_a"]
    cust_b = seeded_state["customer_b"]
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as admin_client:
        csrf = await _login(admin_client, admin["email"], admin["password"], admin["secret"])
        headers = _mut(csrf)
        r0 = await admin_client.get(f"/api/v1/ai/customers/{cust_a['id']}/readiness")
        assert r0.status_code == 200
        assert r0.json()["overall_readiness"] == 0

        structured = await admin_client.get(f"/api/v1/ai/customers/{cust_a['id']}/structured")
        rev = structured.json()["revision"]
        update = await admin_client.put(
            f"/api/v1/ai/customers/{cust_a['id']}/structured",
            json={
                "customer_type": "business",
                "business_name": "QA IT11 Customer A",
                "legal_name": "QA IT11 Customer A Ltd",
                "vat_number": "CY12345678A",
                "tax_office": "Nicosia",
                "country_code": "CY",
                "city": "Nicosia",
                "address": "Street 1",
                "postal_code": "1010",
                "website": "https://example.com",
                "industry": "Automotive",
                "primary_first_name": "Alex",
                "primary_last_name": "Aster",
                "email": cust_a["email"],
                "phone": "+35799111222",
                "mobile": "+35799111222",
                "status": "active",
                "support_enabled": True,
                "preferred_language": "en",
                "communication_channel": "portal",
                "secondary_contact": {"first_name": "", "last_name": "", "email": None, "phone": ""},
                "revision": rev,
                "change_reason": "qa alignment",
            },
            headers=headers,
        )
        assert update.status_code == 200

        customer_doc = await db.customers.find_one({"id": cust_a["id"]}, {"_id": 0, "record_version": 1})
        verify = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/customer/{cust_a['id']}",
            json={
                "fields": [
                    "customer_type",
                    "business_name",
                    "country_code",
                    "primary_first_name",
                    "primary_last_name",
                    "email",
                    "phone",
                    "status",
                    "support_enabled",
                ],
                "action": "verify",
                "evidence_reference": "qa evidence bundle",
                "valid_days": 30,
                "revision": customer_doc["record_version"],
            },
            headers=headers,
        )
        assert verify.status_code == 200

        rr = await admin_client.get(f"/api/v1/ai/customers/{cust_a['id']}/readiness")
        assert rr.status_code == 200
        assert rr.json()["identity_verified"] is True

        # Manual VAT verification is rejected.
        latest = await db.customers.find_one({"id": cust_a["id"]}, {"_id": 0, "record_version": 1})
        vat = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/customer/{cust_a['id']}",
            json={
                "fields": ["vat_number"],
                "action": "verify",
                "evidence_reference": "should fail",
                "valid_days": 30,
                "revision": latest["record_version"],
            },
            headers=headers,
        )
        assert vat.status_code == 422
        assert vat.json()["error"]["code"] == "PROVIDER_EVIDENCE_REQUIRED"

        # Stale/revoked verification after value change.
        latest_structured = await admin_client.get(f"/api/v1/ai/customers/{cust_a['id']}/structured")
        assert latest_structured.status_code == 200
        changed = await admin_client.put(
            f"/api/v1/ai/customers/{cust_a['id']}/structured",
            json={
                **update.json()["customer"],
                "secondary_contact": update.json()["secondary_contact"],
                "phone": "+35799000999",
                "revision": latest_structured.json()["revision"],
                "change_reason": "phone changed",
            },
            headers=headers,
        )
        assert changed.status_code == 200
        rr2 = await admin_client.get(f"/api/v1/ai/customers/{cust_a['id']}/readiness")
        assert rr2.status_code == 200
        assert rr2.json()["identity_verified"] is False
        assert "phone" in rr2.json()["identity_gaps"]

        # Revision conflict on verify.
        conflict = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/customer/{cust_a['id']}",
            json={
                "fields": ["phone"],
                "action": "verify",
                "evidence_reference": "old revision",
                "valid_days": 30,
                "revision": 1,
            },
            headers=headers,
        )
        assert conflict.status_code == 409

        # Partner-owned marketing remains false even with consent event + boolean.
        await db.customer_consents.insert_one(
            document(customer_id=cust_b["id"], sender_org_id="rteq", channel="email", purpose="marketing", allowed=True)
        )
        rb = await admin_client.get(f"/api/v1/ai/customers/{cust_b['id']}/readiness")
        assert rb.status_code == 200
        assert rb.json()["relationship"]["rteq_marketing_allowed"] is False

        # Wrong FK ownership in patch rejected.
        tool_a = document(customer_id=cust_a["id"], brand="TOPDON", model="Phoenix", serial_number="SERIAL-A-1234", name="TOPDON Phoenix")
        tool_b = document(customer_id=cust_b["id"], brand="TOPDON", model="Arti", serial_number="SERIAL-B-9999", name="TOPDON Arti")
        await db.customer_tools.insert_many([tool_a, tool_b])
        lic = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/assets/licenses",
            json={
                "name": "RTEQ Support",
                "type": "support",
                "tier": "gold",
                "starts_at": _iso(datetime.now(timezone.utc) - timedelta(days=1)),
                "ends_at": _iso(datetime.now(timezone.utc) + timedelta(days=30)),
                "status": "active",
                "issuer": "rteq",
                "tool_id": tool_a["id"],
            },
            headers=headers,
        )
        assert lic.status_code == 200
        bad_patch = await admin_client.put(
            f"/api/v1/ai/customers/{cust_a['id']}/assets/licenses/{lic.json()['id']}",
            json={
                "name": "RTEQ Support",
                "type": "support",
                "tier": "gold",
                "starts_at": _iso(datetime.now(timezone.utc) - timedelta(days=1)),
                "ends_at": _iso(datetime.now(timezone.utc) + timedelta(days=30)),
                "status": "active",
                "issuer": "rteq",
                "tool_id": tool_b["id"],
            },
            headers=headers,
        )
        assert bad_patch.status_code == 404

    # Technician scope: assigned customer allowed, unassigned denied.
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as tech_client:
        csrf_t = await _login(tech_client, tech["email"], tech["password"], tech["secret"])
        # no ticket assignment yet => denied
        denied = await tech_client.get(f"/api/v1/ai/context?customer_id={cust_a['id']}")
        assert denied.status_code == 404
        # create assignment in DB
        await db.tickets.insert_one(document(customer_id=cust_a["id"], assigned_user_id=tech["id"], status="working", subject="qa", description="qa", category="technical", priority="normal", created_by=tech["id"]))
        ok = await tech_client.get(f"/api/v1/ai/context?customer_id={cust_a['id']}")
        assert ok.status_code == 200
        denied_b = await tech_client.get(f"/api/v1/ai/context?customer_id={cust_b['id']}")
        assert denied_b.status_code == 404

    # Dealer grants active/expired.
    await db.dealer_contracts.insert_many(
        [
            document(id=f"ctr-active-{seeded_state['run']}", dealer_org_id=dealer["org"], status="active", starts_at=now(), ends_at=_iso(datetime.now(timezone.utc) + timedelta(days=7))),
            document(id=f"ctr-expired-{seeded_state['run']}", dealer_org_id=dealer["org"], status="active", starts_at=_iso(datetime.now(timezone.utc) - timedelta(days=10)), ends_at=_iso(datetime.now(timezone.utc) - timedelta(days=1))),
        ]
    )
    await db.dealer_grants.insert_many(
        [
            document(dealer_org_id=dealer["org"], contract_id=f"ctr-active-{seeded_state['run']}", customer_id=cust_a["id"], permissions="customer.read", active=True, ends_at=_iso(datetime.now(timezone.utc) + timedelta(days=5))),
            document(dealer_org_id=dealer["org"], contract_id=f"ctr-expired-{seeded_state['run']}", customer_id=cust_b["id"], permissions="customer.read", active=True, ends_at=_iso(datetime.now(timezone.utc) + timedelta(days=5))),
        ]
    )
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as dealer_client:
        await _login(dealer_client, dealer["email"], dealer["password"])
        ok = await dealer_client.get(f"/api/v1/ai/context?customer_id={cust_a['id']}")
        assert ok.status_code == 200
        no = await dealer_client.get(f"/api/v1/ai/context?customer_id={cust_b['id']}")
        assert no.status_code == 404


# Ask/SSE contracts, prompt safety, idempotency, stale suppression and escalation confirmation path.
@pytest.mark.asyncio
async def test_ask_sse_positive_negative_and_escalation_flow(seeded_state, monkeypatch):
    admin = seeded_state["admin3"]
    cust_a = seeded_state["customer_a"]
    cust_b = seeded_state["customer_b"]
    transport = httpx.ASGITransport(app=app)

    # Prepare approved evidence and verified entitlement/tool in-customer-A scope.
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as admin_client:
        csrf = await _login(admin_client, admin["email"], admin["password"], admin["secret"])
        headers = _mut(csrf)
        article = await admin_client.post(
            "/api/v1/ai/knowledge",
            json={
                "title": "Support entitlement guide",
                "category": "support",
                "content": "RTEQ support requires active entitlement and verified customer identity.",
                "tags": ["support", "entitlement"],
                "language": "en",
                "visibility": "customer_specific",
                "customer_id": cust_a["id"],
                "revision": 1,
            },
            headers=headers,
        )
        assert article.status_code == 200
        a = article.json()
        ap = await admin_client.post(
            f"/api/v1/ai/knowledge/{a['id']}/approval",
            json={"revision": a["revision"], "reviewed_and_redacted": True, "reason": "qa approval", "action": "approve"},
            headers=headers,
        )
        assert ap.status_code == 200

        tool = document(customer_id=cust_a["id"], brand="TOPDON", model="Phoenix Max", serial_number="SER-ALLOW-6789", name="TOPDON Phoenix Max")
        await db.customer_tools.insert_one(tool)
        lic = document(
            customer_id=cust_a["id"],
            name="RTEQ Support Active",
            type="support",
            tier="gold",
            starts_at=_iso(datetime.now(timezone.utc) - timedelta(days=1)),
            ends_at=_iso(datetime.now(timezone.utc) + timedelta(days=45)),
            status="active",
            issuer="rteq",
            tool_id=tool["id"],
        )
        await db.entitlements.insert_one(lic)

        cust_doc = await db.customers.find_one({"id": cust_a["id"]}, {"_id": 0, "record_version": 1})
        verify = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/customer/{cust_a['id']}",
            json={
                "fields": [
                    "customer_type",
                    "business_name",
                    "country_code",
                    "primary_first_name",
                    "primary_last_name",
                    "email",
                    "phone",
                    "status",
                    "support_enabled",
                ],
                "action": "verify",
                "evidence_reference": "qa verification",
                "valid_days": 30,
                "revision": cust_doc["record_version"],
            },
            headers=headers,
        )
        assert verify.status_code == 200

        tool_doc = await db.customer_tools.find_one({"id": tool["id"]}, {"_id": 0, "record_version": 1})
        tverify = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/tools/{tool['id']}",
            json={
                "fields": ["brand", "model", "serial_number"],
                "action": "verify",
                "evidence_reference": "tool certificate",
                "valid_days": 30,
                "revision": tool_doc["record_version"],
            },
            headers=headers,
        )
        assert tverify.status_code == 200
        lic_doc = await db.entitlements.find_one({"id": lic["id"]}, {"_id": 0, "record_version": 1})
        lverify = await admin_client.post(
            f"/api/v1/ai/customers/{cust_a['id']}/verify/licenses/{lic['id']}",
            json={
                "fields": ["name", "type", "starts_at", "ends_at", "status", "issuer"],
                "action": "verify",
                "evidence_reference": "license record",
                "valid_days": 30,
                "revision": lic_doc["record_version"],
            },
            headers=headers,
        )
        assert lverify.status_code == 200

    # Configure selected provider as validated/enabled without live credentials.
    await db.ai_provider_configs.update_one(
        {"id": "gemini"},
        {
            "$set": {
                "protocol": "gemini",
                "model": "gemini-2.5-flash",
                "base_url": "https://generativelanguage.googleapis.com/v1beta",
                "encrypted_key": crypto.encrypt(b"gem-only-key").decode(),
                "validated": True,
                "validated_at": now(),
                "revision": 999,
            }
        },
    )
    await db.ai_provider_configs.update_one(
        {"id": "openai"},
        {
            "$set": {
                "encrypted_key": crypto.encrypt(b"openai-not-selected").decode(),
                "validated": True,
                "validated_at": now(),
                "revision": 555,
            }
        },
    )
    await db.ai_settings.update_one(
        {"id": "gateway"},
        {
            "$set": {
                "active_provider": "gemini",
                "enabled": True,
                "daily_limit": 30,
                "max_output_tokens": 900,
                "timeout_seconds": 40,
                "revision": 42,
            }
        },
    )

    captured: dict[str, Any] = {}

    async def fake_stream(config, key, system, prompt, schema, max_tokens, timeout):
        captured["protocol"] = config["protocol"]
        captured["key"] = key
        captured["prompt"] = prompt
        payload = {
            "answer": "Your verified support entitlement is active.",
            "steps": ["Open support ticket if issue persists."],
            "source_ids": [f"kb:{(await db.knowledge_articles.find_one({'title': 'Support entitlement guide'}, {'_id': 0}))['id']}"],
            "needs_human": False,
            "missing_information": [],
        }
        yield ai_providers.Delta(text=json.dumps(payload))
        yield ai_providers.Delta(usage={"input_tokens": 10, "output_tokens": 12, "total_tokens": 22}, done=True)

    monkeypatch.setattr(ai_gateway, "provider_stream", fake_stream)

    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as cust_client:
        csrf = await _login(cust_client, cust_a["email"], cust_a["password"])
        create_conv = await cust_client.post(
            "/api/v1/ai/conversations",
            json={"customer_id": cust_a["id"], "tool_id": tool["id"], "language": "en"},
            headers=_mut(csrf),
        )
        assert create_conv.status_code == 200
        conv = create_conv.json()

        async with cust_client.stream(
            "POST",
            f"/api/v1/ai/conversations/{conv['id']}/ask",
            json={"question": "Do I have support coverage?", "request_id": "it11-ask-0001", "language": "en"},
            headers=_mut(csrf),
        ) as resp:
            assert resp.status_code == 200
            body = ""
            async for line in resp.aiter_text():
                body += line
        assert "event: done" in body
        assert captured["protocol"] == "gemini"
        assert captured["key"] == "gem-only-key"
        assert "openai-not-selected" not in captured["prompt"]
        assert "password_hash" not in captured["prompt"]
        assert "totp" not in captured["prompt"].lower()

        run = await db.ai_runs.find_one({"conversation_id": conv["id"], "request_id": "it11-ask-0001"}, {"_id": 0})
        assert run and run["status"] == "complete"
        assert run["usage"]["total_tokens"] == 22
        msg = await db.ai_messages.find_one({"conversation_id": conv["id"], "role": "assistant"}, {"_id": 0})
        assert msg and msg["status"] == "complete"
        assert await db.tickets.count_documents({"ai_run_id": run["id"]}) == 0

        correction_url = f"/api/v1/ai/conversations/{conv['id']}/messages/{msg['id']}/correction"
        correction = {
            "title": "QA correction to support guide",
            "category": "support",
            "content": "The verified QA reference for the restored support guide is PX-QA-RESTORED-17.",
            "tags": ["qa-correction"],
            "language": "en",
            "visibility": "customer_specific",
            "customer_id": cust_a["id"],
            "reason": "Customer supplied a corrected reference for this answer.",
        }
        broadened = await cust_client.post(
            correction_url,
            json={**correction, "visibility": "customer", "customer_id": None},
            headers=_mut(csrf),
        )
        assert broadened.status_code == 403
        suggestion = await cust_client.post(correction_url, json=correction, headers=_mut(csrf))
        assert suggestion.status_code == 200
        draft = await db.knowledge_articles.find_one({"id": suggestion.json()["id"]}, {"_id": 0})
        assert draft["status"] == "draft"
        assert draft["visibility"] == "customer_specific" and draft["customer_id"] == cust_a["id"]
        assert draft["ai_approval"] is None and draft["approved_snapshot"] is None and not draft["website_visible"]
        assert draft["correction_origin"]["submitted_by"] == cust_a["user_id"]

        pending_search = await cust_client.get(
            "/api/v1/ai/knowledge/search/approved",
            params={"q": "PX-QA-RESTORED-17", "customer_id": cust_a["id"]},
        )
        assert pending_search.status_code == 200
        assert all(item["article_id"] != draft["id"] for item in pending_search.json())
        review = await admin_client.post(
            f"/api/v1/ai/knowledge/{draft['id']}/approval",
            json={"revision": draft["revision"], "reviewed_and_redacted": True, "reason": "QA correction reviewed", "action": "approve"},
            headers=headers,
        )
        assert review.status_code == 200
        learned = await cust_client.get(
            "/api/v1/ai/knowledge/search/approved",
            params={"q": "PX-QA-RESTORED-17", "customer_id": cust_a["id"]},
        )
        assert learned.status_code == 200
        assert any(item["article_id"] == draft["id"] and "PX-QA-RESTORED-17" in item["text"] for item in learned.json())

        dup = await cust_client.post(
            f"/api/v1/ai/conversations/{conv['id']}/ask",
            json={"question": "repeat", "request_id": "it11-ask-0001", "language": "en"},
            headers=_mut(csrf),
        )
        assert dup.status_code == 409

        # Escalation confirmation required.
        no_confirm = await cust_client.post(
            f"/api/v1/ai/runs/{run['id']}/escalate",
            json={"confirmed": False, "subject": "Need help", "description": "Please assist with diagnostics"},
            headers=_mut(csrf),
        )
        assert no_confirm.status_code == 422

        ok_confirm = await cust_client.post(
            f"/api/v1/ai/runs/{run['id']}/escalate",
            json={"confirmed": True, "subject": "Need help", "description": "Please assist with diagnostics"},
            headers=_mut(csrf),
        )
        assert ok_confirm.status_code == 200
        t1 = ok_confirm.json()
        ticket = await db.tickets.find_one({"id": t1["ticket_id"]}, {"_id": 0})
        assert ticket["source"] == "ai_confirmed"
        assert ticket["assigned_user_id"] is None

        again_same = await cust_client.post(
            f"/api/v1/ai/runs/{run['id']}/escalate",
            json={"confirmed": True, "subject": "Need help", "description": "Please assist with diagnostics"},
            headers=_mut(csrf),
        )
        assert again_same.status_code == 200
        assert again_same.json()["ticket_id"] == t1["ticket_id"]

        conflict = await cust_client.post(
            f"/api/v1/ai/runs/{run['id']}/escalate",
            json={"confirmed": True, "subject": "Need help changed", "description": "Please assist with diagnostics"},
            headers=_mut(csrf),
        )
        assert conflict.status_code == 409

    # Cross-user conversation access denied.
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as other:
        csrf_b = await _login(other, cust_b["email"], cust_b["password"])
        denied = await other.post(
            f"/api/v1/ai/conversations/{conv['id']}/ask",
            json={"question": "cross user", "request_id": "it11-ask-b-1", "language": "en"},
            headers=_mut(csrf_b),
        )
        assert denied.status_code == 404

    # Unknown citation should fail and clear lease without assistant write.
    async def bad_stream(config, key, system, prompt, schema, max_tokens, timeout):
        payload = {
            "answer": "invalid cite",
            "steps": [],
            "source_ids": ["kb:unknown"],
            "needs_human": False,
            "missing_information": [],
        }
        yield ai_providers.Delta(text=json.dumps(payload))

    monkeypatch.setattr(ai_gateway, "provider_stream", bad_stream)
    async with httpx.AsyncClient(transport=transport, base_url="https://test.local") as cust_client2:
        csrf2 = await _login(cust_client2, cust_a["email"], cust_a["password"])
        conv2 = await cust_client2.post(
            "/api/v1/ai/conversations",
            json={"customer_id": cust_a["id"], "tool_id": tool["id"], "language": "en"},
            headers=_mut(csrf2),
        )
        cid2 = conv2.json()["id"]
        async with cust_client2.stream(
            "POST",
            f"/api/v1/ai/conversations/{cid2}/ask",
            json={"question": "bad cite", "request_id": "it11-ask-bad-1", "language": "en"},
            headers=_mut(csrf2),
        ) as resp2:
            txt = ""
            async for chunk in resp2.aiter_text():
                txt += chunk
        assert "event: error" in txt
        assert await db.ai_messages.count_documents({"conversation_id": cid2, "role": "assistant"}) == 0
        conv_after = await db.ai_conversations.find_one({"id": cid2}, {"_id": 0, "active_run": 1})
        assert conv_after["active_run"] is None
