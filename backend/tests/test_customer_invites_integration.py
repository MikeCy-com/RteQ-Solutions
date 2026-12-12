"""Disposable MongoDB transaction acceptance tests for customer invitation claim."""
import asyncio
import os
from uuid import uuid4

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_invite_integration')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException,Request
from motor.motor_asyncio import AsyncIOMotorClient

import auth
import customer_invites as ci
from core import document


@pytest.fixture
def run_invite_case(monkeypatch):
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:pytest.skip('Requires disposable MongoDB replica set RTEQ_TEST_MONGO_URI')
    assert uri.startswith(('mongodb://127.0.0.1:','mongodb://localhost:'))
    assert '@' not in uri
    def run(callback):
        async def exercise():
            client=AsyncIOMotorClient(uri)
            database=client['rteq_invite_test_'+uuid4().hex]
            monkeypatch.setattr(ci,'db',database)
            monkeypatch.setattr(ci,'client',client)
            async def yes(*args,**kwargs):return True
            async def no_op(*args,**kwargs):return None
            monkeypatch.setattr(ci,'authorize',yes)
            monkeypatch.setattr(ci,'rate_limit',no_op)
            monkeypatch.setattr(ci,'audit',no_op)
            monkeypatch.setattr(auth,'_managed_mail_ready',yes)
            try:
                await database.customer_portal_invites.create_index('token_hash',unique=True,sparse=True)
                await database.customer_portal_invites.create_index([('customer_id',1),('contact_id',1)],
                    unique=True,partialFilterExpression={'status':'pending'})
                await database.users.create_index('email',unique=True)
                await database.customer_contacts.create_index('id',unique=True)
                await database.customers.create_index('id',unique=True)
                return await callback(database)
            finally:
                await client.drop_database(database.name)
                client.close()
        return asyncio.run(exercise())
    return run


def prepare(db,email='member@example.com'):
    async def setup():
        await db.customers.insert_one(document(
            id='original-customer',name='Original customer',business_name='Original Ltd',
            email='contact@example.com',customer_type='business',business_approval_state='approved',
            status='active',portal_enabled=True,owner_org_id='rteq'))
        await db.customer_contacts.insert_one(document(
            id='original-contact',customer_id='original-customer',name='Existing Contact',
            email=email,language='en',portal_user_id=None,portal_enabled=False,
            portal_permissions=['customer.read','tools.read'],record_version=1))
        await db.wallets.insert_one(document(id='original-wallet',customer_id='original-customer',available=42,reserved=0))
    return setup


def request():
    return Request({'type':'http','client':('127.0.0.1',54321),'headers':[]})


async def issue_delivered(db,request_object):
    await ci.issue_customer_invitation('original-customer',
        ci.IssueCustomerInvite(contact_id='original-contact'),request_object,
        {'id':'staff-1','name':'Staff','roles':['admin']})
    invite=await db.customer_portal_invites.find_one({'contact_id':'original-contact'})
    job=await db.account_email_outbox.find_one({'invite_id':invite['id']})
    token=ci.crypto.decrypt(job['token_ciphertext'].encode()).decode()
    assert (await ci.invitation_email_context(job,token))['email']==invite['email']
    await ci.mark_invitation_sent(invite['id'])
    return invite,token


def test_first_time_invitation_links_existing_customer_without_cloning(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        req=request()
        invite,token=await issue_delivered(db,req)
        body=ci.AcceptCustomerInvite(token=token,email='member@example.com',
            name='New Portal Member',password='a unique passphrase of 32 chars',
            confirm_password='a unique passphrase of 32 chars')
        done=await ci.accept_customer_invitation(body,req)
        assert done['ok']
        assert await db.customers.count_documents({})==1
        assert (await db.wallets.find_one({'id':'original-wallet'}))['available']==42
        user=await db.users.find_one({'email':'member@example.com'})
        contact=await db.customer_contacts.find_one({'id':'original-contact'})
        assert user['customer_ids']==['original-customer']
        assert user['roles']==['customer'] and user['email_verified'] is True
        assert contact['portal_user_id']==user['id'] and contact['portal_enabled'] is True
        assert (await db.customer_portal_invites.find_one({'id':invite['id']}))['status']=='accepted'
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(body,req)
        assert await db.users.count_documents({})==1
    run_invite_case(scenario)


def test_activated_contact_permissions_gate_real_customer_scope(run_invite_case,monkeypatch):
    import core
    async def scenario(db):
        await prepare(db)()
        _,token=await issue_delivered(db,request())
        await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
            token=token,email='member@example.com',name='Existing Contact',
            password='a unique passphrase of 32 chars',
            confirm_password='a unique passphrase of 32 chars'),request())
        user=await db.users.find_one({'email':'member@example.com'},{'_id':0})
        monkeypatch.setattr(core,'db',db)
        assert await core.customer_scope(user,'customer.read')=={'id':{'$in':['original-customer']}}
        assert await core.customer_scope(user,'tools.read')=={'id':{'$in':['original-customer']}}
        await db.customer_contacts.update_one({'id':'original-contact'},
            {'$set':{'portal_enabled':False}})
        assert await core.customer_scope(user,'customer.read')=={'id':{'$in':[]}}
        await db.customer_contacts.update_one({'id':'original-contact'},
            {'$set':{'portal_enabled':True,'portal_permissions':['customer.read']}})
        assert await core.customer_scope(user,'tools.read')=={'id':{'$in':[]}}
        assert await core.customer_scope(user,'customer.read')=={'id':{'$in':['original-customer']}}
    run_invite_case(scenario)


def test_existing_verified_customer_login_can_link_another_customer_without_duplicate_user(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        await db.users.insert_one(document(id='existing-member',name='Existing Member',
            email='member@example.com',password_hash=auth.hasher.hash('existing long password 2026'),
            roles=['customer'],grants=[],denials=[],status='active',
            customer_ids=['already-linked'],account_type='business',
            mfa_enabled=False,email_verified=True,security_version=0))
        invite,token=await issue_delivered(db,request())
        done=await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
            token=token,email='member@example.com',password='existing long password 2026',
            existing_account=True),request())
        assert done['ok']
        user=await db.users.find_one({'id':'existing-member'})
        assert set(user['customer_ids'])=={'already-linked','original-customer'}
        assert user['security_version']==1
        assert await db.users.count_documents({})==1
        assert await db.customers.count_documents({})==1
    run_invite_case(scenario)


def test_revoked_and_changed_contact_invites_cannot_link_account(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        invitation,token=await issue_delivered(db,request())
        await db.customer_contacts.update_one({'id':'original-contact'},
            {'$set':{'email':'different@example.com'}})
        assert await ci.invitation_email_context(
            {'invite_id':invitation['id']},
            token) is None
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
                token=token,email='member@example.com',name='Member One',
                password='some very secure long password',confirm_password='some very secure long password'),request())
        assert await db.users.count_documents({})==0
        assert await db.customers.count_documents({})==1
    run_invite_case(scenario)


def test_revocation_blocks_unredeemed_email_link(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        invitation,token=await issue_delivered(db,request())
        await ci.revoke_customer_invitation('original-customer',invitation['id'],
            user={'id':'staff-1','name':'Staff','roles':['admin']})
        revoked=await db.customer_portal_invites.find_one({'id':invitation['id']})
        obsolete_mail=await db.account_email_outbox.find_one({'invite_id':invitation['id']})
        assert revoked['status']=='revoked' and 'token_hash' not in revoked
        assert obsolete_mail['state']=='cancelled' and 'token_ciphertext' not in obsolete_mail
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
                token=token,email='member@example.com',name='Member One',
                password='some very secure long password',confirm_password='some very secure long password'),request())
        assert await db.users.count_documents({})==0
    run_invite_case(scenario)



def test_expired_sent_invite_is_purged_from_pending_records(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        invite,token=await issue_delivered(db,request())
        await db.customer_portal_invites.update_one({'id':invite['id']},
            {'$set':{'expires_at':'2001-01-01T00:00:00+00:00'}})
        await ci.expire_old_invitations()
        expired=await db.customer_portal_invites.find_one({'id':invite['id']})
        assert expired['status']=='expired'
        assert 'token_hash' not in expired
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
                token=token,email='member@example.com',name='Member One',
                password='a strong secret passphrase 2027',
                confirm_password='a strong secret passphrase 2027'),request())
    run_invite_case(scenario)


def test_resending_invite_invalidates_old_token_and_preserves_audit_trace(run_invite_case):
    async def scenario(db):
        await prepare(db)()
        first,token=await issue_delivered(db,request())
        await ci.issue_customer_invitation('original-customer',
            ci.IssueCustomerInvite(contact_id='original-contact'),request(),
            {'id':'staff-1','name':'Staff','roles':['admin']})
        records=await db.customer_portal_invites.find(
            {'customer_id':'original-customer'},{'_id':0}).to_list(10)
        assert len(records)==2
        assert sorted(row['status'] for row in records)==['pending','revoked']
        assert 'token_hash' not in next(row for row in records if row['id']==first['id'])
        old_mail=await db.account_email_outbox.find_one({'invite_id':first['id']})
        assert old_mail['state']=='cancelled' and 'token_ciphertext' not in old_mail
        assert len([row for row in records if row['status']=='pending'])==1
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(ci.AcceptCustomerInvite(
                token=token,email='member@example.com',name='Member One',
                password='a strong secret passphrase 2027',
                confirm_password='a strong secret passphrase 2027'),request())
    run_invite_case(scenario)


def test_failed_link_audit_rolls_back_invitation_contact_and_user(run_invite_case,monkeypatch):
    async def scenario(db):
        await prepare(db)()
        original,token=await issue_delivered(db,request())
        async def reject_acceptance_audit(actor,action,*args,**kwargs):
            if action=='customer.portal_invitation_accepted':
                raise RuntimeError('audit storage unavailable')
        monkeypatch.setattr(ci,'audit',reject_acceptance_audit)
        payload=ci.AcceptCustomerInvite(
            token=token,email='member@example.com',name='New Portal Member',
            password='a unique passphrase of 32 chars',
            confirm_password='a unique passphrase of 32 chars')
        with pytest.raises(RuntimeError,match='audit storage unavailable'):
            await ci.accept_customer_invitation(payload,request())
        current=await db.customer_portal_invites.find_one({'id':original['id']})
        contact=await db.customer_contacts.find_one({'id':'original-contact'})
        assert current['status']=='pending'
        assert current['token_hash']==ci.email_action_token_digest(token)
        assert contact['portal_user_id'] is None
        assert await db.users.count_documents({})==0
    run_invite_case(scenario)


def test_review_approval_invite_and_activation_are_atomic(run_invite_case):
    from datetime import datetime,timedelta,timezone
    async def scenario(db):
        await prepare(db)()
        await db.customer_registration_requests.insert_one(document(id='registration-1',
            email='member@example.com',account_type='business',status='pending',
            purge_at=datetime.now(timezone.utc)+timedelta(days=90)))
        actor={'id':'staff-1','name':'Staff','roles':['admin']}
        with pytest.raises(HTTPException):
            await ci.issue_customer_invitation('original-customer',
                ci.IssueCustomerInvite(contact_id='original-contact',registration_request_id='missing'),
                request(),actor)
        assert await db.customer_portal_invites.count_documents({})==0
        assert await db.account_email_outbox.count_documents({})==0
        assert await db.users.count_documents({})==0
        await ci.issue_customer_invitation('original-customer',
            ci.IssueCustomerInvite(contact_id='original-contact',registration_request_id='registration-1'),
            request(),actor)
        invite=await db.customer_portal_invites.find_one({'registration_request_id':'registration-1'})
        row=await db.customer_registration_requests.find_one({'id':'registration-1'})
        assert row['status']=='invited' and row['invite_id']==invite['id']
        assert await db.users.count_documents({})==0
        job=await db.account_email_outbox.find_one({'invite_id':invite['id']})
        token=ci.crypto.decrypt(job['token_ciphertext'].encode()).decode()
        await ci.mark_invitation_sent(invite['id'])
        await ci.accept_customer_invitation(ci.AcceptCustomerInvite(token=token,email='member@example.com',
            name='Existing Contact',password='a unique passphrase of 32 chars',
            confirm_password='a unique passphrase of 32 chars'),request())
        row=await db.customer_registration_requests.find_one({'id':'registration-1'})
        assert row['status']=='activated'
        assert await db.customers.count_documents({})==1
        assert await db.users.count_documents({})==1
        assert (await db.wallets.find_one({'id':'original-wallet'}))['available']==42
    run_invite_case(scenario)


def test_manual_invitation_no_smtp_one_use_no_mailbox_proof(run_invite_case,monkeypatch):
    from fastapi import Response
    monkeypatch.setenv('PUBLIC_APP_URL','https://shop.example.com')
    async def offline():return False
    async def verify(user,proof):
        assert proof.current_code=='123456'
    monkeypatch.setattr(auth,'_managed_mail_ready',offline)
    monkeypatch.setattr(ci,'step_up',verify)
    async def scenario(db):
        await prepare(db)()
        actor={'id':'issuer','roles':['super_admin'],'mfa_enabled':True,'status':'active','_session':{'mfa_verified':True}}
        await db.users.insert_one(dict(actor,email='issuer@example.com'))
        body=ci.ManualInvitation(contact_id='original-contact',current_password='test',current_code='123456')
        response=Response()
        with pytest.raises(HTTPException) as denied:
            await ci.manual_customer_invitation('original-customer',body,response,{**actor,'roles':['admin']})
        assert denied.value.status_code==403
        result=await ci.manual_customer_invitation('original-customer',body,response,actor)
        assert response.headers['cache-control']=='no-store'
        link=result['invitation_url']
        assert link.startswith('https://shop.example.com/customer-invitation#token=')
        token=link.split('#token=')[1]
        assert not result['delivery_queued']
        assert not await db.account_email_outbox.count_documents({})
        assert token not in str(await db.customer_portal_invites.find_one({}))
        assert token not in str(await ci.list_customer_invitations('original-customer',actor))
        passphrase='a unique passphrase of 32 chars'
        claim=ci.AcceptCustomerInvite(token=token,email='member@example.com',name='Workshop Member',
            password=passphrase,confirm_password=passphrase)
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(claim.model_copy(update={'email':'wrong@example.com'}),request())
        await ci.accept_customer_invitation(claim,request())
        with pytest.raises(HTTPException):
            await ci.accept_customer_invitation(claim,request())
        login=await db.users.find_one({'email':'member@example.com'})
        assert login['roles']==['customer'] and login['customer_ids']==['original-customer']
        assert login['email_verified'] is False
        assert await db.customers.count_documents({})==1
    run_invite_case(scenario)

def test_workshop_support_is_scoped_to_contact_and_device(run_invite_case,monkeypatch):
    import core
    import support
    from unittest.mock import AsyncMock

    async def exercise(database):
        monkeypatch.setattr(core,'db',database)
        monkeypatch.setattr(support,'db',database)
        monkeypatch.setattr(support,'rate_limit',AsyncMock())
        user={'id':'member','roles':['customer'],'customer_ids':['workshop']}
        await database.customers.insert_one({'id':'workshop','status':'active','business_name':'Garage'})
        await database.customer_tools.insert_many([
            {'id':key,'customer_id':cid,'status':state,'name':'Device','serial_number':'EXAMPLE1234'}
            for key,cid,state in [('a','workshop','active'),('b','workshop','active'),
                ('c','other','active'),('d','workshop','retired')]])
        assert [x['id'] for x in await support.request_accounts(user)]==['workshop']
        tools=(await support.support_ticket_options('workshop',user))['tools']
        assert {t['id'] for t in tools}=={'a','b'}
        assert 'serial_number' not in tools[0] and tools[0]['serial_hint'].endswith('1234')
        base={'type':'support','customer_id':'workshop','status':'active',
              'starts_at':'2020-01-01','ends_at':'2099-01-01'}
        await database.entitlements.insert_many([
            {**base,'tool_id':None},{**base,'tool_id':'a'},
            {**base,'tool_id':'b','issuer':'manufacturer'},
            {**base,'tool_id':'b','categories':['remote']},
            {**base,'tool_id':'b','customer_id':'other'}])
        async def state():
            return (await support.check_tool_coverage('workshop','b',user))['state']
        assert await state()=='missing'
        for key in ('c','d'):
            with pytest.raises(HTTPException) as exc:await support.check_tool_coverage('workshop',key,user)
            assert exc.value.status_code==404
        await database.entitlements.insert_one({**base,'id':'target','tool_id':'b','ends_at':'2021-01-01'})
        assert await state()=='expired'
        for changes,expected in [({'starts_at':'2098-01-01','ends_at':'2099-01-01'},'scheduled'),
                ({'starts_at':'2020-01-01'},'active'),({'status':'suspended'},'suspended')]:
            await database.entitlements.update_one({'id':'target'},{'$set':changes})
            assert await state()==expected
        for key in (None,'b'):
            with pytest.raises(HTTPException) as exc:
                await support.open_ticket(support.Ticket(tool_id=key,subject='Help',description='Device issue'),user)
            assert exc.value.status_code==(409 if key else 422)
        assert not await database.tickets.count_documents({})
        monkeypatch.setattr(support,'audit',AsyncMock())
        monkeypatch.setattr(support,'event',AsyncMock())
        body=support.Ticket(tool_id='a',subject='Help',description='Device issue')
        first=await support.open_ticket(body,user,idempotency_key='same-attempt')
        second=await support.open_ticket(body,user,idempotency_key='same-attempt')
        assert first['id']==second['id'] and first['tool_id']=='a'
        assert await database.tickets.count_documents({})==1
        await database.customer_contacts.insert_one({'customer_id':'workshop','portal_user_id':'member',
            'portal_enabled':True,'portal_permissions':['customer.read','support.read']})
        assert await support.request_accounts(user)==[]
        with pytest.raises(HTTPException):await support.check_tool_coverage('workshop','a',user)
    run_invite_case(exercise)
