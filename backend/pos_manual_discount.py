"""Manager-approved price reductions for one exact POS cart revision."""
from typing import Literal
from pydantic import Field,model_validator
from core import Input,db,now,fail,audit,transaction
from shop_promotions import calculate_discount

class ManualRequest(Input):
    revision:int=Field(strict=True,ge=1)
    kind:Literal['percentage','fixed','unit_override']
    value:int=Field(strict=True,ge=1,le=10000000000)
    line_id:str|None=Field(default=None,min_length=1,max_length=100)
    reason:str=Field(min_length=5,max_length=500)

    @model_validator(mode='after')
    def target(self):
        if (self.kind=='unit_override')!=bool(self.line_id) or self.kind=='percentage' and self.value>9500:
            raise ValueError('Invalid discount type or target.')
        return self

class ManualReview(Input):
    revision:int=Field(strict=True,ge=1)
    decision:Literal['approve','reject']
    reason:str=Field(min_length=5,max_length=500)

class ManualRemove(Input):
    revision:int=Field(strict=True,ge=1)

async def policy(session):
    gate=await db.launch_approvals.find_one({'gate':'pos_manual_discount','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''},'discount_tax_basis':'before_tax_calculation'},{'_id':0},session=session)
    if not gate or type(gate.get('maximum_discount_basis_points')) is not int or not 1<=gate['maximum_discount_basis_points']<=9500:
        fail(503,'POS_MANUAL_DISCOUNT_GATED','Approved manual discount limits and tax treatment are required.')
    return gate

def amounts(lines,request,gate):
    if not lines or any(type(x.get('unit_price_minor')) is not int or x['unit_price_minor']<=0
            or type(x.get('quantity')) is not int or x['quantity']<=0 for x in lines):
        fail(409,'POS_DISCOUNT_INVALID','Cart prices require review.')
    base=[x['unit_price_minor']*x['quantity'] for x in lines]
    if request['kind']=='unit_override':
        idx=next((i for i,x in enumerate(lines) if x['id']==request['line_id']),None)
        if idx is None or request['value']>=lines[idx]['unit_price_minor']:
            fail(422,'POS_OVERRIDE_INVALID','Choose a lower positive unit price for an existing line.')
        discounts=[0]*len(lines)
        discounts[idx]=(lines[idx]['unit_price_minor']-request['value'])*lines[idx]['quantity']
    else:
        if request['kind']=='percentage' and request['value']>gate['maximum_discount_basis_points']:
            fail(422,'POS_DISCOUNT_LIMIT','Requested percentage exceeds the approved limit.')
        values=[{'price_minor':x['unit_price_minor'],'quantity':x['quantity'],
            'price_source':x.get('price_source'),'promotion_eligible':True} for x in lines]
        result,total=calculate_discount(values,{'discount_type':request['kind'],'value':request['value'],
            'minimum_order_minor':0,'combinable':True})
        if request['kind']=='fixed' and total!=request['value']:
            fail(422,'POS_DISCOUNT_LIMIT','Requested amount exceeds eligible sale value.')
        discounts=[x['discount_minor'] for x in result]
    if not any(discounts) or any(d<0 or d>=b or d*10000>b*gate['maximum_discount_basis_points']
            for d,b in zip(discounts,base)):
        fail(422,'POS_DISCOUNT_LIMIT','Each line must retain a positive amount within the approved discount limit.')
    if any(x.get('price_source')=='promotion' for x in lines) and gate.get('allow_promotional_price_combination') is not True:
        fail(422,'POS_DISCOUNT_COMBINATION','Manual discounts cannot be combined with promotional prices.')
    return discounts

async def request_discount(cart_id,body,user):
    async def commit(session):
        query={'id':cart_id,'cashier_user_id':user['id'],'status':'draft','revision':body.revision}
        cart=await db.pos_carts.find_one(query,{'_id':0},session=session)
        if not cart:fail(409,'POS_CART_CHANGED','Reload the current sale draft.')
        if cart.get('coupon_code'):fail(409,'POS_DISCOUNT_COMBINATION','Remove the coupon before requesting a manual discount.')
        if not await db.pos_shifts.find_one({'id':cart['shift_id'],'cashier_user_id':user['id'],'status':'open'}, {'_id':0,'id':1},session=session):
            fail(409,'POS_SHIFT_CHANGED','Open shift required.')
        gate=await policy(session)
        request={**body.model_dump(exclude={'revision'}),'status':'requested','requested_by':user['id'],
            'requested_at':now(),'bound_revision':body.revision+1}
        request['discount_minor']=sum(amounts(cart['lines'],request,gate))
        changed=await db.pos_carts.update_one(query,{'$set':{'manual_discount':request,'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Cart changed.')
        await audit(user,'pos.manual_discount_requested','pos_cart',cart_id,after=request,session=session)
        return {**cart,'manual_discount':request,'revision':body.revision+1}
    return await transaction(commit)

async def review_discount(cart_id,body,user):
    async def commit(session):
        query={'id':cart_id,'status':'draft','revision':body.revision,'manual_discount.status':'requested',
            'manual_discount.bound_revision':body.revision}
        cart=await db.pos_carts.find_one(query,{'_id':0},session=session)
        if not cart:fail(409,'POS_DISCOUNT_CHANGED','Discount request changed; reload.')
        req=cart['manual_discount']
        if req['requested_by']==user['id'] or cart['cashier_user_id']==user['id']:
            fail(403,'SELF_APPROVAL','A different manager must review the discount.')
        if body.decision=='approve':
            gate=await policy(session)
            if cart.get('coupon_code') or sum(amounts(cart['lines'],req,gate))!=req['discount_minor']:
                fail(409,'POS_DISCOUNT_CHANGED','Discount calculation changed.')
        values={**req,'status':'approved' if body.decision=='approve' else 'rejected',
            'reviewed_by':user['id'],'reviewed_at':now(),'review_reason':body.reason,'bound_revision':body.revision+1}
        changed=await db.pos_carts.update_one(query,{'$set':{'manual_discount':values,'updated_at':now()},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_DISCOUNT_CHANGED','Discount request changed.')
        await audit(user,'pos.manual_discount_'+values['status'],'pos_cart',cart_id,after=values,session=session)
        return {'id':cart_id,'revision':body.revision+1,'manual_discount':values}
    return await transaction(commit)

async def remove_discount(cart_id,body,user):
    async def commit(session):
        query={'id':cart_id,'cashier_user_id':user['id'],'status':'draft','revision':body.revision}
        cart=await db.pos_carts.find_one(query,{'_id':0},session=session)
        if not cart:fail(409,'POS_CART_CHANGED','Reload the current sale draft.')
        if not cart.get('manual_discount'):return cart
        changed=await db.pos_carts.update_one(query,{'$unset':{'manual_discount':''},'$inc':{'revision':1},'$set':{'updated_at':now()}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Cart changed.')
        await audit(user,'pos.manual_discount_removed','pos_cart',cart_id,before=cart['manual_discount'],session=session)
        cart.pop('manual_discount',None)
        cart['revision']+=1
        return cart
    return await transaction(commit)

async def approved_amounts(cart,lines,session):
    request=cart.get('manual_discount')
    if not request:return None
    if request.get('status')=='rejected':return None
    if (request.get('status')!='approved' or request.get('bound_revision')!=cart['revision']
            or not request.get('reviewed_by') or request['reviewed_by']==cart['cashier_user_id']
            or request['reviewed_by']==request['requested_by'] or cart.get('coupon_code')):
        fail(409,'POS_DISCOUNT_APPROVAL_REQUIRED','Approve the current discount request or remove it.')
    gate=await policy(session)
    result=amounts(lines,request,gate)
    if sum(result)!=request['discount_minor']:
        fail(409,'POS_DISCOUNT_CHANGED','Approved discount amount changed.')
    return result
