"""Secure delivery configuration contract tests. Never invoke real provider networks."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_delivery_contract')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from delivery_settings import redact,validate_host,SMTPUpdate,TwilioUpdate,DEFAULTS
from email_delivery import smtp_settings

def test_provider_read_models_never_expose_secrets():
    smtp={**DEFAULTS['smtp'],'id':'smtp','revision':3,'validated':True,
          'password_ciphertext':'opaque-secret','password':'plaintext-if-ever-loaded'}
    public=redact(smtp,'smtp')
    assert public['password_configured'] is True
    assert 'password_ciphertext' not in public
    assert 'password' not in public
    twilio={**DEFAULTS['twilio'],'id':'twilio','revision':2,'validated':True,'token_ciphertext':'secret'}
    public=redact(twilio,'twilio')
    assert public['token_configured']
    assert 'token_ciphertext' not in public

def test_smtp_hostname_rejects_local_and_nonpublic_destinations():
    validate_host('smtp.example.com')
    for host in ('localhost','127.0.0.1','smtp.internal','mail.local','http://smtp.example.com','smtp.example.com:587'):
        with pytest.raises(HTTPException):
            validate_host(host)

def test_provider_input_requires_proof_and_valid_sids():
    with pytest.raises(Exception):
        SMTPUpdate(revision=1,host='smtp.example.com',port=587,security='starttls',sender='noreply@example.com')
    with pytest.raises(Exception):
        TwilioUpdate(revision=1,account_sid='fake',sender_number='+35799123456',current_password='password')
    valid=TwilioUpdate(revision=1,account_sid='AC'+'a'*32,sender_number='+35799123456',current_password='password')
    assert valid.account_sid.startswith('AC')

def test_legacy_environment_smtp_compatibility():
    settings=smtp_settings({'SMTP_HOST':'smtp.example.com','SMTP_FROM':'notify@example.com','PUBLIC_APP_URL':'https://example.com'})
    assert settings.host=='smtp.example.com'
    assert settings.sender=='notify@example.com'


def test_central_smtp_profile_is_authoritative(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import delivery_settings as delivery

    legacy=smtp_settings({'SMTP_HOST':'smtp.example.com','SMTP_FROM':'notify@example.com'})
    monkeypatch.setattr(delivery,'smtp_settings',lambda:legacy)
    find=AsyncMock(return_value={'id':'smtp','host':'smtp.hostinger.com','sender':'mail@example.com','validated':False})
    monkeypatch.setattr(delivery,'db',SimpleNamespace(delivery_provider_settings=SimpleNamespace(find_one=find)))
    assert asyncio.run(delivery.managed_smtp_settings()) is None
    find.return_value={'id':'smtp','host':'','sender':'','validated':False}
    assert asyncio.run(delivery.managed_smtp_settings()) == legacy
    find.return_value={'id':'smtp','host':'smtp.hostinger.com','sender':'mail@example.com',
        'port':465,'security':'ssl','username':'mail@example.com','validated':True,
        'password_ciphertext':delivery.crypto.encrypt(b'test-only').decode()}
    monkeypatch.setattr(delivery,'public_dns',lambda host:True)
    result=asyncio.run(delivery.managed_smtp_settings())
    assert result.host=='smtp.hostinger.com' and result.port==465 and result.password=='test-only'


def test_invoice_attachments_use_common_email_transport(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import email_delivery
    send=AsyncMock()
    monkeypatch.setattr(email_delivery,'send_account_email',send)
    asyncio.run(email_delivery.send_invoice_email('buyer@example.test','Invoice','Plain','HTML',b'pdf','INV.pdf'))
    send.assert_awaited_once_with('buyer@example.test','Invoice','Plain','HTML',attachment=(b'pdf','INV.pdf'))
