"""Provider-neutral contract; adding a provider never changes wallet business commands."""
import os,asyncio
from abc import ABC,abstractmethod
from datetime import datetime,timezone
import stripe
from core import fail

class Gateway(ABC):
    id:str
    @abstractmethod
    def is_live(self): ...
    @abstractmethod
    async def checkout(self,order,success_url,cancel_url,tax_mode): ...
    @abstractmethod
    async def retrieve(self,session_id): ...
    @abstractmethod
    async def expire(self,session_id): ...
    @abstractmethod
    def verify_event(self,payload,signature): ...

class StripeGateway(Gateway):
    id='stripe'
    def key(self):
        key=os.environ.get('STRIPE_SECRET_KEY')
        if not key:fail(503,'PAYMENTS_NOT_CONFIGURED','Stripe has not been configured.')
        return key
    def is_live(self):
        key=self.key()
        if key.startswith(('sk_test_','rk_test_')):live=False
        elif key.startswith(('sk_live_','rk_live_')):live=True
        else:fail(503,'PAYMENT_MODE_MISMATCH','Unrecognized payment credential mode.')
        configured=os.environ.get('STRIPE_MODE')
        if configured not in ('test','live') or (configured=='live')!=live:
            fail(503,'PAYMENT_MODE_MISMATCH','Payment credentials and configured mode disagree. Checkout is blocked.')
        return live
    async def checkout(self,order,success_url,cancel_url,tax_mode):
        self.is_live()
        # Stripe SDK amounts use integer currency minor units. No client price is trusted.
        lines=[]
        for item in order['items']:
            discount=item.get('discount_minor',0)
            if discount:
                # Keep each immutable product line visible while charging its discounted total.
                net_minor=item['price_minor']*item['quantity']-discount
                title=item['title']+(f" · {item['quantity']} units" if item['quantity']>1 else '')
                lines.append({'price_data':{'currency':'eur','unit_amount':net_minor,'product_data':{'name':title,'tax_code':'txcd_99999999'},'tax_behavior':'exclusive'},'quantity':1})
            else:
                lines.append({'price_data':{'currency':'eur','unit_amount':item['price_minor'],'product_data':{'name':item['title'],'tax_code':'txcd_99999999'},'tax_behavior':'exclusive'},'quantity':item['quantity']})
        kwargs={'api_key':self.key(),'line_items':lines,'mode':'payment','payment_method_types':['card'],
            'success_url':success_url,'cancel_url':cancel_url,'client_reference_id':order['id'],
            'metadata':{'rteq_order_id':order['id'],'customer_id':order['customer_id']},'idempotency_key':'checkout:'+order['id'],
            'billing_address_collection':'required'}
        shipping_countries=order.get('shipping_address_countries') or []
        if shipping_countries:
            kwargs['shipping_address_collection']={'allowed_countries':shipping_countries}
        if tax_mode=='calc_only':kwargs['automatic_tax']={'enabled':True}
        elif tax_mode!='diy':fail(422,'TAX_MODE_UNSUPPORTED','The current physical-tool catalogue uses Stripe tax calculation.')
        s=await asyncio.to_thread(stripe.checkout.Session.create,**kwargs)
        return {'session_id':s.id,'checkout_url':s.url,'livemode':s.livemode}
    async def retrieve(self,session_id):
        s=await asyncio.to_thread(stripe.checkout.Session.retrieve,session_id,api_key=self.key())
        return s.to_dict_recursive()
    async def expire(self,session_id):
        self.is_live()
        s=await asyncio.to_thread(stripe.checkout.Session.expire,session_id,api_key=self.key())
        return s.to_dict_recursive()
    async def checkout_payment_request(self,request,success_url,cancel_url):
        """Create a one-use hosted session for an already issued invoice balance."""
        self.is_live()
        expiry=datetime.fromisoformat(request['expires_at'])
        if expiry.tzinfo is None or expiry.utcoffset() is None:
            fail(422,'INVALID_EXPIRY','Payment link expiry must include a timezone.')
        title=('Payment for invoice '+request['invoice_no'])[:120]
        kwargs={
            'api_key':self.key(),
            'mode':'payment',
            'payment_method_types':['card'],
            'line_items':[{'price_data':{'currency':request['currency'].lower(),'unit_amount':request['amount_minor'],
                'product_data':{'name':title}},'quantity':1}],
            'success_url':success_url,
            'cancel_url':cancel_url,
            'client_reference_id':request['id'],
            'metadata':{'rteq_payment_link_id':request['id'],'invoice_id':request['invoice_id'],'customer_id':request['customer_id']},
            'expires_at':int(expiry.astimezone(timezone.utc).timestamp()),
            'billing_address_collection':'required',
            'idempotency_key':'payment-link:'+request['id'],
        }
        session=await asyncio.to_thread(stripe.checkout.Session.create,**kwargs)
        return {'session_id':session.id,'checkout_url':session.url,'livemode':session.livemode,
            'expires_at':datetime.fromtimestamp(session.expires_at,tz=timezone.utc).isoformat()}
    def verify_event(self,payload,signature):
        secret=os.environ.get('STRIPE_WEBHOOK_SECRET')
        if not secret:fail(503,'WEBHOOK_NOT_CONFIGURED','Payment verification is unavailable.')
        try:return stripe.Webhook.construct_event(payload,signature,secret).to_dict_recursive()
        except (ValueError,stripe.SignatureVerificationError):fail(400,'INVALID_SIGNATURE','Invalid payment event signature.')
    async def tax_status(self):
        s=await asyncio.to_thread(stripe.tax.Settings.retrieve,api_key=self.key())
        return {'ready':s.status=='active','status':s.status}

GATEWAYS={'stripe':StripeGateway()}
def gateway(provider):
    if provider not in GATEWAYS:fail(409,'PROVIDER_UNAVAILABLE','This provider adapter has not been implemented and verified.')
    return GATEWAYS[provider]
