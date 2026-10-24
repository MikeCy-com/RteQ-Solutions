"""Emergency incident response revokes active web/mobile sessions with audit evidence."""
import asyncio
import copy
import os
from datetime import datetime
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_emergency_session_revocation_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import admin


class Sessions:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.query = None
        self.update = None

    async def update_many(self, query, update):
        self.query, self.update = query, copy.deepcopy(update)
        now = datetime.fromisoformat(query['expires_at']['$gt'])
        changed = 0
        for row in self.rows:
            expires = datetime.fromisoformat(row['expires_at'])
            if row.get('revoked') is True or expires <= now:
                continue
            row.update(copy.deepcopy(update['$set']))
            changed += 1
        return SimpleNamespace(modified_count=changed)


def actor(**overrides):
    return {'id': 'root', 'name': 'Root admin', 'roles': ['super_admin'],
        '_session': {'mfa_verified': True}, **overrides}


def install_fakes(monkeypatch, sessions):
    audit_rows = []
    required = []

    async def require(user, permission):
        required.append((user['id'], permission))

    async def audit(_user, action, entity_type, entity_id='', before=None, after=None):
        audit_rows.append({'action': action, 'entity_type': entity_type, 'entity_id': entity_id,
            'before': before, 'after': after})

    monkeypatch.setattr(admin, 'db', SimpleNamespace(sessions=sessions))
    monkeypatch.setattr(admin, 'require', require)
    monkeypatch.setattr(admin, 'audit', audit)
    monkeypatch.setattr(admin, 'now', lambda: '2026-10-25T10:00:00+00:00')
    return audit_rows, required


def session(session_id, client_type, expires_at, revoked=False):
    return {'id': session_id, 'client_type': client_type, 'expires_at': expires_at,
        'revoked': revoked, 'token_hash': f'hash-{session_id}'}


def test_emergency_revoke_covers_web_and_mobile_including_operator_and_audits_reason(monkeypatch):
    sessions = Sessions([
        session('operator', 'web', '2026-10-25T11:00:00+00:00'),
        session('customer-mobile', 'mobile', '2026-10-26T10:00:00+00:00'),
        session('expired', 'web', '2026-10-25T09:59:59+00:00'),
        session('already-revoked', 'mobile', '2026-10-26T10:00:00+00:00', revoked=True),
    ])
    audit_rows, required = install_fakes(monkeypatch, sessions)

    result = asyncio.run(admin.emergency_revoke_sessions(
        admin.EmergencySessionRevocation(reason='INC-2026-014 suspected account compromise'), actor()))

    assert result == {'ok': True, 'revoked_sessions': 2, 'current_session_revoked': True}
    assert [row['revoked'] for row in sessions.rows] == [True, True, False, True]
    assert [row.get('revoked_at') for row in sessions.rows] == [
        '2026-10-25T10:00:00+00:00', '2026-10-25T10:00:00+00:00', None, None]
    assert all('token_hash' not in event['after'] for event in audit_rows)
    assert audit_rows == [{'action': 'security.emergency_sessions_revoked', 'entity_type': 'session',
        'entity_id': '', 'before': None, 'after': {
            'reason': 'INC-2026-014 suspected account compromise', 'revoked_sessions': 2,
            'scope': 'all_active_web_and_mobile_sessions'}}]
    assert required == [('root', 'users.write')]


def test_emergency_revoke_requires_super_admin_and_verified_staff_mfa(monkeypatch):
    install_fakes(monkeypatch, Sessions([]))
    body = admin.EmergencySessionRevocation(reason='Security incident response')

    with pytest.raises(HTTPException) as role_error:
        asyncio.run(admin.emergency_revoke_sessions(body, actor(roles=['admin'])))
    assert role_error.value.status_code == 403
    assert role_error.value.detail['code'] == 'SUPER_ADMIN_REQUIRED'

    with pytest.raises(HTTPException) as mfa_error:
        asyncio.run(admin.emergency_revoke_sessions(body, actor(_session={'mfa_verified': False})))
    assert mfa_error.value.status_code == 403
    assert mfa_error.value.detail['code'] == 'MFA_REQUIRED'


def test_emergency_revoke_requires_a_nontrivial_reason():
    with pytest.raises(ValidationError):
        admin.EmergencySessionRevocation(reason='   ')
