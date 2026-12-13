import csv,io,hashlib,json
from datetime import datetime
from fastapi import APIRouter,Depends,Header,Response
from auth import current_user
from core import db,Result,document,now,fail,audit,digest,staff,Input,permissions
from pydantic import Field
from pymongo.errors import DuplicateKeyError
from customer360_policy import authorize
from business_notification_events import emit_business_notice
from customer360_models import InvoiceDraft,WalletRequest,PaymentRequest
from shop_invoice_pdf import invoice_pdf_response, credit_note_pdf_response

router=APIRouter(prefix='/customers/{cid}/360/finance')

class CreditPolicy(Input):
    currency:str=Field(pattern=r'^[A-Z]{3}$')
    limit_minor:int|None=Field(ge=0,le=99999999999,strict=True)
    revision:int=Field(ge=0,strict=True)


def credit_key(cid):
    return 'credit-'+digest(cid)


@router.put('/credit-limit',response_model=Result)
async def set_credit(cid:str,body:CreditPolicy,user=Depends(current_user)):
    if not staff(user) or 'finance.write' not in permissions(user):
        fail(403,'FINANCE_REQUIRED','Finance access required.')
    await authorize(user,cid,'finance.read')
    await authorize(user,cid,'finance.write')
    key=credit_key(cid)
    previous=await db.shop_settings.find_one({'id':key},{'_id':0,'revision':1,'limits':1}) or {}
    if body.revision!=previous.get('revision',0):
        fail(409,'VERSION_CONFLICT','Credit settings changed. Refresh and try again.')
    limits=dict(previous.get('limits',{}))
    if body.limit_minor is None:
        limits.pop(body.currency,None)
    else:
        limits[body.currency]=body.limit_minor
    try:
        if not body.revision:
            await db.shop_settings.insert_one(document(id=key,revision=1,limits=limits))
        else:
            result=await db.shop_settings.update_one({'id':key,'revision':body.revision},
                {'$set':{'limits':limits,'updated_at':now()},'$inc':{'revision':1}})
            if not result.matched_count:
                fail(409,'VERSION_CONFLICT','Credit settings changed. Refresh and try again.')
    except DuplicateKeyError:
        fail(409,'VERSION_CONFLICT','Credit settings changed. Refresh and try again.')
    await audit(user,'customer.credit_limit','customer',cid,before=previous.get('limits',{}),after=limits)
    return {'limits':limits,'revision':body.revision+1}


async def wallet_totals(cid):
    grouped=await db.wallet_entries.aggregate([{'$match':{'customer_id':cid}},{'$group':{'_id':'$type','amount':{'$sum':'$amount_tokens'}}},{'$project':{'_id':0,'type':'$_id','amount':1}}]).to_list(20)
    sums={r['type']:r['amount'] for r in grouped}
    reserved=sums.get('hold',0)-sums.get('release',0)
    current=sums.get('credit',0)+sums.get('refund',0)-sums.get('debit',0)
    adjustments=await db.wallet_entries.count_documents({'customer_id':cid,'type':'adjustment'})
    cache=await db.wallets.find_one({'customer_id':cid},{'_id':0,'available':1,'reserved':1}) or {'available':0,'reserved':0}
    return {'available':None if adjustments else current-reserved,'reserved':reserved,'current_balance':None if adjustments else current,
        'credited':sums.get('credit',0),'spent':sums.get('debit',0),'refunded':sums.get('refund',0),
        'reconciliation_required':bool(adjustments or cache['available']!=current-reserved or cache['reserved']!=reserved),
        'conversion_rate':1,'currency':'EUR','posting_enabled':False}

async def accounting_totals(cid):
    """Three account-scoped reads regardless of the number of invoices."""
    projection={'_id':0,'id':1,'currency':1,'amount_total_minor':1,'total_minor':1,'paid_minor':1,'due_date':1}
    invoices=await db.invoices.find({'customer_id':cid,'status':{'$in':['issued','paid','partially_paid','overdue']}},
                                    projection).to_list(None)
    if not invoices:return {}

    async def grouped(collection,status,field):
        rows=await collection.aggregate([
            {'$match':{'customer_id':cid,'status':status}},
            {'$group':{'_id':'$invoice_id','total':{'$sum':'$'+field}}}
        ]).to_list(None)
        return {row['_id']:row['total'] for row in rows}

    allocated=await grouped(db.payment_allocations,{'$in':['posted','confirmed']},'amount_minor')
    credits=await grouped(db.credit_notes,'issued','amount_total_minor')
    totals={}
    today=now()[:10]
    for i in invoices:
        currency=i.get('currency','EUR')
        v=totals.setdefault(currency,{'invoiced_minor':0,'paid_minor':0,'outstanding_minor':0,'overdue_minor':0,'credit_notes_minor':0})
        amount=i.get('amount_total_minor',i.get('total_minor',0))
        v['invoiced_minor']+=amount
        paid=max(allocated.get(i['id'],0),i.get('paid_minor',0) or 0)
        credit=credits.get(i['id'],0)
        due=max(0,amount-paid-credit)
        v['paid_minor']+=paid
        v['credit_notes_minor']+=credit
        v['outstanding_minor']+=due
        if i.get('due_date') and i['due_date']<today:v['overdue_minor']+=due
    return totals


async def prior_request(collection,cid,user,key,body):
    if not key or not 8<=len(key)<=120:fail(422,'IDEMPOTENCY_REQUIRED','A valid request identifier is required.')
    request_key=digest(cid+':'+user['id']+':'+key)
    request_hash=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
    old=await db[collection].find_one({'request_key':request_key,'customer_id':cid},{'_id':0})
    if old and old.get('request_hash')!=request_hash:fail(409,'REQUEST_CONFLICT','This request identifier was used for different details.')
    return old,request_key,request_hash

@router.get('/invoices/{invoice_id}/pdf')
async def customer_invoice_pdf(cid: str, invoice_id: str, language: str='en', user=Depends(current_user)):
    await authorize(user, cid, 'finance.read')
    from core import rate_limit
    await rate_limit('invoice-pdf:' + user['id'], 30, 60)
    row = await db.invoices.find_one({'id': invoice_id, 'customer_id': cid}, {'_id': 0})
    if not row:
        fail(404, 'INVOICE_DOCUMENT_NOT_FOUND', 'Issued invoice document not found.')
    return invoice_pdf_response(row, language)


@router.get('/credit-notes/{note_id}/pdf')
async def customer_credit_note_pdf(cid:str,note_id:str,language:str='en',user=Depends(current_user)):
    await authorize(user,cid,'finance.read')
    from core import rate_limit
    await rate_limit('credit-pdf:'+user['id'],30,60)
    row=await db.credit_notes.find_one({'id':note_id,'customer_id':cid,'status':'issued'},{'_id':0})
    if not row:fail(404,'CREDIT_NOTE_NOT_FOUND','Credit note not found.')
    return credit_note_pdf_response(row,language)


@router.get('',response_model=Result)
async def finance(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'finance.read')
    rows={}
    for name in ('invoices','payments','credit_notes','funding_requests','wallet_entries'):
        query={'customer_id':cid};projection={'_id':0,'request_hash':0,'request_key':0}
        if not staff(user):
            projection.update(notes=0,internal_notes=0,reason=0,created_by=0,reviewed_by=0)
            if name=='funding_requests':rows[name]=[];continue
            if name=='invoices':
                query['status']={'$in':['issued','paid','partially_paid','overdue']}
                projection.update(tax_review=0,provider_tax_evidence=0,issued_by=0)
            if name=='payments':query['status']={'$in':['posted','confirmed']}
            if name=='credit_notes':
                query['status']='issued'
                projection.update(tax_review=0,provider_refund_id=0,issued_by=0,shop_refund_id=0)
        rows[name]=await db[name].find(query,projection).sort('created_at',-1).limit(200).to_list(200)
    # Receipt history is read-only and separate from invoices, payments and ledger totals.
    receipts=await db.pos_receipts.find({'customer_id':cid},{'_id':0,'id':1,'receipt_no':1,'issued_at':1,
        'currency':1,'amount_total_minor':1,'tax_minor':1,'subtotal_minor':1,'payment_method':1,
        'lines.name':1,'lines.quantity':1,'lines.unit_price_minor':1,'lines.total_minor':1}
        ).sort('issued_at',-1).limit(100).to_list(100)
    rows['pos_receipts']=receipts
    invoice_ids=[item['id'] for item in rows.get('invoices',[])]
    if invoice_ids:
        links=await db.payment_links.find({
            'customer_id':cid,'invoice_id':{'$in':invoice_ids},
            'provider':{'$in':['stripe','revolut']},
            'status':'paid','payment_status':'paid','verified_at':{'$type':'string'},
        },{'_id':0,'id':1,'invoice_id':1,'provider':1,'amount_minor':1,'currency':1,'verified_at':1}
        ).sort('verified_at',-1).limit(1000).to_list(1000)
        by_invoice={}
        for link in links:
            amount=link.get('amount_minor')
            if type(amount) is not int or amount<=0:continue
            by_invoice.setdefault(link['invoice_id'],[]).append({
                'payment_link_id':link['id'],
                'provider':link['provider'],
                'provider_name':'Revolut Business' if link['provider']=='revolut' else 'Stripe',
                'amount_minor':amount,'currency':link.get('currency','EUR'),
                'verified_at':link['verified_at'],
            })
        for invoice in rows['invoices']:
            invoice['payment_methods']=by_invoice.get(invoice['id'],[])
    if staff(user):
        rows['credit_policy']=await db.shop_settings.find_one({'id':credit_key(cid)},
            {'_id':0,'limits':1,'revision':1}) or {'limits':{},'revision':0}
    return {**rows,'wallet':await wallet_totals(cid),'totals_by_currency':await accounting_totals(cid),'posting_enabled':False,'gate':'Financial posting and invoice issue require approved tax/wallet rules and transaction-capable infrastructure.'}

async def draft_invoice(cid,body,user,key):
    data=body.model_dump();old,rkey,rhash=await prior_request('invoices',cid,user,key,data)
    if old:return old
    if body.due_date:
        try:datetime.fromisoformat(body.due_date)
        except ValueError:fail(422,'INVALID_DATE','Enter a valid due date.')
    lines=[]
    for line in data.pop('lines'):
        subtotal=line['quantity']*line['unit_price_minor']-line['discount_minor']
        if subtotal<0:fail(422,'INVALID_DISCOUNT','Line discount exceeds the line amount.')
        lines.append({**line,'subtotal_minor':subtotal,'tax_minor':None,'total_minor':None})
    row=document(**data,lines=lines,customer_id=cid,status='draft',revision=1,tax_status='pending_review',subtotal_minor=sum(i['subtotal_minor'] for i in lines),amount_total_minor=None,invoice_no=None,created_by=user['id'],request_key=rkey,request_hash=rhash)
    await db.invoices.insert_one(row.copy());await audit(user,'invoice.draft_created','invoice',row['id'],after={'customer_id':cid})
    await emit_business_notice('invoice.draft_created',cid,row['id'])
    return row

@router.post('/invoices',response_model=Result)
async def invoice(cid:str,body:InvoiceDraft,user=Depends(current_user),key:str|None=Header(default=None,alias='Idempotency-Key')):
    await authorize(user,cid,'finance.write');return await draft_invoice(cid,body,user,key)

@router.post('/wallet-requests',response_model=Result)
async def request_tokens(cid:str,body:WalletRequest,user=Depends(current_user),key:str|None=Header(default=None,alias='Idempotency-Key')):
    c=await authorize(user,cid,'finance.write')
    if c['status']!='active' or c.get('wallet_enabled') is False:fail(403,'WALLET_DISABLED','New wallet requests are disabled for this customer.')
    try:datetime.fromisoformat(body.transaction_date)
    except ValueError:fail(422,'INVALID_DATE','Enter a valid transaction date.')
    data=body.model_dump();old,rkey,rhash=await prior_request('funding_requests',cid,user,key,data)
    if old:return old
    adjustment=body.payment_source in ('internal_adjustment','promotional_credit','refund_reversal')
    if adjustment and body.method!='not_applicable':fail(422,'INVALID_METHOD','Adjustments and promotional credits must not invent a payment method.')
    if not adjustment and body.method=='not_applicable':fail(422,'METHOD_REQUIRED','Select the actual payment method.')
    if body.invoice_decision=='link':
        if not body.invoice_id or not await db.invoices.find_one({'id':body.invoice_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Invoice not found for this customer.')
    if body.invoice_decision=='existing_payment':
        if not body.payment_id or not await db.payments.find_one({'id':body.payment_id,'customer_id':cid,'status':{'$in':['posted','confirmed']}},{'_id':0,'id':1}):fail(409,'PAYMENT_NOT_VERIFIED','A confirmed payment belonging to this customer is required.')
    if body.invoice_decision=='create':
        inv=await draft_invoice(cid,InvoiceDraft(lines=[{'description':'Wallet token funding request','quantity':body.amount_tokens,'unit_price_minor':100}]),user,key+':invoice')
        data['invoice_id']=inv['id']
    row=document(**data,customer_id=cid,customer_name=c['business_name'],currency='EUR',amount_minor=body.amount_tokens*100,conversion_rate=1,status='awaiting_policy_review',payment_status='not_applicable' if adjustment else 'unverified',created_by=user['id'],request_key=rkey,request_hash=rhash)
    await db.funding_requests.insert_one(row.copy());await audit(user,'wallet.credit_requested','funding',row['id'],after={'customer_id':cid,'amount_tokens':body.amount_tokens,'invoice_decision':body.invoice_decision})
    await emit_business_notice('wallet.credit_requested',cid,row['id'])
    return row

@router.post('/payments',response_model=Result)
async def payment(cid:str,body:PaymentRequest,user=Depends(current_user),key:str|None=Header(default=None,alias='Idempotency-Key')):
    await authorize(user,cid,'finance.write')
    try:datetime.fromisoformat(body.payment_date)
    except ValueError:fail(422,'INVALID_DATE','Enter a valid payment date.')
    data=body.model_dump();old,rkey,rhash=await prior_request('payments',cid,user,key,data)
    if old:return old
    if body.invoice_id and not await db.invoices.find_one({'id':body.invoice_id,'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Invoice not found.')
    row=document(**data,customer_id=cid,status='pending_verification',created_by=user['id'],request_key=rkey,request_hash=rhash)
    await db.payments.insert_one(row.copy());await audit(user,'payment.review_requested','payment',row['id'],after={'customer_id':cid})
    await emit_business_notice('payment.review_requested',cid,row['id'])
    return row

@router.get('/wallet.csv')
async def export_wallet(cid:str,user=Depends(current_user)):
    await authorize(user,cid,'finance.read')
    output=io.StringIO();w=csv.writer(output);w.writerow(['Timestamp','Type','Tokens','Reference','Actor','Reason'])
    async for row in db.wallet_entries.find({'customer_id':cid},{'_id':0}).sort('created_at',1):
        values=[str(row.get(k,'')) for k in ('created_at','type','amount_tokens','reference_id','created_by','reason')]
        w.writerow(["'"+v if v.startswith(('=','+','-','@','\t','\r')) else v for v in values])
    await audit(user,'wallet.exported','customer',cid)
    return Response('\ufeff'+output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=wallet.csv'})
