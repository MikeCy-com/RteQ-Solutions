"""Fail-closed customer portal invitation contracts (offline)."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_invite_unit')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import pytest
from pydantic import ValidationError
from datetime import datetime,timedelta,timezone
from customer_invites import AcceptCustomerInvite,IssueCustomerInvite,invite_public,invite_valid
from email_delivery import account_action_link,account_email_content


def fixture_invite():
    return {
        'id':'invite-1','customer_id':'existing-customer','contact_id':'contact-1',
        'email':'customer@example.com','status':'pending','delivery_status':'sent',
        'token_hash':'secret-hash','issued_by':'staff-user',
        'expires_at':(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat()
    }


def fixture_contact():
    return {'id':'contact-1','customer_id':'existing-customer',
            'email':'customer@example.com','portal_user_id':None,'name':'Existing Customer',
            'portal_permissions':['customer.read']}


def fixture_customer():
    return {'id':'existing-customer','status':'active','customer_type':'business',
            'portal_enabled':True,'business_name':'Original Business'}


def test_invite_is_valid_only_for_original_active_customer_and_contact():
    invite,contact,customer=fixture_invite(),fixture_contact(),fixture_customer()
    assert invite_valid(invite,contact,customer)
    assert not invite_valid({**invite,'status':'revoked'},contact,customer)
    assert not invite_valid({**invite,'expires_at':'2001-01-01T00:00:00+00:00'},contact,customer)
    assert not invite_valid(invite,{**contact,'email':'changed@example.com'},customer)
    assert not invite_valid(invite,{**contact,'portal_user_id':'someone-else'},customer)
    assert not invite_valid(invite,{**contact,'portal_permissions':[]},customer)
    assert not invite_valid(invite,{**contact,'customer_id':'another-company'},customer)
    assert not invite_valid(invite,contact,{**customer,'portal_enabled':False})
    assert not invite_valid(invite,contact,{**customer,'status':'suspended'})
    assert not invite_valid(invite,contact,{**customer,'customer_type':'unclassified'})


def test_staff_list_never_returns_invitation_secret_or_creator():
    row=fixture_invite()
    result=invite_public(row)
    assert result['id']==row['id']
    for field in ('token_hash','token_ciphertext','issued_by','accepted_user_id'):
        assert field not in result
    expired=invite_public({**row,'expires_at':'2000-01-01T00:00:00+00:00'})
    assert expired['status']=='expired'


def test_activation_request_requires_email_and_strong_token():
    with pytest.raises(ValidationError):
        AcceptCustomerInvite(token='too-short',email='customer@example.com',name='Alex Customer',password='password')
    with pytest.raises(ValidationError):
        AcceptCustomerInvite(token='X'*48,email='not-an-email',name='Alex Customer',password='password')
    assert IssueCustomerInvite(contact_id='contact-1').contact_id=='contact-1'
    with pytest.raises(ValidationError):
        IssueCustomerInvite(contact_id='')


def test_invitation_mail_link_is_fragment_only_and_sanitized_in_html():
    link=account_action_link('/customer-invitation','X'*40,{'PUBLIC_APP_URL':'https://rteq.example.com'})
    assert link=='https://rteq.example.com/customer-invitation#token='+'X'*40
    for language in ('en','el'):
        subject,text,html=account_email_content('customer_invite','<Admin> & Customer',link,language)
        assert '48' in text
        assert 'customer-invitation' in html
        assert '&lt;Admin&gt;' in html
        assert '<Admin>' not in html
        assert subject
