"""Additional scanner adapter tests: no executable fallback or stale signatures."""
import pytest
import clamav_client as av


def test_invalid_scanner_port_and_oversized_stream_fail_closed(monkeypatch):
    monkeypatch.setenv('CLAMD_HOST','scanner')
    monkeypatch.setenv('CLAMD_PORT','99999')
    with pytest.raises(av.ScannerUnavailable):av.endpoint()
    for payload in (b'',b'x'*(av.MAX_BYTES+1)):
        with pytest.raises(av.ScannerUnavailable):av.scan_remote(('scanner',3310),payload)


def test_storage_uses_current_clamd_adapter(monkeypatch):
    import storage
    monkeypatch.setenv('CLAMD_HOST','scanner')
    monkeypatch.setenv('CLAMD_PORT','3310')
    monkeypatch.setattr(storage,'check_health',lambda address:None)
    monkeypatch.setattr(storage,'scan_remote',lambda address,data:'clean')
    assert storage.scanner_configured()
    assert storage.scan(b'example')=='clean'
