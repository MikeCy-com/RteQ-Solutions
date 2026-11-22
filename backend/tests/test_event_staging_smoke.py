"""Offline contract tests for safe staging smoke verification; no network."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'event_staging_smoke.py'
spec = importlib.util.spec_from_file_location('rteq_event_staging_smoke', SCRIPT)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def test_staging_requires_bare_https_origin():
    assert smoke.origin('https://staging.example.test') == 'https://staging.example.test/'
    for invalid in (
        'http://staging.example.test', 'https://user:pass@staging.example.test',
        'https://staging.example.test/api', 'https://staging.example.test/?token=secret',
        'https://staging.example.test/#token',
    ):
        with pytest.raises(ValueError):
            smoke.origin(invalid)


def test_all_public_event_and_consent_routes_are_read_only_get_checks():
    visited = []
    def reader(url):
        visited.append(url)
        if url.endswith('/api/health'):
            return 200, 'application/json', b'{"status":"ok","release_approved":false}'
        return 200, 'text/html; charset=utf-8', b'<!doctype html><html><body>OK</body></html>'
    result = smoke.audit('https://staging.example.test', reader=reader)
    assert result['status'] == 'PASS'
    assert '/events/schedule-response' in result['routes_checked']
    assert '/el/marketing/unsubscribe' in result['routes_checked']
    assert len(visited) == 1 + len(smoke.PUBLIC_PAGES)
    assert all(url.startswith('https://staging.example.test/') for url in visited)
    assert 'GET-only' in result['scope']


def test_unhealthy_or_unsafe_staging_never_claims_pass():
    def reader(url):
        if url.endswith('/api/health'):
            return 200, 'application/json', b'{"status":"ok","release_approved":true}'
        if url.endswith('/events'):
            return 200, 'application/json', b'{}'
        return 200, 'text/html', b'<html></html>'
    result = smoke.audit('https://staging.example.test', reader=reader)
    assert result['status'] == 'FAIL'
    assert {issue['path'] for issue in result['issues']} == {
        '/api/health', '/events', '/el/events'}
