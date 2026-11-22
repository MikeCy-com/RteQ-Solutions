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

def test_revolut_checkout_accepts_physical_order_only_with_prevalidated_delivery(monkeypatch):
    configured(monkeypatch)
    instance=RevolutGateway()
    order={'id':ORDER_ID,'customer_id':'customer-1','currency':'eur','subtotal_minor':2000,
        'shipping_address_countries':['CY'],
        'shipping_address':{'name':'Customer','line1':'Street 1','city':'Nicosia',
                            'postal_code':'1000','country_code':'CY'}}
    monkeypatch.setattr(instance,'_request',lambda *args,**kwargs:{
        'id':PROVIDER_ID,'checkout_url':'https://checkout.revolut.com/payment-link/safe'})
    value=asyncio.run(instance.checkout(order,'https://example.test/payment?session_id={CHECKOUT_SESSION_ID}',
        'https://example.test/cart','diy'))
    assert value['session_id']==PROVIDER_ID
    order['shipping_address']['country_code']='US'
    with pytest.raises(HTTPException):
        asyncio.run(instance.checkout(order,'https://example.test/payment','https://example.test/cart','diy'))

def test_revolut_invoice_hosted_link_honours_issued_balance_and_provider_identity(monkeypatch):
    from datetime import datetime,timezone,timedelta
    configured(monkeypatch)
    instance=RevolutGateway()
    capture={}
    def request(method,path,payload=None):
        capture.update(method=method,path=path,payload=payload)
        return {'id':PROVIDER_ID,'checkout_url':'https://checkout.revolut.com/payment-link/invoice'}
    monkeypatch.setattr(instance,'_request',request)
    issued={'id':'invoice-link-1','invoice_id':'invoice-1','invoice_no':'INV-77',
            'customer_id':'customer-1','amount_minor':12345,'currency':'EUR',
            'expires_at':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()}
    result=asyncio.run(instance.checkout_payment_request(issued,
        'https://rteqsolutions.com/payment/success?session_id={CHECKOUT_SESSION_ID}',
        'https://rteqsolutions.com/invoices'))
    assert result['session_id']==PROVIDER_ID
    assert capture['payload']['amount']==12345
    assert capture['payload']['metadata']=={
        'rteq_payment_link_id':'invoice-link-1','invoice_id':'invoice-1','customer_id':'customer-1'}
    assert capture['payload']['redirect_url'].endswith('session_id=invoice-link-1')
    assert capture['payload']['expire_pending_after'].startswith('PT')

def test_refund_order_is_idempotent_and_does_not_immediately_mark_money_returned(monkeypatch):
    configured(monkeypatch)
    instance=RevolutGateway()
    seen=[]
    def request(method,path,payload=None,idempotency_key=None):
        seen.append((method,path,payload,idempotency_key))
        if method=='GET':return {'id':PROVIDER_ID,'type':'payment','state':'completed','amount':1200,'currency':'EUR'}
        return {'id':str(uuid4()),'type':'refund','related_order_id':PROVIDER_ID}
    monkeypatch.setattr(instance,'_request',request)
    result=asyncio.run(instance.refund_order(PROVIDER_ID,500,'EUR','refund-1'))
    assert result['status']=='processing'
    assert seen[1][0:2]==('POST','/orders/'+PROVIDER_ID+'/refund')
    assert seen[1][2]['amount']==500
    assert seen[1][3]=='rteq-refund:refund-1'
