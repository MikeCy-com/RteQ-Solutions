"""An assigned technician or carefully scoped MFA admin may produce output."""
import os

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_order_access_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
import tuning_order_access as policy


@pytest.fixture(autouse=True)
def effective_permissions(monkeypatch):
    monkeypatch.setattr(policy,'permissions',lambda user:set(user.get('effective_permissions',[])))


def user(user_id='member',roles=('technician',),mfa=False,permissions=()):
    return {'id':user_id,'roles':list(roles),'effective_permissions':list(permissions),
            '_session':{'mfa_verified':mfa}}


def test_assigned_technician_can_work_but_other_technician_cannot():
    order={'assigned_user_id':'tech-1'}
    assert policy.can_work_on_file_order(order,user(user_id='tech-1'))
    assert not policy.can_work_on_file_order(order,user(user_id='tech-2'))


def test_admin_override_requires_role_permissions_and_verified_mfa():
    order={'assigned_user_id':'tech-1'}
    needed=['file.write','tuning.files.work','tuning.orders.manage']
    assert policy.can_work_on_file_order(order,user('admin-1',('admin',),True,needed))
    assert policy.can_work_on_file_order(order,user('owner',('super_admin',),True,needed))
    assert not policy.can_work_on_file_order(order,user('admin-1',('admin',),False,needed))
    assert not policy.can_work_on_file_order(order,user('staff',('tuning_manager',),True,needed))
    assert not policy.can_work_on_file_order(order,user('staff',('customer',),True,needed))
    for missing in needed:
        assert not policy.can_work_on_file_order(order,user('admin-1',('admin',),True,[p for p in needed if p!=missing]))
