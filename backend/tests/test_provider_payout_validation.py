"""Fail-closed provider payout and bank-review regressions."""
import asyncio
import os
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_payout_validation_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import provider_payouts as payouts
from payment_gateway import PaymentProviderError

PAYMENT={'id':'txn_payment','source':'ch_1','type':'charge','currency':'eur',
         'amount':1050,'fee':50,'net':1000}
DEBIT={'id':'txn_debit','source':'po_1','type':'payout','currency':'eur','net':-1000}

def test_valid_stripe_payout_components():
    result=payouts.stripe_components([PAYMENT,DEBIT],1000,'po_1')
    assert len(result)==1 and result[0]['net_minor']==1000

@pytest.mark.parametrize('entries',[
    [PAYMENT,None],
    [PAYMENT,DEBIT,{**DEBIT,'id':'txn_second_debit'}],
    [{**PAYMENT,'amount':51,'net':1}, {**DEBIT,'net':-1.0}],
])
def test_malformed_payout_components_rejected(entries):
    with pytest.raises(HTTPException) as exc:
        payouts.stripe_components(entries,1 if entries[0]['net']==1 else 1000,'po_1')
    assert exc.value.status_code==409

@pytest.mark.parametrize('provider',['stripe','revolut'])
def test_non_object_payout_rejected(provider):
    with pytest.raises(HTTPException) as exc:
        payouts.normalize_payout(provider,[], 'payout')
    assert exc.value.status_code==409

def test_blank_bank_reference_rejected_before_database(monkeypatch):
    monkeypatch.setattr(payouts,'finance_scope',AsyncMock())
    body=payouts.BankEvidence(revision=1,amount_minor=1000,statement_date=date.today(),
        account_reference='   ',transaction_reference='valid',evidence_reference='statement-1')
    with pytest.raises(HTTPException) as exc:
        asyncio.run(payouts.submit_bank('payout',body,user={'id':'finance-user'}))
    assert exc.value.status_code==422

@pytest.mark.parametrize('provider',['stripe','revolut'])
def test_failed_provider_recheck_never_commits_bank_review(monkeypatch,provider):
    monkeypatch.setattr(payouts,'finance_scope',AsyncMock())
    limiter=AsyncMock()
    monkeypatch.setattr(payouts,'rate_limit',limiter)
    collection=SimpleNamespace(find_one=AsyncMock(return_value={
        'provider':provider,'provider_payout_id':'payout','bank_evidence':{'submitted_by':'submitter'}
    }))
    monkeypatch.setattr(payouts,'db',SimpleNamespace(provider_payouts=collection))
    gateway=SimpleNamespace(retrieve_payout=AsyncMock(side_effect=PaymentProviderError('secret upstream error')))
    monkeypatch.setattr(payouts,'gateway',lambda _:gateway)
    transaction=AsyncMock()
    monkeypatch.setattr(payouts,'transaction',transaction)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(payouts.review_bank('payout',payouts.BankReview(revision=1,
            decision='approve',reason='Checked statement'),user={'id':'reviewer'}))
    assert exc.value.status_code==503
    assert 'secret upstream error' not in str(exc.value.detail)
    transaction.assert_not_awaited()
    limiter.assert_awaited_once()


def test_malformed_stripe_settlement_entry_rejected():
    from provider_settlements import stripe_entries
    with pytest.raises(HTTPException) as exc:
        stripe_entries([None],1000,0)
    assert exc.value.status_code==409

def test_truncated_revolut_report_row_rejected_even_for_unrelated_order():
    from provider_settlements import revolut_entries
    header='transaction_id,order_id,original_order_id,type,state,amount,currency,settlement_amount,settlement_currency,fee_amount,fee_currency'
    with pytest.raises(HTTPException) as exc:
        revolut_entries(header+'\nother,other,other\n','target',1000,0)
    assert exc.value.status_code==409

def test_empty_settlement_evidence_rejected():
    from provider_settlements import check_totals
    with pytest.raises(HTTPException) as exc:
        check_totals([],0,0)
    assert exc.value.status_code==409


@pytest.mark.parametrize('status',['processing','completed','failed','expired'])
def test_revolut_report_status_lifecycle(monkeypatch,status):
    from payment_gateway import RevolutGateway
    from uuid import uuid4
    report_id=str(uuid4())
    adapter=RevolutGateway()
    monkeypatch.setattr(adapter,'is_live',lambda:True)
    calls=[]
    def request(method,path):
        calls.append((method,path))
        return {'report_run_id':report_id,'status':status,'file_url':'https://untrusted.invalid/file'}
    monkeypatch.setattr(adapter,'_request',request)
    assert asyncio.run(adapter.settlement_report_status(report_id))=={'report_run_id':report_id,'status':status}
    assert calls==[('GET','/report-runs/'+report_id)]

@pytest.mark.parametrize('status',['processing','failed','expired'])
def test_revolut_unavailable_report_never_downloaded(monkeypatch,status):
    from payment_gateway import RevolutGateway
    from uuid import uuid4
    report_id=str(uuid4())
    adapter=RevolutGateway()
    monkeypatch.setattr(adapter,'is_live',lambda:True)
    monkeypatch.setattr(adapter,'_request',lambda *args:{'report_run_id':report_id,'status':status})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(adapter.settlement_report(report_id))
    assert exc.value.status_code==409

@pytest.mark.parametrize('response',[None,{}, {'status':'completed','report_run_id':'wrong'}])
def test_revolut_report_identity_mismatch(monkeypatch,response):
    from payment_gateway import RevolutGateway
    from uuid import uuid4
    adapter=RevolutGateway()
    monkeypatch.setattr(adapter,'is_live',lambda:True)
    monkeypatch.setattr(adapter,'_request',lambda *args:response)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(adapter.settlement_report_status(str(uuid4())))
    assert exc.value.status_code==409
