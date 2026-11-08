"""Invoice payment links use issued invoice totals and never expose provider secrets."""
import asyncio
import os
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_invoice_payment_link_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from payment_gateway import StripeGateway
import payments
from payments import InvoicePaymentLinkCreate,_invoice_payment_revision_filter,_payment_link_expiry,_payment_link_public,_verified_checkout_url,payment_link_session_matches


def test_link_expiry_requires_timezone_and_provider_supported_window():
    with pytest.raises(HTTPException):
        _payment_link_expiry(datetime.now())
    with pytest.raises(HTTPException):
        _payment_link_expiry(datetime.now(timezone.utc)+timedelta(minutes=10))
    with pytest.raises(HTTPException):
        _payment_link_expiry(datetime.now(timezone.utc)+timedelta(hours=25))
    result=_payment_link_expiry(datetime.now(timezone.utc)+timedelta(hours=1))
    assert result.endswith('+00:00')


def test_payment_link_amount_must_be_positive_minor_units():
    with pytest.raises(ValidationError):
        InvoicePaymentLinkCreate(amount_minor=0)
    assert InvoicePaymentLinkCreate().amount_minor is None


def test_invoice_payment_update_accepts_legacy_revision_one_without_revision_field():
    query,revision=_invoice_payment_revision_filter({'id':'invoice-1','status':'issued'})
    assert revision==1
    assert query['$or']==[{'revision':1},{'revision':{'$exists':False}}]


def test_payment_link_projection_omits_bearer_session_and_idempotency_data():
    result=_payment_link_public({
        'id':'link-1','invoice_id':'invoice-1','invoice_no':'INV-2026-000001','customer_id':'customer-1',
        'amount_minor':2500,'currency':'EUR','status':'open','provider_session_id':'cs_secret',
        'payment_intent':'pi_private','request_key':'hashed-key','request_hash':'private-hash',
        'active_invoice_id':'invoice-1','created_by':'staff-1',
    })
    assert result['id']=='link-1'
    assert not {'provider_session_id','payment_intent','request_key','request_hash','active_invoice_id'} & set(result)


def test_provider_session_must_match_exact_invoice_link_amount_and_identity():
    row={'id':'link-1','invoice_id':'invoice-1','customer_id':'customer-1','currency':'EUR',
        'amount_minor':2500,'provider_livemode':False}
    session={'id':'cs_test_1','client_reference_id':'link-1','metadata':{
        'rteq_payment_link_id':'link-1','invoice_id':'invoice-1','customer_id':'customer-1'},
        'currency':'eur','amount_subtotal':2500,'amount_total':2500,'livemode':False,'mode':'payment'}
    assert payment_link_session_matches(row,session)
    assert not payment_link_session_matches(row,{**session,'amount_total':2501})
    assert not payment_link_session_matches(row,{**session,'metadata':{**session['metadata'],'customer_id':'other'}})
    assert not payment_link_session_matches(row,{**session,'mode':'subscription'})


def test_checkout_url_requires_verified_stripe_host_without_credentials_or_unexpected_port():
    assert _verified_checkout_url('https://checkout.stripe.com/c/pay/session')
    for url in ('http://checkout.stripe.com/c/pay/session','https://checkout.stripe.com.evil.test/session',
                'https://user@checkout.stripe.com/session','https://checkout.stripe.com:444/session',
                'https://checkout.stripe.com:notaport/session'):
        assert _verified_checkout_url(url) is None


def test_payment_link_mutations_and_url_retrieval_require_mfa_before_database_access(monkeypatch):
    async def allow_permission(*_args):
        return None
    monkeypatch.setattr(payments,'require',allow_permission)
    user={'id':'staff-1','_session':{'mfa_verified':False}}

    async def check_guards():
        for operation in (
            payments.create_invoice_payment_link('invoice-1',InvoicePaymentLinkCreate(), 'request-123', user),
            payments.retry_invoice_payment_link('link-1',user),
            payments.invoice_payment_link_url('link-1',user),
            payments.cancel_invoice_payment_link('link-1',user),
        ):
            with pytest.raises(HTTPException) as error:
                await operation
            assert error.value.status_code==403
            assert error.value.detail['code']=='MFA_REQUIRED'
    asyncio.run(check_guards())


def test_stripe_invoice_link_charges_only_the_fixed_issued_invoice_amount():
    expiry=datetime.now(timezone.utc)+timedelta(hours=2)
    stripe_session=SimpleNamespace(id='cs_test_invoice',url='https://checkout.stripe.com/c/pay/link',livemode=False,expires_at=int(expiry.timestamp()))
    request={'id':'link-1','invoice_id':'invoice-1','invoice_no':'INV-2026-000001','customer_id':'customer-1',
        'amount_minor':12345,'currency':'EUR','expires_at':expiry.isoformat()}
    with patch.object(StripeGateway,'is_live',return_value=False),patch.object(StripeGateway,'key',return_value='sk_test_fixture'),\
            patch('payment_gateway.stripe.checkout.Session.create',return_value=stripe_session) as create:
        result=asyncio.run(StripeGateway().checkout_payment_request(request,'https://rteq.example/success','https://rteq.example/cancel'))
    kwargs=create.call_args.kwargs
    assert result['session_id']=='cs_test_invoice'
    assert kwargs['line_items'][0]['price_data']['unit_amount']==12345
    assert kwargs['line_items'][0]['price_data']['currency']=='eur'
    assert kwargs['metadata']=={'rteq_payment_link_id':'link-1','invoice_id':'invoice-1','customer_id':'customer-1'}
    assert kwargs['client_reference_id']=='link-1'
    assert kwargs['expires_at']==int(expiry.timestamp())
    assert 'automatic_tax' not in kwargs

def test_invoice_link_checkout_validation_accepts_only_correct_revolut_host():
    assert _verified_checkout_url('https://checkout.revolut.com/payment-link/1','revolut')
    assert _verified_checkout_url('https://sandbox-checkout.revolut.com/payment-link/1','revolut')
    assert not _verified_checkout_url('https://checkout.revolut.com.evil.test/steal','revolut')
    assert not _verified_checkout_url('https://checkout.stripe.com/this-is-not-revolut','revolut')

def test_revolut_invoice_normalization_reuses_existing_finance_matching_contract():
    row={'id':'rteq-link-1','customer_id':'cust-1','invoice_id':'invoice-1',
         'amount_minor':2000,'currency':'EUR','provider':'revolut','provider_livemode':False}
    session={'id':'d1d15c89-c375-4f1e-9b64-942f932b8761',
        'client_reference_id':'rteq-link-1','mode':'payment','metadata':{
        'rteq_payment_link_id':'rteq-link-1','customer_id':'cust-1','invoice_id':'invoice-1'},
        'currency':'eur','amount_subtotal':2000,'amount_total':2000,'livemode':False}
    assert payment_link_session_matches(row,session)
    assert not payment_link_session_matches(row,{**session,'amount_total':2001})
    assert not payment_link_session_matches(row,{**session,'metadata':{**session['metadata'],'invoice_id':'wrong'}})
