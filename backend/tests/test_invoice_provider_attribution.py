"""Finance paid-via fields must only rely on provider-confirmed links."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_provider_attribution_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import accounting

def test_invoice_payment_methods_use_only_confirmed_links(monkeypatch):
    queries=[]
    class Cursor:
        def sort(self,*args):return self
        def limit(self,value):return self
        async def to_list(self,n):
            return [{'id':'link-1','invoice_id':'invoice-a','provider':'revolut',
                'amount_minor':2500,'currency':'EUR','verified_at':'2026-11-08T12:00:00Z'},
                {'id':'link-2','invoice_id':'invoice-a','provider':'stripe',
                'amount_minor':500,'currency':'EUR','verified_at':'2026-11-08T12:01:00Z'}]
    class Links:
        def find(self,filter,projection):
            queries.append(filter);return Cursor()
    monkeypatch.setattr(accounting,'db',SimpleNamespace(payment_links=Links()))
    invoices=[{'id':'invoice-a','status':'partially_paid'},{'id':'invoice-b','status':'issued'}]
    result=asyncio.run(accounting.annotate_verified_invoice_payments(invoices))
    assert queries[0]['status']=='paid' and queries[0]['payment_status']=='paid'
    assert queries[0]['verified_at']=={'$type':'string'}
    assert len(result[0]['payment_methods'])==2
    assert result[0]['payment_methods'][0]['provider_name']=='Revolut Business'
    assert result[1]['payment_methods']==[]

def test_invoice_provider_labels_never_infer_specific_revolut_pay_method():
    assert accounting.provider_payment_label('revolut')=='Revolut Business'
    assert accounting.provider_payment_label('stripe')=='Stripe'
    assert accounting.provider_payment_label('unknown') is None
