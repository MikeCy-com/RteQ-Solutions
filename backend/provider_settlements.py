"""Read-only, original-provider financial evidence. No ledger posting or bank payout inference."""
import csv,io,re
import stripe
from uuid import UUID
from typing import Literal
from pydantic import Field
from fastapi import APIRouter,Depends,Query
from core import Input,Result,db,document,now,fail,audit,transaction,require,staff,customer_scope,digest,rate_limit
from auth import current_user
from payment_gateway import gateway,PaymentProviderError
from pos_card_sale import verify_order as verify_pos_revolut
from payments import payment_link_session_matches

router=APIRouter(prefix='/finance/settlements')
CHANNELS={'online_shop':'checkout_orders','issued_invoices':'payment_links','pos':'pos_transactions'}
class Refresh(Input):
    channel:Literal['online_shop','issued_invoices','pos']
    source_id:str=Field(min_length=1,max_length=100)
    report_id:UUID|None=None

async def finance_scope(user,write=False):
    if not staff(user):fail(403,'STAFF_REQUIRED','Finance staff only.')
    await require(user,'finance.read')
    if await customer_scope(user,'finance.read')!={}:
        fail(403,'SETTLEMENT_SCOPE_REQUIRED','Organization-wide Finance access required.')
    if write:
        await require(user,'finance.approve')
        if not user.get('_session',{}).get('mfa_verified'):
            fail(403,'MFA_REQUIRED','MFA required for provider reconciliation.')

def source_query(channel):
    base={'provider':{'$in':['stripe','revolut']}}
    if channel=='online_shop':
        return {**base,'verified_source':'provider_api','livemode':True,'payment_status':{'$in':['paid','partially_refunded','refunded']}}
    if channel=='issued_invoices':
        return {**base,'provider_livemode':True,'payment_status':'paid','status':'paid','verified_at':{'$type':'string'}}
    return {**base,'payment_method':'card','payment_status':'paid','status':'completed'}

def source_view(channel,row):
    amount=row.get('amount_minor') if channel=='issued_invoices' else row.get('amount_total_minor')
    refunded=row.get('refunded_minor',0)
    if type(amount) is not int or amount<=0 or type(refunded) is not int or not 0<=refunded<=amount:
        fail(409,'SETTLEMENT_REVIEW','Original collection amounts require review.')
    return {'channel':channel,'source_id':row['id'],'provider':row['provider'],
        'currency':str(row.get('currency','')).upper(),'gross_minor':amount,'refunded_minor':refunded}

def stripe_entries(entries,gross,refunds):
    if not isinstance(entries,list) or not entries or len(entries)>101:
        fail(409,'SETTLEMENT_REVIEW','Provider entries require review.')
    result=[];seen=set();sources=set()
    for row in entries:
        if not isinstance(row,dict):fail(409,'SETTLEMENT_REVIEW','Invalid provider balance entry.')
        ref=row.get('id');source=row.get('source_id')
        amount,fee,net=(row.get(k) for k in ('gross_minor','fee_minor','net_minor'))
        if (not isinstance(ref,str) or not isinstance(source,str) or ref in seen or source in sources
                or row.get('currency')!='eur' or row.get('kind') not in ('payment','refund')
                or any(type(x) is not int for x in (amount,fee,net)) or amount!=row.get('expected_gross_minor')
                or net!=amount-fee or row.get('status') not in ('available','pending')
                or (row['kind']=='payment' and amount<=0) or (row['kind']=='refund' and amount>=0)):
            fail(409,'SETTLEMENT_REVIEW','Balance entry mismatch or unsupported currency conversion.')
        seen.add(ref);sources.add(source)
        result.append({k:row.get(k) for k in ('id','source_id','kind','gross_minor','fee_minor','net_minor','status','available_on')})
    check_totals(result,gross,refunds)
    return result

def euro_minor(value):
    if not isinstance(value,str) or not re.fullmatch(r'-?[0-9]{1,12}(?:[.][0-9]{1,2})?',value):
        fail(409,'SETTLEMENT_REVIEW','Invalid report decimal amount.')
    negative=value.startswith('-');whole,_,fraction=value.lstrip('-').partition('.')
    return (-1 if negative else 1)*(int(whole)*100+int(fraction.ljust(2,'0') or '0'))

def revolut_entries(raw,order_id,gross,refunds):
    needed={'transaction_id','order_id','original_order_id','type','state','amount','currency',
        'settlement_amount','settlement_currency','fee_amount','fee_currency'}
    try:
        reader=csv.DictReader(io.StringIO(raw),strict=True)
        headers=reader.fieldnames or []
        if not needed.issubset(headers) or len(headers)!=len(set(headers)):
            fail(409,'SETTLEMENT_REPORT_INVALID','Use a full Merchant settlement report.')
        result=[];seen=set()
        for index,row in enumerate(reader):
            if index>=50000:fail(409,'SETTLEMENT_REPORT_INVALID','Use a smaller report period.')
            if None in row or any(row.get(k) is None for k in needed):
                fail(409,'SETTLEMENT_REPORT_INVALID','Invalid report row.')
            if order_id not in (row['original_order_id'],row['order_id']):continue
            if row['original_order_id']!=order_id or row['type'] not in ('SETTLEMENT','REFUND') or row['state']!='COMPLETED':
                fail(409,'SETTLEMENT_REVIEW','Chargeback or unsupported settlement requires manual review.')
            if any(row[k]!='EUR' for k in ('currency','settlement_currency','fee_currency')):
                fail(409,'SETTLEMENT_REVIEW','Cross-currency settlements require manual review.')
            ref=str(UUID(row['transaction_id']))
            source=str(UUID(row['order_id']))
            if ref in seen or (row['type']=='SETTLEMENT' and source!=order_id) or (row['type']=='REFUND' and source==order_id):
                fail(409,'SETTLEMENT_REVIEW','Duplicate or mismatched report transaction.')
            seen.add(ref)
            amount,fee,net=(euro_minor(row[k]) for k in ('amount','fee_amount','settlement_amount'))
            if amount<=0:fail(409,'SETTLEMENT_REVIEW','Invalid report gross amount.')
            kind='payment' if row['type']=='SETTLEMENT' else 'refund'
            signed=amount if kind=='payment' else -amount
            if net!=signed-fee:
                fail(409,'SETTLEMENT_REVIEW','Provider gross, fee and net do not reconcile.')
            result.append({'id':ref,'source_id':source,'kind':kind,'gross_minor':signed,
                'fee_minor':fee,'net_minor':net,'status':'settled'})
            if len(result)>101:fail(409,'SETTLEMENT_REVIEW','Settlement history requires review.')
    except (csv.Error,ValueError,TypeError):
        fail(409,'SETTLEMENT_REPORT_INVALID','Invalid settlement report.')
    check_totals(result,gross,refunds)
    return result

def check_totals(entries,gross,refunds):
    if (not entries or sum(x['gross_minor'] for x in entries if x['kind']=='payment')!=gross
            or -sum(x['gross_minor'] for x in entries if x['kind']=='refund')!=refunds):
        fail(409,'SETTLEMENT_BALANCE_CHANGED','Provider evidence is incomplete or differs from recorded collections and refunds.')

async def verify_source(channel,row,adapter,summary):
    if adapter.is_live() is not True or summary['currency']!='EUR':
        fail(409,'SETTLEMENT_MODE_MISMATCH','Live EUR provider evidence required.')
    provider=row['provider']
    if channel=='pos':
        if provider=='revolut':
            order=await adapter.retrieve(row['provider_order_id'])
            verify_pos_revolut(row,order)
            if order.get('provider_state')!='completed' or order.get('refunded_amount')!=summary['refunded_minor']:
                fail(409,'SETTLEMENT_BALANCE_CHANGED','Original merchant order differs.')
            return row['provider_order_id']
        intent=await adapter.retrieve_pos_payment_intent(row['provider_intent_id'])
        if (intent.get('id')!=row['provider_intent_id'] or intent.get('livemode') is not True or intent.get('status')!='succeeded'
                or intent.get('currency')!='eur' or intent.get('amount_received')!=summary['gross_minor']
                or intent.get('latest_charge')!=row.get('provider_payment_id')
                or (intent.get('metadata') or {}).get('rteq_pos_sale_id')!=row['id']):
            fail(409,'SETTLEMENT_REVIEW','Original POS intent mismatch.')
        return row['provider_intent_id']
    session=await adapter.retrieve(row['provider_session_id'])
    meta=session.get('metadata') or {}
    if (session.get('id')!=row['provider_session_id'] or session.get('livemode') is not True or session.get('payment_status')!='paid'
            or session.get('currency')!='eur' or session.get('amount_total')!=summary['gross_minor']
            or session.get('payment_intent')!=row.get('payment_intent')):
        fail(409,'SETTLEMENT_REVIEW','Original payment session mismatch.')
    if channel=='issued_invoices':
        if not payment_link_session_matches(row,session):fail(409,'SETTLEMENT_REVIEW','Invoice link mismatch.')
    elif session.get('client_reference_id')!=row['id'] or meta.get('rteq_order_id')!=row['id'] or meta.get('customer_id')!=row['customer_id']:
        fail(409,'SETTLEMENT_REVIEW','Shop order mismatch.')
    if provider=='revolut' and session.get('refunded_amount')!=summary['refunded_minor']:
        fail(409,'SETTLEMENT_BALANCE_CHANGED','Original merchant refund balance differs.')
    return row['payment_intent']

@router.post('/refresh',response_model=Result)
async def refresh(body:Refresh,user=Depends(current_user)):
    await finance_scope(user,True)
    await rate_limit('provider-settlement:'+user['id'],20,60)
    collection=db[CHANNELS[body.channel]]
    row=await collection.find_one({**source_query(body.channel),'id':body.source_id},{'_id':0})
    if not row:fail(404,'SETTLEMENT_SOURCE_NOT_FOUND','Verified live collection not found.')
    summary=source_view(body.channel,row)
    adapter=gateway(row['provider'])
    try:
        ref=await verify_source(body.channel,row,adapter,summary)
        if row['provider']=='stripe':
            if body.report_id:fail(422,'SETTLEMENT_REPORT_INVALID','Stripe uses balance transactions.')
            charge,entries=await adapter.settlement_transactions(ref)
            if (charge.get('payment_intent')!=ref or charge.get('livemode') is not True or charge.get('currency')!='eur'
                    or charge.get('paid') is not True or charge.get('captured') is not True
                    or charge.get('amount')!=summary['gross_minor'] or charge.get('amount_refunded')!=summary['refunded_minor']
                    or (body.channel=='pos' and charge.get('id')!=row.get('provider_payment_id'))):
                fail(409,'SETTLEMENT_REVIEW','Original Stripe charge does not reconcile.')
            entries=stripe_entries(entries,summary['gross_minor'],summary['refunded_minor'])
        else:
            if not body.report_id:fail(422,'SETTLEMENT_REPORT_REQUIRED','Enter a completed Merchant settlement report UUID.')
            entries=revolut_entries(await adapter.settlement_report(str(body.report_id)),ref,summary['gross_minor'],summary['refunded_minor'])
    except (PaymentProviderError,stripe.StripeError):
        fail(503,'SETTLEMENT_PROVIDER_UNAVAILABLE','Provider evidence could not be retrieved.')
    evidence={**summary,'provider_reference':ref,'entries':entries,
        'fee_minor':sum(x['fee_minor'] for x in entries),'provider_net_minor':sum(x['net_minor'] for x in entries),
        'evidence_source':'stripe_balance_transactions' if row['provider']=='stripe' else 'revolut_settlement_report',
        'report_id':str(body.report_id) if body.report_id else None,'verified_at':now(),'verified_by':user['id'],
        'bank_payout_verified':False,'accounting_status':'review_required'}
    key=digest(body.channel+':'+body.source_id)
    async def commit(session):
        fresh=await collection.find_one({**source_query(body.channel),'id':body.source_id},{'_id':0},session=session)
        if (not fresh or source_view(body.channel,fresh)!=summary
                or any(fresh.get(k)!=row.get(k) for k in ('provider_session_id','payment_intent','provider_order_id','provider_intent_id','provider_payment_id','customer_id','invoice_id'))):
            fail(409,'SETTLEMENT_BALANCE_CHANGED','Collection changed during verification.')
        # Serialize evidence refresh against provider payment/refund changes.
        changed=await collection.update_one({'id':row['id'],'provider':row['provider']},
            {'$inc':{'settlement_evidence_revision':1}},session=session)
        if not changed.modified_count:fail(409,'SETTLEMENT_BALANCE_CHANGED','Collection changed during verification.')
        # All evidence is one latest snapshot for this source, not a financial posting.
        await db.provider_settlement_evidence.update_one({'id':key},{'$set':evidence,'$setOnInsert':{'id':key,'created_at':now()}},upsert=True,session=session)
        await audit(user,'finance.provider_settlement_verified','provider_settlement_evidence',key,
            after={'provider':row['provider'],'channel':body.channel,'gross_minor':summary['gross_minor'],
                   'fee_minor':evidence['fee_minor'],'provider_net_minor':evidence['provider_net_minor']},session=session)
        return {'id':key,**evidence}
    return await transaction(commit)

@router.get('',response_model=Result)
async def list_evidence(channel:Literal['online_shop','issued_invoices','pos']='online_shop',
    page:int=Query(1,ge=1,le=100),user=Depends(current_user)):
    await finance_scope(user)
    rows=await db[CHANNELS[channel]].find(source_query(channel),{'_id':0}).sort([('created_at',-1),('id',1)]).skip((page-1)*25).limit(26).to_list(26)
    items=[]
    for row in rows[:25]:
        try:summary=source_view(channel,row)
        except Exception:continue
        evidence=await db.provider_settlement_evidence.find_one({'channel':channel,'source_id':row['id']},{'_id':0,'entries':0})
        if evidence and any(evidence.get(k)!=summary[k] for k in ('provider','gross_minor','refunded_minor','currency')):
            evidence=None
        items.append({**summary,'evidence':evidence})
    return {'items':items,'page':page,'has_more':len(rows)>25,'bank_payout_verified':False}
