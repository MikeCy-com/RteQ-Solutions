"""Unit checks for the customer/dealer mobile bearer-session boundary."""

import asyncio
import os
from datetime import datetime, timezone
from types import SimpleNamespace

from cryptography.fernet import Fernet

os.environ.setdefault('MONGO_URL', 'mongodb://localhost:27017')
os.environ.setdefault('DB_NAME', 'rteq_mobile_auth_tests')
os.environ.setdefault('APP_ORIGIN', 'https://example.test')
os.environ.setdefault('ENCRYPTION_KEY', Fernet.generate_key().decode())

import pytest
from fastapi import HTTPException
from starlette.requests import Request

import auth
from core import digest


class SessionCollection:
    def __init__(self):
        self.row = None
        self.updated = []

    async def insert_one(self, row):
        self.row = row

    async def find_one(self, query, projection=None):
        if not self.row or query.get('token_hash') != self.row.get('token_hash'):
            return None
        if self.row.get('revoked') is not query.get('revoked'):
            return None
        if self.row.get('expires_at', '') <= query.get('expires_at', {}).get('$gt', ''):
            return None
        return dict(self.row)

    async def update_one(self, query, update):
        self.updated.append((query, update))
        if self.row and query.get('id') == self.row.get('id'):
            self.row.update(update.get('$set', {}))
            return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


class UserCollection:
    def __init__(self, user):
        self.user = user

    async def find_one(self, query, projection=None):
        if query.get('id') != self.user.get('id'):
            return None
        status = query.get('status')
        if isinstance(status, dict):
            if self.user.get('status') not in status.get('$in', []):
                return None
        elif status is not None and status != self.user.get('status'):
            return None
        return dict(self.user)


class ChallengeCollection:
    def __init__(self):
        self.row = None
        self.query = None

    async def insert_one(self, row):
        self.row = row

    async def find_one_and_update(self, query, update, **kwargs):
        self.query = query
        if not self.row or self.row.get('token_hash') != query.get('token_hash'):
            return None
        if self.row.get('used') is not query.get('used'):
            return None
        client_type = query.get('client_type')
        if isinstance(client_type, dict) and (client_type.get('$ne') == self.row.get('client_type') or self.row.get('client_type') in client_type.get('$nin', [])):
            return None
        if isinstance(client_type, str) and client_type != self.row.get('client_type'):
            return None
        self.row['attempts'] += update.get('$inc', {}).get('attempts', 0)
        return dict(self.row)

    async def update_one(self, query, update):
        if self.row and query.get('id') == self.row.get('id') and self.row.get('used') is query.get('used'):
            self.row.update(update.get('$set', {}))
            return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


class LoginUserCollection:
    def __init__(self, user):
        self.user = user

    async def find_one(self, query, projection=None):
        if query.get('email') == self.user.get('email') or query.get('id') == self.user.get('id'):
            status = query.get('status')
            if isinstance(status, dict) and self.user.get('status') not in status.get('$in', []):
                return None
            if isinstance(status, str) and status != self.user.get('status'):
                return None
            return dict(self.user)
        return None


def request(method='GET', headers=(), cookies=''):
    raw_headers = [(key.lower().encode(), value.encode()) for key, value in headers]
    if cookies:
        raw_headers.append((b'cookie', cookies.encode()))
    scope = {
        'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
        'method': method, 'scheme': 'https', 'path': '/api/v1/auth/mobile/me',
        'raw_path': b'/api/v1/auth/mobile/me', 'query_string': b'',
        'headers': raw_headers, 'server': ('example.test', 443),
        'client': ('127.0.0.1', 12345), 'root_path': '',
    }
    return Request(scope)


@pytest.fixture
def fake_auth_db(monkeypatch):
    user = {
        'id': 'customer-1', 'name': 'Customer One', 'email': 'customer@example.com',
        'roles': ['customer'], 'status': 'active', 'customer_ids': [],
        'mfa_enabled': False, 'security_version': 4, 'grants': [], 'denials': [],
    }
    sessions = SessionCollection()
    challenges = ChallengeCollection()
    db = SimpleNamespace(
        sessions=sessions,
        auth_challenges=challenges,
        users=UserCollection(user),
        customer_contacts=SimpleNamespace(),
        customers=SimpleNamespace(),
    )
    monkeypatch.setattr(auth, 'db', db)
    monkeypatch.setattr(auth, 'audit', _noop)
    return user, sessions, challenges


async def _noop(*args, **kwargs):
    return None


def test_mobile_sessions_are_short_lived_opaque_and_revocable(fake_auth_db):
    user, sessions, _ = fake_auth_db
    result = asyncio.run(auth.issue_mobile_session(user))

    assert result['token_type'] == 'Bearer'
    assert result['expires_in'] == 30 * 60
    assert result['access_token']
    assert 'csrf' not in result
    assert sessions.row['client_type'] == 'mobile'
    assert sessions.row['token_hash'] == digest(result['access_token'])
    assert sessions.row['token_hash'] != result['access_token']
    lifetime = datetime.fromisoformat(sessions.row['expires_at']) - datetime.fromisoformat(sessions.row['created_at'])
    assert 1798 <= lifetime.total_seconds() <= 1800


def test_mobile_bearer_works_without_csrf_but_cookie_cannot_use_mobile_session(fake_auth_db):
    user, sessions, _ = fake_auth_db
    result = asyncio.run(auth.issue_mobile_session(user))

    principal = asyncio.run(auth.current_user(request('POST', [('Authorization', f"Bearer {result['access_token']}")])))
    assert principal['id'] == user['id']
    assert sessions.updated[-1][1]['$set']['last_active']

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.current_user(request('GET', cookies=f"{auth.COOKIE}={result['access_token']}")))
    assert rejected.value.status_code == 401


def test_mobile_bearer_cannot_authenticate_staff(fake_auth_db):
    user, sessions, _ = fake_auth_db
    result = asyncio.run(auth.issue_mobile_session(user))
    user['roles'] = ['admin']

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.current_user(request('GET', [('Authorization', f"Bearer {result['access_token']}")])))
    assert rejected.value.status_code == 401


def test_mobile_session_mint_rechecks_live_portal_roles(fake_auth_db):
    user, sessions, _ = fake_auth_db
    stale_portal_user = dict(user)
    user['roles'] = ['customer', 'admin']

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.issue_mobile_session(stale_portal_user))

    assert rejected.value.status_code == 401
    assert sessions.row is None


def test_mobile_mfa_challenges_are_tagged_and_cannot_be_completed_as_web(fake_auth_db, monkeypatch):
    user, _, challenges = fake_auth_db
    user['mfa_secret'] = 'encrypted-test-secret'
    challenge_payload = asyncio.run(auth.challenge_for(user,client_type='mobile'))
    assert challenges.row['client_type'] == 'mobile'
    assert challenges.row['token_hash'] == digest(challenge_payload['challenge'])

    async def no_limit(*args, **kwargs):
        return None

    monkeypatch.setattr(auth,'rate_limit',no_limit)
    body=auth.MFA(challenge=challenge_payload['challenge'],code='123456')
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.complete_mfa(body,request(),auth.Response(),'web'))
    assert rejected.value.status_code==401
    assert challenges.query['client_type']=={'$nin':['mobile','pos_mobile']}


def test_mobile_login_issues_a_bearer_session_only_for_portal_roles(fake_auth_db, monkeypatch):
    user, sessions, _ = fake_auth_db
    user.update(password_hash='password-hash', roles=['dealer'])
    monkeypatch.setattr(auth.db, 'users', LoginUserCollection(user))
    monkeypatch.setattr(auth, 'hasher', SimpleNamespace(verify=lambda _encoded, _password: True))
    monkeypatch.setattr(auth, 'rate_limit', _noop)

    result = asyncio.run(auth.mobile_login(
        auth.MobileCredentials(email=user['email'], password='anything'),
        request(), auth.Response(),
    ))

    assert result['user']['roles'] == ['dealer']
    assert result['token_type'] == 'Bearer'
    assert sessions.row['client_type'] == 'mobile'


def test_mobile_login_rejects_staff_and_mixed_portal_roles(fake_auth_db, monkeypatch):
    user, sessions, challenges = fake_auth_db
    user.update(password_hash='password-hash', roles=['customer', 'admin'])
    monkeypatch.setattr(auth.db, 'users', LoginUserCollection(user))
    monkeypatch.setattr(auth, 'hasher', SimpleNamespace(verify=lambda _encoded, _password: True))
    monkeypatch.setattr(auth, 'rate_limit', _noop)

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.mobile_login(
            auth.MobileCredentials(email=user['email'], password='anything'),
            request(), auth.Response(),
        ))

    assert rejected.value.status_code == 401
    assert sessions.row is None
    assert challenges.row is None


def test_mobile_mfa_challenge_is_consumed_if_user_role_changes(fake_auth_db, monkeypatch):
    user, _, challenges = fake_auth_db
    user['mfa_secret'] = 'encrypted-test-secret'
    payload = asyncio.run(auth.challenge_for(user, client_type='mobile'))
    user['roles'] = ['customer', 'admin']
    monkeypatch.setattr(auth, 'rate_limit', _noop)

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(auth.complete_mfa(
            auth.MFA(challenge=payload['challenge'], code='123456'),
            request(), auth.Response(), 'mobile',
        ))

    assert rejected.value.status_code == 401
    assert challenges.row['used'] is True

