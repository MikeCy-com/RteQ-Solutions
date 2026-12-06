import re
"""Provider-neutral contract; adding a provider never changes wallet business commands."""
import os,asyncio,hashlib,hmac,json,uuid,time
from urllib.parse import urlsplit
import requests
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
        shipping=order.get('shipping_quote') or {}
        shipping_minor=order.get('shipping_minor',0)
        if type(shipping_minor) is not int or shipping_minor<0 or (shipping_minor and shipping.get('shipping_minor')!=shipping_minor):
            fail(409,'SHIPPING_QUOTE_INVALID','The delivery charge requires review.')
        if shipping_minor:
            product={'name':'Delivery — '+str(shipping.get('name_en') or shipping.get('code') or 'Shipping')[:150]}
            if tax_mode=='calc_only':
                code=shipping.get('stripe_tax_code')
                if not isinstance(code,str) or not re.fullmatch(r'txcd_[0-9]{8}',code):
                    fail(503,'SHIPPING_TAX_GATED','Configure an approved shipping tax classification.')
                product['tax_code']=code
            lines.append({'price_data':{'currency':order['currency'].lower(),'unit_amount':shipping_minor,
                'product_data':product,'tax_behavior':'exclusive'},'quantity':1})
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
    async def refund_order(self,session_id,amount_minor,currency,request_id):
        live=self.is_live()
        session=await self.retrieve(session_id)
        intent=session.get('payment_intent')
        if (session.get('id')!=session_id or session.get('livemode') is not live
                or session.get('payment_status')!='paid' or session.get('currency')!=currency.lower()
                or not isinstance(intent,str) or not re.fullmatch(r'pi_[A-Za-z0-9_]{1,197}',intent)
                or type(amount_minor) is not int or not 0<amount_minor<=session.get('amount_total',0)):
            fail(409,'REFUND_ORDER_MISMATCH','The original payment is not eligible for refund.')
        refund=await asyncio.to_thread(stripe.Refund.create,payment_intent=intent,amount=amount_minor,
            metadata={'rteq_refund_id':request_id},idempotency_key='rteq-refund:'+request_id,api_key=self.key())
        if not isinstance(refund.id,str) or not re.fullmatch(r're_[A-Za-z0-9_]{1,197}',refund.id):
            raise PaymentProviderError('Invalid Stripe refund reference')
        return {'provider_refund_id':refund.id,'status':'processing'}

    async def pos_location(self,location_id):
        self.is_live()
        if not isinstance(location_id,str) or not re.fullmatch(r'tml_[A-Za-z0-9_]{1,197}',location_id):
            fail(422,'POS_LOCATION_INVALID','Invalid Stripe Terminal location.')
        location=await asyncio.to_thread(stripe.terminal.Location.retrieve,location_id,api_key=self.key())
        raw=location.to_dict_recursive()
        if raw.get('id')!=location_id or (raw.get('address') or {}).get('country')!='CY':
            fail(409,'POS_LOCATION_INVALID','Use a verified Cyprus Stripe Terminal location.')
        return {'id':location_id,'name':str(raw.get('display_name') or '')[:100]}

    async def create_pos_payment_intent(self,sale):
        live=self.is_live()
        if sale.get('status')!='pending_provider_payment' or sale.get('tax_status')!='approved' or sale.get('provider')!='stripe' or sale.get('currency')!='EUR':
            fail(409,'POS_AMOUNT_INVALID','A locked approved Stripe POS sale is required.')
        amount=sale.get('amount_total_minor')
        if type(amount) is not int or not 0<amount<=10000000000:
            fail(409,'POS_AMOUNT_INVALID','Invalid approved sale amount.')
        intent=await asyncio.to_thread(stripe.PaymentIntent.create,amount=amount,currency='eur',
            payment_method_types=['card_present'],capture_method='automatic',
            metadata={'rteq_pos_sale_id':sale['id'],'rteq_pos_location_id':sale['provider_location_id']},
            idempotency_key='rteq-pos-intent:'+sale['id'],api_key=self.key())
        raw=intent.to_dict_recursive()
        if raw.get('livemode') is not live or raw.get('amount')!=amount or raw.get('currency')!='eur':
            raise PaymentProviderError('Stripe POS intent does not match the sale')
        return raw

    async def pos_connection_token(self,location_id):
        await self.pos_location(location_id)
        token=await asyncio.to_thread(stripe.terminal.ConnectionToken.create,location=location_id,api_key=self.key())
        secret=getattr(token,'secret',None)
        if not isinstance(secret,str) or not secret:raise PaymentProviderError('Invalid Stripe Terminal token')
        return secret

    async def cancel_pos_payment_intent(self,intent_id,request_id):
        await self.retrieve_pos_payment_intent(intent_id)
        intent=await asyncio.to_thread(stripe.PaymentIntent.cancel,intent_id,
            idempotency_key='rteq-pos-cancel:'+request_id,api_key=self.key())
        return intent.to_dict_recursive()

    async def retrieve_pos_payment_intent(self,intent_id):
        live=self.is_live()
        if not isinstance(intent_id,str) or not re.fullmatch(r'pi_[A-Za-z0-9_]{1,197}',intent_id):
            fail(422,'REFUND_REFERENCE_INVALID','Invalid Stripe POS payment reference.')
        intent=await asyncio.to_thread(stripe.PaymentIntent.retrieve,intent_id,api_key=self.key())
        raw=intent.to_dict_recursive()
        if raw.get('id')!=intent_id or raw.get('livemode') is not live:
            fail(409,'REFUND_ORDER_MISMATCH','Stripe POS payment identity or mode differs.')
        return raw

    async def refund_pos_payment(self,intent_id,amount_minor,currency,request_id):
        intent=await self.retrieve_pos_payment_intent(intent_id)
        if (intent.get('status')!='succeeded' or intent.get('currency')!=currency.lower()
                or type(intent.get('amount_received')) is not int or type(amount_minor) is not int
                or not 0<amount_minor<=intent['amount_received']):
            fail(409,'REFUND_ORDER_MISMATCH','The original Stripe POS payment is not eligible for refund.')
        refund=await asyncio.to_thread(stripe.Refund.create,payment_intent=intent_id,amount=amount_minor,
            metadata={'rteq_refund_id':request_id},idempotency_key='rteq-pos-refund:'+request_id,api_key=self.key())
        if not isinstance(refund.id,str) or not re.fullmatch(r're_[A-Za-z0-9_]{1,197}',refund.id):
            raise PaymentProviderError('Invalid Stripe POS refund reference')
        return {'provider_refund_id':refund.id,'status':'processing'}

    async def retrieve_refund(self,refund_id):
        self.is_live()
        if not isinstance(refund_id,str) or not re.fullmatch(r're_[A-Za-z0-9_]{1,197}',refund_id):
            fail(422,'REFUND_REFERENCE_INVALID','Invalid refund reference.')
        refund=await asyncio.to_thread(stripe.Refund.retrieve,refund_id,api_key=self.key())
        result=refund.to_dict_recursive()
        if result.get('id')!=refund_id:
            fail(409,'REFUND_ORDER_MISMATCH','Provider refund identity mismatch.')
        return result

    async def retrieve_payment_charge(self,intent_id):
        self.is_live()
        if not isinstance(intent_id,str) or not re.fullmatch(r'pi_[A-Za-z0-9_]{1,197}',intent_id):
            fail(422,'REFUND_REFERENCE_INVALID','Invalid payment reference.')
        intent=await asyncio.to_thread(stripe.PaymentIntent.retrieve,intent_id,api_key=self.key())
        raw=intent.to_dict_recursive()
        if raw.get('id')!=intent_id or raw.get('status')!='succeeded':
            fail(409,'REFUND_ORDER_MISMATCH','Original payment is not confirmed.')
        return await self.retrieve_refunded_charge(raw.get('latest_charge'))

    async def retrieve_payout(self,payout_id):
        if self.is_live() is not True:fail(409,'SETTLEMENT_MODE_MISMATCH','Live provider evidence required.')
        if not isinstance(payout_id,str) or not re.fullmatch(r'po_[A-Za-z0-9_]{1,197}',payout_id):
            fail(422,'PAYOUT_REFERENCE_INVALID','Invalid Stripe payout reference.')
        raw=(await asyncio.to_thread(stripe.Payout.retrieve,payout_id,api_key=self.key())).to_dict_recursive()
        if raw.get('id')!=payout_id or raw.get('livemode') is not True:
            fail(409,'PAYOUT_IDENTITY_MISMATCH','Payout identity or mode differs.')
        return {'id':payout_id,'status':raw.get('status'),'amount_minor':raw.get('amount'),
            'currency':str(raw.get('currency','')).upper(),'automatic':raw.get('automatic'),
            'arrival_date':raw.get('arrival_date'),'created':raw.get('created'),'destination_id':raw.get('destination')}

    async def payout_balance_entries(self,payout_id):
        payout=await self.retrieve_payout(payout_id)
        if payout.get('status')!='paid' or payout.get('automatic') is not True:
            fail(409,'PAYOUT_REVIEW_REQUIRED','Only paid automatic payouts have supported transaction attribution.')
        rows=[];cursor=None
        for _ in range(10):
            params={'payout':payout_id,'limit':100,'api_key':self.key()}
            if cursor:params['starting_after']=cursor
            page=(await asyncio.to_thread(stripe.BalanceTransaction.list,**params)).to_dict_recursive()
            if not isinstance(page.get('data'),list):fail(409,'PAYOUT_REVIEW_REQUIRED','Invalid balance transaction page.')
            for row in page['data']:
                rows.append({k:row.get(k) for k in ('id','source','type','currency','amount','fee','net','status')})
            if page.get('has_more') is False:return payout,rows
            if not page['data'] or not page.get('has_more'):break
            cursor=page['data'][-1].get('id')
            if not cursor:break
        fail(409,'PAYOUT_REVIEW_REQUIRED','Complete payout transaction history required.')

    async def settlement_transactions(self,intent_id):
        """Read charge and succeeded-refund ledger entries, not estimated fees."""
        if self.is_live() is not True:
            fail(409,'SETTLEMENT_MODE_MISMATCH','Live provider evidence required.')
        charge=await self.retrieve_payment_charge(intent_id)
        if charge.get('refunds_pending') is not False:
            fail(409,'SETTLEMENT_PENDING','Resolve pending refunds before reconciliation.')
        page=(await asyncio.to_thread(stripe.Refund.list,charge=charge['id'],limit=100,api_key=self.key())).to_dict_recursive()
        if page.get('has_more') or not isinstance(page.get('data'),list):
            fail(409,'SETTLEMENT_REVIEW','Complete refund history required.')
        refs=[(charge['id'],charge.get('balance_transaction'),'payment',charge['amount'])]
        seen=set()
        for row in page['data']:
            ref=row.get('id')
            if not isinstance(ref,str) or not ref.startswith('re_') or ref in seen or row.get('charge')!=charge['id'] or row.get('payment_intent')!=intent_id:
                fail(409,'SETTLEMENT_REVIEW','Refund identity mismatch.')
            seen.add(ref)
            if row.get('status')=='succeeded':
                refs.append((ref,row.get('balance_transaction'),'refund',-row['amount']))
            elif row.get('status') not in ('failed','canceled'):
                fail(409,'SETTLEMENT_PENDING','Resolve pending refunds.')
        entries=[]
        for source,balance,kind,amount in refs:
            if not isinstance(balance,str) or not re.fullmatch(r'txn_[A-Za-z0-9_]{1,197}',balance):
                fail(409,'SETTLEMENT_PENDING','Provider balance transaction is not available.')
            raw=(await asyncio.to_thread(stripe.BalanceTransaction.retrieve,balance,api_key=self.key())).to_dict_recursive()
            if raw.get('id')!=balance or raw.get('source')!=source:
                fail(409,'SETTLEMENT_REVIEW','Balance transaction source mismatch.')
            entries.append({'id':balance,'source_id':source,'kind':kind,'currency':raw.get('currency'),
                'gross_minor':raw.get('amount'),'fee_minor':raw.get('fee'),'net_minor':raw.get('net'),
                'status':raw.get('status'),'expected_gross_minor':amount,'available_on':raw.get('available_on')})
        return charge,entries

    async def retrieve_refunded_charge(self,charge_id):
        """Retrieve the current cumulative refund evidence, never trust webhook totals alone."""
        self.is_live()
        if not isinstance(charge_id,str) or not re.fullmatch(r'ch_[A-Za-z0-9_]{1,197}',charge_id):
            fail(422,'REFUND_REFERENCE_INVALID','Invalid charge reference.')
        charge=await asyncio.to_thread(stripe.Charge.retrieve,charge_id,api_key=self.key())
        result=charge.to_dict_recursive()
        if result.get('id')!=charge_id:
            fail(409,'REFUND_ORDER_MISMATCH','Provider charge reference mismatch.')
        refunds=await asyncio.to_thread(stripe.Refund.list,charge=charge_id,limit=100,api_key=self.key())
        page=refunds.to_dict_recursive()
        if page.get('has_more') or not isinstance(page.get('data'),list):
            fail(409,'REFUND_REVIEW_REQUIRED','Refund history requires manual verification.')
        seen=set()
        succeeded=0
        pending=False
        for refund in page['data']:
            ref=refund.get('id')
            if not isinstance(ref,str) or not ref.startswith('re_') or ref in seen or refund.get('charge')!=charge_id or refund.get('currency')!=result.get('currency'):
                fail(409,'REFUND_ORDER_MISMATCH','Provider refund history does not match the charge.')
            seen.add(ref)
            if refund.get('status') not in ('succeeded','failed','canceled'):
                pending=True
            if refund.get('status')=='succeeded':
                amount=refund.get('amount')
                if type(amount) is not int or amount<=0:
                    fail(409,'REFUND_AMOUNT_UNVERIFIED','Provider refund history contains invalid amounts.')
                succeeded+=amount
        if type(result.get('amount_refunded')) is not int or succeeded>result['amount_refunded']:
            fail(409,'REFUND_AMOUNT_UNVERIFIED','Provider refund history does not reconcile.')
        result['amount_refunded']=succeeded
        result['refunds_pending']=pending
        return result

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


class PaymentProviderError(Exception):
    """Provider transport failure; secrets and raw provider errors stay server-side."""

class RevolutGateway(Gateway):
    id='revolut'
    API_VERSION='2026-08-17'
    BASE={'sandbox':'https://sandbox-merchant.revolut.com','live':'https://merchant.revolut.com'}
    HOSTS={'checkout.revolut.com','sandbox-checkout.revolut.com'}

    def key(self):
        value=os.environ.get('REVOLUT_SECRET_KEY','').strip()
        if not value:fail(503,'PAYMENTS_NOT_CONFIGURED','Revolut Merchant API credentials are missing.')
        return value

    def is_live(self):
        mode=os.environ.get('REVOLUT_MODE','').strip()
        if mode not in self.BASE:fail(503,'PAYMENT_MODE_MISMATCH','Set REVOLUT_MODE to sandbox or live.')
        self.key()
        if not os.environ.get('REVOLUT_WEBHOOK_SECRET','').strip():
            fail(503,'WEBHOOK_NOT_CONFIGURED','Revolut webhook signing must be configured before payment collection.')
        return mode=='live'

    def _url(self,path):
        mode=os.environ.get('REVOLUT_MODE')
        if mode not in self.BASE:fail(503,'PAYMENT_MODE_MISMATCH','Revolut mode is not configured.')
        return self.BASE[mode]+'/api'+path

    @staticmethod
    def safe_checkout_url(value):
        try:
            u=urlsplit(value or '')
            return value if u.scheme=='https' and u.hostname in RevolutGateway.HOSTS and not u.username and not u.password and u.port in (None,443) else None
        except (ValueError,TypeError):
            return None

    def _request(self,method,path,payload=None,idempotency_key=None):
        # Fixed API hosts and validated order IDs prevent SSRF. Never log API credentials.
        headers={'Authorization':'Bearer '+self.key(),'Content-Type':'application/json',
                 'Revolut-Api-Version':self.API_VERSION}
        if idempotency_key:
            if not isinstance(idempotency_key,str) or len(idempotency_key)>120:
                fail(422,'INVALID_IDEMPOTENCY_KEY','Invalid provider request identifier.')
            headers['Idempotency-Key']=idempotency_key
        try:
            r=requests.request(method,self._url(path),headers=headers,json=payload,timeout=(5,15),allow_redirects=False)
            if r.status_code<200 or r.status_code>=300 or len(r.content)>1000000:
                raise PaymentProviderError('Revolut Merchant API unavailable')
            return r.json()
        except (requests.RequestException,ValueError):
            raise PaymentProviderError('Revolut Merchant API unavailable') from None

    async def checkout(self,order,success_url,cancel_url,tax_mode):
        live=self.is_live()
        if tax_mode!='diy':
            fail(409,'TAX_MODE_UNSUPPORTED','Revolut requires verified externally calculated VAT.')
        if order.get('shipping_address_countries'):
            if live and os.environ.get('REVOLUT_PARITY_LIVE_APPROVED')!='1':
                fail(503,'REVOLUT_PARITY_NOT_APPROVED','Revolut physical checkout awaits live merchant and shipping acceptance.')
            address=order.get('shipping_address') or {}
            required=('name','line1','city','postal_code','country_code')
            if not isinstance(address,dict) or any(not address.get(k) for k in required) or address.get('country_code') not in order['shipping_address_countries']:
                fail(409,'SHIPPING_ADDRESS_REQUIRED','Revolut physical checkout requires a prevalidated RTEQ delivery address.')
        amount=order.get('checkout_subtotal_minor',order['subtotal_minor'])
        if type(amount) is not int or amount<=0:
            fail(409,'AMOUNT_INVALID','Approved checkout amount is invalid.')
        currency=order['currency'].upper()
        approved={x.strip().upper() for x in os.environ.get('REVOLUT_ALLOWED_CURRENCIES','EUR').split(',') if x.strip()}
        if currency not in approved:
            fail(409,'CURRENCY_UNSUPPORTED','The merchant has not approved this currency for Revolut checkout.')
        redirect=success_url.replace('{CHECKOUT_SESSION_ID}',order['id'])
        payload={'amount':amount,'currency':currency,'capture_mode':'automatic',
                 'description':('RTEQ order '+order['id'])[:100],
                 'redirect_url':redirect,
                 'merchant_order_data':{'reference':order['id']},
                 'metadata':{'rteq_order_id':order['id'],'customer_id':order['customer_id']}}
        raw=await asyncio.to_thread(self._request,'POST','/orders',payload)
        url=self.safe_checkout_url(raw.get('checkout_url'))
        try:uuid.UUID(str(raw['id']))
        except (ValueError,KeyError,TypeError):
            raise PaymentProviderError('Revolut returned invalid order ID')
        if not url:raise PaymentProviderError('Revolut returned invalid hosted URL')
        return {'session_id':raw['id'],'checkout_url':url,'livemode':live}

    async def checkout_payment_request(self,request,success_url,cancel_url):
        """Collect the fixed balance on a legally issued invoice; never recalculate it."""
        live=self.is_live()
        if live and os.environ.get('REVOLUT_PARITY_LIVE_APPROVED')!='1':
            fail(503,'REVOLUT_PARITY_NOT_APPROVED','Revolut live invoice collection awaits merchant acceptance.')
        expiry=datetime.fromisoformat(request['expires_at'])
        if expiry.tzinfo is None or expiry.utcoffset() is None:
            fail(422,'INVALID_EXPIRY','Invoice payment link expiry needs a timezone.')
        minutes=int((expiry.astimezone(timezone.utc)-datetime.now(timezone.utc)).total_seconds()//60)
        if not 20<=minutes<=1440:
            fail(409,'PAYMENT_LINK_EXPIRED','Invoice payment link expiry is out of range.')
        amount=request['amount_minor']
        currency=request['currency'].upper()
        approved={x.strip().upper() for x in os.environ.get('REVOLUT_ALLOWED_CURRENCIES','EUR').split(',') if x.strip()}
        if type(amount) is not int or amount<=0 or currency not in approved:
            fail(422,'AMOUNT_UNSUPPORTED','Invoice amount or currency is not approved for Revolut.')
        payload={'amount':amount,'currency':currency,'capture_mode':'automatic',
                 'description':('Invoice '+request['invoice_no'])[:100],
                 'expire_pending_after':'PT'+str(minutes)+'M',
                 'redirect_url':success_url.replace('{CHECKOUT_SESSION_ID}',request['id']),
                 'merchant_order_data':{'reference':request['id']},
                 'metadata':{'rteq_payment_link_id':request['id'],
                             'invoice_id':request['invoice_id'],'customer_id':request['customer_id']}}
        raw=await asyncio.to_thread(self._request,'POST','/orders',payload)
        try:uuid.UUID(str(raw['id']))
        except (ValueError,TypeError,KeyError):
            raise PaymentProviderError('Invalid Revolut payment link reference')
        url=self.safe_checkout_url(raw.get('checkout_url'))
        if not url:raise PaymentProviderError('Invalid Revolut hosted payment link')
        return {'session_id':raw['id'],'checkout_url':url,'livemode':live,
                'expires_at':request['expires_at']}

    async def refund_order(self,session_id,amount_minor,currency,request_id):
        """Refund creates a NEW asynchronous refund order, never an immediate credit."""
        live=self.is_live()
        if live and os.environ.get('REVOLUT_PARITY_LIVE_APPROVED')!='1':
            fail(503,'REVOLUT_PARITY_NOT_APPROVED','Live provider refunds require approved reconciliation.')
        try:uuid.UUID(session_id)
        except (ValueError,TypeError):
            fail(422,'PAYMENT_NOT_FOUND','Invalid provider order reference.')
        if type(amount_minor) is not int or amount_minor<=0:
            fail(422,'INVALID_REFUND_AMOUNT','Invalid refund amount.')
        original=await asyncio.to_thread(self._request,'GET','/orders/'+session_id)
        if original.get('type') not in ('payment',None) or original.get('state')!='completed':
            fail(409,'PAYMENT_NOT_REFUNDABLE','Only completed payment orders can be refunded.')
        if original.get('currency','').upper()!=currency.upper() or original.get('amount',0)<amount_minor:
            fail(409,'REFUND_AMOUNT_MISMATCH','The refund exceeds the original payment or uses a different currency.')
        payload={'amount':amount_minor,'currency':currency.upper(),
                 'merchant_order_data':{'reference':request_id},
                 'metadata':{'rteq_refund_id':request_id}}
        raw=await asyncio.to_thread(self._request,'POST','/orders/'+session_id+'/refund',
                                    payload,'rteq-refund:'+request_id)
        try:uuid.UUID(str(raw['id']))
        except (ValueError,KeyError,TypeError):
            raise PaymentProviderError('Invalid Revolut refund order reference')
        if raw.get('type') not in ('refund',None) or raw.get('related_order_id',session_id)!=session_id:
            raise PaymentProviderError('Provider refund reference mismatch')
        return {'provider_refund_id':raw['id'],'status':'processing'}

    async def retrieve(self,session_id):
        try:uuid.UUID(session_id)
        except (ValueError,TypeError):fail(404,'PAYMENT_NOT_FOUND','Invalid Revolut order reference.')
        raw=await asyncio.to_thread(self._request,'GET','/orders/'+session_id)
        if raw.get('id')!=session_id:raise PaymentProviderError('Revolut order identity mismatch')
        state=raw.get('state')
        if state not in {'pending','processing','authorised','completed','failed','cancelled'}:
            raise PaymentProviderError('Unknown Revolut order state')
        amount=raw.get('amount')
        if type(amount) is not int or amount<=0:raise PaymentProviderError('Invalid Revolut amount')
        metadata=raw.get('metadata') or {}
        if not isinstance(metadata,dict):metadata={}
        return {'id':session_id,'client_reference_id':metadata.get('rteq_payment_link_id') or metadata.get('rteq_order_id'),
                'metadata':metadata,'mode':'payment','currency':str(raw.get('currency','')).lower(),
                'amount_subtotal':amount,'amount_total':amount,
                'livemode':os.environ.get('REVOLUT_MODE')=='live',
                'payment_status':'paid' if state=='completed' else 'unpaid',
                'status':'complete' if state=='completed' else 'expired' if state in {'failed','cancelled'} else 'open',
                'payment_intent':session_id,'total_details':{'amount_tax':0},
                'provider_state':state,'provider_type':raw.get('type','payment'),
                'related_order_id':raw.get('related_order_id'),
                'refunded_amount':raw.get('refunded_amount',0),
                'url':self.safe_checkout_url(raw.get('checkout_url'))}

    async def retrieve_payout(self,payout_id):
        if self.is_live() is not True:fail(409,'SETTLEMENT_MODE_MISMATCH','Live provider evidence required.')
        try:payout_id=str(uuid.UUID(payout_id))
        except (ValueError,TypeError):fail(422,'PAYOUT_REFERENCE_INVALID','Invalid Revolut payout reference.')
        raw=await asyncio.to_thread(self._request,'GET','/payouts/'+payout_id)
        if raw.get('id')!=payout_id:fail(409,'PAYOUT_IDENTITY_MISMATCH','Merchant payout identity differs.')
        return {'id':payout_id,'status':raw.get('state'),'amount_minor':raw.get('amount'),
            'currency':raw.get('currency'),'created':raw.get('created_at'),'destination_type':raw.get('destination_type')}

    async def settlement_report_status(self,report_id):
        """Read a report's authoritative lifecycle state without trusting file URLs."""
        if self.is_live() is not True:
            fail(409,'SETTLEMENT_MODE_MISMATCH','Live provider evidence required.')
        try:report_id=str(uuid.UUID(report_id))
        except (ValueError,TypeError,AttributeError):fail(422,'SETTLEMENT_REPORT_INVALID','Use a Merchant report UUID.')
        details=await asyncio.to_thread(self._request,'GET','/report-runs/'+report_id)
        if (not isinstance(details,dict) or details.get('report_run_id')!=report_id
                or details.get('status') not in ('processing','completed','failed','expired')):
            fail(409,'SETTLEMENT_REPORT_INVALID','Merchant report identity or status differs.')
        return {'report_run_id':report_id,'status':details['status']}

    async def settlement_report(self,report_id):
        """Fetch an existing completed report from a fixed Merchant API route."""
        details=await self.settlement_report_status(report_id)
        report_id=details['report_run_id']
        if details['status'] in ('failed','expired'):
            fail(409,'SETTLEMENT_REPORT_UNAVAILABLE','Merchant report failed or expired; generate a new report.')
        if details['status']!='completed':
            fail(409,'SETTLEMENT_REPORT_PENDING','A completed Merchant settlement report is required.')
        def download():
            headers={'Authorization':'Bearer '+self.key(),'Revolut-Api-Version':self.API_VERSION,'Accept':'text/csv'}
            try:
                # Never follow the provider-supplied file URL or redirects.
                with requests.get(self._url('/report-runs/'+report_id+'/file'),headers=headers,
                    timeout=(5,30),allow_redirects=False,stream=True) as response:
                    if response.status_code!=200 or 'text/csv' not in response.headers.get('Content-Type','').lower():
                        raise PaymentProviderError('Merchant settlement report unavailable')
                    parts=[];size=0
                    for part in response.iter_content(chunk_size=65536):
                        size+=len(part)
                        if size>5_000_000:raise PaymentProviderError('Merchant settlement report too large')
                        parts.append(part)
                    return b''.join(parts).decode('utf-8-sig')
            except (requests.RequestException,UnicodeError):
                raise PaymentProviderError('Merchant settlement report unavailable') from None
        return await asyncio.to_thread(download)

    async def expire(self,session_id):
        try:uuid.UUID(session_id)
        except (ValueError,TypeError):fail(404,'PAYMENT_NOT_FOUND','Invalid Revolut order reference.')
        await asyncio.to_thread(self._request,'POST','/orders/'+session_id+'/cancel')
        return await self.retrieve(session_id)

    def verify_event(self,payload,signature,timestamp=None):
        secret=os.environ.get('REVOLUT_WEBHOOK_SECRET','').strip()
        if not secret:fail(503,'WEBHOOK_NOT_CONFIGURED','Revolut webhook secret is missing.')
        if not timestamp or not timestamp.isdigit() or abs(time.time()*1000-int(timestamp))>300000:
            fail(400,'WEBHOOK_TIMESTAMP_INVALID','Stale or invalid Revolut webhook timestamp.')
        expected='v1='+hmac.new(secret.encode(),b'v1.'+timestamp.encode()+b'.'+payload,hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(expected,item.strip()) for item in signature.split(',')):
            fail(400,'INVALID_SIGNATURE','Invalid Revolut webhook signature.')
        try:body=json.loads(payload)
        except (ValueError,UnicodeDecodeError):fail(400,'INVALID_EVENT','Invalid webhook body.')
        event=body.get('event')
        order_id=body.get('order_id')
        if event not in {'ORDER_COMPLETED','ORDER_CANCELLED','ORDER_FAILED','ORDER_AUTHORISED','ORDER_PAYMENT_DECLINED','ORDER_PAYMENT_FAILED'}:
            fail(400,'INVALID_EVENT','Unsupported Revolut event.')
        try:uuid.UUID(str(order_id))
        except (ValueError,TypeError):fail(400,'INVALID_EVENT','Missing Revolut order ID.')
        # The immutable raw body identifies a retried event; processing remains idempotent.
        return {'id':hashlib.sha256(payload).hexdigest(),'type':event,'order_id':order_id}


    @staticmethod
    def merchant_uuid(value,description='Merchant reference'):
        try:
            identifier=str(uuid.UUID(str(value)))
            if identifier!=value.lower():
                raise ValueError('Noncanonical merchant UUID')
            return identifier
        except (TypeError,ValueError,AttributeError):
            fail(422,'MERCHANT_REFERENCE_INVALID',description+' is invalid.')

    async def list_pos_terminals(self,location_id):
        """Read-only pairing discovery; no payment or POS sale is created."""
        location=self.merchant_uuid(location_id,'Location')
        self.is_live()
        # Query parameters are fixed and UUID-validated, not user-provided URLs.
        response=await asyncio.to_thread(self._request,'GET',
            '/terminals?operation_mode=pos&location_id='+location)
        raw=response.get('terminals',[])
        if not isinstance(raw,list):raise PaymentProviderError('Invalid Revolut terminal list')
        terminals=[]
        for item in raw[:100]:
            try:
                identifier=self.merchant_uuid(item.get('id'),'Terminal')
            except Exception:
                continue
            terminals.append({'id':identifier,
                'name':str(item.get('name') or 'Revolut Terminal')[:100],
                'type':str(item.get('type') or '')[:70],
                'online':item.get('online') is True,
                'last_online_at':item.get('last_online_at'),
                'battery_level':item.get('battery_level') if type(item.get('battery_level')) is int else None})
        return terminals

    @staticmethod
    def verified_pos_payment(response,approved_amount,currency):
        """A completed terminal intent is NOT proof of capture; verify payment."""
        if not isinstance(response,dict):raise PaymentProviderError('Invalid terminal payment response')
        state=response.get('state')
        if state not in ('captured','completed'):
            return {'verified':False,'state':state if state in {
                'pending','processing','authorised','capture_started','declined','failed','cancelled'
            } else 'unknown'}
        if (type(response.get('amount')) is not int or response['amount']!=approved_amount
                or str(response.get('currency','')).upper()!=currency.upper()):
            raise PaymentProviderError('POS payment amount or currency mismatch')
        pm=response.get('payment_method') or {}
        if not isinstance(pm,dict):pm={}
        last_four=str(pm.get('last_four') or '')
        return {'verified':True,'state':state,
            'provider':'revolut','payment_method':'card',
            'card_brand':str(pm.get('card_brand') or '')[:25],
            'last_four':last_four if len(last_four)==4 and last_four.isdigit() else None}

    async def create_pos_merchant_order(self,sale,location_id):
        """Only call after an immutable approved, tax-calculated POS sale exists."""
        live=self.is_live()
        if live and os.environ.get('REVOLUT_PARITY_LIVE_APPROVED')!='1':
            fail(503,'REVOLUT_PARITY_NOT_APPROVED','Terminal checkout has not been certified.')
        if not sale.get('tax_status')=='approved' or sale.get('status')!='pending_provider_payment':
            fail(409,'POS_TAX_OR_SALE_NOT_APPROVED','Approve tax and lock the POS sale before collecting card payment.')
        amount=sale.get('amount_total_minor')
        if type(amount) is not int or amount<=0 or sale.get('currency')!='EUR':
            fail(409,'POS_AMOUNT_INVALID','A fixed approved EUR sale total is required.')
        location=self.merchant_uuid(location_id,'Location')
        payload={'amount':amount,'currency':'EUR','channel':'pos',
                 'location_id':location,'fulfilment_type':'take_away',
                 'capture_mode':'manual',
                 'metadata':{'pos_partner_name':'RTEQ OS','rteq_pos_sale_id':sale['id']}}
        raw=await asyncio.to_thread(self._request,'POST','/orders',payload,
             'rteq-pos:'+sale['id'])
        ref=self.merchant_uuid(raw.get('id'),'Order')
        return {'order_id':ref,'amount_minor':amount,'currency':'EUR','livemode':live}

    async def push_pos_payment(self,merchant_order_id,terminal_id,amount_minor):
        order=self.merchant_uuid(merchant_order_id,'Order')
        terminal=self.merchant_uuid(terminal_id,'Terminal')
        if type(amount_minor) is not int or amount_minor<=0:
            fail(422,'POS_AMOUNT_INVALID','Invalid terminal amount.')
        raw=await asyncio.to_thread(self._request,'POST',
            '/orders/'+order+'/payment-intents',
            {'amount':amount_minor,'terminal_id':terminal})
        payment_intent=self.merchant_uuid(raw.get('id'),'Payment intent')
        if raw.get('order_id')!=order or raw.get('amount')!=amount_minor:
            raise PaymentProviderError('Terminal payment intent does not match the order')
        return {'id':payment_intent,'order_id':order,'terminal_id':terminal,
                'state':'pending','amount_minor':amount_minor}

    async def pos_intent_status(self,payment_intent_id):
        ref=self.merchant_uuid(payment_intent_id,'Payment intent')
        raw=await asyncio.to_thread(self._request,'GET','/payment-intents/'+ref)
        if raw.get('id')!=ref or raw.get('state') not in (
            'pending','processing','completed','failed','cancelled'):
            raise PaymentProviderError('Invalid terminal intent state')
        response={'id':ref,'state':raw['state'],'order_id':raw.get('order_id'),
                  'terminal_id':raw.get('terminal_id'),'amount_minor':raw.get('amount'),'currency':raw.get('currency')}
        if raw['state']=='completed':
            response['payment_id']=self.merchant_uuid(raw.get('payment_id'),'Payment')
        return response

    async def pos_payment_status(self,payment_id,approved_amount,currency):
        ref=self.merchant_uuid(payment_id,'Payment')
        raw=await asyncio.to_thread(self._request,'GET','/payments/'+ref)
        if raw.get('id')!=ref:raise PaymentProviderError('Payment identity mismatch')
        result=self.verified_pos_payment(raw,approved_amount,currency)
        return {**result,'payment_id':ref,'order_id':raw.get('order_id')}

    async def cancel_pos_intent(self,payment_intent_id):
        ref=self.merchant_uuid(payment_intent_id,'Payment intent')
        raw=await asyncio.to_thread(self._request,'POST','/payment-intents/'+ref+'/cancel')
        if raw.get('id')!=ref or raw.get('state')!='cancelled':
            raise PaymentProviderError('Unable to confirm terminal intent cancellation')
        return {'id':ref,'state':'cancelled'}

    async def tax_status(self):
        return {'ready':False,'status':'external_tax_verification_required'}

GATEWAYS={'stripe':StripeGateway(),'revolut':RevolutGateway()}
def gateway(provider):
    if provider not in GATEWAYS:fail(409,'PROVIDER_UNAVAILABLE','This provider adapter has not been implemented and verified.')
    return GATEWAYS[provider]
