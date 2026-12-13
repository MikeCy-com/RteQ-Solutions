from datetime import datetime,timezone
from fastapi import APIRouter,Depends,Query
from pydantic import ValidationError
from auth import current_user
from core import db,Result,document,now,uid,digest,fail,audit,event,permissions,staff,customer_scope,require
from customer360_models import Tool,License,LicenseAction,Contact,Vehicle,Note,Settings,ConsentRecord
from customer360_policy import authorize,technical_view,allowed
from sensitive_data import SensitiveDataError,decrypt_identifier,protect_vehicle_identifiers
from device_coverage import add_device_coverage
from customer360_notifications import create_staff_note_notification

router=APIRouter(prefix='/customers/{cid}/360')
KINDS={'tools':('customer_tools',Tool,'tools'), 'updates':('update_licenses',License,'licenses'),
 'support-licenses':('entitlements',License,'licenses'),'subscriptions':('subscriptions',License,'licenses'),
 'contacts':('customer_contacts',Contact,'customer'),'vehicles':('vehicles',Vehicle,'tools'),
 'notes':('customer_notes',Note,'customer.notes')}

def preserve_staff_vehicle_notes(data,old,user):
    """Keep staff-only notes out of customer-controlled vehicle writes."""
    if not staff(user):data['internal_notes']=(old or {}).get('internal_notes','')
    return data

def effective_status(row):
    if row.get('status')=='active':
        if row.get('ends_at','9999')<=now():return 'expired'
        if row.get('starts_at','')>now():return 'scheduled'
    return row.get('status','active')

def query_for(cid,kind):
    q={'customer_id':cid}
    if kind=='support-licenses':q.update(type={'$in':['support','Support']},migrated_to={'$exists':False})
    if kind=='notes':q['deleted_at']={'$exists':False}
    return q

async def record_event(user,cid,kind,row,action,reason=''):
    from ai_text import redact
    await audit(user,f'customer360.{kind}.{action}',kind,row['id'],after={'customer_id':cid,'reason':redact(reason)})
    await event('licenses.updated' if kind in ('updates','support-licenses','subscriptions') else f'{kind}.updated',cid,row['id'])

async def save_record(cid,kind,body,user,record_id=None):
    if kind not in KINDS:fail(404,'NOT_FOUND','Record type not found.')
    collection,Model,domain=KINDS[kind]
    await authorize(user,cid,domain+'.write')
    if not staff(user) and kind not in ('vehicles',):fail(403,'STAFF_ONLY','Only authorized staff may manage this record.')
    try:parsed=Model.model_validate(body)
    except ValidationError:fail(422,'INVALID_RECORD','Check required fields, dates, lengths and allowed values.')
    data=parsed.model_dump(exclude={'record_version'})
    old=await db[collection].find_one({**query_for(cid,kind),'id':record_id},{'_id':0}) if record_id else None
    if record_id and not old:fail(404,'NOT_FOUND','Record not found.')
    if old and parsed.record_version!=old.get('record_version',1):fail(409,'VERSION_CONFLICT','This record changed. Reopen it before saving.')
    if kind=='vehicles':
        data=preserve_staff_vehicle_notes(data,old,user)
        data.update(protect_vehicle_identifiers(data,old,parsed.model_fields_set))
    if kind=='tools':
        if data['product_id']:
            p=await db.products.find_one({'id':data['product_id']},{'_id':0,'id':1,'sku':1})
            if not p:fail(422,'INVALID_PRODUCT','Select an existing catalog product.')
            data['sku']=p.get('sku','')
        # A scoped exact check also catches older records that have not received dedupe keys.
        import re
        dup=await db.customer_tools.find_one({'customer_id':cid,'id':{'$ne':record_id},'brand':{'$regex':'^'+re.escape(data['brand'])+'$','$options':'i'},'serial_number':{'$regex':'^'+re.escape(data['serial_number'])+'$','$options':'i'}},{'_id':0,'id':1})
        if dup:fail(409,'DUPLICATE_TOOL','A tool with this brand and serial number is already registered.')
        data['dedupe_key']=digest(cid+':'+data['brand'].casefold()+':'+data['serial_number'].casefold())
        known={e['id']:e for e in (old or {}).get('remote_endpoints',[])}
        if not 'remote.manage' in permissions(user) and data['remote_endpoints']!=(old or {}).get('remote_endpoints',[]):
            fail(403,'REMOTE_PERMISSION_REQUIRED','Remote access editing requires remote management permission.')
        endpoints=[]
        for e in data['remote_endpoints']:
            if e['id'] and e['id'] not in known:fail(422,'INVALID_ENDPOINT','Remote endpoint does not belong to this tool.')
            e.update(id=e['id'] or uid(),teamviewer_id=e['teamviewer_id'].replace(' ',''),connection_status='unknown',configuration_status='not_verified')
            endpoints.append(e)
        if len({e['id'] for e in endpoints})!=len(endpoints):fail(422,'DUPLICATE_ENDPOINT','Duplicate endpoint identifier.')
        data['remote_endpoints']=endpoints
        data['history']=(old or {}).get('history',[])+[{'at':now(),'actor_id':user['id'],'actor_name':user['name'],'action':'updated' if old else 'registered'}]
    if kind in ('updates','support-licenses','subscriptions'):
        if kind=='updates' and not data['tool_id']:fail(422,'TOOL_REQUIRED','An update license must be linked to a purchased tool.')
        if data['tool_id'] and not await db.customer_tools.find_one({'id':data['tool_id'],'customer_id':cid},{'_id':0,'id':1}):fail(404,'NOT_FOUND','Purchased tool not found.')
        if old:
            if data['status']!=old.get('status','active'):
                fail(409,'LIFECYCLE_ACTION_REQUIRED','Use renewal, suspension, reactivation or cancellation to change status.')
            if any(data[k]!=old.get(k) and old.get(k) not in (None,'') for k in ('starts_at','ends_at')):
                fail(409,'LIFECYCLE_ACTION_REQUIRED','Use renewal to change existing coverage dates. Missing legacy dates may be completed during review.')
        data['type']={'updates':'updates','support-licenses':'support','subscriptions':'subscription'}[kind]
        if kind!='support-licenses':data['remote_eligible']=False;data['categories']=[]
        active_key=digest(cid+':'+str(data['tool_id'])+':'+data['license_type'].casefold()+':'+data['name'].casefold())
        if data['status']=='active' and data['ends_at']>now():
            import re
            overlap={'customer_id':cid,'id':{'$ne':record_id},'tool_id':data['tool_id'],'name':{'$regex':'^'+re.escape(data['name'])+'$','$options':'i'},'status':'active','starts_at':{'$lt':data['ends_at']},'ends_at':{'$gt':max(data['starts_at'],now())}}
            if await db[collection].find_one(overlap,{'_id':0,'id':1}):fail(409,'DUPLICATE_LICENSE','An active entitlement with overlapping coverage already exists.')
        await db[collection].update_many({'active_key':active_key,'ends_at':{'$lte':now()}},{'$unset':{'active_key':''}})
        if data['status']=='active' and data['ends_at']>now():data['active_key']=active_key
        data['history']=(old or {}).get('history',[])+[{'at':now(),'actor_id':user['id'],'actor_name':user['name'],'action':'details_updated' if old else 'registered'}]
    if kind=='contacts':
        data['email']=str(data['email']).lower()
        if await db.customer_contacts.find_one({'customer_id':cid,'email':data['email'],'id':{'$ne':record_id}},{'_id':0,'id':1}):fail(409,'DUPLICATE_CONTACT','This customer already has a contact with that email.')
        data['portal_permissions']=sorted(set(data['portal_permissions'])|{'customer.read'})
        access_changed=any(data.get(k)!=(old or {}).get(k) for k in ('portal_user_id','portal_enabled','portal_permissions'))
        if access_changed and (data['portal_user_id'] or (old or {}).get('portal_user_id')):
            await authorize(user,cid,'customer.settings.write')
        # Unlinking would remove the restrictive contact record while leaving
        # legacy customer_ids membership on the user. Disable access instead.
        if (old or {}).get('portal_user_id') and data['portal_user_id']!=old['portal_user_id']:
            fail(409,'PORTAL_UNLINK_REQUIRES_REVIEW','Disable portal access on this contact; changing a linked identity requires a separate membership revocation workflow.')
        if data['portal_user_id']:
            member=await db.users.find_one({'id':data['portal_user_id'],'customer_ids':cid,'roles':{'$in':['customer','dealer']}},{'_id':0,'id':1,'roles':1})
            if not member or any(r not in ('customer','dealer') for r in member['roles']):fail(422,'INVALID_MEMBER','Select an existing customer portal member. Staff identities cannot be linked.')
            duplicate=await db.customer_contacts.find_one({'customer_id':cid,'portal_user_id':data['portal_user_id'],'id':{'$ne':record_id}},{'_id':0,'id':1})
            if duplicate:fail(409,'DUPLICATE_MEMBER','This portal member is already linked to a contact.')
        data['portal_access']='enabled' if data['portal_user_id'] and data['portal_enabled'] else 'disabled' if data['portal_user_id'] else 'not_linked'
    if kind=='notes':
        if data['attachment_id'] and data['attachment_id']!=(old or {}).get('attachment_id'):
            await authorize(user,cid,'customer.documents.read')
            attachment=await db.customer_documents.find_one({'id':data['attachment_id'],'customer_id':cid,'is_deleted':{'$ne':True},'status':'clean'},{'_id':0,'id':1})
            if not attachment:fail(404,'NOT_FOUND','Select an available, scanned document for this note.')
        if data['mention_user_id'] and data['mention_user_id']!=(old or {}).get('mention_user_id'):
            recipient=await db.users.find_one({'id':data['mention_user_id'],'status':'active'},{'_id':0,'id':1,'name':1,'roles':1,'grants':1,'denials':1})
            if not recipient or not staff(recipient) or 'customer.notes.read' not in permissions(recipient):
                fail(422,'INVALID_MENTION','Select an active staff member who can read private notes.')
            scope=await customer_scope(recipient,'customer.notes.read')
            if not await db.customers.find_one({'$and':[scope,{'id':cid}]},{'_id':0,'id':1}):
                fail(422,'INVALID_MENTION','The selected staff member cannot access this customer.')
        data['author_name']=(old or {}).get('author_name',user['name'])
        data['history']=(old or {}).get('history',[])+([{'text':old['text'],'at':now(),'actor_id':user['id']}] if old else [])
    if old:
        update={'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}}
        if kind in ('updates','support-licenses','subscriptions') and 'active_key' not in data:update['$unset']={'active_key':''}
        changed=await db[collection].update_one({'id':record_id,'customer_id':cid,'record_version':parsed.record_version},update)
        if not changed.matched_count:fail(409,'VERSION_CONFLICT','This record changed. Reopen it before saving.')
        row=await db[collection].find_one({'id':record_id,'customer_id':cid},{'_id':0})
    else:
        row=document(**data,customer_id=cid,created_by=user['id']);await db[collection].insert_one(row.copy())
    if kind=='notes' and row.get('mention_user_id') and row.get('mention_user_id')!=(old or {}).get('mention_user_id'):
        await create_staff_note_notification(row,'customer_note_mention',row['mention_user_id'],revision=row.get('record_version',1))
    if kind=='contacts' and data['primary']:
        await db.customers.update_one({'id':cid},{'$set':{'primary_contact_id':row['id']}})
    elif kind=='contacts':
        await db.customers.update_one({'id':cid,'primary_contact_id':row['id']},{'$unset':{'primary_contact_id':''}})
    await record_event(user,cid,kind,row,'updated' if old else 'created')
    return technical_view(row,user)

@router.get('/records/{kind}',response_model=list[Result])
async def list_records(cid:str,kind:str,skip:int=Query(0,ge=0),limit:int=Query(200,ge=1,le=500),user=Depends(current_user),tool_id:str|None=None):
    if kind not in KINDS:fail(404,'NOT_FOUND','Record type not found.')
    collection,_,domain=KINDS[kind];c=await authorize(user,cid,domain+'.read')
    query=query_for(cid,kind)
    if tool_id:
        if domain!='licenses':fail(422,'INVALID_FILTER','Choose a licence record type.')
        if not staff(user) and not await allowed(user,cid,'tools.read'):
            fail(404,'NOT_FOUND','Record not found.')
        query['tool_id']={'$in':[tool_id,None]} if kind=='support-licenses' else tool_id
    rows=await db[collection].find(query,{'_id':0}).sort([('pinned',-1),('created_at',-1),('id',-1)]).skip(skip).limit(limit).to_list(limit)
    if kind=='tools' and rows:
        by_id={row['id']:row for row in rows}
        for row in rows:
            row['warranty_status']='unknown' if not row.get('warranty_end') else 'expired' if row['warranty_end']<now()[:10] else 'active'
        if 'licenses.read' not in user.get('denials',[]) and await allowed(user,cid,'licenses.read'):
            await add_device_coverage(db,cid,rows,now())
            states={}
            async for licence in db.update_licenses.find({'customer_id':cid,'tool_id':{'$in':list(by_id)}},
                    {'_id':0,'tool_id':1,'status':1,'starts_at':1,'ends_at':1}):
                tid=licence.get('tool_id')
                state=effective_status(licence)
                if state=='active' or tid not in states:
                    states[tid]=state
            for tid,row in by_id.items():
                row['update_license_status']=states.get(tid,'none')
        if await allowed(user,cid,'remote.read'):
            remote_query={'customer_id':cid,'tool_id':{'$in':list(by_id)},'started_at':{'$exists':True}}
            if 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:
                remote_query['technician_id']=user['id']
            sessions=await db.remote_authorizations.aggregate([{'$match':remote_query},
                {'$group':{'_id':'$tool_id','latest':{'$max':'$started_at'}}}]).to_list(len(by_id))
            latest={item['_id']:item['latest'] for item in sessions}
            for tid,row in by_id.items():
                row['last_remote_session']=latest.get(tid)
    for r in rows:
        if kind=='contacts':r['primary']=c.get('primary_contact_id')==r['id']
        if kind in ('updates','support-licenses','subscriptions'):r['effective_status']=effective_status(r)
    views=[technical_view(r,user) for r in rows]
    if kind in ('updates','support-licenses','subscriptions'):
        # Resolve names by customer and tool together. Never include remote identifiers.
        can_see_devices=staff(user) or ('tools.read' not in user.get('denials',[]) and await allowed(user,cid,'tools.read'))
        ids=list({r['tool_id'] for r in rows if r.get('tool_id')}) if can_see_devices else []
        tools=await db.customer_tools.find({'customer_id':cid,'id':{'$in':ids}},
            {'_id':0,'id':1,'name':1}).to_list(len(ids)) if ids else []
        names={tool['id']:tool.get('name') for tool in tools}
        for row,view in zip(rows,views):
            view['tool_name']=names.get(row.get('tool_id'))
            if not staff(user):
                if not can_see_devices and view.pop('tool_id',None):
                    view['device_bound']=True
                view.pop('cancellation_details',None)
                view['licence_events']=public_licence_events(row)
    return views


def public_licence_events(row):
    # A separate allowlist keeps staff identities, explanations and activation keys private.
    events=[]
    for item in (row.get('history') or [])[-50:]:
        if not isinstance(item,dict) or item.get('action') not in (
                'registered','details_updated','renew','suspend','reactivate','cancel',
                'shop_activation','shop_renewal','shop_refund_restore_prior_term','shop_refund_cancel_grant'):
            continue
        event={'action':item['action']}
        for key in ('at','old_expiration','new_expiration'):
            if not isinstance(item.get(key),str):
                continue
            try:
                event[key]=datetime.fromisoformat(item[key].replace('Z','+00:00')).isoformat()
            except ValueError:
                continue
        if 'at' in event:
            events.append(event)
    return events


@router.get('/records/vehicles/{record_id}/identifiers',response_model=Result)
async def vehicle_identifiers(cid:str,record_id:str,user=Depends(current_user)):
    await authorize(user,cid,'tools.read')
    customer_self='customer' in set(user.get('roles',[])) and 'dealer' not in set(user.get('roles',[])) and not staff(user)
    if not customer_self:await require(user,'vehicles.sensitive.read')
    row=await db.vehicles.find_one({'id':record_id,'customer_id':cid},{'_id':0})
    if not row:fail(404,'NOT_FOUND','Vehicle not found.')
    try:
        identifiers={field:decrypt_identifier(row,field) for field in ('vin','license_plate')}
    except SensitiveDataError:
        fail(503,'SENSITIVE_DATA_UNAVAILABLE','This vehicle identifier is temporarily unavailable.')
    fields=sorted(field for field,value in identifiers.items() if value)
    await audit(user,'customer360.vehicle_identifiers_revealed','vehicle',record_id,after={'customer_id':cid,'fields':fields})
    return identifiers

@router.post('/records/{kind}',response_model=Result)
async def create(cid:str,kind:str,body:dict,user=Depends(current_user)):return await save_record(cid,kind,body,user)

@router.put('/records/{kind}/{record_id}',response_model=Result)
async def update(cid:str,kind:str,record_id:str,body:dict,user=Depends(current_user)):return await save_record(cid,kind,body,user,record_id)

@router.delete('/records/notes/{record_id}',response_model=Result)
async def delete_note(cid:str,record_id:str,record_version:int,user=Depends(current_user)):
    await authorize(user,cid,'customer.notes.write')
    result=await db.customer_notes.update_one({'id':record_id,'customer_id':cid,'record_version':record_version,'deleted_at':{'$exists':False}},{'$set':{'deleted_at':now(),'deleted_by':user['id']},'$inc':{'record_version':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Note changed or was already removed.')
    await record_event(user,cid,'notes',{'id':record_id},'deleted');return {'ok':True}

@router.post('/licenses/{kind}/{record_id}/action',response_model=Result)
async def license_action(cid:str,kind:str,record_id:str,body:LicenseAction,user=Depends(current_user)):
    await authorize(user,cid,'licenses.write')
    if kind not in ('updates','support-licenses','subscriptions'):fail(404,'NOT_FOUND','License type not found.')
    collection=KINDS[kind][0];old=await db[collection].find_one({**query_for(cid,kind),'id':record_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','License not found.')
    if body.record_version!=old.get('record_version',1):fail(409,'VERSION_CONFLICT','License changed. Reopen it before saving.')
    status=old.get('status','active');data={}
    if body.action=='renew':
        if status=='cancelled':fail(409,'INVALID_STATE','A cancelled license cannot be renewed.')
        try:end=datetime.fromisoformat((body.ends_at or '').replace('Z','+00:00'));end=end.replace(tzinfo=timezone.utc).isoformat() if not end.tzinfo else end.astimezone(timezone.utc).isoformat()
        except ValueError:fail(422,'INVALID_DATE','Enter a valid new expiration date.')
        if end<=max(old['ends_at'],now()):fail(422,'INVALID_DATE','Renewal must extend the current expiration into the future.')
        data.update(ends_at=end,status='active',renewal_date=now(),purchase_reference=body.purchase_reference)
    elif body.action=='suspend':
        if status!='active':fail(409,'INVALID_STATE','Only active licenses can be suspended.')
        data['status']='suspended'
    elif body.action=='reactivate':
        if status!='suspended' or old['ends_at']<=now():fail(409,'INVALID_STATE','Only unexpired suspended licenses can be reactivated.')
        data['status']='active'
    else:
        if status=='cancelled':fail(409,'INVALID_STATE','License already cancelled.')
        data.update(status='cancelled',cancellation_details=body.reason)
    update={'$set':{**data,'updated_at':now()},'$inc':{'record_version':1},'$push':{'history':{'at':now(),'actor_id':user['id'],'actor_name':user['name'],'action':body.action,'reason':body.reason,'old_expiration':old['ends_at'],'new_expiration':data.get('ends_at',old['ends_at'])}}}
    if data['status']=='active':
        key=digest(cid+':'+str(old.get('tool_id'))+':'+old.get('license_type','standard').casefold()+':'+old['name'].casefold())
        await db[collection].update_many({'active_key':key,'ends_at':{'$lte':now()}},{'$unset':{'active_key':''}})
        update['$set']['active_key']=key
    else:update['$unset']={'active_key':''}
    result=await db[collection].update_one({'id':record_id,'customer_id':cid,'record_version':body.record_version},update)
    if not result.modified_count:fail(409,'VERSION_CONFLICT','License changed. Refresh it before retrying.')
    await record_event(user,cid,kind,old,body.action,body.reason)
    return technical_view(await db[collection].find_one({'id':record_id},{'_id':0}),user)

@router.put('/settings',response_model=Result)
async def settings(cid:str,body:Settings,user=Depends(current_user)):
    c=await authorize(user,cid,'customer.settings.write')
    if body.account_manager_id and not await db.users.find_one({'id':body.account_manager_id,'status':'active','roles':{'$in':['admin','super_admin']}},{'_id':0,'id':1}):fail(422,'INVALID_MANAGER','Select an active account manager.')
    if body.owner_org_id!='rteq' and not await db.organizations.find_one({'id':body.owner_org_id,'type':{'$in':['dealer','reseller']}},{'_id':0,'id':1}):fail(422,'INVALID_ORGANIZATION','Select an existing dealer organization.')
    if (body.relationship_source=='direct')!=(body.owner_org_id=='rteq'):fail(422,'INVALID_RELATIONSHIP','Relationship source and organization must agree.')
    data=body.model_dump(exclude={'record_version','reason'})
    r=await db.customers.update_one({'id':cid,'record_version':body.record_version},{'$set':{**data,'updated_at':now()},'$inc':{'record_version':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Customer changed. Reopen settings before saving.')
    if c['status']!=body.status:await db.customer_status_history.insert_one(document(customer_id=cid,old_status=c['status'],new_status=body.status,reason=body.reason,actor_id=user['id']))
    if c.get('owner_org_id')!=body.owner_org_id:
        await db.customer_relationship_history.insert_one(document(customer_id=cid,previous_org=c.get('owner_org_id'),owner_org_id=body.owner_org_id,actor_id=user['id'],reason=body.reason))
        await db.dealer_grants.update_many({'customer_id':cid,'dealer_org_id':{'$ne':body.owner_org_id}},{'$set':{'active':False}})
    await record_event(user,cid,'settings',c,'updated',body.reason);return {'ok':True}

@router.get('/relationship-history',response_model=list[Result])
async def relationship_history(cid:str,user=Depends(current_user)):
    """Return a staff-only, bounded projection of customer relationship ownership changes."""
    await authorize(user,cid,'customer.settings.write')
    rows=await db.customer_relationship_history.find({'customer_id':cid},
        {'_id':0,'id':1,'previous_org':1,'owner_org_id':1,'actor_id':1,'reason':1,'created_at':1})\
        .sort([('created_at',-1),('id',-1)]).limit(100).to_list(100)
    organization_ids={value for row in rows for value in (row.get('previous_org'),row.get('owner_org_id')) if value}
    actor_ids={row.get('actor_id') for row in rows if row.get('actor_id')}
    organizations=await db.organizations.find({'id':{'$in':list(organization_ids)}},{'_id':0,'id':1,'name':1}).to_list(200) if organization_ids else []
    actors=await db.users.find({'id':{'$in':list(actor_ids)}},{'_id':0,'id':1,'name':1}).to_list(200) if actor_ids else []
    organization_names={row['id']:row.get('name',row['id']) for row in organizations}
    actor_names={row['id']:row.get('name','Staff') for row in actors}
    return [{'id':row.get('id'),'previous_org_id':row.get('previous_org'),
        'previous_org_name':organization_names.get(row.get('previous_org'),row.get('previous_org','')),
        'owner_org_id':row.get('owner_org_id'),
        'owner_org_name':organization_names.get(row.get('owner_org_id'),row.get('owner_org_id','')),
        'actor_name':actor_names.get(row.get('actor_id'),'Staff'),'reason':row.get('reason',''),
        'created_at':row.get('created_at')} for row in rows]

@router.post('/consent',response_model=Result)
async def record_consent(cid:str,body:ConsentRecord,user=Depends(current_user)):
    await authorize(user,cid,'customer.consent.write')
    if not await db.organizations.find_one({'id':body.sender_org_id},{'_id':0,'id':1}):fail(422,'INVALID_ORGANIZATION','Consent must identify an existing sender organization.')
    row=document(**body.model_dump(),customer_id=cid,recorded_by=user['id'],withdrawn_at=now() if not body.allowed else None)
    await db.customer_consents.insert_one(row.copy())
    if body.sender_org_id=='rteq' and body.channel=='email':await db.customers.update_one({'id':cid},{'$set':{'marketing_consent':body.allowed}})
    await record_event(user,cid,'consent',row,'recorded');return row

