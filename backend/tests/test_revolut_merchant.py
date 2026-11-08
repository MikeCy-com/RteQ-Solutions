"""Offline contract tests: Revolut Merchant checkout is gated and verified server-side."""
import os,asyncio,hashlib,hmac,json,time
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_revolut_test')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import pytest
from fastapi import HTTPException
from payment_gateway import RevolutGateway,PaymentProviderError,gateway

ORDER_ID=str(uuid4())
PROVIDER_ID=str(uuid4())

def configured(monkeypatch,mode='sandbox'):
    monkeypatch.setenv('REVOLUT_MODE',mode)
    monkeypatch.setenv('REVOLUT_SECRET_KEY','sandbox-fixture-not-a-real-key')
    monkeypatch.setenv('REVOLUT_WEBHOOK_SECRET','wsk_fixture_not_a_real_secret')

def test_gateway_registration_and_credentials_fail_closed(monkeypatch):
    assert isinstance(gateway('revolut'),RevolutGateway)
    for name in ('REVOLUT_SECRET_KEY','REVOLUT_WEBHOOK_SECRET'):
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setenv('REVOLUT_MODE','sandbox')
    with pytest.raises(HTTPException):RevolutGateway().is_live()
    configured(monkeypatch,'sandbox')
    assert not RevolutGateway().is_live()
    configured(monkeypatch,'live')
    assert RevolutGateway().is_live()
    monkeypatch.setenv('REVOLUT_MODE','wrong')
    with pytest.raises(HTTPException):RevolutGateway().is_live()

def test_merchant_checkout_uses_server_amount_and_id_not_client_payment_status(monkeypatch):
    configured(monkeypatch)
    gateway=RevolutGateway()
    seen={}
    def request(method,path,body=None):
        seen.update(method=method,path=path,body=body)
        return {'id':PROVIDER_ID,'checkout_url':'https://checkout.revolut.com/payment-link/token'}
    monkeypatch.setattr(gateway,'_request',request)
    order={'id':ORDER_ID,'customer_id':'customer-1','currency':'eur',
           'subtotal_minor':2500,'checkout_subtotal_minor':2000,
           'items':[{'price_minor':2500,'quantity':1,'title':'Digital license'}]}
    result=asyncio.run(gateway.checkout(order,'https://rteqsolutions.com/payment/success?session_id={CHECKOUT_SESSION_ID}',
        'https://rteqsolutions.com/cart','diy'))
    assert result=={'session_id':PROVIDER_ID,'checkout_url':'https://checkout.revolut.com/payment-link/token','livemode':False}
    assert seen['method']=='POST' and seen['path']=='/orders'
    assert seen['body']['amount']==2000
    assert seen['body']['currency']=='EUR'
    assert seen['body']['capture_mode']=='automatic'
    assert seen['body']['metadata']=={'rteq_order_id':ORDER_ID,'customer_id':'customer-1'}
    assert 'session_id='+ORDER_ID in seen['body']['redirect_url']
    assert 'Authorization' not in str(seen)

def test_revolut_rejects_unverified_shipping_or_tax_or_url(monkeypatch):
    configured(monkeypatch)
    gateway=RevolutGateway()
    order={'id':ORDER_ID,'customer_id':'customer-1','currency':'eur','subtotal_minor':2000,
           'shipping_address_countries':['CY']}
    with pytest.raises(HTTPException):
        asyncio.run(gateway.checkout(order,'https://example.test/return','https://example.test/cart','diy'))
    order.pop('shipping_address_countries')
    with pytest.raises(HTTPException):
        asyncio.run(gateway.checkout(order,'https://example.test/return','https://example.test/cart','calc_only'))
    for url in ('http://checkout.revolut.com/path','https://checkout.revolut.com.evil.test/path',
                'https://username@checkout.revolut.com/path','https://checkout.revolut.com:444/path'):
        assert gateway.safe_checkout_url(url) is None
    monkeypatch.setattr(gateway,'_request',lambda *args,**kwargs:{
        'id':PROVIDER_ID,'checkout_url':'https://checkout.revolut.com.evil.test/checkout'})
    with pytest.raises(PaymentProviderError):
        asyncio.run(gateway.checkout(order,'https://example.test/return','https://example.test/cart','diy'))

def test_retrieve_maps_authoritative_completed_state_only(monkeypatch):
    configured(monkeypatch)
    gateway=RevolutGateway()
    row={'id':PROVIDER_ID,'state':'completed','amount':1234,'currency':'EUR',
         'metadata':{'rteq_order_id':ORDER_ID,'customer_id':'customer-1'}}
    monkeypatch.setattr(gateway,'_request',lambda *a,**k:row)
    session=asyncio.run(gateway.retrieve(PROVIDER_ID))
    assert session['payment_status']=='paid'
    assert session['client_reference_id']==ORDER_ID
    assert session['amount_total']==1234
    for state in ('pending','processing','authorised'):
        row['state']=state
        assert asyncio.run(gateway.retrieve(PROVIDER_ID))['payment_status']=='unpaid'
    row['state']='cancelled'
    assert asyncio.run(gateway.retrieve(PROVIDER_ID))['status']=='expired'

def test_webhook_signature_validates_raw_payload_timestamp_and_multi_secret_rotation(monkeypatch):
    configured(monkeypatch)
    gateway=RevolutGateway()
    body=json.dumps({'event':'ORDER_COMPLETED','order_id':PROVIDER_ID},separators=(',',':')).encode()
    timestamp=str(int(time.time()*1000))
    signature='v1='+hmac.new(b'wsk_fixture_not_a_real_secret',
        b'v1.'+timestamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
    result=gateway.verify_event(body,'v1='+('0'*64)+','+signature,timestamp)
    assert result['order_id']==PROVIDER_ID
    with pytest.raises(HTTPException):gateway.verify_event(body+b' ',signature,timestamp)
    with pytest.raises(HTTPException):gateway.verify_event(body,signature,str(int(timestamp)-301000))
    with pytest.raises(HTTPException):gateway.verify_event(body,signature.replace('v1=','v2='),timestamp)

def test_gateway_does_not_leak_keys_on_provider_http_error(monkeypatch):
    configured(monkeypatch)
    class Response:
        status_code=401
        content=b'credential invalid'
    monkeypatch.setattr('payment_gateway.requests.request',lambda *a,**k:Response())
    with pytest.raises(PaymentProviderError) as exc:
        RevolutGateway()._request('POST','/orders',{})
    assert 'sandbox-fixture' not in str(exc.value)
    assert 'credential invalid' not in str(exc.value)
