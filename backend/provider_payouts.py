"""Read existing payouts and independently review bank-statement evidence.

Provider-paid is not bank-confirmed. No transfer or financial posting is made.
"""
from datetime import date,datetime,timezone
from typing import Literal
import re
import stripe
from fastapi import APIRouter,Depends,Query
from pydantic import Field
from auth import current_user
from core import Input,Result,db,document,now,fail,audit,transaction,digest,rate_limit
from payment_gateway import gateway,PaymentProviderError
from provider_settlements import finance_scope

router=APIRouter(prefix='/finance/payouts')
class PayoutLookup(Input):
    provider:Literal['stripe','revolut']
    payout_id:str=Field(min_length=1,max_length=200)

class BankEvidence(Input):
    revision:int=Field(strict=True,ge=1)
    amount_minor:int=Field(strict=True,gt=0,le=100000000000)
    statement_date:date
    account_reference:str=Field(min_length=3,max_length=100)
    transaction_reference:str=Field(min_length=3,max_length=160)
    evidence_reference:str=Field(min_length=5,max_length=300)

class BankReview(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=500)

def normalize_payout(provider,raw,ref):
    if not isinstance(raw,dict) or raw.get('id')!=ref or raw.get('currency')!='EUR':
        fail(409,'PAYOUT_IDENTITY_MISMATCH','Only matching EUR payouts are supported.')
    amount=raw.get('amount_minor')
    if type(amount) is not int or amount<=0 or raw.get('status')!=('paid' if provider=='stripe' else 'completed'):
        fail(409,'PAYOUT_PENDING','A completed provider payout is required.')
    created=raw.get('created')
    try:
        dt=datetime.fromtimestamp(created,tz=timezone.utc) if type(created) is int else datetime.fromisoformat(created)
        if dt.tzinfo is None:raise ValueError()
    except (ValueError,TypeError,OverflowError,OSError):
        fail(409,'PAYOUT_REVIEW_REQUIRED','Provider payout date is invalid.')
    return {'provider':provider,'provider_payout_id':ref,'currency':'EUR','amount_minor':amount,
        'provider_status':raw['status'],'provider_created_at':dt.isoformat(),
        'destination_reference':raw.get('destination_id') if provider=='stripe' else raw.get('destination_type'),
        'automatic':raw.get('automatic') if provider=='stripe' else None}

def stripe_components(raw,amount,payout_ref):
    rows=[];seen=set();payout_debit_seen=False
    if not isinstance(raw,list) or not raw or len(raw)>1000:
        fail(409,'PAYOUT_REVIEW_REQUIRED','Complete payout components required.')
    for entry in raw:
        if not isinstance(entry,dict):
            fail(409,'PAYOUT_REVIEW_REQUIRED','Invalid balance entry.')
        ref=entry.get('id')
        if not isinstance(ref,str) or not re.fullmatch(r'txn_[A-Za-z0-9_]{1,197}',ref) or ref in seen:
            fail(409,'PAYOUT_REVIEW_REQUIRED','Duplicate or invalid balance entry.')
        seen.add(ref)
        # Exclude only the payout debit itself, not unrelated adjustments.
        if entry.get('type')=='payout' and entry.get('source')==payout_ref:
            if (payout_debit_seen or entry.get('currency')!='eur'
                    or type(entry.get('net')) is not int or entry.get('net')!=-amount):
                fail(409,'PAYOUT_REVIEW_REQUIRED','Payout debit does not match.')
            payout_debit_seen=True
            continue
        gross,fee,net=(entry.get(k) for k in ('amount','fee','net'))
        if entry.get('currency')!='eur' or any(type(x) is not int for x in (gross,fee,net)) or gross-fee!=net:
            fail(409,'PAYOUT_REVIEW_REQUIRED','Balance component amounts do not reconcile.')
        rows.append({'id':ref,'source_id':entry.get('source'),'kind':entry.get('type'),
            'gross_minor':gross,'fee_minor':fee,'net_minor':net})
    if sum(row['net_minor'] for row in rows)!=amount:
        fail(409,'PAYOUT_COMPONENT_MISMATCH','Payout amount differs from its balance components.')
    return rows

@router.post('/retrieve',response_model=Result)
async def retrieve(body:PayoutLookup,user=Depends(current_user)):
    await finance_scope(user,True)
    await rate_limit('finance-payout:'+user['id'],20,60)
    adapter=gateway(body.provider)
    try:
        raw=await adapter.retrieve_payout(body.payout_id)
        evidence=normalize_payout(body.provider,raw,body.payout_id)
        components=None
        if body.provider=='stripe' and raw.get('automatic') is True:
            payout,entries=await adapter.payout_balance_entries(body.payout_id)
            if normalize_payout(body.provider,payout,body.payout_id)!=evidence:
                fail(409,'PAYOUT_CHANGED','Provider payout changed during retrieval.')
            components=stripe_components(entries,evidence['amount_minor'],body.payout_id)
    except (stripe.StripeError,PaymentProviderError):
        fail(503,'PAYOUT_PROVIDER_UNAVAILABLE','Provider payout retrieval unavailable.')
    key=digest(body.provider+':payout:'+body.payout_id)
    async def commit(session):
        existing=await db.provider_payouts.find_one({'id':key},{'_id':0},session=session)
        if existing:
            if any(existing.get(k)!=v for k,v in evidence.items()):
                fail(409,'PAYOUT_CHANGED','Recorded payout differs; Finance exception review required.')
            if components is None:return existing
        matches=[]
        for component in components or []:
            if await db.provider_payouts.find_one({'id':{'$ne':key},'provider':'stripe','components.id':component['id']},{'_id':1},session=session):
                fail(409,'PAYOUT_COMPONENT_MISMATCH','Balance entry already belongs to another payout.')
            found=await db.provider_settlement_evidence.find({'provider':'stripe','entries.id':component['id']},
                {'_id':0,'channel':1,'source_id':1,'entries':1},session=session).limit(2).to_list(2)
            matches_exact=[row for row in found if any(entry['id']==component['id']
                and entry.get('source_id')==component['source_id'] and entry.get('net_minor')==component['net_minor']
                and entry.get('gross_minor')==component['gross_minor'] and entry.get('fee_minor')==component['fee_minor']
                for entry in row['entries'])]
            if len(found)>1:fail(409,'PAYOUT_COMPONENT_MISMATCH','Settlement entry linked more than once.')
            if matches_exact:
                matches.append({**component,'channel':matches_exact[0]['channel'],'source_id_internal':matches_exact[0]['source_id']})
            else:matches.append(component)
        unmatched=sum('source_id_internal' not in x for x in matches) if components is not None else None
        if existing:
            old_entries=[{k:v for k,v in entry.items() if k not in ('channel','source_id_internal')} for entry in existing.get('components',[])]
            if old_entries!=components:
                fail(409,'PAYOUT_CHANGED','Previously verified components differ; Finance exception review required.')
            if existing.get('components')==matches:return existing
            values={'components':matches,'unmatched_components':unmatched,'provider_verified_at':now(),'provider_verified_by':user['id']}
            changed=await db.provider_payouts.update_one({'id':key,'revision':existing['revision']},{'$set':values,'$inc':{'revision':1}},session=session)
            if not changed.modified_count:fail(409,'PAYOUT_CHANGED','Payout changed.')
            await audit(user,'finance.payout_components_rematched','provider_payout',key,after={'unmatched_components':unmatched},session=session)
            return {**existing,**values,'revision':existing['revision']+1}
        row=document(**evidence,id=key,revision=1,provider_verified_at=now(),provider_verified_by=user['id'],
            component_status='verified' if components is not None else 'review_required',
            components=matches,unmatched_components=unmatched,
            bank_status='unmatched',accounting_status='review_required')
        await db.provider_payouts.insert_one(row.copy(),session=session)
        await audit(user,'finance.payout_retrieved','provider_payout',key,
            after={'provider':body.provider,'amount_minor':evidence['amount_minor']},session=session)
        return row
    return await transaction(commit)

@router.post('/{payout_id}/bank-evidence',response_model=Result)
async def submit_bank(payout_id:str,body:BankEvidence,user=Depends(current_user)):
    await finance_scope(user,True)
    if body.statement_date>date.today():fail(422,'BANK_DATE_INVALID','Statement date cannot be in the future.')
    # Stable bank transaction identity prevents allocating one credit twice.
    account=body.account_reference.strip().casefold()
    ref=body.transaction_reference.strip().casefold()
    if (len(account)<3 or len(ref)<3 or any(ord(c)<32 or ord(c)==127 for c in account+ref)):
        fail(422,'BANK_REFERENCE_INVALID','Invalid statement reference.')
    if len(body.evidence_reference.strip())<5:
        fail(422,'BANK_REFERENCE_INVALID','Statement evidence reference is required.')
    key=digest(account+':'+ref)
    async def commit(session):
        row=await db.provider_payouts.find_one({'id':payout_id,'revision':body.revision,
            'bank_status':{'$in':['unmatched','rejected']}},{'_id':0},session=session)
        if not row:fail(409,'PAYOUT_CHANGED','Reload payout evidence.')
        if body.amount_minor!=row['amount_minor'] or body.statement_date.isoformat()<row['provider_created_at'][:10]:
            fail(409,'BANK_AMOUNT_MISMATCH','Bank statement amount or date differs from the payout.')
        if await db.provider_payouts.find_one({'id':{'$ne':payout_id},'bank_transaction_key':key},{'_id':1},session=session):
            fail(409,'BANK_REFERENCE_REUSED','Bank transaction already allocated to another payout.')
        evidence={**body.model_dump(mode='json',exclude={'revision'}),'submitted_by':user['id'],'submitted_at':now()}
        changed=await db.provider_payouts.update_one({'id':payout_id,'revision':body.revision},
            {'$set':{'bank_status':'pending_review','bank_evidence':evidence,'bank_transaction_key':key},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'PAYOUT_CHANGED','Payout changed.')
        await audit(user,'finance.payout_bank_evidence_submitted','provider_payout',payout_id,after={'amount_minor':body.amount_minor},session=session)
        return {**row,'bank_status':'pending_review','bank_evidence':evidence,'revision':body.revision+1}
    return await transaction(commit)

@router.post('/{payout_id}/bank-review',response_model=Result)
async def review_bank(payout_id:str,body:BankReview,user=Depends(current_user)):
    await finance_scope(user,True)
    await rate_limit('finance-payout-review:'+user['id'],20,60)
    initial=await db.provider_payouts.find_one({'id':payout_id,'revision':body.revision,'bank_status':'pending_review'},{'_id':0})
    if not initial:fail(409,'PAYOUT_CHANGED','Reload payout evidence.')
    if initial['bank_evidence']['submitted_by']==user['id']:
        fail(403,'SELF_APPROVAL','An independent Finance reviewer is required.')
    if body.decision=='approve':
        try:
            raw=await gateway(initial['provider']).retrieve_payout(initial['provider_payout_id'])
            latest=normalize_payout(initial['provider'],raw,initial['provider_payout_id'])
        except (stripe.StripeError,PaymentProviderError):
            fail(503,'PAYOUT_PROVIDER_UNAVAILABLE','Provider payout retrieval unavailable.')
        if any(initial.get(k)!=v for k,v in latest.items()):
            fail(409,'PAYOUT_CHANGED','Provider payout changed.')
    async def commit(session):
        row=await db.provider_payouts.find_one({'id':payout_id,'revision':body.revision,'bank_status':'pending_review'},{'_id':0},session=session)
        if not row:fail(409,'PAYOUT_CHANGED','Payout changed.')
        values={'bank_status':'statement_reviewed' if body.decision=='approve' else 'rejected',
            'bank_reviewed_by':user['id'],'bank_reviewed_at':now(),'bank_review_reason':body.reason}
        updates={'$set':values,'$inc':{'revision':1}}
        if body.decision=='reject':updates['$unset']={'bank_transaction_key':''}
        changed=await db.provider_payouts.update_one({'id':payout_id,'revision':body.revision},updates,session=session)
        if not changed.modified_count:fail(409,'PAYOUT_CHANGED','Payout changed.')
        await audit(user,'finance.payout_bank_'+body.decision,'provider_payout',payout_id,
            after={'reason':body.reason},session=session)
        return {**row,**values,'revision':body.revision+1}
    return await transaction(commit)

@router.get('',response_model=Result)
async def list_payouts(page:int=Query(1,ge=1,le=100),user=Depends(current_user)):
    await finance_scope(user)
    rows=await db.provider_payouts.find({}, {'_id':0,'components':0,'bank_transaction_key':0}).sort([('provider_created_at',-1),('id',1)]).skip((page-1)*25).limit(26).to_list(26)
    return {'items':rows[:25],'page':page,'has_more':len(rows)>25}
