"""Merchant push-payment contract tests: read-only pairing and independently confirmed capture."""
import os,asyncio
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_pos_revolut_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import pos
from payment_gateway import RevolutGateway,PaymentProviderError

LOCATION=str(uuid4());DEVICE=str(uuid4());ORDER=str(uuid4());INTENT=str(uuid4());PAYMENT=str(uuid4())

def configured(monkeypatch):
    monkeypatch.setenv('REVOLUT_MODE','sandbox')
    monkeypatch.setenv('REVOLUT_SECRET_KEY','test-merchant-key')
    monkeypatch.setenv('REVOLUT_WEBHOOK_SECRET','test-signing-secret')

def test_terminal_discovery_is_get_only_and_location_scoped(monkeypatch):
    configured(monkeypatch)
    g=RevolutGateway();calls=[]
    def request(method,path,*args,**kwargs):
        calls.append((method,path))
        return {'terminals':[{'id':DEVICE,'name':'RTEQ Counter Terminal','online':True,'type':'newland_n950','battery_level':88}]}
    monkeypatch.setattr(g,'_request',request)
    rows=asyncio.run(g.list_pos_terminals(LOCATION))
    assert rows[0]['id']==DEVICE and rows[0]['online']
    assert calls==[('GET','/terminals?operation_mode=pos&location_id='+LOCATION)]
    with pytest.raises(HTTPException):
        asyncio.run(g.list_pos_terminals('../evil'))

def test_terminal_intent_complete_is_not_proof_of_payment(monkeypatch):
    configured(monkeypatch)
    g=RevolutGateway()
    def request(method,path,*args,**kwargs):
        if path.startswith('/payment-intents/'):
            return {'id':INTENT,'state':'completed','order_id':ORDER,'payment_id':PAYMENT}
        return {'id':PAYMENT,'state':'declined','amount':3500,'currency':'EUR'}
    monkeypatch.setattr(g,'_request',request)
    intent=asyncio.run(g.pos_intent_status(INTENT))
    assert intent['state']=='completed' and intent['payment_id']==PAYMENT
    payment=asyncio.run(g.pos_payment_status(PAYMENT,3500,'EUR'))
    assert payment['verified'] is False and payment['state']=='declined'

def test_card_capture_requires_matching_authoritative_amount_and_currency(monkeypatch):
    configured(monkeypatch)
    g=RevolutGateway()
    monkeypatch.setattr(g,'_request',lambda *args,**kw:{
       'id':PAYMENT,'state':'captured','amount':5500,'currency':'EUR',
       'payment_method':{'card_brand':'Visa','last_four':'4242','number':'DO_NOT_EXPOSE'}})
    result=asyncio.run(g.pos_payment_status(PAYMENT,5500,'EUR'))
    assert result['verified'] is True
    assert result['last_four']=='4242' and result['card_brand']=='Visa'
    assert 'number' not in result and 'number' not in str(result)
    with pytest.raises(PaymentProviderError):
        asyncio.run(g.pos_payment_status(PAYMENT,5501,'EUR'))

def test_creating_pos_order_requires_locked_tax_approved_sale(monkeypatch):
    configured(monkeypatch)
    g=RevolutGateway()
    monkeypatch.setattr(g,'_request',lambda *args,**kwargs:pytest.fail('External charge/order attempted before approval'))
    sale={'id':'sale-1','status':'draft','tax_status':'pending_review',
          'amount_total_minor':1000,'currency':'EUR'}
    with pytest.raises(HTTPException):
        asyncio.run(g.create_pos_merchant_order(sale,LOCATION))
    sale.update(status='pending_provider_payment',tax_status='approved',amount_total_minor=None)
    with pytest.raises(HTTPException):
        asyncio.run(g.create_pos_merchant_order(sale,LOCATION))

def test_pos_binding_is_mfa_protected_before_merchant_lookup(monkeypatch):
    async def auth(*args):pass
    monkeypatch.setattr(pos,'authorize',auth)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(pos.discover_revolut_terminals(LOCATION,{'id':'staff-1','_session':{'mfa_verified':False}}))
    assert exc.value.status_code==403

def test_binding_models_require_revision_and_valid_device_ids():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        pos.RevolutTerminalBinding(location_id=LOCATION,provider_terminal_id=DEVICE,reason='Pair')
    ok=pos.RevolutTerminalBinding(location_id=LOCATION,provider_terminal_id=DEVICE,reason='Pair',revision=1)
    assert ok.provider_terminal_id==DEVICE
    with pytest.raises(ValidationError):
        pos.RevolutTerminalBinding(location_id='../bad',provider_terminal_id=DEVICE,reason='Pair',revision=1)


def test_stripe_pos_refund_uses_exact_payment_intent_and_stable_provider_key(monkeypatch):
    from payment_gateway import StripeGateway
    import stripe
    monkeypatch.setenv('STRIPE_MODE','test')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_fixture')
    calls=[]
    intent={'id':'pi_fixture','livemode':False,'status':'succeeded','currency':'eur','amount_received':1200}
    monkeypatch.setattr(stripe.PaymentIntent,'retrieve',lambda *args,**kwargs:SimpleNamespace(to_dict_recursive=lambda:intent))
    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(id='re_fixture')
    monkeypatch.setattr(stripe.Refund,'create',create)
    provider=StripeGateway()
    result=asyncio.run(provider.refund_pos_payment('pi_fixture',500,'EUR','return-fixture'))
    assert result=={'provider_refund_id':'re_fixture','status':'processing'}
    assert calls[0]['payment_intent']=='pi_fixture'
    assert calls[0]['amount']==500 and calls[0]['metadata']['rteq_refund_id']=='return-fixture'
    assert calls[0]['idempotency_key']=='rteq-pos-refund:return-fixture'
    with pytest.raises(HTTPException):
        asyncio.run(provider.refund_pos_payment('pi_fixture',1300,'EUR','bad'))
    intent['livemode']=True
    with pytest.raises(HTTPException):
        asyncio.run(provider.refund_pos_payment('pi_fixture',500,'EUR','bad-mode'))
    assert len(calls)==1
