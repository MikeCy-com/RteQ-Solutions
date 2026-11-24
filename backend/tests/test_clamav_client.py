"""ClamAV INSTREAM protocol tests without running or downloading a scanner."""
import os

import pytest

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_scanner_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import clamav_client
import storage


class FakeSocket:
    def __init__(self,response):
        self.response=response
        self.sent=bytearray()
        self.timeouts=[]
    def __enter__(self):return self
    def __exit__(self,*args):return None
    def settimeout(self,value):self.timeouts.append(value)
    def sendall(self,data):self.sent.extend(data)
    def recv(self,limit):
        if not self.response:return b''
        chunk=self.response[:limit]
        self.response=self.response[limit:]
        return chunk


def fake_connection(monkeypatch,reply):
    sock=FakeSocket(reply)
    monkeypatch.setattr(clamav_client.socket,'create_connection',
        lambda destination,timeout:sock)
    return sock


def test_healthy_clamd_responds_to_ping(monkeypatch):
    sock=fake_connection(monkeypatch,b'PONG\0')
    assert clamav_client.daemon_ready('clamav',3310)
    assert bytes(sock.sent)==b'zPING\0'


@pytest.mark.parametrize(('reply','status'),[(b'stream: OK\0','clean'),
                                              (b'stream: Eicar-Test-Signature FOUND\0','rejected')])
def test_instream_transmits_exact_file_bytes_and_interprets_results(monkeypatch,reply,status):
    sock=fake_connection(monkeypatch,reply)
    assert clamav_client.scan_stream(b'abc','clamav',3310)==status
    assert bytes(sock.sent)==b'zINSTREAM\0'+b'\0\0\0\x03abc'+b'\0\0\0\0'


@pytest.mark.parametrize('reply',[b'stream: Size limit exceeded. ERROR\0',
                                  b'Unexpected response\0',b'',b'stream: OKAY\0'])
def test_scanner_errors_never_release_quarantined_files(monkeypatch,reply):
    fake_connection(monkeypatch,reply)
    with pytest.raises(RuntimeError):
        clamav_client.scan_stream(b'test','clamav',3310)


def test_invalid_scanner_port_and_oversized_stream_fail_closed(monkeypatch):
    monkeypatch.setenv('CLAMAV_HOST','clamav')
    monkeypatch.setenv('CLAMAV_PORT','99999')
    assert storage.scanner_configured() is False
    with pytest.raises(RuntimeError):
        storage.scan(b'example')
    with pytest.raises(ValueError):
        clamav_client.scan_stream(b'', 'clamav', 3310)
    with pytest.raises(ValueError):
        clamav_client.scan_stream(b'x'*(clamav_client.MAX_UPLOAD_BYTES+1),'clamav',3310)


def test_storage_scanner_uses_clamd_when_host_is_configured(monkeypatch):
    monkeypatch.setenv('CLAMAV_HOST','clamav')
    monkeypatch.setenv('CLAMAV_PORT','3310')
    called=[]
    def scanned(data,host,port):
        called.append((data,host,port))
        return 'clean'
    monkeypatch.setattr(clamav_client,'scan_stream',scanned)
    monkeypatch.setattr(clamav_client,'daemon_ready',lambda host,port:True)
    assert storage.scanner_configured()
    assert storage.scan(b'customer-private-data')=='clean'
    assert called==[(b'customer-private-data','clamav',3310)]
