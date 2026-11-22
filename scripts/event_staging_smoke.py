#!/usr/bin/env python3
"""Read-only RTEQ event/consent route smoke check.

Usage: python3 scripts/event_staging_smoke.py --base-url https://YOUR-STAGING-HOST
Does not authenticate, submit forms, consume tokens, or send email/SMS.
This cannot establish browser or provider production readiness.
"""
import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler

MAX_BODY = 1_000_000
PUBLIC_PAGES = (
    '/', '/el/', '/events', '/el/events',
    '/events/schedule-response', '/el/events/schedule-response',
    '/marketing/consent', '/el/marketing/consent',
    '/marketing/unsubscribe', '/el/marketing/unsubscribe',
)


class BlockRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or
            parsed.username or parsed.password or parsed.query or parsed.fragment or
            parsed.path not in ('', '/')):
        raise ValueError('Pass a bare HTTPS staging origin with no credentials, path or query')
    return urlunsplit((parsed.scheme, parsed.netloc, '/', '', ''))


def read_url(url):
    req = Request(url, headers={'User-Agent': 'RTEQ-Staging-ReadOnly-Events/1.0'})
    with build_opener(BlockRedirect).open(req, timeout=12) as response:
        payload = response.read(MAX_BODY + 1)
        if len(payload) > MAX_BODY:
            raise ValueError('Response exceeds maximum safe audit size')
        return response.status, response.headers.get('Content-Type', ''), payload


def audit(base_url, reader=read_url):
    base = origin(base_url)
    issues = []
    checked = []
    def fetch(path):
        try:
            status, content_type, payload = reader(urljoin(base, path.lstrip('/')))
            checked.append(path)
            return status, content_type, payload
        except (HTTPError, URLError, OSError, ValueError) as exc:
            issues.append({'path': path, 'reason': 'Unavailable: ' + type(exc).__name__})
            return None
    health = fetch('/api/health')
    if health:
        status, content_type, payload = health
        try:
            data = json.loads(payload)
        except (UnicodeError, ValueError):
            data = {}
        if status != 200 or data.get('status') != 'ok':
            issues.append({'path': '/api/health', 'reason': 'Health endpoint not OK'})
        if data.get('release_approved') is True:
            issues.append({'path': '/api/health', 'reason': 'Unexpected release-approved flag on staging'})
    for path in PUBLIC_PAGES:
        result = fetch(path)
        if not result:
            continue
        status, content_type, payload = result
        if status != 200 or 'text/html' not in content_type.lower() or b'<html' not in payload.lower():
            issues.append({'path': path, 'reason': 'Public HTML route failed'})
    return {'status': 'PASS' if not issues else 'FAIL',
            'base_url': base, 'routes_checked': checked, 'issues': issues,
            'scope': 'GET-only transport/route smoke; browser/SMTP/Twilio checks required'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True)
    args = parser.parse_args()
    try:
        result = audit(args.base_url)
    except ValueError as exc:
        result = {'status': 'FAIL', 'reason': str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
