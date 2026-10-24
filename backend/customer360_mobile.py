"""Mobile-only account discovery for customer vehicle records."""
from fastapi import APIRouter,Depends
from auth import current_user
from core import db,Result,fail,customer_scope

router=APIRouter()

@router.get('/mobile/vehicle-accounts',response_model=list[Result])
async def mobile_vehicle_accounts(user=Depends(current_user)):
    if user.get('_session',{}).get('client_type')!='mobile':
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    common=[{'onboarding_state':{'$ne':'pending'}},{'portal_enabled':{'$ne':False}}]
    read_scope=await customer_scope(user,'tools.read')
    rows=await db.customers.find({'$and':[read_scope,*common]},
        {'_id':0,'id':1,'business_name':1,'name':1,'status':1})\
        .sort([('business_name',1),('id',1)]).limit(1000).to_list(1000)
    write_scope=await customer_scope(user,'tools.write')
    writable=set(await db.customers.distinct('id',{'$and':[write_scope,*common]}))
    return [{**row,'can_write':row['id'] in writable} for row in rows]


@router.get('/mobile/support-accounts',response_model=list[Result])
async def mobile_support_accounts(user=Depends(current_user)):
    if user.get('_session',{}).get('client_type')!='mobile':
        fail(401,'AUTH_REQUIRED','Please sign in to continue.')
    scope=await customer_scope(user,'support.write')
    filters=[scope,{'status':'active'},{'onboarding_state':{'$ne':'pending'}},
        {'portal_enabled':{'$ne':False}},{'support_enabled':{'$ne':False}}]
    rows=await db.customers.find({'$and':filters},
        {'_id':0,'id':1,'business_name':1,'name':1,'status':1})\
        .sort([('business_name',1),('id',1)]).limit(1000).to_list(1000)
    return rows

