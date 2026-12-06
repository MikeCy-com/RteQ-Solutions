"""Reuse CRM customer scope and approved Shop account pricing for POS."""
import re
from core import db,customer_scope,require,fail,staff
from shop_pricing import partner_contract_is_current

FIELDS={'_id':0,'id':1,'name':1,'business_name':1,'legal_name':1,'customer_type':1,
        'country_code':1,'owner_org_id':1,'status':1}

def customer_label(row):
    return {'id':row['id'],'name':row.get('business_name') or row.get('legal_name') or row.get('name') or row['id'],
        'customer_type':row.get('customer_type'),'country_code':row.get('country_code')}

async def scope_for_customer(user):
    if not staff(user):fail(403,'POS_STAFF_REQUIRED','Authorized staff are required.')
    await require(user,'customer.read')
    return await customer_scope(user,'customer.read')

async def search_customers(user,query):
    scope=await scope_for_customer(user)
    term=re.escape(query.strip())
    if len(query.strip())<2:fail(422,'POS_CUSTOMER_QUERY_REQUIRED','Enter at least two characters.')
    rows=await db.customers.find({'$and':[scope,{'status':'active','onboarding_state':{'$ne':'pending'}},
        {'$or':[{field:{'$regex':term,'$options':'i'}} for field in ('name','business_name','legal_name','id')]}]},
        FIELDS).sort('id',1).limit(25).to_list(25)
    return [customer_label(row) for row in rows]

async def customer_context(user,cid,session=None, *, settle=False):
    if not cid:return None,None
    scope=await scope_for_customer(user)
    kw={'session':session} if session is not None else {}
    row=await db.customers.find_one({'$and':[scope,{'id':cid,'status':'active','onboarding_state':{'$ne':'pending'}}]},FIELDS,**kw)
    if not row:fail(404,'POS_CUSTOMER_NOT_FOUND','Active customer not found in your CRM scope.')
    owner=row.get('owner_org_id')
    dealer_id=None
    if owner not in (None,'','rteq'):
        org=await db.organizations.find_one({'id':owner,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1,'status':1},**kw)
        profile=await db.partner_profiles.find_one({'organization_id':owner},{'_id':0},**kw)
        if not org or org.get('status') in ('disabled','archived','suspended') or not partner_contract_is_current(profile):
            fail(409,'POS_DEALER_REVIEW','The dealer relationship requires review.')
        dealer_id=owner
    if settle:
        gate=await db.launch_approvals.find_one({'gate':'pos_customer_checkout','status':'approved',
            'evidence_reference':{'$type':'string','$ne':''}},{'_id':0},**kw)
        if not gate or row.get('country_code')!='CY' or row.get('customer_type') not in gate.get('receipt_allowed_customer_types',[]):
            fail(503,'POS_CUSTOMER_CHECKOUT_GATED','The customer requires an approved local receipt and invoicing policy.')
        if dealer_id and gate.get('allow_dealer_receipts') is not True:
            fail(503,'POS_DEALER_CHECKOUT_GATED','Dealer receipt and invoicing policy requires approval.')
    return customer_label(row),dealer_id
