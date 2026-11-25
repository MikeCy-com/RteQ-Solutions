"""Staff registration queue: explicit approval or identity-reviewed link to a known CRM customer.

This is separate from existing business VAT/VIES approval and does not merge
wallets, payments, orders, entitlements, or other financial records.
"""
from typing import Literal
from fastapi import APIRouter,Depends,Query
from pydantic import Field
from core import db,client,Input,Result,now,document,fail,require,audit,staff
from auth import current_user
from notification_center import notify

router=APIRouter()

class RegistrationDecision(Input):
    action:Literal['approve','reject','link']
    reason:str=Field(min_length=10,max_length=1000)
    target_customer_id:str|None=Field(default=None,max_length=128)
    confirm_identity_verified:bool=False
    record_version:int=Field(ge=1)

async def _review_access(user):
    if not staff(user) or not set(user.get('roles',[]))&{'super_admin','admin'}:
        fail(403,'ADMIN_REQUIRED','Registration approval requires a platform administrator.')
    await require(user,'customer.read')
    await require(user,'customer.write')
    await require(user,'customer.settings.write')

async def review_row(customer_id):
    row=await db.customers.find_one({'id':customer_id,'source':'website'},
        {'_id':0,'id':1,'business_name':1,'name':1,'email':1,'customer_type':1,
         'country_code':1,'vat_number':1,'vat_validation':1,'registration_review_state':1,
         'business_approval_state':1,'created_at':1,'updated_at':1,'record_version':1,
         'status':1,'linked_to_customer_id':1})
    if not row:fail(404,'REGISTRATION_NOT_FOUND','Website registration not found.')
    return row

async def _linked_signup(customer_id):
    users=await db.users.find({'customer_ids':customer_id,'registration_source':'website'},
        {'_id':0,'id':1,'name':1,'email':1,'email_verified':1,'account_type':1,
         'registration_review_state':1,'customer_ids':1}).limit(5).to_list(5)
    return users

@router.get('/admin/registrations',response_model=Result)
async def list_registrations(state:Literal['pending','approved','rejected','linked']='pending',
                             limit:int=Query(50,ge=1,le=100),user=Depends(current_user)):
    await _review_access(user)
    query={'source':'website','registration_review_state':state}
    count=await db.customers.count_documents(query)
    rows=await db.customers.find(query,{
        '_id':0,'id':1,'business_name':1,'name':1,'email':1,'customer_type':1,
        'registration_review_state':1,'business_approval_state':1,'created_at':1,
        'record_version':1,'country_code':1,'vat_validation.state':1,
        'linked_to_customer_id':1
    }).sort('created_at',-1).limit(limit).to_list(limit)
    return {'items':rows,'total':count}

@router.get('/admin/registrations/{customer_id}',response_model=Result)
async def registration_detail(customer_id:str,user=Depends(current_user)):
    await _review_access(user)
    row=await review_row(customer_id)
    linked=await _linked_signup(customer_id)
    return {'registration':row,'signup_users':linked}

@router.get('/admin/registrations/{customer_id}/link-options',response_model=Result)
async def registration_link_options(customer_id:str,q:str=Query('',max_length=80),
                                     user=Depends(current_user)):
    await _review_access(user)
    await review_row(customer_id)
    if len(q.strip())<2:return {'items':[]}
    query={'id':{'$ne':customer_id},'status':'active',
           'onboarding_state':{'$ne':'pending'},
           'registration_review_state':{'$nin':['pending','rejected','linked']},
           '$or':[{'business_name':{'$regex':__import__('re').escape(q.strip()),'$options':'i'}},
                  {'email':{'$regex':__import__('re').escape(q.strip()),'$options':'i'}},
                  {'vat_number':{'$regex':__import__('re').escape(q.strip()),'$options':'i'}}]}
    rows=await db.customers.find(query,{
       '_id':0,'id':1,'business_name':1,'email':1,'customer_type':1,
       'business_approval_state':1,'vat_number':1
    }).sort('business_name',1).limit(20).to_list(20)
    return {'items':rows}

async def _link_identity_atomic(registration,user_row,target,operator,reason):
    # Never silently move an account that already has financial/activity records.
    # A replica set is required so the reassignment and provisional closure are atomic.
    hello=await client.admin.command('hello')
    if not (hello.get('setName') or hello.get('msg')=='isdbgrid'):
        fail(503,'TRANSACTIONS_REQUIRED','Linking existing customer profiles requires transaction-capable MongoDB.')
    async def change(tx):
        provisional=registration['id'];target_id=target['id']
        current=await db.users.find_one({'id':user_row['id'],'customer_ids':[provisional],
             'registration_review_state':'pending','email_verified':True},
             {'_id':0,'id':1},session=tx)
        if not current:fail(409,'REGISTRATION_CHANGED','Registration changed. Reload before linking.')
        target_fresh=await db.customers.find_one({'id':target_id,'status':'active',
            'onboarding_state':{'$ne':'pending'},'registration_review_state':{'$nin':['pending','rejected','linked']}},
            {'_id':0,'id':1,'customer_type':1,'business_approval_state':1},session=tx)
        if not target_fresh:fail(409,'TARGET_CHANGED','The destination customer is not available.')
        wallet=await db.wallets.find_one({'customer_id':provisional},
            {'_id':0,'available':1,'reserved':1},session=tx)
        if not wallet or wallet.get('available')!=0 or wallet.get('reserved')!=0:
            fail(409,'PROVISIONAL_WALLET_NONEMPTY','Cannot link a registration with wallet activity.')
        for collection in ('wallet_entries','checkout_orders','invoices','file_orders','tickets',
                           'payments','customer_tools','update_licenses','subscriptions'):
            if await db[collection].count_documents({'customer_id':provisional},session=tx):
                fail(409,'PROVISIONAL_HISTORY_EXISTS',
                     'Registration already has linked records. Review manually without merging history.')
        changed=await db.customers.update_one({'id':provisional,
            'registration_review_state':'pending','record_version':registration['record_version']},
            {'$set':{'registration_review_state':'linked','linked_to_customer_id':target_id,
                     'reviewed_at':now(),'reviewed_by':operator['id'],'status':'inactive',
                     'updated_at':now()},
             '$inc':{'record_version':1}},session=tx)
        if changed.modified_count!=1:fail(409,'REGISTRATION_CHANGED','Registration changed. Reload.')
        changed_user=await db.users.update_one({'id':user_row['id'],
            'registration_review_state':'pending','customer_ids':[provisional],
            'email_verified':True},
            {'$set':{'customer_ids':[target_id],'organization_id':target_id,
                'registration_review_state':'approved',
                'account_type':target_fresh.get('customer_type','individual'),
                'business_approval_state':target_fresh.get('business_approval_state','not_required'),
                'registration_linked_from_id':provisional,'updated_at':now()},
             '$inc':{'security_version':1}},session=tx)
        if changed_user.modified_count!=1:
            fail(409,'REGISTRATION_CHANGED','Registration changed. Reload.')
        return {'registration_id':provisional,'linked_to_customer_id':target_id,'state':'linked'}
    async with await client.start_session() as session:
        result=await session.with_transaction(change)
    await audit(operator,'registration.linked','customer',registration['id'],
        after={'target_customer_id':target['id'],'reason':reason})
    return result

@router.post('/admin/registrations/{customer_id}/decision',response_model=Result)
async def decide_registration(customer_id:str,body:RegistrationDecision,
                              user=Depends(current_user)):
    await _review_access(user)
    registration=await review_row(customer_id)
    if registration.get('registration_review_state')!='pending':
        fail(409,'ALREADY_REVIEWED','This registration has already been reviewed.')
    if registration.get('record_version',1)!=body.record_version:
        fail(409,'VERSION_CONFLICT','Registration changed. Refresh before deciding.')
    users=await _linked_signup(customer_id)
    if len(users)!=1 or users[0].get('customer_ids')!=[customer_id]:
        fail(409,'SIGNUP_LINK_AMBIGUOUS','Registration cannot be approved with ambiguous linked accounts.')
    signup=users[0]
    if not signup.get('email_verified') and body.action in ('approve','link'):
        fail(409,'EMAIL_VERIFICATION_REQUIRED','The applicant must verify their email first.')
    if body.action=='link':
        if not body.confirm_identity_verified or not body.target_customer_id:
            fail(422,'IDENTITY_CONFIRMATION_REQUIRED','Confirm the customer identity and choose a target.')
        if body.target_customer_id==customer_id:
            fail(409,'TARGET_SAME','Choose an existing customer other than this registration.')
        target=await db.customers.find_one({'id':body.target_customer_id,'status':'active',
            'onboarding_state':{'$ne':'pending'},
            'registration_review_state':{'$nin':['pending','rejected','linked']}},{'_id':0})
        if not target:fail(404,'TARGET_NOT_FOUND','Existing customer profile not found.')
        result=await _link_identity_atomic(registration,signup,target,user,body.reason)
    else:
        if body.target_customer_id:
            fail(422,'TARGET_NOT_APPLICABLE','Choose Link to connect an existing customer.')
        if body.action=='approve' and registration.get('customer_type')=='business':
            # Keep the existing live VIES and verified-email approval gates.
            from crm import business_approval,BusinessAccountDecision
            if registration.get('business_approval_state')!='approved':
                await business_approval(customer_id,BusinessAccountDecision(
                    action='approve',reason=body.reason),user)
            registration=await review_row(customer_id)
        state='approved' if body.action=='approve' else 'rejected'
        changed=await db.customers.update_one({'id':customer_id,
             'registration_review_state':'pending','record_version':registration.get('record_version',1)},
            {'$set':{'registration_review_state':state,'reviewed_at':now(),
                'reviewed_by':user['id'],'review_reason':body.reason,'updated_at':now()},
             '$inc':{'record_version':1}})
        if changed.modified_count!=1:fail(409,'VERSION_CONFLICT','Registration changed. Refresh.')
        # Keep the provisional account blocked if the user-state write fails.
        # Roll back the review marker using a version guard so the request can
        # be retried. Never report approval without verifying both writes.
        try:
            changed_user=await db.users.update_one(
                {'id':signup['id'],'registration_review_state':'pending',
                 'customer_ids':[customer_id]},
                {'$set':{'registration_review_state':state,'updated_at':now()},
                 '$inc':{'security_version':1}})
            if changed_user.modified_count!=1:
                fail(409,'REGISTRATION_CHANGED',
                     'The signup account changed. Refresh before deciding.')
        except Exception:
            try:
                await db.customers.update_one(
                    {'id':customer_id,'registration_review_state':state,
                     'record_version':registration.get('record_version',1)+1},
                    {'$set':{'registration_review_state':'pending','updated_at':now()},
                     '$unset':{'reviewed_at':'','reviewed_by':'','review_reason':''},
                     '$inc':{'record_version':1}})
            except Exception:
                # The signup user is still pending and cannot access services;
                # operators must investigate an incomplete review write.
                pass
            raise
        await audit(user,'registration.'+state,'customer',customer_id,
            after={'state':state,'reason':body.reason})
        result={'registration_id':customer_id,'state':state}
    # Notifications refer to the exact registration review, never the dashboard.
    try:
        await notify('customer.registration_'+result['state'],customer_id,
            summary='Registration '+result['state']+': '+(registration.get('business_name') or 'customer'),
            recipient_roles=['super_admin','admin'],
            source_event_id='registration-review:'+customer_id+':'+result['state'])
    except Exception:
        pass
    return result
