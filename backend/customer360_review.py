"""Explicit staff review links preserved legacy endpoints without guessing ownership."""
from fastapi import APIRouter,Depends
from pydantic import Field
from auth import current_user
from core import db,Input,Result,now,fail,audit
from customer360_models import Endpoint
from customer360_policy import authorize

router=APIRouter(prefix='/customers/{cid}/360/migration')

class DeviceMapping(Input):
    tool_id:str
    endpoint:Endpoint
    reason:str=Field(min_length=5,max_length=1000)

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