"""Regression coverage for managed SMTP on customer signup and account recovery."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
import auth

def test_queue_email_verification_accepts_managed_smtp(monkeypatch):
    user={'id':'u1','email':'test@example.com','email_verified':False}
    monkeypatch.setattr(auth,'_managed_mail_ready',AsyncMock(return_value=True))
    monkeypatch.setattr(auth,'queue_account_email',AsyncMock())
    update=AsyncMock(return_value=SimpleNamespace(modified_count=1))
    monkeypatch.setattr(auth,'db',SimpleNamespace(users=SimpleNamespace(update_one=update)))
    assert asyncio.run(auth.queue_verification_email(user)) is True
    assert auth.queue_account_email.await_count==1
    assert auth.queue_account_email.await_args.args[1]=='verify'
    assert update.await_count==1

def test_queue_email_verification_skips_when_managed_relay_is_off(monkeypatch):
    monkeypatch.setattr(auth,'_managed_mail_ready',AsyncMock(return_value=False))
    send=AsyncMock()
    monkeypatch.setattr(auth,'queue_account_email',send)
    assert asyncio.run(auth.queue_verification_email({'id':'u1','email':'test@example.com'})) is False
    send.assert_not_awaited()

def test_password_reset_uses_managed_relay_but_keeps_generic_response(monkeypatch):
    monkeypatch.setattr(auth,'_managed_mail_ready',AsyncMock(return_value=True))
    monkeypatch.setattr(auth,'rate_limit',AsyncMock())
    queued=AsyncMock()
    monkeypatch.setattr(auth,'queue_account_email',queued)
    user={'id':'u1','email':'user@example.com','name':'User','language':'en'}
    dbusers=SimpleNamespace(find_one=AsyncMock(return_value=user),
        update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)))
    monkeypatch.setattr(auth,'db',SimpleNamespace(users=dbusers))
    response=asyncio.run(auth.password_reset_request(
        SimpleNamespace(email='USER@example.com'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert response=={'ok':True,'delivery_available':True}
    queued.assert_awaited_once()
    assert queued.await_args.args[1]=='reset'

def test_password_reset_unknown_address_does_not_enqueue(monkeypatch):
    monkeypatch.setattr(auth,'_managed_mail_ready',AsyncMock(return_value=True))
    monkeypatch.setattr(auth,'rate_limit',AsyncMock())
    queued=AsyncMock()
    monkeypatch.setattr(auth,'queue_account_email',queued)
    monkeypatch.setattr(auth,'db',SimpleNamespace(users=SimpleNamespace(find_one=AsyncMock(return_value=None))))
    response=asyncio.run(auth.password_reset_request(
        SimpleNamespace(email='unknown@example.com'),
        SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))))
    assert response=={'ok':True,'delivery_available':True}
    queued.assert_not_awaited()
