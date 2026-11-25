"""Offline backup status monitoring regressions."""
import json
from datetime import datetime,timezone,timedelta
from backup_health import backup_health

NOW=datetime(2026,11,25,12,tzinfo=timezone.utc)

def state(tmp_path,status='success',started=None,updated=None,last=None):
    started=started or NOW-timedelta(minutes=15)
    updated=updated or NOW-timedelta(minutes=5)
    file=tmp_path/'status.json'
    file.write_text(json.dumps({'state':status,'started_at':started.isoformat(),
        'updated_at':updated.isoformat(),'last_success_at':last.isoformat() if last else None}))
    return backup_health(file,NOW)

def test_not_configured_and_missing(tmp_path):
    assert backup_health(None,NOW)=='not_configured'
    assert backup_health(tmp_path/'missing',NOW)=='missing'

def test_valid_success(tmp_path):
    assert state(tmp_path,last=NOW-timedelta(minutes=5))=='success'

def test_stale_success(tmp_path):
    assert state(tmp_path,started=NOW-timedelta(hours=28),
        updated=NOW-timedelta(hours=27),last=NOW-timedelta(hours=27))=='stale'

def test_failed_attempt(tmp_path):
    assert state(tmp_path,status='failed',last=NOW-timedelta(hours=20))=='failed'

def test_first_run_and_stalled(tmp_path):
    assert state(tmp_path,status='running')=='running'
    assert state(tmp_path,status='running',started=NOW-timedelta(hours=4))=='stalled'

def test_running_with_stale_previous_backup(tmp_path):
    assert state(tmp_path,status='running',last=NOW-timedelta(hours=27))=='stale'

def test_future_and_impossible_success_rejected(tmp_path):
    assert state(tmp_path,updated=NOW+timedelta(hours=1),last=NOW)=='invalid'
    assert state(tmp_path,last=NOW-timedelta(hours=2))=='invalid'
    assert state(tmp_path)=='invalid'

def test_malformed_oversized_and_naive_time(tmp_path):
    file=tmp_path/'status.json'
    for data in ('not json','[]','x'*4097,
                 '{"state":"success","updated_at":"2026-11-25T12:00:00"}'):
        file.write_text(data)
        assert backup_health(file,NOW)=='invalid'
