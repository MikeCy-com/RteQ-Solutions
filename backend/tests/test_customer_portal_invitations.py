"""Invitation and application release contract tests (no external services)."""
import os
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_invite_unit')
os.environ.setdefault('APP_ORIGIN','https://rteqsolutions.com')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from customer_portal_invitations import (
 InvitationSettings,NewInvitation,BulkInvitations,AcceptInvitation,eligible_recipient,
 BASIC_PORTAL_PERMISSIONS,
)
from app_distribution import AppRelease,DistributionSettings,trusted_download_url
from email_delivery import account_email_content,account_action_link


def test_invitation_settings_bound_expiry_and_batch_size():
    assert InvitationSettings().expiry_hours==72
    assert InvitationSettings().max_bulk==25
    with pytest.raises(ValidationError):InvitationSettings(max_bulk=400)
    with pytest.raises(ValidationError):InvitationSettings(expiry_hours=999)
    with pytest.raises(ValidationError):BulkInvitations(customer_ids=['c']*26)


def test_one_time_invitation_password_and_language_model_requirements():
    with pytest.raises(ValidationError):AcceptInvitation(token='bad',name='Name',password='short',confirm_password='short')
    with pytest.raises(ValidationError):NewInvitation(language='fr')
    assert 'customer.read' in BASIC_PORTAL_PERMISSIONS
    assert 'finance.read' not in BASIC_PORTAL_PERMISSIONS


def test_invitation_email_sends_single_use_fragment_and_bilingual_message():
    url=account_action_link('/accept-invitation','opaque-token',
         {'PUBLIC_APP_URL':'https://rteqsolutions.com'})
    assert url=='https://rteqsolutions.com/accept-invitation#token=opaque-token'
    en=account_email_content('portal_invite','Workshop owner',url,'en')
    el=account_email_content('portal_invite','Ιδιοκτήτης',url,'el')
    assert 'invitation' in en[0].lower()
    assert 'λογαριασμό' in el[0].lower()
    assert 'existing customer' in en[1]
    assert 'https://rteqsolutions.com/' in en[1]
    assert 'opaque-token' not in en[0]


@pytest.mark.parametrize('bad_url',[
 'http://rteqsolutions.com/install.exe',
 'https://evil.example/download.exe',
 'https://github.com/attacker/malware/releases/download/app.exe',
 'https://rteqsolutions.com.evil.example/app.exe',
 'javascript:alert(1)','https://rteqsolutions.com:444/installer.exe',
])
def test_unsigned_or_untrusted_download_links_are_rejected(bad_url):
    assert not trusted_download_url(bad_url)
    with pytest.raises(ValidationError):AppRelease(url=bad_url)


def test_approved_releases_require_explicit_signing_and_device_testing():
    url='https://rteqsolutions.com/downloads/rteq-pos-1.0.exe'
    assert trusted_download_url(url)
    with pytest.raises(ValidationError):AppRelease(status='released',url=url,version='1.0',signed=False,verified=True)
    with pytest.raises(ValidationError):AppRelease(status='released',url=url,version='1.0',signed=True,verified=False)
    release=AppRelease(status='released',url=url,version='1.0',signed=True,verified=True)
    assert release.status=='released'
    assert DistributionSettings().pos_windows.status=='unavailable'
    assert DistributionSettings().technician_android.url==''


def test_imported_customer_can_be_invited_without_preenabling_portal(monkeypatch):
    import asyncio
    import customer_portal_invitations as invites
    class Collection:
        def __init__(self,value):self.value=value
        async def find_one(self,query,projection=None):
            return self.value
    class FakeDB:
        customers=Collection({'id':'c1','status':'active','source':'legacy_import',
                              'portal_enabled':False,'email':'owner@example.test','business_name':'Garage'})
        customer_contacts=Collection(None)
        users=Collection(None)
    monkeypatch.setattr(invites,'db',FakeDB())
    customer,contact,email=asyncio.run(eligible_recipient('c1'))
    assert customer['id']=='c1' and not customer['portal_enabled']
    assert contact is None and email=='owner@example.test'


def test_nonimported_disabled_customer_stays_blocked(monkeypatch):
    import asyncio
    import customer_portal_invitations as invites
    class Collection:
        async def find_one(self,query,projection=None):
            return {'id':'c2','status':'active','source':'manual','portal_enabled':False,
                    'email':'owner@example.test'}
    monkeypatch.setattr(invites,'db',type('FakeDB',(),{'customers':Collection()})())
    with pytest.raises(HTTPException) as exc:asyncio.run(eligible_recipient('c2'))
    assert exc.value.status_code==409
