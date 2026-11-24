#!/usr/bin/env python3
"""Outbound RTEQ <-> licensed WinOLS OLS530 ticket broker (metadata only).

WinOLS does not expose a documented public REST API. This broker downloads
only a clean original for a staff-queued order and creates a local JSON ticket.
An independently deployed licensed OLS530 Lua script must read that ticket,
perform the actual WinOLS project search, and write a JSON result. The broker
posts match candidates back as REVIEW_REQUIRED, never as deliverable files.

No third-party Python packages required.
"""
import argparse
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_ORIGINAL_BYTES = 20 * 1024 * 1024
JOB_ID = re.compile(r'^[A-Za-z0-9-]{8,80}$')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Redirect blocked: bridge credentials must stay on one host.')


def configuration():
    base = os.environ.get('RTEQ_WINOLS_BRIDGE_URL', '').rstrip('/')
    key = os.environ.get('RTEQ_WINOLS_AGENT_TOKEN', '')
    folder = os.environ.get('RTEQ_WINOLS_TICKET_DIR', '')
    url = urllib.parse.urlsplit(base)
    if (url.scheme != 'https' or not url.hostname or url.username or url.password
            or url.query or url.fragment):
        raise RuntimeError('RTEQ_WINOLS_BRIDGE_URL must be an HTTPS API base URL.')
    if len(key) < 32:
        raise RuntimeError('A dedicated 32+ character RTEQ_WINOLS_AGENT_TOKEN is required.')
    if not folder:
        raise RuntimeError('Set RTEQ_WINOLS_TICKET_DIR to a private NTFS directory.')
    directory = Path(folder).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return base, key, directory


def request(base, key, route, *, lease=None, method='GET', payload=None):
    if not route.startswith('/winols/'):
        raise ValueError('Only fixed RTEQ WinOLS API paths are permitted.')
    data = None if payload is None else json.dumps(
        payload, separators=(',', ':')).encode('utf-8')
    headers = {
        'X-RTEQ-WinOLS-Key': key, 'Accept': 'application/json',
        'Cache-Control': 'no-store',
    }
    if lease:
        headers['X-RTEQ-WinOLS-Lease'] = lease
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(base + route, headers=headers,
                                 data=data, method=method)
    opener = urllib.request.build_opener(NoRedirect(),
                                          urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req, timeout=70) as resp:
            result = resp.read(MAX_ORIGINAL_BYTES + 4096)
            if len(result) > MAX_ORIGINAL_BYTES + 1024:
                raise RuntimeError('Response exceeded the safety size limit.')
            return result if route.endswith('/original') else json.loads(result)
    except urllib.error.HTTPError as exc:
        raise RuntimeError('RTEQ bridge request failed (HTTP %s).' % exc.code) from None


def atomic_json(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def run_one(base, key, directory, max_wait=300):
    queue = request(base, key, '/winols/agent/jobs/next')
    job = queue.get('job')
    if job is None:
        return False
    job_id = job.get('id', '')
    if not JOB_ID.fullmatch(job_id):
        raise RuntimeError('Invalid job id from server.')
    lease = job['lease']
    root = directory / job_id
    root.mkdir(exist_ok=True)
    original = root / 'original.bin'
    answer_path = root / 'winols-result.json'
    ticket_path = root / 'winols-ticket.json'
    if answer_path.exists() or ticket_path.exists():
        # The matching lease may have expired or been reassigned.
        # Never consume stale tickets from an older attempt.
        raise RuntimeError('Stale WinOLS ticket exists; operator cleanup required.')
    data = request(base, key, '/winols/agent/jobs/' + job_id + '/original',
                   lease=lease)
    expected_size = job['original_size']
    expected_sha = job['original_sha256']
    if len(data) != expected_size or hashlib.sha256(data).hexdigest() != expected_sha:
        raise RuntimeError('Clean original failed hash/size verification.')
    with original.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    # Ticket schema is OUR bridge protocol, not a claimed EVC API.
    atomic_json(ticket_path, {
        'protocol': 'rteq-winols-ticket-v1',
        'job_id': job_id,
        'original_file': str(original),
        'original_sha256': expected_sha,
        'original_size': expected_size,
        'match_hints': job.get('hints', {}),
        'result_file': str(answer_path),
        'note': 'Licensed OLS530 worker: output metadata only; no automatic delivery.',
    })
    print('Queued local WinOLS ticket:', job_id, flush=True)
    end = time.monotonic() + min(max_wait, 480)
    while time.monotonic() < end:
        if answer_path.is_file():
            try:
                result = json.loads(answer_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                raise RuntimeError('Invalid OLS530 result JSON.') from None
            if not isinstance(result, dict) or result.get('status') not in (
                    'candidates', 'no_match', 'failed'):
                raise RuntimeError('OLS530 result status is invalid.')
            if set(result) - {'status', 'candidates', 'message'}:
                raise RuntimeError('Unknown result fields are not allowed.')
            response = request(base, key,
                '/winols/agent/jobs/' + job_id + '/result',
                lease=lease, method='POST', payload=result)
            if not response.get('ok'):
                raise RuntimeError('RTEQ did not accept the WinOLS result.')
            print('WinOLS candidate result recorded for staff review:', job_id,
                  flush=True)
            for p in (original, ticket_path, answer_path):
                p.unlink(missing_ok=True)
            try:root.rmdir()
            except OSError:pass
            return True
        time.sleep(2)
    # Deliberate timeout: never turn missing WinOLS output into a false 'match'.
    request(base, key, '/winols/agent/jobs/' + job_id + '/result', lease=lease,
            method='POST',
            payload={'status': 'failed', 'message': 'No OLS530 ticket result before timeout.'})
    print('WinOLS ticket timed out without a match:', job_id, flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--loop', action='store_true', help='Keep polling as a Windows worker')
    parser.add_argument('--poll-seconds', type=int, default=20)
    args = parser.parse_args()
    if not 5 <= args.poll_seconds <= 300:
        parser.error('--poll-seconds must be between 5 and 300')
    base, key, directory = configuration()
    while True:
        try:
            ran = run_one(base, key, directory)
        except Exception as exc:
            # No token, private bytes, WinOLS project paths, or customer metadata in logs.
            print('WinOLS bridge error:', type(exc).__name__, str(exc), file=sys.stderr)
            if not args.loop:
                return 1
            ran = False
        if not args.loop:
            return 0
        if not ran:
            time.sleep(args.poll_seconds)


if __name__ == '__main__':
    sys.exit(main())
