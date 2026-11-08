"""Transaction-backed proof that a one-time invite links, rather than duplicates, CRM data."""
import asyncio
import os
from uuid import uuid4
from urllib.parse import urlsplit,parse_qs

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_invitation_transactions')
os.environ.setdefault('APP_ORIGIN','https://rteqsolutions.com')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from starlette.requests import Request
from test_shop_suppliers import mongo_uri
import auth
import customer_portal_invitations as invites


def browser_request():
    return Request({'type':'http','method':'POST','path':'/api/v1/auth/invitations/accept',
                    'headers':[],'client':('127.0.0.1',42311),'server':('localhost',443),
                    'scheme':'https'})


@pytest.fixture
def import_account(mongo_uri,monkeypatch):
    async def run_case(callback):
        client=AsyncIOMotorClient(mongo_uri)
        name='rteq_invitation_' + uuid4().hex
        database=client[name]
        original_auth_db=auth.db
        original_invite_db=invites.db
        original_invite_client=invites.client
        try:
            monkeypatch.setenv('OWNER_EMAIL','owner@rteqsolutions.com')
            monkeypatch.setattr(auth,'db',database)
            monkeypatch.setattr(invites,'db',database)
            monkeypatch.setattr(invites,'client',client)
            monkeypatch.setattr(invites,'smtp_configured',lambda:True)
            async def no_limit(*args):return None
            async def no_audit(*args,**kwargs):return None
            monkeypatch.setattr(invites,'rate_limit',no_limit)
            monkeypatch.setattr(invites,'audit',no_audit)
            await database.users.create_index('email',unique=True)
            await database.customer_contacts.create_index([('customer_id',1),('email',1)],unique=True)
            await database.customer_portal_invitations.create_index('token_hash',unique=True,sparse=True)
            await database.customers.insert_one({
                'id':'imported-business','business_name':'Legacy Workshop',
                'name':'Legacy Workshop','email':'owner@example.test',
                'customer_type':'business','source':'legacy_import','status':'active',
                'portal_enabled':False,'mobile_enabled':False,'notification_email':False})
            await database.wallets.insert_one({'id':'wallet-1','customer_id':'imported-business','available':100})
            await database.customer_tools.insert_one({'id':'tool-1','customer_id':'imported-business','name':'Topdon Device'})
            await database.entitlements.insert_one({'id':'license-1','customer_id':'imported-business','name':'Support'})
            return await callback(database)
        finally:
            monkeypatch.setattr(auth,'db',original_auth_db)
            monkeypatch.setattr(invites,'db',original_invite_db)
            monkeypatch.setattr(invites,'client',original_invite_client)
            await client.drop_database(name)
            client.close()
    return lambda callback:asyncio.run(run_case(callback))


def test_customer_invitation_claim_preserves_tools_licences_wallet_and_customer_id(import_account):
    async def check(db):
        admin={'id':'owner','name':'RTEQ Owner','roles':['super_admin'],'status':'active'}
        invite=await invites.issue('imported-business',admin,show_link=True)
        link=invite['one_time_link']
        token=parse_qs(urlsplit(link).fragment)['token'][0]
        assert await db.users.count_documents({})==0
        before=await db.customers.find_one({'id':'imported-business'})
        assert before['portal_enabled'] is False
        preview=await invites.preview_invitation(invites.InvitationToken(token=token),browser_request())
        assert preview['customer_name']=='Legacy Workshop'
        assert preview['masked_email'].startswith('ow***@')
        claim=invites.AcceptInvitation(token=token,name='Business Owner',password='Unique!StrongPassword#2026',
                                       confirm_password='Unique!StrongPassword#2026')
        result=await invites.accept_invitation(claim,browser_request())
        assert result['customer_id']=='imported-business'
        assert result['sign_in_path']=='/login'
        assert await db.customers.count_documents({})==1
        assert await db.wallets.count_documents({})==1
        assert await db.customer_tools.count_documents({'customer_id':'imported-business'})==1
        assert await db.entitlements.count_documents({'customer_id':'imported-business'})==1
        user=await db.users.find_one({'email':'owner@example.test'})
        assert user['customer_ids']==['imported-business']
        assert user['organization_id']=='imported-business'
        assert user['email_verified'] is True
        assert user['roles']==['customer']
        assert (await db.customers.find_one({'id':'imported-business'}))['portal_enabled'] is True
        assert (await db.customers.find_one({'id':'imported-business'}))['mobile_enabled'] is False
        contact=await db.customer_contacts.find_one({'customer_id':'imported-business'})
        assert contact['portal_user_id']==user['id']
        assert 'finance.read' not in contact['portal_permissions']
        with pytest.raises(HTTPException) as exc:
            await invites.accept_invitation(claim,browser_request())
        assert exc.value.status_code==400
        accepted=await db.customer_portal_invitations.find_one({'id':invite['id']})
        assert accepted['status']=='accepted' and 'token_hash' not in accepted
        assert not await db.customers.find_one({'source':'website'})
    import_account(check)


def test_reissued_customer_invite_revokes_first_token(import_account):
    async def check(db):
        admin={'id':'owner','name':'Owner','roles':['super_admin'],'status':'active'}
        first=await invites.issue('imported-business',admin,show_link=True)
        second=await invites.issue('imported-business',admin,show_link=True)
        first_token=parse_qs(urlsplit(first['one_time_link']).fragment)['token'][0]
        second_token=parse_qs(urlsplit(second['one_time_link']).fragment)['token'][0]
        assert first_token!=second_token
        with pytest.raises(HTTPException):
            await invites.preview_invitation(invites.InvitationToken(token=first_token),browser_request())
        latest=await invites.preview_invitation(invites.InvitationToken(token=second_token),browser_request())
        assert latest['customer_name']=='Legacy Workshop'
        assert await db.customer_portal_invitations.count_documents({'status':'revoked'})==1
        assert await db.customer_portal_invitations.count_documents({'status':'pending'})==1
    import_account(check)


def test_public_registration_cannot_duplicate_a_legacy_customer_before_invitation(import_account):
    from starlette.responses import Response
    async def check(db):
        before=await db.customers.count_documents({})
        payload=auth.Registration(name='Existing Customer',email='owner@example.test',
            password='StrongUniquePassword!2026',account_type='individual')
        with pytest.raises(HTTPException) as error:
            await auth.register(payload,browser_request(),Response())
        assert error.value.status_code==409
        assert error.value.detail['code']=='CUSTOMER_INVITATION_REQUIRED'
        assert await db.customers.count_documents({})==before
        assert await db.users.count_documents({})==0
    import_account(check)


def test_super_admin_can_generate_a_manual_single_use_invitation_without_smtp(import_account,monkeypatch):
    async def check(db):
        monkeypatch.setattr(invites,'smtp_configured',lambda:False)
        actor={'id':'owner','name':'RTEQ Owner','roles':['super_admin'],'status':'active'}
        item=await invites.issue('imported-business',actor,delivery='manual')
        assert item['delivery']=='manual'
        assert item['one_time_link'].startswith('https://rteqsolutions.com/accept-invitation#token=')
        assert await db.account_email_outbox.count_documents({})==0
        token=parse_qs(urlsplit(item['one_time_link']).fragment)['token'][0]
        assert (await invites.preview_invitation(invites.InvitationToken(token=token),browser_request()))['customer_name']=='Legacy Workshop'
        accepted=await invites.accept_invitation(invites.AcceptInvitation(token=token,name='Owner',
            password='Unique!StrongPassword#2026',confirm_password='Unique!StrongPassword#2026'),browser_request())
        assert accepted['customer_id']=='imported-business'
        assert await db.customers.count_documents({})==1
    import_account(check)
