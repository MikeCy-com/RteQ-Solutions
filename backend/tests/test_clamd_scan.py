"""Local, deterministic protocol tests; no live antivirus or VPS required."""
import os
import struct
from types import SimpleNamespace

import pytest

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_clamd_protocol_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import clamd_scan
import storage


class FakeSocket:
    def __init__(self,response):
        self.response=response
        self.sent=[]
        self.timeout=None
    def __enter__(self):return self
    def __exit__(self,*args):return None
    def settimeout(self,timeout):self.timeout=timeout
    def sendall(self,payload):self.sent.append(payload)
    def recv(self,size):
        if self.response is None:return b''
        current,self.response=self.response,None
        return current


def connect_to(monkeypatch,response):
    fake=FakeSocket(response)
    def create(endpoint,timeout):
        assert endpoint==('scanner',3310)
        assert timeout==clamd_scan.PING_TIMEOUT
        return fake
    monkeypatch.setattr(clamd_scan.socket,'create_connection',create)
    monkeypatch.setenv('CLAMD_HOST','scanner')
    monkeypatch.setenv('CLAMD_PORT','3310')
    return fake


def test_clamd_ping_verifies_daemon_not_merely_config(monkeypatch):
    sock=connect_to(monkeypatch,b'PONG\0')
    assert clamd_scan.clamd_available() is True
    assert sock.sent==[b'zPING\0']
    # Each PING opens a new connection; create another one-shot fake for
    # the readiness call rather than reusing an already consumed response.
    connect_to(monkeypatch,b'PONG\0')
    assert storage.scanner_configured() is True
    sock=connect_to(monkeypatch,b'ERROR\0')
    assert storage.scanner_configured() is False


def test_clean_scan_uses_framed_stream_and_terminating_chunk(monkeypatch):
    sock=connect_to(monkeypatch,b'stream: OK\0')
    data=b'ECU'+bytes(range(256))*310
    assert storage.scan(data)=='clean'
    assert sock.sent[0]==b'zINSTREAM\0'
    assert sock.sent[-1]==b'\0\0\0\0'
    frames=b''.join(sock.sent[1:-1])
    decoded=bytearray()
    while frames:
        size=struct.unpack('!I',frames[:4])[0]
        assert 0<size<=clamd_scan.CHUNK_SIZE
        decoded.extend(frames[4:4+size])
        frames=frames[4+size:]
    assert bytes(decoded)==data


@pytest.mark.parametrize('response,expected',[
    (b'stream: Eicar-Test-Signature FOUND\0','rejected'),
    (b'stream: OK\0','clean'),
])
def test_valid_clean_and_infected_verdicts(monkeypatch,response,expected):
    connect_to(monkeypatch,response)
    assert clamd_scan.scan_with_clamd(b'original')==expected


@pytest.mark.parametrize('response',[
    b'stream: INSTREAM size limit exceeded. ERROR\0',
    b'stream: scan failed ERROR\0',b'PONG\0',b'\0',b'',
    b'stream: OK followed by unsupported content\0',
])
def test_unknown_or_error_verdicts_never_leave_quarantine(monkeypatch,response):
    connect_to(monkeypatch,response)
    with pytest.raises(RuntimeError):
        storage.scan(b'original')


def test_daemon_unreachable_fails_closed_and_is_not_ready(monkeypatch):
    monkeypatch.setenv('CLAMD_HOST','scanner')
    monkeypatch.setenv('CLAMD_PORT','3310')
    def unavailable(*args,**kwargs):raise ConnectionRefusedError()
    monkeypatch.setattr(clamd_scan.socket,'create_connection',unavailable)
    assert storage.scanner_configured() is False
    with pytest.raises(RuntimeError,match='unavailable'):
        storage.scan(b'original')


def test_remote_config_disabled_retains_existing_cli_scanner_behavior(monkeypatch):
    monkeypatch.delenv('CLAMD_HOST',raising=False)
    monkeypatch.setattr(storage,'scanner_executable',lambda:'/usr/bin/clamscan')
    assert storage.scanner_configured() is True


def test_remote_config_rejects_invalid_port_and_oversized_data(monkeypatch):
    monkeypatch.setenv('CLAMD_HOST','scanner')
    monkeypatch.setenv('CLAMD_PORT','0')
    with pytest.raises(RuntimeError,match='port'):
        clamd_scan.clamd_endpoint()
    assert storage.scanner_configured() is False
    monkeypatch.setenv('CLAMD_PORT','3310')
    with pytest.raises(RuntimeError,match='payload'):
        clamd_scan.scan_with_clamd(b'')


def test_compose_scanner_profiles_are_opt_in_internal_and_do_not_publish_ports():
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    for name in ('docker-compose.yml','docker-compose.hostinger.yml'):
        text=(root/name).read_text()
        service=text.split('  clamav:\n',1)[1].split('\n  api:\n',1)[0]
        assert 'image: clamav/clamav:stable' in service
        assert 'profiles: ["file-scanning"]' in service
        assert 'clamav_signatures:/var/lib/clamav' in service
        assert '    networks:\n      - scanner\n      - scanner_updates' in service
        assert 'internal: true' in text.split('  scanner:\n',1)[1]
        assert 'scanner_updates:' in text
        assert 'ports:' not in service
        api=text.split('  api:\n',1)[1].split('\n  frontend:\n',1)[0]
        assert 'CLAMD_HOST: ${CLAMD_HOST:-}' in api
        assert 'CLAMD_PORT: ${CLAMD_PORT:-3310}' in api
        assert '      - scanner' in api
