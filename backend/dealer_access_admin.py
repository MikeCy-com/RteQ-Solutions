"""Administer dealer contracts and explicitly scoped customer grants."""
import re
from datetime import datetime,timezone
from typing import Literal

from fastapi import APIRouter,Depends,Query
from pydantic import Field,model_validator

from auth import current_user
from core import db,Input,Result,document,now,fail,require,audit
from ai_text import redact

router=APIRouter(prefix='/admin/dealer-access')
GRANTABLE_PERMISSIONS={
    'customer.read','tools.read','licenses.read','support.read','support.write',
    'file.read','message.read','message.write','customer.documents.read',
}


def parse_instant(value,require_timezone=False):
    try:parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    except (AttributeError,TypeError,ValueError):raise ValueError('Use an ISO-8601 timestamp.')
    if parsed.tzinfo is None:
        if require_timezone:raise ValueError('Contract and grant timestamps must include a timezone.')
        parsed=parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def utc_instant(value):return parse_instant(value,require_timezone=True).isoformat()


def effective_contract(contract,at=None):
    at=at or datetime.now(timezone.utc)
    try:return contract.get('status')=='active' and parse_instant(contract['starts_at'])<=at and parse_instant(contract['ends_at'])>at
    except (KeyError,ValueError):return False


class ContractDraft(Input):
    dealer_org_id:str=Field(min_length=1,max_length=100)
    reference:str=Field(min_length=2,max_length=120)
    starts_at:str
    ends_at:str
    reason:str=Field(min_length=5,max_length=500)

    @model_validator(mode='after')
    def dates(self):
        self.starts_at=utc_instant(self.starts_at);self.ends_at=utc_instant(self.ends_at)
        if self.ends_at<=self.starts_at:raise ValueError('Contract end must be after its start.')
        return self


class ContractTransition(Input):
    record_version:int=Field(ge=1)
    action:Literal['activate','suspend','terminate']
    reason:str=Field(min_length=5,max_length=500)
    evidence_reference:str=Field(default='',max_length=200)


class GrantCreate(Input):
    contract_id:str=Field(min_length=1,max_length=100)
    customer_id:str=Field(min_length=1,max_length=100)
    permission:Literal['customer.read','tools.read','licenses.read','support.read','support.write','file.read','message.read','message.write','customer.documents.read']
    ends_at:str
    evidence_reference:str=Field(min_length=3,max_length=200)
    reason:str=Field(min_length=5,max_length=500)

    @model_validator(mode='after')
    def expiry(self):
        self.ends_at=utc_instant(self.ends_at)
        return self


class GrantTransition(Input):
    record_version:int=Field(ge=1)
    action:Literal['revoke','reactivate']
    reason:str=Field(min_length=5,max_length=500)
    evidence_reference:str=Field(default='',max_length=200)


async def require_manager(user):
    await require(user,'dealer.relationships.manage')


async def active_dealer(dealer_org_id):
    # Older organization records predate a lifecycle status. Treat only an
    # explicit disabled state as inactive; the signed dealer contract remains
    # the authority for customer access.
    organization=await db.organizations.find_one({'id':dealer_org_id,'type':{'$in':['dealer','reseller']},'status':{'$nin':['inactive','suspended','disabled','archived']}},{'_id':0,'id':1,'name':1,'type':1})
    if not organization:fail(422,'INVALID_DEALER','Select an active dealer or reseller organization.')
    return organization


async def lock_effective_contract(contract):
    if not effective_contract(contract):fail(409,'CONTRACT_NOT_EFFECTIVE','Customer access requires a currently effective dealer contract.')
    await active_dealer(contract['dealer_org_id'])
    locked=await db.dealer_contracts.update_one({'id':contract['id'],'record_version':contract.get('record_version',1),'status':'active'},
        {'$set':{'updated_at':now()},'$inc':{'record_version':1}})
    if not locked.modified_count:fail(409,'CONTRACT_CHANGED','The dealer contract changed. Refresh and retry.')


async def verify_grant_contract(grant_id,contract_id,actor,reason):
    contract=await db.dealer_contracts.find_one({'id':contract_id},{'_id':0,'id':1,'status':1,'starts_at':1,'ends_at':1})
    if contract and effective_contract(contract):return
    revoked=await db.dealer_grants.update_one({'id':grant_id,'active':True},
        {'$set':{'active':False,'revoked_at':now(),'revoked_reason':'Dealer contract changed during grant update.','updated_at':now()},
         '$inc':{'record_version':1},'$push':{'history':{'at':now(),'actor_id':actor['id'],'action':'contract_changed','reason':reason}}})
    if revoked.modified_count:
        await audit(actor,'dealer.grant.contract_changed','dealer_grant',grant_id,after={'contract_id':contract_id,'reason':redact(reason)})
    fail(409,'CONTRACT_CHANGED','The dealer contract changed while the grant was being saved. The grant remains inactive.')


@router.get('',response_model=Result)
async def overview(contract_offset:int=Query(0,ge=0),grant_offset:int=Query(0,ge=0),user=Depends(current_user)):
    await require_manager(user)
    organizations=await db.organizations.find({'type':{'$in':['dealer','reseller']},'status':{'$nin':['inactive','suspended','disabled','archived']}},{'_id':0,'id':1,'name':1,'type':1,'status':1}).sort([('name',1),('id',1)]).limit(500).to_list(500)
    contract_query=db.dealer_contracts.find({}, {'_id':0,'id':1,'dealer_org_id':1,'reference':1,'status':1,'starts_at':1,'ends_at':1,'evidence_reference':1,'created_by':1,'last_decision_by':1,'created_at':1,'updated_at':1,'record_version':1})
    grant_query=db.dealer_grants.find({}, {'_id':0,'id':1,'dealer_org_id':1,'contract_id':1,'customer_id':1,'permissions':1,'active':1,'ends_at':1,'evidence_reference':1,'created_by':1,'created_at':1,'updated_at':1,'record_version':1})
    contracts=await contract_query.sort([('created_at',-1),('id',-1)]).skip(contract_offset).limit(200).to_list(200)
    grants=await grant_query.sort([('created_at',-1),('id',-1)]).skip(grant_offset).limit(300).to_list(300)
    contracts_total,grants_total=await db.dealer_contracts.count_documents({}),await db.dealer_grants.count_documents({})
    org_names={row['id']:row.get('name',row['id']) for row in organizations}
    customer_ids={row.get('customer_id') for row in grants if row.get('customer_id')}
    customers=await db.customers.find({'id':{'$in':list(customer_ids)}},{'_id':0,'id':1,'name':1,'business_name':1}).to_list(500) if customer_ids else []
    customer_names={row['id']:row.get('business_name') or row.get('name') or row['id'] for row in customers}
    for row in contracts:row['organization_name']=org_names.get(row.get('dealer_org_id'),row.get('dealer_org_id',''))
    for row in grants:
        row['organization_name']=org_names.get(row.get('dealer_org_id'),row.get('dealer_org_id',''))
        row['customer_name']=customer_names.get(row.get('customer_id'),row.get('customer_id',''))
        row['permission_label']=row.get('permissions','')
    return {'organizations':organizations,'contracts':contracts,'grants':grants,
        'contracts_total':contracts_total,'grants_total':grants_total,
        'grantable_permissions':sorted(GRANTABLE_PERMISSIONS)}


@router.get('/customers',response_model=list[Result])
async def find_customers(search:str=Query(min_length=2,max_length=100),user=Depends(current_user)):
    await require_manager(user)
    search=search.strip()
    if len(search)<2:fail(422,'SEARCH_TOO_SHORT','Enter at least two non-space characters to search customers.')
    pattern=re.escape(search)
    query={'onboarding_state':{'$ne':'pending'},'status':{'$nin':['blocked','archived']},'$or':[{'business_name':{'$regex':pattern,'$options':'i'}},{'name':{'$regex':pattern,'$options':'i'}},{'email':{'$regex':pattern,'$options':'i'}},{'id':{'$regex':pattern,'$options':'i'}}]}
    rows=await db.customers.find(query,{'_id':0,'id':1,'name':1,'business_name':1,'email':1,'owner_org_id':1}).sort([('business_name',1),('id',1)]).limit(50).to_list(50)
    return [{'id':row['id'],'name':row.get('business_name') or row.get('name') or row['id'],'email':row.get('email',''),'owner_org_id':row.get('owner_org_id','')} for row in rows]


@router.post('/contracts',response_model=Result)
async def create_contract(body:ContractDraft,user=Depends(current_user)):
    await require_manager(user);organization=await active_dealer(body.dealer_org_id)
    row=document(dealer_org_id=organization['id'],reference=body.reference.strip(),starts_at=body.starts_at,ends_at=body.ends_at,
        status='draft',evidence_reference='',created_by=user['id'],last_reason=body.reason.strip())
    await db.dealer_contracts.insert_one(row.copy())
    await audit(user,'dealer.contract.created','dealer_contract',row['id'],after={'dealer_org_id':organization['id'],'status':'draft','reason':redact(body.reason.strip())})
    return {key:row.get(key) for key in ('id','dealer_org_id','reference','starts_at','ends_at','status','created_at','record_version')}


@router.post('/contracts/{contract_id}/transition',response_model=Result)
async def transition_contract(contract_id:str,body:ContractTransition,user=Depends(current_user)):
    await require_manager(user)
    old=await db.dealer_contracts.find_one({'id':contract_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Dealer contract not found.')
    if old.get('record_version',1)!=body.record_version:fail(409,'VERSION_CONFLICT','Dealer contract changed. Reopen it before deciding.')
    before=old.get('status','draft')
    if body.action=='activate':
        if before not in ('draft','suspended'):fail(409,'INVALID_STATE','Only a draft or suspended contract can be activated.')
        if not body.evidence_reference.strip():fail(422,'EVIDENCE_REQUIRED','Record the signed contract reference before activation.')
        if old.get('created_by')==user['id'] or old.get('last_decision_by')==user['id']:
            fail(403,'INDEPENDENT_REVIEW_REQUIRED','A different administrator must activate or reinstate this contract.')
        await active_dealer(old['dealer_org_id'])
        try:expired=parse_instant(old['ends_at'])<=datetime.now(timezone.utc)
        except (KeyError,ValueError):expired=True
        if expired:fail(422,'CONTRACT_EXPIRED','An expired contract cannot be activated.')
        after='active'
    elif body.action=='suspend':
        if before!='active':fail(409,'INVALID_STATE','Only an active contract can be suspended.')
        after='suspended'
    else:
        if before=='terminated':fail(409,'INVALID_STATE','This contract is already terminated.')
        after='terminated'
    if body.action=='activate' and before=='suspended':
        await db.dealer_grants.update_many({'contract_id':contract_id,'active':True},{'$set':{'active':False,'revoked_at':now(),'revoked_reason':'Contract reinstated; grants require renewed review.','updated_at':now()},'$inc':{'record_version':1}})
    update={'$set':{'status':after,'last_reason':body.reason.strip(),'last_decision_by':user['id'],'updated_at':now()},'$inc':{'record_version':1},
        '$push':{'history':{'at':now(),'actor_id':user['id'],'actor_name':user.get('name','Staff'),'action':body.action,'from':before,'to':after,'reason':body.reason.strip()}}}
    if body.action=='activate':update['$set']['evidence_reference']=body.evidence_reference.strip()
    saved=await db.dealer_contracts.update_one({'id':contract_id,'record_version':body.record_version},update)
    if not saved.modified_count:fail(409,'VERSION_CONFLICT','Dealer contract changed. Reopen it before deciding.')
    if after!='active':
        await db.dealer_grants.update_many({'contract_id':contract_id,'active':True},{'$set':{'active':False,'revoked_at':now(),'revoked_reason':body.reason.strip(),'updated_at':now()},'$inc':{'record_version':1},'$push':{'history':{'at':now(),'actor_id':user['id'],'action':'contract_'+body.action,'reason':body.reason.strip()}}})
    await audit(user,'dealer.contract.'+body.action,'dealer_contract',contract_id,before={'status':before},after={'status':after,'reason':redact(body.reason.strip()),'evidence_reference':redact(body.evidence_reference.strip()) if body.action=='activate' else ''})
    return {'ok':True,'status':after,'record_version':body.record_version+1}


@router.post('/grants',response_model=Result)
async def create_grant(body:GrantCreate,user=Depends(current_user)):
    await require_manager(user)
    contract=await db.dealer_contracts.find_one({'id':body.contract_id},{'_id':0})
    if not contract:fail(404,'CONTRACT_NOT_FOUND','Dealer contract not found.')
    if not effective_contract(contract):
        fail(409,'CONTRACT_NOT_EFFECTIVE','Customer access requires a currently effective dealer contract.')
    if parse_instant(body.ends_at)<=datetime.now(timezone.utc) or parse_instant(body.ends_at)>parse_instant(contract['ends_at']):
        fail(422,'INVALID_GRANT_EXPIRY','Grant expiry must be in the future and no later than the contract end.')
    customer=await db.customers.find_one({'id':body.customer_id,'onboarding_state':{'$ne':'pending'}},{'_id':0,'id':1,'status':1})
    if not customer:fail(404,'NOT_FOUND','Customer not found.')
    if customer.get('status') in ('blocked','archived'):fail(409,'CUSTOMER_UNAVAILABLE','Access cannot be granted to a blocked or archived customer.')
    grant_key={'dealer_org_id':contract['dealer_org_id'],'contract_id':contract['id'],'customer_id':body.customer_id,'permissions':body.permission}
    active=await db.dealer_grants.find_one({**grant_key,'active':True},{'_id':0})
    current_time=datetime.now(timezone.utc)
    try:active_is_current=bool(active and parse_instant(active.get('ends_at'))>current_time)
    except ValueError:active_is_current=False
    if active_is_current:fail(409,'GRANT_EXISTS','An active grant already covers this customer and permission.')
    # Serialize grant creation against contract suspension/termination.
    await lock_effective_contract(contract)
    existing=active or await db.dealer_grants.find_one(grant_key,{'_id':0})
    if existing:
        was_active=bool(existing.get('active'))
        saved=await db.dealer_grants.update_one({'id':existing['id'],'record_version':existing.get('record_version',1),'active':was_active},
            {'$set':{'active':True,'ends_at':body.ends_at,'evidence_reference':body.evidence_reference.strip(),'last_decision_by':user['id'],'reason':body.reason.strip(),'updated_at':now()},'$inc':{'record_version':1},'$unset':{'revoked_at':'','revoked_reason':''},'$push':{'history':{'at':now(),'actor_id':user['id'],'actor_name':user.get('name','Staff'),'action':'renewed' if was_active else 'reactivated','reason':body.reason.strip()}}})
        if not saved.modified_count:fail(409,'VERSION_CONFLICT','The prior grant changed. Refresh and retry.')
        row=await db.dealer_grants.find_one({'id':existing['id']},{'_id':0})
        action='renewed' if was_active else 'reactivated'
    else:
        row=document(dealer_org_id=contract['dealer_org_id'],contract_id=contract['id'],customer_id=body.customer_id,
            permissions=body.permission,active=True,ends_at=body.ends_at,evidence_reference=body.evidence_reference.strip(),
            reason=body.reason.strip(),created_by=user['id'],last_decision_by=user['id'],history=[{'at':now(),'actor_id':user['id'],'actor_name':user.get('name','Staff'),'action':'created','reason':body.reason.strip()}])
        await db.dealer_grants.insert_one(row.copy());action='created'
    await verify_grant_contract(row['id'],contract['id'],user,body.reason.strip())
    await audit(user,'dealer.grant.'+action,'dealer_grant',row['id'],after={'customer_id':body.customer_id,'dealer_org_id':contract['dealer_org_id'],'contract_id':contract['id'],'permission':body.permission,'ends_at':body.ends_at,'evidence_reference':redact(body.evidence_reference.strip()),'reason':redact(body.reason.strip())})
    return {key:row.get(key) for key in ('id','dealer_org_id','contract_id','customer_id','permissions','active','ends_at','record_version')}


@router.post('/grants/{grant_id}/transition',response_model=Result)
async def transition_grant(grant_id:str,body:GrantTransition,user=Depends(current_user)):
    await require_manager(user)
    old=await db.dealer_grants.find_one({'id':grant_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Dealer grant not found.')
    if old.get('record_version',1)!=body.record_version:fail(409,'VERSION_CONFLICT','Dealer grant changed. Reopen it before deciding.')
    if body.action=='reactivate':
        if old.get('active'):fail(409,'INVALID_STATE','This dealer grant is already active.')
        if len(body.evidence_reference.strip())<3:fail(422,'EVIDENCE_REQUIRED','Record renewed customer authorization before reactivating this grant.')
        contract=await db.dealer_contracts.find_one({'id':old['contract_id']},{'_id':0})
        if not contract or not effective_contract(contract):
            fail(409,'CONTRACT_NOT_EFFECTIVE','Grant reactivation requires a currently effective contract.')
        if parse_instant(old.get('ends_at'))<=datetime.now(timezone.utc) or parse_instant(old.get('ends_at'))>parse_instant(contract['ends_at']):
            fail(409,'INVALID_GRANT_EXPIRY','The grant expiry must be reviewed against the active contract.')
        duplicate=await db.dealer_grants.find_one({'dealer_org_id':old['dealer_org_id'],'contract_id':old['contract_id'],'customer_id':old['customer_id'],'permissions':old.get('permissions'),'active':True,'id':{'$ne':grant_id}},{'_id':0,'id':1})
        if duplicate:fail(409,'GRANT_EXISTS','An active dealer grant already covers this customer and permission.')
        await lock_effective_contract(contract)
        after=True
    else:
        if not old.get('active'):fail(409,'INVALID_STATE','This dealer grant is already revoked.')
        after=False
    grant_set={'active':after,'updated_at':now(),'revoked_at':None if after else now(),'revoked_reason':'' if after else body.reason.strip(),'reason':body.reason.strip(),'last_decision_by':user['id']}
    if after:grant_set['evidence_reference']=body.evidence_reference.strip()
    saved=await db.dealer_grants.update_one({'id':grant_id,'record_version':body.record_version},
        {'$set':grant_set,'$inc':{'record_version':1},'$push':{'history':{'at':now(),'actor_id':user['id'],'actor_name':user.get('name','Staff'),'action':body.action,'reason':body.reason.strip()}}})
    if not saved.modified_count:fail(409,'VERSION_CONFLICT','Dealer grant changed. Reopen it before deciding.')
    if after:await verify_grant_contract(grant_id,old['contract_id'],user,body.reason.strip())
    await audit(user,'dealer.grant.'+body.action,'dealer_grant',grant_id,before={'active':bool(old.get('active'))},after={'active':after,'reason':redact(body.reason.strip()),'evidence_reference':redact(body.evidence_reference.strip()) if after else ''})
    return {'ok':True,'active':after,'record_version':body.record_version+1}
