"""Customer 360 settings writers get correct saved settings, no unrelated data."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_customer360_settings_projection_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import customer360_policy as policy


def customer():
    return {'id':'customer-1','business_name':'Example Garage',
        'status':'active','owner_org_id':'dealer-1','record_version':7,
        'portal_enabled':False,'mobile_enabled':False,'support_enabled':True,
        'file_services_enabled':False,'wallet_enabled':False,
        'notification_in_app':False,'notification_email':False,
        'account_manager_id':'manager-1',
        'default_technician_group':'group-1','relationship_source':'dealer',
        'internal_description':'Private internal customer note',
        'remote_endpoints':[{'teamviewer_id':'secret-123'}],
        'creation_request_hash':'secret-digest'}


def test_scoped_settings_writer_receives_saved_false_switches(monkeypatch):
    monkeypatch.setattr(policy,'staff',lambda user:True)
    monkeypatch.setattr(policy,'permissions',lambda user:{'customer.settings.write'})
    result=policy.customer_view(customer(),{'id':'settings-user','roles':['admin']})
    assert result['portal_enabled'] is False
    assert result['mobile_enabled'] is False
    assert result['file_services_enabled'] is False
    assert result['wallet_enabled'] is False
    assert result['notification_in_app'] is False
    assert result['owner_org_id']=='dealer-1'
    assert result['relationship_source']=='dealer'
    assert result['default_technician_group']=='group-1'
    assert 'internal_description' not in result
    assert 'remote_endpoints' not in result
    assert 'creation_request_hash' not in result


def test_nonwriter_cannot_receive_sensitive_settings_projection(monkeypatch):
    monkeypatch.setattr(policy,'staff',lambda user:True)
    monkeypatch.setattr(policy,'permissions',lambda user:{'customer.read'})
    result=policy.customer_view(customer(),{'id':'readonly','roles':['admin']})
    assert result['business_name']=='Example Garage'
    assert result['status']=='active'
    assert 'portal_enabled' not in result
    assert 'account_manager_id' not in result
    assert 'remote_endpoints' not in result
