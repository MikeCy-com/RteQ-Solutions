"""Direct staff permissions are explicit, audited, revocable, and scoped."""
import asyncio
import copy
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_admin_permission_override_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import admin
from core import permissions


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, _limit):
        return copy.deepcopy(self.rows)


class Users:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)

    async def find_one(self, query, _projection=None):
        row = next((item for item in self.rows if item.get('id') == query.get('id')), None)
        return copy.deepcopy(row)

    def find(self, query, _projection=None):
        rows = [row for row in self.rows if all(
            row.get(key) == value if key == 'status' else value in row.get(key, [])
            for key, value in query.items()
        )]
        return Cursor(rows)

    async def update_one(self, query, update):
        row = next((item for item in self.rows if item.get('id') == query.get('id')), None)
        if not row:
            return SimpleNamespace(matched_count=0)
        for key, expected in query.items():
            if key == 'id':
                continue
            if isinstance(expected, dict) and '$exists' in expected:
                if (key in row) != expected['$exists']:
                    return SimpleNamespace(matched_count=0)
            elif row.get(key) != expected:
                return SimpleNamespace(matched_count=0)
        row.update(copy.deepcopy(update.get('$set', {})))
        for key, amount in update.get('$inc', {}).items():
            row[key] = row.get(key, 0) + amount
        return SimpleNamespace(matched_count=1)


class Sessions:
    def __init__(self):
        self.revoked_user_ids = []

    async def update_many(self, query, update):
        if update.get('$set', {}).get('revoked'):
            self.revoked_user_ids.append(query['user_id'])
        return SimpleNamespace(modified_count=1)


def install_fakes(monkeypatch, rows):
    users = Users(rows)
    sessions = Sessions()
    audit_rows = []

    async def allow(_user, _permission):
        return None

    async def audit(_actor, action, entity_type, entity_id, before=None, after=None):
        audit_rows.append({'action': action, 'entity_type': entity_type, 'entity_id': entity_id,
                           'before': before, 'after': after})

    monkeypatch.setattr(admin, 'db', SimpleNamespace(users=users, sessions=sessions))
    monkeypatch.setattr(admin, 'require', allow)
    monkeypatch.setattr(admin, 'audit', audit)
    return users, sessions, audit_rows


def actor(**overrides):
    return {'id': 'root', 'roles': ['super_admin'], '_session': {'mfa_verified': True}, **overrides}


def target(**overrides):
    return {'id': 'staff-1', 'name': 'Workshop technician', 'roles': ['technician'],
            'grants': [], 'denials': [], 'status': 'active', 'security_version': 4, **overrides}


def test_permission_override_editor_returns_role_sources_and_current_direct_changes(monkeypatch):
    install_fakes(monkeypatch, [target(grants=['finance.read'], denials=['file.read'])])

    result = asyncio.run(admin.get_user_permission_overrides('staff-1', actor()))

    rows = {row['permission']: row for row in result['permission_catalog']}
    assert result['security_version'] == 4
    assert result['grants'] == ['finance.read']
    assert result['denials'] == ['file.read']
    assert rows['file.read']['roles'] == ['admin', 'customer_support', 'super_admin', 'technician', 'tuning_manager']
    assert 'finance.read' in result['effective_permissions']
    assert 'file.read' not in result['effective_permissions']


def test_permission_changes_revoke_sessions_and_audit_the_reason(monkeypatch):
    users, sessions, audit_rows = install_fakes(monkeypatch, [target()])
    body = admin.PermissionOverridesChange(security_version=4, grants=['finance.read'],
        denials=['file.read'], reason='Temporary finance cover')

    result = asyncio.run(admin.set_user_permission_overrides('staff-1', body, actor()))

    saved = users.rows[0]
    assert saved['grants'] == ['finance.read']
    assert saved['denials'] == ['file.read']
    assert saved['security_version'] == 5
    assert sessions.revoked_user_ids == ['staff-1']
    assert result['effective_permissions'] == sorted(permissions(saved))
    assert audit_rows[0]['action'] == 'admin.user_permission_overrides_changed'
    assert audit_rows[0]['after']['reason'] == 'Temporary finance cover'


def test_permission_changes_require_super_admin_mfa_and_a_different_target(monkeypatch):
    install_fakes(monkeypatch, [target()])
    body = admin.PermissionOverridesChange(security_version=4, grants=['finance.read'], reason='Temporary cover')

    with pytest.raises(HTTPException) as denied_role:
        asyncio.run(admin.set_user_permission_overrides('staff-1', body, actor(roles=['admin'])))
    assert denied_role.value.status_code == 403
    assert denied_role.value.detail['code'] == 'SUPER_ADMIN_REQUIRED'

    with pytest.raises(HTTPException) as denied_mfa:
        asyncio.run(admin.set_user_permission_overrides('staff-1', body, actor(_session={'mfa_verified': False})))
    assert denied_mfa.value.status_code == 403
    assert denied_mfa.value.detail['code'] == 'MFA_REQUIRED'

    with pytest.raises(HTTPException) as denied_self:
        asyncio.run(admin.set_user_permission_overrides('root', body, actor()))
    assert denied_self.value.status_code == 403
    assert denied_self.value.detail['code'] == 'SELF_PERMISSION_CHANGE'


def test_permission_changes_reject_stale_versions_unknowns_conflicts_and_external_escalation(monkeypatch):
    install_fakes(monkeypatch, [target()])

    stale = admin.PermissionOverridesChange(security_version=3, grants=['finance.read'], reason='Temporary cover')
    with pytest.raises(HTTPException) as stale_error:
        asyncio.run(admin.set_user_permission_overrides('staff-1', stale, actor()))
    assert stale_error.value.status_code == 409
    assert stale_error.value.detail['code'] == 'VERSION_CONFLICT'

    unknown = admin.PermissionOverridesChange(security_version=4, grants=['not.a.permission'], reason='Temporary cover')
    with pytest.raises(HTTPException) as unknown_error:
        asyncio.run(admin.set_user_permission_overrides('staff-1', unknown, actor()))
    assert unknown_error.value.status_code == 422
    assert unknown_error.value.detail['code'] == 'UNKNOWN_PERMISSION'

    conflict = admin.PermissionOverridesChange(security_version=4, grants=['file.read'], denials=['file.read'], reason='Conflicting test')
    with pytest.raises(HTTPException) as conflict_error:
        asyncio.run(admin.set_user_permission_overrides('staff-1', conflict, actor()))
    assert conflict_error.value.status_code == 422
    assert conflict_error.value.detail['code'] == 'CONFLICTING_PERMISSION_OVERRIDE'

    external = target(id='customer-1', roles=['customer'])
    install_fakes(monkeypatch, [external])
    escalated = admin.PermissionOverridesChange(security_version=4, grants=['users.write'], reason='Unauthorized test')
    with pytest.raises(HTTPException) as external_error:
        asyncio.run(admin.set_user_permission_overrides('customer-1', escalated, actor()))
    assert external_error.value.status_code == 422
    assert external_error.value.detail['code'] == 'UNKNOWN_PERMISSION'

    accountant = target(id='accountant-1', roles=['accountant_read_only'])
    install_fakes(monkeypatch, [accountant])
    elevated = admin.PermissionOverridesChange(security_version=4, grants=['customer.write'], reason='Unauthorized escalation')
    with pytest.raises(HTTPException) as accountant_error:
        asyncio.run(admin.set_user_permission_overrides('accountant-1', elevated, actor()))
    assert accountant_error.value.status_code == 422
    assert accountant_error.value.detail['code'] == 'UNKNOWN_PERMISSION'


def test_owner_and_last_active_super_admin_cannot_be_locked_out(monkeypatch):
    owner = target(id='owner', roles=['super_admin'], bootstrap_owner=True)
    install_fakes(monkeypatch, [owner])
    body = admin.PermissionOverridesChange(security_version=4, grants=[], reason='Owner change test')
    with pytest.raises(HTTPException) as owner_error:
        asyncio.run(admin.set_user_permission_overrides('owner', body, actor()))
    assert owner_error.value.status_code == 403
    assert owner_error.value.detail['code'] == 'OWNER_PROTECTED'

    last_admin = target(id='last-admin', roles=['super_admin'])
    install_fakes(monkeypatch, [last_admin])
    lockout = admin.PermissionOverridesChange(security_version=4, grants=[], denials=['users.write'], reason='Lockout prevention test')
    with pytest.raises(HTTPException) as lockout_error:
        asyncio.run(admin.set_user_permission_overrides('last-admin', lockout, actor()))
    assert lockout_error.value.status_code == 409
    assert lockout_error.value.detail['code'] == 'LAST_SUPER_ADMIN_PERMISSION'
