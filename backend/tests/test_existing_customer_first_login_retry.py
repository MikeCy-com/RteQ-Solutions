"""Public registration may reissue a first-login link only for a safely eligible invited user."""
import asyncio,os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_existing_first_login_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('OWNER_EMAIL','owner@example.test')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import auth


def user(**changes):
    return {'id':'pending-user','email':'first@example.test','name':'First User',
            'language':'en','roles':['customer'],'status':'pending_activation',
            'account_setup_pending':True,'registration_review_state':'approved',
            **changes}


class Users:
    def __init__(self):self.updates=[]
    async def update_one(self,query,update):
        self.updates.append((query,update))
        return SimpleNamespace(modified_count=1)


def setup(monkeypatch,ready=True,queue_failure=False):
    users=Users()
    sent=[]
    async def mail_ready():return ready
    async def send(actor,kind,token,expires):
        sent.append((actor,kind,token,expires))
        if queue_failure:raise RuntimeError('storage unavailable')
    monkeypatch.setattr(auth,'_managed_mail_ready',mail_ready)
    monkeypatch.setattr(auth,'queue_account_email',send)
    monkeypatch.setattr(auth,'db',SimpleNamespace(users=users))
    return users,sent


def test_approved_never_activated_account_gets_secure_first_login_invitation(monkeypatch):
    users,sent=setup(monkeypatch)
    result=asyncio.run(auth.maybe_queue_unactivated_invitation(user()))
    assert result is True
    assert len(sent)==1
    assert sent[0][1]=='invite'
    assert len(sent[0][2])>=32
    assert sent[0][0]['email']=='first@example.test'
    assert users.updates[0][0]['status']=='pending_activation'
    assert users.updates[0][0]['account_setup_pending'] is True
    assert '$or' in users.updates[0][0]
    assert users.updates[0][1]['$set']['first_login']['token_hash']
    assert 'password_hash' not in str(users.updates[0])


def test_existing_valid_invitation_is_not_invalidated(monkeypatch):
    users,sent=setup(monkeypatch)
    result=asyncio.run(auth.maybe_queue_unactivated_invitation(
        user(first_login={'created_at':auth.now()})))
    assert result is False
    assert users.updates==[]
    assert sent==[]


def test_existing_active_user_password_is_never_replaced_from_register(monkeypatch):
    users,sent=setup(monkeypatch)
    result=asyncio.run(auth.maybe_queue_unactivated_invitation(
        user(status='active',password_hash='existing-password-hash')))
    assert result is False
    assert users.updates==[]
    assert sent==[]


def test_pending_approval_or_privileged_users_cannot_get_first_login_link(monkeypatch):
    users,sent=setup(monkeypatch)
    for account in (user(registration_review_state='pending'),
                    user(roles=['admin']),user(roles=['customer','admin']),
                    user(account_setup_pending=False),
                    user(status='rejected')):
        assert asyncio.run(auth.maybe_queue_unactivated_invitation(account)) is False
    assert users.updates==[]
    assert sent==[]


def test_smtp_unavailable_is_not_reported_as_queued(monkeypatch):
    users,sent=setup(monkeypatch,ready=False)
    assert asyncio.run(auth.maybe_queue_unactivated_invitation(user())) is False
    assert users.updates==[]
    assert sent==[]


def test_failed_outbox_enqueue_clears_new_token_for_later_safe_retry(monkeypatch):
    users,sent=setup(monkeypatch,queue_failure=True)
    try:
        asyncio.run(auth.maybe_queue_unactivated_invitation(user()))
        assert False,'A failed outbox insert must be surfaced to the caller'
    except RuntimeError:
        pass
    assert len(sent)==1
    assert len(users.updates)==2
    assert users.updates[1][1]['$unset']=={'first_login':''}
    assert users.updates[1][0]['first_login.token_hash']==(
        users.updates[0][1]['$set']['first_login']['token_hash']
    )
