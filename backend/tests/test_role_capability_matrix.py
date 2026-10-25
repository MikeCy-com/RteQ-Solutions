import asyncio
import os

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_role_capability_matrix_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')

import pytest
from fastapi import HTTPException

import admin


class _PolicyCursor:
    def sort(self, *_args):
        return self

    def limit(self, *_args):
        return self

    async def to_list(self, _limit):
        return []


class _RolePolicies:
    def find(self, _query, _projection):
        return _PolicyCursor()


class _Roles:
    def find(self, _query, _projection):
        return _PolicyCursor()


def test_role_capability_matrix_requires_user_management_permission(monkeypatch):
    checked=[]

    async def require(user,permission):
        checked.append((user['id'],permission))

    monkeypatch.setattr(admin,'require',require)
    monkeypatch.setattr(admin,'db',type('DB',(),{'role_capability_policies':_RolePolicies(),'roles':_Roles()})())
    result=asyncio.run(admin.role_capabilities({'id':'root','roles':['super_admin']}))
    assert checked==[('root','users.write')]
    assert result['roles']==sorted(result['roles'],key=lambda role:role['role'])
    roles={row['role']:set(row['permissions']) for row in result['roles']}
    assert {'customer.read','users.write'}<=roles['super_admin']
    assert 'users.write' not in roles['technician']
    assert result['roles'][0]['allowed_permissions']


def test_role_capability_matrix_is_super_admin_only(monkeypatch):
    async def require(_user,_permission):
        return None

    monkeypatch.setattr(admin,'require',require)
    with pytest.raises(HTTPException) as denied:
        asyncio.run(admin.role_capabilities({'id':'operator','roles':['admin']}))
    assert denied.value.status_code==403
    assert denied.value.detail['code']=='SUPER_ADMIN_REQUIRED'
