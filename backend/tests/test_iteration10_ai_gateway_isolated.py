"""Iteration10 isolated tests for AI gateway/provider contracts."""

import json
import socket
import subprocess
import sys
import asyncio
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[1]))

from ai_providers import Delta, decode_event, headers, request_spec, validate_destination, ProviderFailure


# Native adapter contracts + isolated gateway defaults/protection checks.
def test_isolated_gateway_defaults_and_plaintext_key_rejection():
    proc = subprocess.run(
        ["python", "/app/backend/tests/iteration10_isolated_probe.py"],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(proc.stdout.strip())
    assert data["defaults"]["active_provider"] == "openai"
    assert data["defaults"]["enabled"] is False
    assert data["defaults"]["openai_model"] == "gpt-6-astra"
    assert data["defaults"]["openai_key_configured"] is False
    assert data["defaults"]["openai_validated"] is False
    assert data["ai_disabled_code"] == "AI_DISABLED"
    assert data["plaintext_key_rejected"] is True


def test_request_spec_openai_contract():
    url, h, body = request_spec(
        {
            "protocol": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-6-astra",
            "structured_output": True,
        },
        "sk-test",
        "system",
        "prompt",
        {"type": "object"},
        800,
    )
    assert url.endswith("/responses")
    assert h["Authorization"] == "Bearer sk-test"
    assert body["max_output_tokens"] == 800
    assert body["store"] is False
    assert body["text"]["format"]["type"] == "json_schema"


def test_request_spec_gemini_contract_and_header_auth():
    url, h, body = request_spec(
        {
            "protocol": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "model": "gemini-2.5-flash",
            "structured_output": True,
        },
        "gem-key",
        "system",
        "prompt",
        {"type": "object"},
        600,
    )
    assert ":streamGenerateContent?alt=sse" in url
    assert h["x-goog-api-key"] == "gem-key"
    assert "Authorization" not in h
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_decode_events_openai_anthropic_and_compatible_usage():
    openai_delta = decode_event("openai", "", {"type": "response.output_text.delta", "delta": "abc"}, {})
    assert isinstance(openai_delta, Delta)
    assert openai_delta.text == "abc"

    usage = {}
    decode_event("anthropic", "", {"type": "message_start", "message": {"usage": {"input_tokens": 5}}}, usage)
    done = decode_event("anthropic", "", {"type": "message_stop"}, usage)
    assert done.done is True
    assert done.usage["input_tokens"] == 5

    compatible = decode_event(
        "compatible",
        "",
        {
            "choices": [{"delta": {"content": "hello"}, "finish_reason": None}],
            "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5},
        },
        {},
    )
    assert compatible.text == "hello"
    assert compatible.usage["total_tokens"] == 5


def test_validate_destination_rejects_private_or_invalid_urls(monkeypatch):
    def fake_getaddrinfo(host, port, type=None):
        if host == "api.openai.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
        if host == "private.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.7", 443))]
        raise OSError("dns")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    ok = asyncio.run(validate_destination("https://api.openai.com/v1"))
    assert ok == "https://api.openai.com/v1"

    for bad in (
        "http://api.openai.com/v1",
        "https://localhost/v1",
        "https://user:pass@api.openai.com/v1",
        "https://api.openai.com:444/v1",
        "https://api.openai.com/v1?key=x",
    ):
        with pytest.raises(ProviderFailure):
            asyncio.run(validate_destination(bad))

    with pytest.raises(ProviderFailure):
        asyncio.run(validate_destination("https://private.example.com/v1"))


def test_headers_protocols_and_reject_unknown():
    assert headers("openai", "k")["Authorization"] == "Bearer k"
    assert headers("anthropic", "k")["x-api-key"] == "k"
    assert headers("gemini", "k")["x-goog-api-key"] == "k"
    with pytest.raises(ProviderFailure):
        headers("unknown", "k")
