"""Offline protocol, signature freshness and deployment isolation checks."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import re
import struct
import pytest
import yaml
import clamav_client as av

NOW=datetime(2026,11,25,12,tzinfo=timezone.utc)
FRESH=b'ClamAV 1.4.7/29001/Wed Nov 25 09:00:00 2026'
ADDRESS=('scanner',3310)

def test_fresh_signature_accepted():
    assert av.signature_timestamp(FRESH,NOW)==NOW-timedelta(hours=3)

@pytest.mark.parametrize('reply',[
    b'ClamAV 1.4.7/29001/Sun Nov 22 09:00:00 2026',
    b'ClamAV 1.4.7/29001/Thu Nov 26 09:00:00 2026',
    b'ClamAV 1.4.7',b'ClamAV 1.4.7/0/Wed Nov 25 09:00:00 2026',b'PONG',
])
def test_stale_future_missing_or_invalid_signature_rejected(reply):
    with pytest.raises(av.ScannerUnavailable):av.signature_timestamp(reply,NOW)

@pytest.mark.parametrize('reply,expected',[
    (b'stream: OK','clean'),(b'stream: Test-Signature FOUND','rejected'),
    (b'stream: Heuristics.Limits.Exceeded FOUND','rejected'),
    (b'INSTREAM size limit exceeded. ERROR',None),(b'ERROR',None),
    (b'not stream: OK',None),(b'stream: OK\n',None),
])
def test_scan_only_accepts_exact_complete_results(monkeypatch,reply,expected):
    health=[]
    monkeypatch.setattr(av,'check_health',lambda address:health.append(address))
    monkeypatch.setattr(av,'exchange',lambda address,command,data,timeout:reply)
    if expected is None:
        with pytest.raises(av.ScannerUnavailable):av.scan_remote(ADDRESS,b'file')
    else:assert av.scan_remote(ADDRESS,b'file')==expected
    assert len(health)==(2 if expected=='clean' else 1)

def test_clean_result_not_released_if_post_scan_health_fails(monkeypatch):
    calls=iter([None,av.ScannerUnavailable('unavailable')])
    def health(address):
        result=next(calls)
        if result:raise result
    monkeypatch.setattr(av,'check_health',health)
    monkeypatch.setattr(av,'exchange',lambda *args,**kwargs:b'stream: OK')
    with pytest.raises(av.ScannerUnavailable):av.scan_remote(ADDRESS,b'file')

def test_unreachable_scanner_does_not_return_clean(monkeypatch):
    def connect(*args,**kwargs):raise ConnectionRefusedError()
    monkeypatch.setattr(av.socket,'create_connection',connect)
    with pytest.raises(av.ScannerUnavailable):av.scan_remote(ADDRESS,b'file')

def test_instream_wire_format_and_fragmented_reply(monkeypatch):
    class FakeSocket:
        def __init__(self):self.sent=[];self.parts=iter([b'stream: ',b'OK\0'])
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def settimeout(self,value):assert value>0
        def sendall(self,data):self.sent.append(data)
        def recv(self,size):return next(self.parts,b'')
    conn=FakeSocket()
    monkeypatch.setattr(av.socket,'create_connection',lambda *a,**kw:conn)
    data=b'a'*65536+b'z'
    assert av.exchange(ADDRESS,b'INSTREAM',data,timeout=60)==b'stream: OK'
    assert conn.sent==[b'zINSTREAM\0',struct.pack('!I',65536)+data[:65536],
                       struct.pack('!I',1)+b'z',b'\0\0\0\0']

@pytest.mark.parametrize('name',['docker-compose.yml','docker-compose.hostinger.yml'])
def test_scanner_has_no_public_ports_or_customer_storage(name):
    root=Path(__file__).resolve().parents[2]
    compose=yaml.safe_load((root/name).read_text())
    svc=compose['services'];scanner=svc['scanner']
    if name == 'docker-compose.hostinger.yml':
        assert re.fullmatch(r'ghcr\.io/mikecy-com/rteq-runtime-scanner@sha256:[a-f0-9]{64}', scanner['image'])
        assert 'build' not in scanner
    else:
        assert scanner['build']['context'] == '${RTEQ_SOURCE_CONTEXT:-.}'
        assert scanner['build']['dockerfile'] == 'Dockerfile.scanner'
    assert not scanner.get('ports') and not scanner.get('privileged')
    assert 'traefik.enable=false' in scanner['labels']
    assert set(scanner['networks'])=={'scanning','scanner_egress'}
    assert compose['networks']['scanning']['internal'] is True
    assert scanner['volumes']==['clamav_signatures:/var/lib/clamav']
    assert scanner['environment']['CLAMD_CONF_AlertExceedsMax']=='yes'
    assert svc['api']['environment']['CLAMD_HOST']=='scanner'
    assert set(n for n,v in svc.items() if 'scanning' in v.get('networks',[]))=={'scanner','api'}
    assert set(n for n,v in svc.items() if 'scanner_egress' in v.get('networks',[]))=={'scanner'}
