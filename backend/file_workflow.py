from fastapi import APIRouter,Depends
from pydantic import Field
from typing import Literal
from core import db,Input,Result,document,now,fail,require,audit,event,transaction,scoped_rows,staff,customer_record
from auth import current_user
from finance_files import order_detail

router=APIRouter()

@router.get('/file-orders/{id}/history',response_model=list[Result])
async def file_history(id:str,user=Depends(current_user)):
    order=await order_detail(id,user)
    ids=[id]+[a['id'] for a in order.get('assets',[])]
    return await db.audit_events.find({'entity_id':{'$in':ids},'action':{'$regex':'^(file_order\\.|file\\.|wallet\\.)'}},{'_id':0,'id':1,'created_at':1,'actor_user_id':1,'actor_name':1,'action':1,'entity_type':1,'entity_id':1}).sort('created_at',-1).limit(300).to_list(300)

@router.post('/file-orders/{id}/claim',response_model=Result)
async def claim(id:str,user=Depends(current_user)):
    await require(user,'file.write');order=await order_detail(id,user)
    if order['status'] not in ('submitted','working'):fail(409,'ORDER_NOT_FUNDED','Only submitted, funded work can be assigned.')
    await db.file_orders.update_one({'id':id,'status':order['status']},{'$set':{'status':'working','assigned_user_id':user['id'],'updated_at':now()}})
    await audit(user,'file_order.assigned','file_order',id);return await order_detail(id,user)

class Fulfil(Input):
    item_id:str
    asset_id:str
    note:str=Field(min_length=3,max_length=2000)

@router.post('/file-orders/{id}/fulfil',response_model=Result)
async def fulfil(id:str,body:Fulfil,user=Depends(current_user)):
    await require(user,'file.write');order=await order_detail(id,user)
    if order.get('assigned_user_id')!=user['id']:fail(403,'ASSIGNMENT_REQUIRED','Only the assigned technician can deliver this work.')
    asset=await db.file_assets.find_one({'id':body.asset_id,'order_id':id,'customer_id':order['customer_id'],'role':'output','status':'clean','is_deleted':False},{'_id':0})
    if not asset:fail(409,'CLEAN_OUTPUT_REQUIRED','A clean output file linked to this order is required.')
    async def commit(session):
        current=await db.file_orders.find_one({'id':id},{'_id':0},session=session)
        clean=await db.file_assets.find_one({'id':body.asset_id,'order_id':id,'customer_id':current['customer_id'],'role':'output','status':'clean','is_deleted':False},{'_id':0,'id':1},session=session)
        if not clean:fail(409,'CLEAN_OUTPUT_REQUIRED','Output clearance changed. Review the file again.')
        item=next((i for i in current['items'] if i['id']==body.item_id),None)
        if not item:fail(404,'NOT_FOUND','Order item not found.')
        if item.get('state')=='fulfilled':return {'ok':True,'already_fulfilled':True}
        if current['status'] not in ('submitted','working','partially_fulfilled') or item.get('state')=='cancelled':fail(409,'INVALID_STATE','This item cannot be delivered.')
        price=item['token_price'];cid=current['customer_id']
        w=await db.wallets.update_one({'customer_id':cid,'reserved':{'$gte':price}},{'$inc':{'reserved':-price,'record_version':1}},session=session)
        if not w.matched_count:fail(409,'RESERVATION_MISMATCH','The wallet reservation does not match this order.')
        # Clear the hold AND post its debit; available remains unchanged, journal reconciles.
        for kind in ('release','debit'):
            await db.wallet_entries.insert_one(document(customer_id=cid,type=kind,amount_tokens=price,reference_id=id,item_id=item['id'],idempotency_key=f'capture:{kind}:{id}:{item["id"]}',created_by=user['id']),session=session)
        items=[{**i,'state':'fulfilled','captured_tokens':price,'refunded_tokens':0,'delivery_asset_id':body.asset_id,'fulfilled_at':now()} if i['id']==body.item_id else i for i in current['items']]
        complete=all(i.get('state') in ('fulfilled','cancelled') for i in items)
        await db.file_orders.update_one({'id':id},{'$set':{'items':items,'status':'fulfilled' if complete else 'partially_fulfilled','updated_at':now()}},session=session)
        await audit(user,'file_order.item_fulfilled','file_order',id,after={'item_id':body.item_id,'tokens':price,'note':body.note},session=session)
        await event('file_order.item_delivered',cid,id,session)
        return {'ok':True,'item_id':body.item_id}
    return await transaction(commit)

class Cancellation(Input):
    reason:str=Field(min_length=3,max_length=2000)

@router.post('/file-orders/{id}/cancel',response_model=Result)
async def cancel(id:str,body:Cancellation,user=Depends(current_user)):
    order=await order_detail(id,user)
    if staff(user):await require(user,'file.write')
    if order['status']=='draft':
        changed=await db.file_orders.update_one({'id':id,'status':'draft'},{'$set':{'status':'cancelled','cancel_reason':body.reason,'updated_at':now()}})
        if not changed.modified_count:fail(409,'INVALID_STATE','Order state changed. Reload before cancelling.')
        await audit(user,'file_order.draft_cancelled','file_order',id);return {'ok':True}
    async def commit(session):
        current=await db.file_orders.find_one({'id':id},{'_id':0},session=session)
        if current['status']=='cancelled':return {'ok':True}
        remaining=[i for i in current['items'] if i.get('state') not in ('fulfilled','cancelled')]
        if not remaining:fail(409,'NOT_CANCELLABLE','Delivered items require the approved refund workflow.')
        amount=sum(i['token_price'] for i in remaining);cid=current['customer_id']
        result=await db.wallets.update_one({'customer_id':cid,'reserved':{'$gte':amount}},{'$inc':{'reserved':-amount,'available':amount,'record_version':1}},session=session)
        if not result.matched_count:fail(409,'RESERVATION_MISMATCH','The reservation could not be reconciled.')
        await db.wallet_entries.insert_one(document(customer_id=cid,type='release',amount_tokens=amount,reference_id=id,idempotency_key='cancel:'+id,created_by=user['id'],reason=body.reason),session=session)
        items=[{**i,'state':'cancelled'} if i in remaining else i for i in current['items']]
        await db.file_orders.update_one({'id':id},{'$set':{'items':items,'status':'partially_fulfilled' if any(i.get('state')=='fulfilled' for i in items) else 'cancelled','cancel_reason':body.reason}},session=session)
        await audit(user,'file_order.cancelled','file_order',id,after={'released_tokens':amount,'reason':body.reason},session=session)
        return {'ok':True,'released_tokens':amount}
    return await transaction(commit)

class Refund(Input):
    item_id:str
    amount_tokens:int=Field(gt=0,le=100000)
    reason:str=Field(min_length=5,max_length=2000)

@router.post('/file-orders/{id}/refunds',response_model=Result)
async def request_refund(id:str,body:Refund,user=Depends(current_user)):
    order=await order_detail(id,user)
    item=next((i for i in order['items'] if i['id']==body.item_id),None)
    if not item or item.get('state')!='fulfilled':fail(409,'NOT_FULFILLED','Only delivered items can be refunded.')
    if body.amount_tokens>item.get('captured_tokens',0)-item.get('refunded_tokens',0):fail(422,'REFUND_EXCEEDED','The refund exceeds the unrefunded captured tokens.')
    row=document(**body.model_dump(),order_id=id,customer_id=order['customer_id'],status='pending',created_by=user['id'])
    await db.refund_requests.insert_one(row.copy());await audit(user,'wallet.refund_requested','refund',row['id']);return row

@router.get('/finance/refunds',response_model=list[Result])
async def refunds(user=Depends(current_user)):return await scoped_rows(user,'refund_requests','finance.read')

class RefundDecision(Input):
    action:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=2000)

@router.post('/finance/refunds/{id}/decision',response_model=Result)
async def decide_refund(id:str,body:RefundDecision,user=Depends(current_user)):
    await require(user,'finance.approve')
    rows=await scoped_rows(user,'refund_requests','finance.read',{'id':id},1)
    if not rows:fail(404,'NOT_FOUND','Refund not found.')
    refund=rows[0]
    if refund['created_by']==user['id']:fail(403,'SELF_APPROVAL','A different Finance reviewer must decide this request.')
    if not user['_session'].get('mfa_verified'):fail(403,'MFA_REQUIRED','MFA is required.')
    if body.action=='reject':
        r=await db.refund_requests.update_one({'id':id,'status':'pending'},{'$set':{'status':'rejected','decision_reason':body.reason,'reviewed_by':user['id']}})
        if not r.modified_count:fail(409,'INVALID_STATE','This request is no longer pending.')
        await audit(user,'wallet.refund_rejected','refund',id);return {'ok':True}
    async def commit(session):
        r=await db.refund_requests.find_one({'id':id},{'_id':0},session=session)
        if r['status']=='approved':return {'ok':True,'already_approved':True}
        if r['status']!='pending':fail(409,'INVALID_STATE','Request is not pending.')
        order=await db.file_orders.find_one({'id':r['order_id'],'customer_id':r['customer_id']},{'_id':0},session=session)
        item=next((i for i in order['items'] if i['id']==r['item_id']),None)
        if not item or r['amount_tokens']>item.get('captured_tokens',0)-item.get('refunded_tokens',0):fail(409,'REFUND_EXCEEDED','The item has insufficient refundable tokens.')
        amount=r['amount_tokens'];cid=r['customer_id']
        await db.wallets.update_one({'customer_id':cid},{'$inc':{'available':amount,'record_version':1}},session=session)
        await db.wallet_entries.insert_one(document(customer_id=cid,type='refund',amount_tokens=amount,reference_id=r['order_id'],item_id=r['item_id'],idempotency_key='refund:'+id,created_by=user['id'],reason=body.reason),session=session)
        items=[{**i,'refunded_tokens':i.get('refunded_tokens',0)+amount} if i['id']==r['item_id'] else i for i in order['items']]
        await db.file_orders.update_one({'id':order['id']},{'$set':{'items':items}},session=session)
        await db.refund_requests.update_one({'id':id},{'$set':{'status':'approved','reviewed_by':user['id'],'decision_reason':body.reason,'reviewed_at':now()}},session=session)
        await audit(user,'wallet.refund_approved','refund',id,after={'tokens':amount,'reason':body.reason},session=session)
        return {'ok':True,'refunded_tokens':amount}
    return await transaction(commit)