"""Local tests for crash-safe OLS530 Windows broker (offline, no license needed)."""
import hashlib
import importlib.util
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[2] / 'scripts' / 'winols_ols530_agent.py'
SPEC = importlib.util.spec_from_file_location('rteq_winols_agent_test', MODULE_PATH)
agent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent)


def job(lease='L' * 48, delta=300):
    data = b'\x01\x02TEST-ECU-ORIGINAL'
    return ({
        'id': 'test-job-12345678',
        'lease': lease,
        'original_size': len(data),
        'original_sha256': hashlib.sha256(data).hexdigest(),
        'expires_at': (datetime.now(timezone.utc) + timedelta(seconds=delta)).isoformat(),
        'hints': {'hardware_number': '1K0907115B'},
    }, data)


def test_agent_success_sends_candidates_and_erases_local_original(tmp_path, monkeypatch):
    item, original = job()
    seen = []
    def request(base, key, route, **kwargs):
        seen.append((route, kwargs))
        if route.endswith('/next'): return {'job': item}
        if route.endswith('/original'): return original
        if route.endswith('/result'):
            assert kwargs['payload']['status'] == 'no_match'
            return {'ok': True}
        raise AssertionError('Unexpected route')
    def produce_result(seconds):
        tickets = list(tmp_path.glob('*/winols-ticket.json'))
        assert len(tickets) == 1
        ticket = json.loads(tickets[0].read_text(encoding='utf-8'))
        assert ticket['job_id'] == item['id']
        assert ticket['ticket_id'] == tickets[0].parent.name
        assert ticket['expires_epoch'] > time.time()
        assert Path(ticket['original_file']).read_bytes() == original
        Path(ticket['result_file']).write_text(
            json.dumps({'status':'no_match','message':'no similar projects'}), encoding='utf-8')
    monkeypatch.setattr(agent, 'request', request)
    monkeypatch.setattr(agent.time, 'sleep', produce_result)
    assert agent.run_one('https://rteq.example/api/v1', 'key', tmp_path, max_wait=10)
    assert len(seen) == 3
    assert not list(tmp_path.glob('*/original.bin'))
    assert not list(tmp_path.glob('*/winols-ticket.json'))
    assert not list(tmp_path.glob('*/winols-result.json'))


def test_agent_timeout_reports_failure_and_cleans_original(tmp_path, monkeypatch):
    item, original = job()
    posted = []
    def request(base, key, route, **kwargs):
        if route.endswith('/next'):return {'job': item}
        if route.endswith('/original'):return original
        posted.append(kwargs['payload'])
        return {'ok': True}
    monkeypatch.setattr(agent, 'request', request)
    assert agent.run_one('https://rteq.example/api/v1','key',tmp_path,max_wait=0)
    assert posted == [{'status':'failed','message':'WinOLS search timed out.'}]
    assert list(tmp_path.iterdir()) == []


def test_expired_server_lease_fails_and_cleans_private_original(tmp_path, monkeypatch):
    item, original = job(delta=-10)
    def request(base, key, route, **kwargs):
        if route.endswith('/next'):return {'job': item}
        if route.endswith('/original'):return original
        raise AssertionError('No result should be posted for an expired lease')
    monkeypatch.setattr(agent, 'request', request)
    with pytest.raises(RuntimeError, match='expired'):
        agent.run_one('https://rteq.example/api/v1','key',tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_sweeper_only_removes_old_known_ticket_dirs(tmp_path):
    old = tmp_path / ('test-job-12345678-' + '0'*16)
    old.mkdir()
    (old/'original.bin').write_bytes(b'secret-original')
    (old/'winols-ticket.json').write_text('{}')
    os.utime(old, (time.time()-1800, time.time()-1800))
    new = tmp_path / ('test-job-12345678-' + '1'*16)
    new.mkdir()
    (new/'original.bin').write_bytes(b'current-original')
    other = tmp_path / 'customer-projects'
    other.mkdir()
    (other/'original.bin').write_bytes(b'not-owned')
    agent.sweep_stale_tickets(tmp_path)
    assert not old.exists()
    assert (new/'original.bin').exists()
    assert (other/'original.bin').exists()


def test_broker_refuses_non_https_or_weak_agent_secret(tmp_path, monkeypatch):
    monkeypatch.setenv('RTEQ_WINOLS_BRIDGE_URL','http://rteq.example/api/v1')
    monkeypatch.setenv('RTEQ_WINOLS_AGENT_TOKEN','K'*48)
    monkeypatch.setenv('RTEQ_WINOLS_TICKET_DIR',str(tmp_path))
    with pytest.raises(RuntimeError,match='HTTPS'):
        agent.configuration()
    monkeypatch.setenv('RTEQ_WINOLS_BRIDGE_URL','https://rteq.example/api/v1')
    monkeypatch.setenv('RTEQ_WINOLS_AGENT_TOKEN','weak')
    with pytest.raises(RuntimeError,match='32'):
        agent.configuration()
