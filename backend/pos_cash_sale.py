"""Online-only POS cash settlement; no external payment calls in transactions."""
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import UUID
import re
from pydantic import Field
from core import Input,db,document,now,fail,audit,transaction,digest
from shop_inventory import stock_key
from pos_customer import customer_context
from shop_pricing import resolve_price
from shop_promotions import apply_coupon, reserve_coupon, set_claim_status
from pos_manual_discount import approved_amounts

CASH_GATES={'pos_cyprus_vat','pos_hardware','pos_receipt_archive','pos_accounting','pos_cash_checkout',
    'wallet_policy','tax_policy','lawful_catalog'}


class CashQuote(Input):
    revision:int=Field(strict=True,ge=1)


class CashFinalize(CashQuote):
    request_id:UUID
    quote_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_total_minor:int=Field(strict=True,gt=0,le=10000000000)
    tendered_minor:int=Field(strict=True,gt=0,le=10000000000)


def line_tax(quantity,unit,rate,inclusive):
    if any(type(x) is not int for x in (quantity,unit,rate)) or not 1<=quantity<=10000 or unit<=0 or not 0<=rate<=10000 or type(inclusive) is not bool:
        fail(409,'POS_TAX_RULE_INVALID','Approved line tax configuration is invalid.')
    base=quantity*unit
    if inclusive:
        tax=(base*rate+(10000+rate)//2)//(10000+rate)
        return base-tax,tax,base
    tax=(base*rate+5000)//10000
    return base,tax,base+tax


async def _configuration(session):
    gates=await db.launch_approvals.find({'gate':{'$in':list(CASH_GATES)},'status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0},session=session).limit(30).to_list(30)
    by_gate={row['gate']:row for row in gates}
    if set(by_gate)!=CASH_GATES or len(gates)!=len(CASH_GATES):
        fail(503,'POS_RELEASE_GATED','Cash finalization requires approved POS, tax, archive and accounting configuration.')
    tax=by_gate['pos_cyprus_vat']
    rules=tax.get('pos_tax_rules')
    issuer=by_gate['pos_receipt_archive'].get('issuer_snapshot')
    today=datetime.now(ZoneInfo('Europe/Nicosia')).date().isoformat()
    if not isinstance(rules,dict) or not rules or not isinstance(issuer,dict) or any(not isinstance(issuer.get(k),str) or not issuer[k].strip() for k in ('legal_name','address','vat_number','country_code')) or issuer['country_code']!='CY':
        fail(503,'POS_CONFIGURATION_REQUIRED','Configure approved receipt identity and effective tax rules.')
    if tax.get('rounding')!='line_half_up' or not isinstance(tax.get('effective_from'),str) or tax['effective_from']>today or not isinstance(tax.get('effective_until'),str) or tax['effective_until']<today:
        fail(503,'POS_TAX_RULE_INVALID','An effective accountant-approved line rounding policy is required.')
    return rules,issuer,tax['evidence_reference']


async def _cart_context(cart_id,user,revision,session):
    cart=await db.pos_carts.find_one({'id':cart_id,'cashier_user_id':user['id'],'status':'draft','revision':revision},{'_id':0},session=session)
    if not cart:fail(409,'POS_CART_CHANGED','Reload the current sale draft.')
    if not cart.get('lines') or cart.get('currency')!='EUR':
        fail(409,'POS_CASH_CART_UNSUPPORTED','Use a nonempty EUR retail cart.')
    if cart.get('customer_id'):
        customer,dealer_id=await customer_context(user,cart['customer_id'],session,settle=True)
        if customer!=cart.get('customer_snapshot') or dealer_id!=cart.get('dealer_org_id'):
            fail(409,'POS_CUSTOMER_CHANGED','Select the customer again to refresh the account and pricing context.')
    shift=await db.pos_shifts.find_one({'id':cart['shift_id'],'terminal_id':cart['terminal_id'],
        'cashier_user_id':user['id'],'status':'open'},{'_id':0},session=session)
    terminal=await db.pos_terminals.find_one({'id':cart['terminal_id'],'status':'active'},{'_id':0},session=session)
    if not shift or not terminal:fail(409,'POS_SHIFT_NOT_FOUND','Open cashier shift and active terminal required.')
    location=await db.inventory_locations.find_one({'id':terminal.get('inventory_location_id','main'),'status':'active'},{'_id':0},session=session)
    if not location:fail(409,'INVENTORY_LOCATION_INACTIVE','Receiving location is unavailable.')
    return cart,shift,terminal,location


async def _priced_lines(cart,rules,session,lock=False):
    lines=[]
    coupon_inputs=[]
    seen=set()
    for line in cart['lines']:
        product=await db.products.find_one({'id':line['product_id'],'status':'published','purchase_mode':'purchase',
            'product_type':{'$in':['physical','accessory']}},{'_id':0},session=session)
        publication=(product or {}).get('publication')
        if not product or not isinstance(publication,dict) or publication.get('purchase_mode')!='purchase':
            fail(409,'POS_PRODUCT_UNAVAILABLE','Only published physical retail products can be finalized.')
        variant_id=line.get('variant_id')
        current=next((v for v in product.get('variants',[]) if v.get('id')==variant_id and v.get('status','active')=='active'),None) if variant_id else product
        published=next((v for v in publication.get('variants',[]) if v.get('id')==variant_id and v.get('status','active')=='active'),None) if variant_id else publication
        if not current or not published or current.get('stock_tracking') is not True or published.get('stock_tracking') is not True:
            fail(409,'POS_STOCK_REQUIRED','Only tracked stock can be finalized.')
        if cart.get('customer_id'):
            if current.get('price_minor')!=published.get('price_minor'):
                fail(409,'POS_PRICE_CHANGED','Published product price changed.')
            price=await resolve_price(product,current if variant_id else None,line['quantity'],
                cart['customer_id'],cart.get('dealer_org_id'),session=session)
            unit=price['unit_price_minor']
            if (price['currency']!='EUR' or type(unit) is not int or unit<=0
                    or unit!=line.get('unit_price_minor') or price['price_source']!=line.get('price_source')
                    or price.get('rule_id')!=line.get('price_rule_id') or line.get('discount_minor',0)!=0):
                fail(409,'POS_PRICE_CHANGED','Refresh the approved customer price before collecting payment.')
        else:
            unit=current.get('price_minor')
            if (unit!=published.get('price_minor') or unit!=line.get('unit_price_minor') or line.get('price_rule_id')
                    or line.get('discount_minor',0)!=0 or line.get('price_source')!='retail'):
                fail(409,'POS_PRICE_CHANGED','Refresh retail price; discounts and special price rules need a reviewed checkout path.')
            if await db.price_rules.find_one({'status':'active','approved_by':{'$type':'string'},
                'starts_at':{'$lte':now()},'ends_at':{'$gt':now()},'minimum_quantity':{'$lte':line['quantity']},
                'currency':'EUR','scope':{'$nin':['customer','dealer','tier']},
                '$and':[{'$or':[{'product_id':product['id']},{'product_id':None},{'product_id':''}]},
                    {'$or':[{'category_id':{'$in':product.get('category_ids',[])}},{'category_id':None},{'category_id':''}]}]},
                {'_id':0,'id':1},session=session):
                fail(409,'POS_PRICE_CHANGED','Active special pricing requires review before cash finalization.')
        category=product.get('tax_category_id')
        rule=rules.get(category) if isinstance(category,str) else None
        inclusive=product.get('price_includes_tax',False)
        if not isinstance(rule,dict) or category!=line.get('tax_category_id') or inclusive!=line.get('price_includes_tax') or rule.get('price_includes_tax') is not inclusive or not isinstance(rule.get('treatment'),str) or not rule['treatment'].strip():
            fail(409,'POS_TAX_RULE_REQUIRED','Every item requires an approved matching tax rule.')
        net,tax,gross=line_tax(line['quantity'],unit,rule.get('rate_basis_points'),inclusive)
        key=stock_key(product['id'],variant_id)
        if key in seen:fail(409,'POS_DUPLICATE_LINE','Duplicate stock line.')
        seen.add(key)
        if lock:
            changed=await db.products.update_one({'id':product['id'],'revision':product.get('revision'),'status':'published'},
                {'$inc':{'inventory_revision':1}},session=session)
            if not changed.modified_count:fail(409,'POS_PRODUCT_CHANGED','Product changed.')
        lines.append({**line,'stock_key':key,'subtotal_minor':net,'tax_minor':tax,'total_minor':gross,
            'tax_treatment':rule['treatment'],'rate_basis_points':rule['rate_basis_points']})
        coupon_inputs.append({'product_id':product['id'],'price_minor':unit,'quantity':line['quantity'],
            'currency':'EUR','price_source':line['price_source'],'category_ids':product.get('category_ids',[]),
            'brand_id':product.get('brand_id'),'product_type':product.get('product_type'),
            'featured':publication.get('featured',False)})
    promotion=None
    discounts=await approved_amounts(cart,lines,session)
    if cart.get('coupon_code'):
        gate=await db.launch_approvals.find_one({'gate':'pos_coupon_checkout','status':'approved',
            'evidence_reference':{'$type':'string','$ne':''},'discount_tax_basis':'before_tax_calculation'},{'_id':0},session=session)
        if not gate:fail(503,'POS_COUPON_GATED','Approved coupon tax treatment is required.')
        customer_type='dealer' if cart.get('dealer_org_id') else (cart.get('customer_snapshot') or {}).get('customer_type')
        discounted, result=await apply_coupon(coupon_inputs,cart['coupon_code'],cart.get('customer_id'),
            customer_type,cart.get('dealer_org_id'),session=session)
        promotion=result['promotion_snapshot']
        discounts=[x['discount_minor'] for x in discounted]
        if sum(discounts)!=result['discount_minor']:
            fail(409,'POS_DISCOUNT_INVALID','Coupon total requires review.')
    if discounts is not None:
        for line,discount in zip(lines,discounts):
            base=line['quantity']*line['unit_price_minor']-discount
            if type(discount) is not int or discount<0 or base<0:
                fail(409,'POS_DISCOUNT_INVALID','Coupon discount is invalid.')
            rate=line['rate_basis_points']
            if line['price_includes_tax']:
                tax=(base*rate+(10000+rate)//2)//(10000+rate)
                net,gross=base-tax,base
            else:
                net=base
                tax=(base*rate+5000)//10000
                gross=net+tax
            line.update(discount_minor=discount,subtotal_minor=net,tax_minor=tax,total_minor=gross)
        if sum(x['discount_minor'] for x in lines)!=sum(discounts) or sum(x['total_minor'] for x in lines)<=0:
            fail(409,'POS_DISCOUNT_INVALID','Discount total requires review.')
    return lines,promotion


async def reserve_pos_coupon(sale,session):
    if sale.get('promotion_snapshot'):
        await reserve_coupon(sale['promotion_snapshot']['id'],sale.get('customer_id'),sale['id'],session=session,channel='pos')


async def settle_pos_coupon(sale,status,session):
    if not sale.get('promotion_snapshot'):return
    claim=await db.shop_promotion_claims.find_one({'order_id':sale['id'],'channel':'pos',
        'promotion_id':sale['promotion_snapshot']['id'],'customer_id':sale.get('customer_id')},{'_id':0},session=session)
    if not claim or claim.get('status') not in ('reserved',status):
        fail(409,'POS_COUPON_CLAIM_REVIEW','The reserved coupon use requires review.')
    await set_claim_status(sale['id'],status,session=session)


def _fingerprint(cart,lines,issuer,evidence,promotion=None):
    import json
    return digest(json.dumps({'id':cart['id'],'revision':cart['revision'],'lines':lines,'issuer':issuer,'tax_evidence':evidence,
        'customer_id':cart.get('customer_id'),'customer_snapshot':cart.get('customer_snapshot'),'dealer_org_id':cart.get('dealer_org_id'),'promotion':promotion,'manual_discount':cart.get('manual_discount')},
        sort_keys=True,separators=(',',':')))


async def cash_quote(cart_id,body,user):
    async def commit(session):
        rules,issuer,evidence=await _configuration(session)
        cart,shift,terminal,location=await _cart_context(cart_id,user,body.revision,session)
        lines,promotion=await _priced_lines(cart,rules,session)
        return {'cart_id':cart_id,'revision':body.revision,'currency':'EUR','lines':lines,
            'subtotal_minor':sum(x['subtotal_minor'] for x in lines),'tax_minor':sum(x['tax_minor'] for x in lines),
            'discount_minor':sum(x.get('discount_minor',0) for x in lines),'promotion_code':promotion['code'] if promotion else None,
            'amount_total_minor':sum(x['total_minor'] for x in lines),'quote_fingerprint':_fingerprint(cart,lines,issuer,evidence,promotion)}
    return await transaction(commit)


async def finalize_cash(cart_id,body,user):
    key=digest('pos-cash:'+cart_id+':'+user['id']+':'+str(body.request_id))
    fingerprint=digest(body.model_dump_json())
    async def commit(session):
        existing=await db.pos_transactions.find_one({'cart_id':cart_id,'cashier_user_id':user['id']},{'_id':0},session=session)
        if existing:
            if existing.get('request_key')!=key or existing.get('request_hash')!=fingerprint:
                fail(409,'POS_ALREADY_FINALIZED','Sale already finalized; retrieve the original receipt.')
            receipt=await db.pos_receipts.find_one({'transaction_id':existing['id']},{'_id':0},session=session)
            if not receipt:fail(409,'POS_RECEIPT_REVIEW','Receipt archive requires review.')
            return receipt
        rules,issuer,evidence=await _configuration(session)
        cart,shift,terminal,location=await _cart_context(cart_id,user,body.revision,session)
        lines,promotion=await _priced_lines(cart,rules,session,lock=True)
        total=sum(x['total_minor'] for x in lines)
        if total!=body.expected_total_minor or body.quote_fingerprint!=_fingerprint(cart,lines,issuer,evidence,promotion):
            fail(409,'POS_QUOTE_CHANGED','Review the current price and tax quote.')
        if body.tendered_minor<total:fail(422,'POS_CASH_INSUFFICIENT','Received cash is less than the sale total.')
        stamp=now()
        sale=document(cart_id=cart_id,terminal_id=terminal['id'],shift_id=shift['id'],cashier_user_id=user['id'],
            inventory_location_id=location['id'],customer_id=cart.get('customer_id'),customer_snapshot=cart.get('customer_snapshot'),
            dealer_org_id=cart.get('dealer_org_id'),lines=lines,currency='EUR',payment_method='cash',
            subtotal_minor=sum(x['subtotal_minor'] for x in lines),tax_minor=sum(x['tax_minor'] for x in lines),
            amount_total_minor=total,tendered_minor=body.tendered_minor,change_minor=body.tendered_minor-total,
            status='completed',payment_status='paid',paid_at=stamp,request_key=key,request_hash=fingerprint,
            tax_evidence_reference=evidence,accounting_status='review_required',promotion_snapshot=promotion,
            manual_discount=cart.get('manual_discount') if cart.get('manual_discount',{}).get('status')=='approved' else None,
            discount_minor=sum(x.get('discount_minor',0) for x in lines))
        await reserve_pos_coupon(sale,session)
        for line in sorted(lines,key=lambda x:x['stock_key']):
            account=await db.inventory_accounts.find_one({'stock_key':line['stock_key'],'location_id':location['id']},{'_id':0},session=session)
            if not account or account['on_hand']-account['reserved']<line['quantity']:
                fail(409,'POS_STOCK_UNAVAILABLE','Insufficient unreserved stock at the terminal location.')
            before=account['on_hand'];after=before-line['quantity']
            changed=await db.inventory_accounts.update_one({'id':account['id'],'revision':account['revision']},
                {'$set':{'on_hand':after,'updated_at':stamp,'updated_by':user['id']},'$inc':{'revision':1}},session=session)
            if not changed.modified_count:fail(409,'VERSION_CONFLICT','Stock changed.')
            await db.inventory_movements.insert_one(document(stock_key=line['stock_key'],location_id=location['id'],
                product_id=line['product_id'],variant_id=line.get('variant_id'),movement_type='pos_sale',
                quantity_delta=-line['quantity'],quantity_before=before,quantity_after=after,
                reason='Verified POS cash sale',actor_user_id=user['id'],pos_transaction_id=sale['id'],
                request_key=digest(key+':'+line['stock_key'])),session=session)
        year=datetime.now(ZoneInfo('Europe/Nicosia')).year
        series=await db.invoice_sequences.find_one({'series_id':f'POS-{year}','status':'active','year':year},{'_id':0},session=session)
        if not series:fail(503,'POS_RECEIPT_SERIES_REQUIRED','Approved active receipt series required.')
        seq=series.get('next_sequence');width=series.get('number_width');prefix=series.get('prefix')
        if type(seq) is not int or seq<1 or type(width) is not int or not 1<=width<=12 or not isinstance(prefix,str) or not re.fullmatch(r'[A-Z0-9]{1,12}',prefix):
            fail(409,'POS_RECEIPT_SERIES_INVALID','Receipt numbering requires review.')
        number=f'{prefix}-{year}-{seq:0{width}d}'
        if await db.pos_receipts.find_one({'receipt_no':number},{'_id':0,'id':1},session=session):
            fail(409,'POS_RECEIPT_SERIES_INVALID','Receipt number already exists.')
        changed=await db.invoice_sequences.update_one({'series_id':series['series_id'],'status':'active','next_sequence':seq},
            {'$inc':{'next_sequence':1}},session=session)
        if not changed.modified_count:fail(409,'VERSION_CONFLICT','Receipt series changed.')
        receipt=document(transaction_id=sale['id'],cart_id=cart_id,receipt_no=number,issued_at=stamp,issuer_snapshot=issuer,
            customer_id=cart.get('customer_id'),customer_snapshot=cart.get('customer_snapshot'),
            terminal_id=terminal['id'],terminal_name=terminal['name'],shift_id=shift['id'],cashier_user_id=user['id'],
            currency='EUR',lines=lines,subtotal_minor=sale['subtotal_minor'],tax_minor=sale['tax_minor'],
            amount_total_minor=total,payment_method='cash',tendered_minor=body.tendered_minor,change_minor=sale['change_minor'])
        receipt.update(discount_minor=sale['discount_minor'],promotion_code=promotion['code'] if promotion else None,
            discount_source='manual' if sale.get('manual_discount') else 'coupon' if promotion else None)
        sale['receipt_id']=receipt['id']
        changed=await db.pos_shifts.update_one({'id':shift['id'],'revision':shift['revision'],'status':'open'},
            {'$inc':{'cash_sales_minor':total,'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_SHIFT_CHANGED','Cashier shift changed.')
        changed=await db.pos_carts.update_one({'id':cart_id,'revision':body.revision,'status':'draft'},
            {'$set':{'status':'finalized','transaction_id':sale['id'],'receipt_id':receipt['id'],'updated_at':stamp},'$inc':{'revision':1}},session=session)
        if not changed.modified_count:fail(409,'POS_CART_CHANGED','Sale draft changed.')
        await settle_pos_coupon(sale,'redeemed',session)
        await db.pos_transactions.insert_one(sale.copy(),session=session)
        await db.pos_receipts.insert_one(receipt.copy(),session=session)
        await audit(user,'pos.cash_sale_completed','pos_transaction',sale['id'],after={'receipt_no':number,'total_minor':total},session=session)
        return receipt
    return await transaction(commit)
