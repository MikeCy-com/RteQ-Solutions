"""Custom roles must remain inside a built-in role's approved access boundary."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_custom_role_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

import pytest
from fastapi import HTTPException

import admin
import auth
from core import PERMISSIONS, permissions


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def sort(self, *_args):
        return self

    def limit(self, *_args):
        return self

    async def to_list(self, length):
        return self.rows[:length]


class Roles:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.inserted = None

    async def find_one(self, query, _projection=None):
        row = self.rows.get(query.get('key'))
        return dict(row) if row else None

    def find(self, query, _projection=None):
        keys = query.get('key', {}).get('$in', [])
        return Cursor([dict(self.rows[key]) for key in keys if key in self.rows])

    async def insert_one(self, row):
        self.inserted = dict(row)
        self.rows[row['key']] = dict(row)


class Policies:
    def __init__(self, rows=None):
        self.rows = rows or {}

    async def find_one(self, query, _projection=None):
        row = self.rows.get(query.get('role'))
        return dict(row) if row else None

    def find(self, query, _projection=None):
        roles = query.get('role', {}).get('$in', [])
        return Cursor([dict(self.rows[role]) for role in roles if role in self.rows])


def body(**overrides):
    values = {
        'key': 'custom_workshop_assistant',
        'scope_profile': 'technician',
        'name_en': 'Workshop assistant',
        'name_el': 'Βοηθός συνεργείου',
        'description_en': '',
        'description_el': '',
        'permissions': ['support.read'],
        'reason': 'Create a limited workshop role',
    }
    values.update(overrides)
    return admin.CustomRoleCreate(**values)


def test_custom_role_creation_uses_only_the_selected_scope_permissions(monkeypatch):
    roles = Roles()
    policies = Policies()
    audit_rows = []

    async def authorize(_user):
        return None

    async def audit(*args, **kwargs):
        audit_rows.append((args, kwargs))

    monkeypatch.setattr(admin, '_require_super_admin_permission_management', authorize)
    monkeypatch.setattr(admin, 'audit', audit)
    monkeypatch.setattr(admin, 'db', SimpleNamespace(roles=roles, role_capability_policies=policies))
    result = asyncio.run(admin.create_custom_role(body(), {'id': 'root', 'roles': ['super_admin']}))

    assert result['key'] == 'custom_workshop_assistant'
    assert roles.inserted['scope_profile'] == 'technician'
    assert roles.inserted['permissions'] == ['support.read']
    assert audit_rows[0][0][1] == 'admin.custom_role_created'


def test_custom_role_cannot_borrow_capabilities_from_another_role(monkeypatch):
    async def authorize(_user):
        return None

    monkeypatch.setattr(admin, '_require_super_admin_permission_management', authorize)
    monkeypatch.setattr(admin, 'db', SimpleNamespace(roles=Roles(), role_capability_policies=Policies()))
    with pytest.raises(HTTPException) as denied:
        asyncio.run(admin.create_custom_role(body(permissions=['users.write']), {'id': 'root', 'roles': ['super_admin']}))

    assert denied.value.status_code == 422
    assert denied.value.detail['code'] == 'ROLE_PERMISSION_NOT_ALLOWED'


def test_custom_role_login_loads_capabilities_and_existing_data_scope(monkeypatch):
    custom = {'key': 'custom_workshop_assistant', 'role_type': 'custom', 'status': 'active',
              'scope_profile': 'technician', 'permissions': ['support.read']}
    database = SimpleNamespace(roles=Roles({custom['key']: custom}), role_capability_policies=Policies())
    user = {'id': 'staff-1', 'roles': [custom['key']]}

    asyncio.run(auth.attach_role_capability_overrides(user, database=database))

    assert permissions(user) == {'support.read'}
    assert user['_role_scope_profiles'] == ['technician']
    assert 'users.write' not in permissions(user)
    assert 'users.write' in PERMISSIONS['super_admin']
    assert 'users.write' not in PERMISSIONS['admin']
