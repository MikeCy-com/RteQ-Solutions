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
from datetime import datetime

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


def sweep_stale_tickets(directory, min_age_seconds=900):
    """Purge orphaned local originals after crash, never follow directory symlinks.

    The caller owns this private NTFS directory. Retrying uses an attempt-specific
    ticket folder, so old tickets cannot be mistaken for the new lease.
    """
    for folder in directory.iterdir():
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(
                r'[A-Za-z0-9-]{8,80}-[a-f0-9]{16}', folder.name):
            continue
        try:
            age = time.time() - folder.stat().st_mtime
            if age < min_age_seconds:
                continue
            for leaf in ('winols-ticket.json', 'winols-result.json',
                         'winols-result.json.tmp', 'winols-ticket.json.tmp',
                         'original.bin'):
                (folder / leaf).unlink(missing_ok=True)
            folder.rmdir()
        except OSError:
            # Restrict cleanup to known files; report leftovers in Windows logs.
            continue


def cleanup_attempt(folder):
    """Remove original data and expected metadata on success or failure."""
    for leaf in ('winols-ticket.json', 'winols-result.json',
                 'winols-result.json.tmp', 'winols-ticket.json.tmp',
                 'original.bin'):
        try:
            (folder / leaf).unlink(missing_ok=True)
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


def run_one(base, key, directory, max_wait=300):
    sweep_stale_tickets(directory)
    queue = request(base, key, '/winols/agent/jobs/next')
    job = queue.get('job')
    if job is None:
        return False
    job_id = job.get('id', '')
    if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
        raise RuntimeError('Invalid job id from server.')
    lease = job.get('lease', '')
    if not isinstance(lease, str) or len(lease) < 24:
        raise RuntimeError('Missing job lease.')
    attempt_id = job_id + '-' + hashlib.sha256(lease.encode()).hexdigest()[:16]
    root = directory / attempt_id
    if root.exists():
        raise RuntimeError('Lease-specific ticket folder already exists.')
    root.mkdir()
    original = root / 'original.bin'
    answer_path = root / 'winols-result.json'
    ticket_path = root / 'winols-ticket.json'
    try:
        data = request(base, key, '/winols/agent/jobs/' + job_id + '/original',
                       lease=lease)
        expected_size = job['original_size']
        expected_sha = job['original_sha256']
        if not isinstance(expected_size, int) or expected_size < 1 or expected_size > MAX_ORIGINAL_BYTES:
            raise RuntimeError('Invalid original size in agent ticket.')
        if not isinstance(expected_sha, str) or not re.fullmatch(r'[a-f0-9]{64}', expected_sha):
            raise RuntimeError('Invalid original SHA-256 in agent ticket.')
        if len(data) != expected_size or hashlib.sha256(data).hexdigest() != expected_sha:
            raise RuntimeError('Clean original failed hash/size verification.')
        with original.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        expiry = datetime.fromisoformat(job['expires_at'].replace('Z', '+00:00'))
        if expiry.tzinfo is None:
            raise RuntimeError('Server lease expiry has no timezone.')
        expires_epoch = int(expiry.timestamp())
        if expires_epoch <= int(time.time()):
            raise RuntimeError('Search lease expired before WinOLS ticket creation.')
        # Ticket protocol belongs to RTEQ, NOT a vendor REST API.
        atomic_json(ticket_path, {
            'protocol': 'rteq-winols-ticket-v1',
            'job_id': job_id,
            'ticket_id': attempt_id,
            'expires_epoch': expires_epoch,
            'original_file': str(original),
            'original_sha256': expected_sha,
            'original_size': expected_size,
            'match_hints': job.get('hints', {}),
            'result_file': str(answer_path),
            'note': 'Licensed OLS530: results are untrusted metadata for staff review only.',
        })
        print('Queued WinOLS search ticket:', job_id, flush=True)
        end = time.monotonic() + min(max_wait, 480, max(0, expires_epoch - time.time() - 15))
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
                response = request(base, key, '/winols/agent/jobs/' + job_id + '/result',
                    lease=lease, method='POST', payload=result)
                if not response.get('ok'):
                    raise RuntimeError('RTEQ did not accept the WinOLS result.')
                print('WinOLS candidates queued for staff review:', job_id, flush=True)
                return True
            time.sleep(2)
        # No successful OLS530 response => no alleged match.
        request(base, key, '/winols/agent/jobs/' + job_id + '/result', lease=lease,
                method='POST',
                payload={'status': 'failed', 'message': 'WinOLS search timed out.'})
        return True
    except Exception:
        # A local corrupt ticket, disk issue or WinOLS error should become an
        # actionable failed job instead of waiting for a lease timeout.
        # Never transmit filesystem paths, private bytes or exception strings.
        try:
            request(base, key, '/winols/agent/jobs/' + job_id + '/result',
                    lease=lease, method='POST',
                    payload={'status': 'failed',
                             'message': 'Windows WinOLS agent failed during search.'})
        except Exception:
            pass  # A revoked/expired lease is handled by the server's retry budget.
        raise
    finally:
        cleanup_attempt(root)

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
