"""Explicit staff review maps preserved legacy records without guessing ownership."""
from datetime import datetime,timezone
from fastapi import APIRouter,Depends
from pydantic import Field
from typing import Literal
from auth import current_user
from core import db,Input,Result,now,fail,audit,digest,event,staff,uid
from customer360_models import Endpoint
from customer360_policy import authorize

router=APIRouter(prefix='/customers/{cid}/360/migration')

class DeviceMapping(Input):
    tool_id:str
    endpoint:Endpoint
    reason:str=Field(min_length=5,max_length=1000)

class LicenseClassification(Input):
    classification:Literal['updates','support-licenses','subscriptions']
    tool_id:str|None=Field(default=None,max_length=100)
    reason:str=Field(min_length=5,max_length=1000)

def valid_coverage(row):
    try:
        starts=datetime.fromisoformat(str(row.get('starts_at','')).replace('Z','+00:00'))
        ends=datetime.fromisoformat(str(row.get('ends_at','')).replace('Z','+00:00'))
        if starts.tzinfo is None:starts=starts.replace(tzinfo=timezone.utc)
        if ends.tzinfo is None:ends=ends.replace(tzinfo=timezone.utc)
        return ends>starts
    except (TypeError,ValueError):
        return False

def coverage_current(row):
    try:
        ends=datetime.fromisoformat(str(row.get('ends_at','')).replace('Z','+00:00'))
        if ends.tzinfo is None:ends=ends.replace(tzinfo=timezone.utc)
        return ends>datetime.now(timezone.utc)
    except (TypeError,ValueError):
        return False

@router.post('/devices/{device_id}',response_model=Result)
async def map_device(cid:str,device_id:str,body:DeviceMapping,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write');await authorize(user,cid,'tools.write');await authorize(user,cid,'remote.manage')
    device=await db.devices.find_one({'id':device_id,'customer_id':cid},{'_id':0})
    review=await db.customer_migration_review.find_one({'id':'device:'+device_id,'customer_id':cid},{'_id':0})
    tool=await db.customer_tools.find_one({'id':body.tool_id,'customer_id':cid},{'_id':0})
    if not device or not review or not tool:fail(404,'NOT_FOUND','Legacy device, review item or purchased tool not found.')
    if device.get('migrated_tool_id'):
        if device['migrated_tool_id']!=tool['id']:fail(409,'ALREADY_MAPPED','The device is already linked to a different tool.')
        return {'ok':True,'tool_id':tool['id'],'already_mapped':True}
    endpoint=body.endpoint.model_dump();endpoint.update(id=device_id,teamviewer_id=endpoint['teamviewer_id'].replace(' ',''),configuration_status='not_verified',connection_status='unknown',legacy_source_id=device_id)
    if body.endpoint.id and body.endpoint.id!=device_id:fail(422,'INVALID_ENDPOINT','Legacy endpoint IDs must be preserved.')
    if await db.customer_tools.find_one({'id':{'$ne':tool['id']},'$or':[{'remote_endpoints.teamviewer_id':endpoint['teamviewer_id']},{'remote_endpoints.id':device_id}]},{'_id':0,'id':1}):fail(409,'DUPLICATE_ENDPOINT','This remote endpoint already belongs to another tool.')
    # An interrupted mapping can be resumed only for the chosen tool, not claimed by two competing writes.
    lock=await db.customer_migration_review.update_one({'id':review['id'],'customer_id':cid,'$or':[{'state':'pending'},{'state':'linking','target_tool_id':tool['id']}]},{'$set':{'state':'linking','target_tool_id':tool['id'],'reviewed_by':user['id'],'reason':body.reason,'updated_at':now()}})
    if not lock.matched_count:fail(409,'REVIEW_CONFLICT','Another administrator has already reviewed this item.')
    existing=next((e for e in tool.get('remote_endpoints',[]) if e['id']==device_id),None)
    if not existing:
        if len(tool.get('remote_endpoints',[]))>=20:fail(409,'ENDPOINT_LIMIT','The selected tool already has 20 endpoints.')
        result=await db.customer_tools.update_one({'id':tool['id'],'customer_id':cid,'record_version':tool['record_version'],'remote_endpoints.id':{'$ne':device_id}},
            {'$push':{'remote_endpoints':endpoint,'history':{'at':now(),'actor_id':user['id'],'actor_name':user['name'],'action':'legacy_endpoint_mapped','source_id':device_id,'reason':body.reason}},'$set':{'updated_at':now()},'$inc':{'record_version':1}})
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Tool changed. Refresh and retry the same reviewed mapping.')
    await db.devices.update_one({'id':device_id,'customer_id':cid},{'$set':{'migrated_tool_id':tool['id'],'legacy_read_only':True,'migrated_at':now()}})
    await db.customer_migration_review.update_one({'id':review['id'],'target_tool_id':tool['id']},{'$set':{'state':'mapped','mapped_at':now()}})
    from ai_text import redact
    await audit(user,'customer360.tools.legacy_endpoint_mapped','tools',tool['id'],after={'customer_id':cid,'source_id':device_id,'reason':redact(body.reason)})
    return {'ok':True,'tool_id':tool['id'],'endpoint_id':device_id}

@router.post('/licenses/{license_id}',response_model=Result)
async def classify_license(cid:str,license_id:str,body:LicenseClassification,user=Depends(current_user)):
    await authorize(user,cid,'customer.settings.write')
    if not staff(user):fail(403,'STAFF_ONLY','Only authorized staff may classify legacy licenses.')
    review_id='license:'+license_id
    review=await db.customer_migration_review.find_one({'id':review_id,'customer_id':cid,'kind':'license'},{'_id':0})
    if not review:fail(404,'NOT_FOUND','Legacy license review item not found.')
    destination={'updates':'update_licenses','support-licenses':'entitlements','subscriptions':'subscriptions'}[body.classification]
    target_record_id=review.get('target_record_id') or (license_id if destination!='entitlements' else None)
    if review.get('state')=='classified':
        if review.get('target_domain')!=destination:fail(409,'ALREADY_CLASSIFIED','This legacy license was classified into a different category.')
        return {'ok':True,'classification':body.classification,'already_classified':True}
    if review.get('state') not in ('pending','classifying'):
        fail(409,'REVIEW_CONFLICT','Another administrator has already reviewed this item.')
    source=await db.entitlements.find_one({'id':license_id,'customer_id':cid,'migrated_to':{'$exists':False}},{'_id':0})
    if not source:
        recovered=await db[destination].find_one({'customer_id':cid,'legacy_source':'entitlements','legacy_source_id':license_id},{'_id':0,'id':1})
        if review.get('state')=='classifying' and review.get('target_domain')==destination and recovered:
            await db.customer_migration_review.update_one({'id':review_id,'customer_id':cid,'target_domain':destination},{'$set':{'state':'classified','classified_at':now()}})
            return {'ok':True,'classification':body.classification,'destination':destination,'record_id':recovered['id'],'already_classified':True}
        fail(404,'NOT_FOUND','Unclassified legacy license not found.')

    tool_id=body.tool_id
    if body.classification=='updates':
        if not tool_id:fail(422,'TOOL_REQUIRED','Choose the purchased tool covered by this update license.')
        if not await db.customer_tools.find_one({'id':tool_id,'customer_id':cid},{'_id':0,'id':1}):fail(422,'INVALID_TOOL','Choose a purchased tool belonging to this customer.')
    elif source.get('tool_id') and not await db.customer_tools.find_one({'id':source['tool_id'],'customer_id':cid},{'_id':0,'id':1}):
        fail(409,'INVALID_LEGACY_TOOL','The legacy license points to a tool outside this customer. Resolve the tool association before classification.')

    if target_record_id is None:target_record_id=uid()
    target_tool_id=tool_id if body.classification=='updates' else source.get('tool_id')
    target=await db[destination].find_one({'id':target_record_id},{'_id':0})
    if review.get('state')=='classifying':
        if not target or target.get('customer_id')!=cid or target.get('legacy_source')!='entitlements':
            fail(409,'REVIEW_IN_PROGRESS','This classification is already being processed. Refresh and retry after it completes.')
        if review.get('target_domain')!=destination or review.get('target_tool_id')!=target_tool_id:
            fail(409,'REVIEW_CONFLICT','This interrupted classification selected different details.')
    else:
        if target:fail(409,'LICENSE_ID_CONFLICT','A record already uses the selected migration ID.')
        lock=await db.customer_migration_review.update_one(
            {'id':review_id,'customer_id':cid,'state':'pending'},
            {'$set':{'state':'classifying','target_domain':destination,'target_tool_id':target_tool_id,'target_record_id':target_record_id,'reviewed_by':user['id'],'classification_reason':body.reason,'updated_at':now()}}
        )
        if not lock.matched_count:fail(409,'REVIEW_CONFLICT','Another administrator has already reviewed this item.')

    if target and (target.get('customer_id')!=cid or target.get('legacy_source')!='entitlements'):
        fail(409,'LICENSE_ID_CONFLICT','A different record already uses this license ID.')
    if not target:
        migrated={**source,'id':target_record_id,'type':{'updates':'updates','support-licenses':'support','subscriptions':'subscription'}[body.classification],
            'legacy_source':'entitlements','legacy_classified_by':user['id'],'legacy_classified_at':now(),
            'legacy_source_id':license_id,'legacy_classification_reason':body.reason,'schema_version':1}
        migrated['history']=[*(migrated.get('history') if isinstance(migrated.get('history'),list) else []),
            {'at':now(),'actor_id':user['id'],'actor_name':user['name'],'action':'legacy_classified','reason':body.reason,'source_id':license_id}]
        migrated.pop('_id',None)
        migrated.pop('active_key',None)
        if body.classification=='updates':migrated['tool_id']=tool_id
        if body.classification=='support-licenses':migrated['remote_eligible']=bool(source.get('remote_eligible',False))
        if migrated.get('status') not in ('active','expired','suspended','cancelled') or not valid_coverage(migrated):
            migrated['status']='suspended'
            migrated['migration_hold_reason']='Coverage dates or status need staff verification.'
        else:migrated.pop('migration_hold_reason',None)
        migrated.pop('migrated_to',None);migrated.pop('legacy_read_only',None)
        if migrated.get('status')=='active' and coverage_current(migrated):
            key=digest(cid+':'+str(migrated.get('tool_id'))+':'+str(migrated.get('license_type','standard')).casefold()+':'+str(migrated.get('name','')).casefold())
            duplicate=await db[destination].find_one({'active_key':key,'id':{'$nin':[target_record_id,license_id]}},{'_id':0,'id':1})
            if duplicate:
                await db.customer_migration_review.update_one({'id':review_id,'customer_id':cid,'state':'classifying','target_record_id':target_record_id},
                    {'$set':{'state':'pending'},'$unset':{'target_domain':'','target_tool_id':'','target_record_id':'','reviewed_by':'','classification_reason':''}})
                fail(409,'DUPLICATE_LICENSE','An active license with the same entitlement is already registered.')
            migrated['active_key']=key
        if destination=='entitlements':
            await db.entitlements.update_one({'id':license_id,'customer_id':cid},{'$unset':{'active_key':''}})
        await db[destination].insert_one(migrated.copy())
    elif body.classification=='updates' and target.get('tool_id')!=tool_id:
        fail(409,'REVIEW_CONFLICT','This interrupted classification already selected a different purchased tool.')

    await db.entitlements.update_one({'id':license_id,'customer_id':cid,'migrated_to':{'$exists':False}},
        {'$set':{'migrated_to':destination,'legacy_read_only':True,'migrated_at':now()},'$unset':{'active_key':''}})
    await db.customer_migration_review.update_one({'id':review_id,'customer_id':cid,'target_domain':destination},
        {'$set':{'state':'classified','classified_at':now()}})
    from ai_text import redact
    await audit(user,'customer360.licenses.legacy_classified',body.classification,target_record_id,
        after={'customer_id':cid,'source_id':license_id,'destination':destination,'tool_id':tool_id if body.classification=='updates' else source.get('tool_id'),'reason':redact(body.reason)})
    await event('licenses.updated',cid,target_record_id)
    migrated_row=await db[destination].find_one({'id':target_record_id,'customer_id':cid},{'_id':0,'status':1,'migration_hold_reason':1})
    return {'ok':True,'classification':body.classification,'destination':destination,'record_id':target_record_id,'status':migrated_row.get('status'),'migration_hold_reason':migrated_row.get('migration_hold_reason')}
