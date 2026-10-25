"""Role capability bundles remain server-resolved and auditable."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_role_capability_bundles_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import admin
import auth
import accounting
from core import PERMISSIONS, permissions
import sales
import sales_social


def test_role_bundle_replaces_default_before_user_grants_and_denials():
    user={
        'roles':['technician'],
        '_role_capability_overrides':{'technician':{'support.read'}},
        'grants':['report.read'],
        'denials':['support.read'],
    }
    assert permissions(user)=={'report.read'}


class Cursor:
    def __init__(self,rows):self.rows=rows
    async def to_list(self,length):return self.rows[:length]


class EmptyRoleCollection:
    def find(self,_query,_projection):return Cursor([])


def test_auth_loads_only_the_signed_in_users_editable_role_policies(monkeypatch):
    seen={}
    class Policies:
        def find(self,query,projection):
            seen.update(query)
            return Cursor([{'role':'technician','permissions':['support.read']}])
    monkeypatch.setattr(auth,'db',SimpleNamespace(role_capability_policies=Policies()))
    user={'id':'staff-1','roles':['technician','customer']}
    asyncio.run(auth.attach_role_capability_overrides(user))
    assert seen=={'role':{'$in':['technician']}}
    assert user['_role_capability_overrides']=={'technician':{'support.read'}}
    # The editable technician bundle must not replace the locked customer role.
    assert permissions(user)=={'support.read'} | PERMISSIONS['customer']


class PolicyCollection:
    def __init__(self):self.rows={}
    async def find_one(self,query,projection):
        row=self.rows.get(query['role'])
        return dict(row) if row else None
    async def insert_one(self,row):self.rows[row['role']]=dict(row)
    async def update_one(self,query,update):
        row=self.rows.get(query['role'])
        if not row or row.get('record_version')!=query['record_version']:
            return SimpleNamespace(matched_count=0)
        row['permissions']=update['$set']['permissions']
        row.update({k:v for k,v in update['$set'].items() if k!='permissions'})
        row['record_version']+=update['$inc']['record_version']
        return SimpleNamespace(matched_count=1)


class Users:
    async def distinct(self,field,query):return ['technician-1','technician-2']


class Sessions:
    def __init__(self):self.query=None;self.update=None
    async def update_many(self,query,update):self.query=query;self.update=update


def test_role_bundle_update_audits_change_and_revokes_sessions(monkeypatch):
    policies=PolicyCollection();sessions=Sessions();audit_rows=[]
    async def authorize(_user):return None
    async def audit(*args,**kwargs):audit_rows.append((args,kwargs))
    monkeypatch.setattr(admin,'_require_super_admin_permission_management',authorize)
    monkeypatch.setattr(admin,'audit',audit)
    monkeypatch.setattr(admin,'db',SimpleNamespace(role_capability_policies=policies,roles=EmptyRoleCollection(),users=Users(),sessions=sessions))
    body=admin.RoleCapabilitiesChange(record_version=0,permissions=['support.read'],reason='Restrict technician role')
    actor={'id':'owner-1','roles':['super_admin']}
    result=asyncio.run(admin.update_role_capabilities('technician',body,actor))
    assert result['permissions']==['support.read'] and result['record_version']==1
    assert policies.rows['technician']['permissions']==['support.read']
    assert sessions.query=={'user_id':{'$in':['technician-1','technician-2']},'revoked':{'$ne':True}}
    assert audit_rows[0][0][1]=='admin.role_capabilities_changed'


def test_role_bundle_rejects_locked_roles_unknown_permissions_and_stale_versions(monkeypatch):
    async def authorize(_user):return None
    monkeypatch.setattr(admin,'_require_super_admin_permission_management',authorize)
    actor={'id':'owner-1','roles':['super_admin']}
    locked=admin.RoleCapabilitiesChange(record_version=0,permissions=[],reason='Attempt lock edit')
    with pytest.raises(HTTPException) as denied:
        asyncio.run(admin.update_role_capabilities('super_admin',locked,actor))
    assert denied.value.status_code==403 and denied.value.detail['code']=='ROLE_LOCKED'
    with pytest.raises(HTTPException) as admin_locked:
        asyncio.run(admin.update_role_capabilities('admin',locked,actor))
    assert admin_locked.value.status_code==403 and admin_locked.value.detail['code']=='ROLE_LOCKED'

    unknown=admin.RoleCapabilitiesChange(record_version=0,permissions=['not.a.real.permission'],reason='Attempt unknown')
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(admin.update_role_capabilities('technician',unknown,actor))
    assert invalid.value.status_code==422 and invalid.value.detail['code']=='UNKNOWN_PERMISSION'

    policies=PolicyCollection();policies.rows['technician']={'role':'technician','permissions':['support.read'],'record_version':2}
    monkeypatch.setattr(admin,'db',SimpleNamespace(role_capability_policies=policies,roles=EmptyRoleCollection(),users=Users(),sessions=Sessions()))
    stale=admin.RoleCapabilitiesChange(record_version=1,permissions=['support.read','file.read'],reason='Stale version')
    with pytest.raises(HTTPException) as conflict:
        asyncio.run(admin.update_role_capabilities('technician',stale,actor))
    assert conflict.value.status_code==409 and conflict.value.detail['code']=='VERSION_CONFLICT'


def test_default_role_permissions_remain_unchanged_without_a_database_override():
    assert permissions({'roles':['technician']})==PERMISSIONS['technician']


def test_manager_shortcuts_follow_effective_capabilities_instead_of_role_names():
    sales_manager={'roles':['sales_manager'],'_role_capability_overrides':{'sales_manager':set()}}
    social_manager={'roles':['marketing'],'_role_capability_overrides':{'marketing':set()}}
    assert not sales.is_manager(sales_manager)
    assert not sales_social.is_manager(social_manager)


def test_finance_summary_shortcut_follows_effective_finance_read_capability():
    finance_user={'roles':['finance'],'_role_capability_overrides':{'finance':set()}}
    assert asyncio.run(accounting._approved_expense_totals(finance_user))==[]


def test_role_bundle_cannot_add_capabilities_from_a_different_role(monkeypatch):
    async def authorize(_user):return None
    monkeypatch.setattr(admin,'_require_super_admin_permission_management',authorize)
    body=admin.RoleCapabilitiesChange(record_version=0,permissions=['users.write'],reason='Grant user access')
    with pytest.raises(HTTPException) as denied:
        asyncio.run(admin.update_role_capabilities('technician',body,{'id':'root','roles':['super_admin']}))
    assert denied.value.status_code==422
    assert denied.value.detail['code']=='ROLE_PERMISSION_NOT_ALLOWED'
