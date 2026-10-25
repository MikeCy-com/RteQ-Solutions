"""Public partner centre directory and CMS-managed map pins."""
import re
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends
from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db, Input, Result, document, now, fail, require, audit

router=APIRouter()

class PartnerLocation(Input):
    name:dict
    partner_type:Literal['distributor','workshop_centre']='workshop_centre'
    slug:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{1,79}$')
    description:dict=Field(default_factory=dict)
    address:dict=Field(default_factory=dict)
    city:dict=Field(default_factory=dict)
    latitude:float=Field(ge=34.5,le=35.8)
    longitude:float=Field(ge=32.2,le=34.75)
    phone:str=Field(default='',max_length=40)
    email:str=Field(default='',max_length=254)
    website:str=Field(default='',max_length=500)
    status:Literal['active','inactive']='active'
    revision:int=Field(default=1,ge=1)

    @field_validator('name','description','address','city')
    @classmethod
    def valid_localized(cls,value):
        if set(value)-{'en','el'} or any(not isinstance(v,str) or len(v)>1000 for v in value.values()):
            raise ValueError('Use English and Greek text.')
        return value

    @field_validator('email')
    @classmethod
    def valid_email(cls,value):
        value=value.strip()
        if value and (value.count('@')!=1 or any(ch.isspace() for ch in value)):
            raise ValueError('Enter a valid email address.')
        return value

    @field_validator('website')
    @classmethod
    def valid_website(cls,value):
        value=value.strip()
        if value and not (value.startswith('/') and not value.startswith('//')):
            parsed=urlsplit(value)
            if parsed.scheme!='https' or not parsed.netloc:
                raise ValueError('Use an HTTPS website URL.')
        return value

def public_location(row):
    return {**{key:row.get(key) for key in ('id','name','slug','description','address','city','latitude','longitude','phone','email','website')},
        'partner_type':row.get('partner_type','workshop_centre')}

def validate_location(data):
    for key in ('name','description','address','city'):
        value=data.get(key,{})
        if not isinstance(value,dict) or set(value)-{'en','el'} or any(not isinstance(v,str) for v in value.values()):
            fail(422,'INVALID_TRANSLATION','Use English and Greek text for centre details.')
    if not any(v.strip() for v in data.get('name',{}).values()):
        fail(422,'LOCATION_NAME_REQUIRED','Add a partner centre name.')
    if data.get('status')=='active' and any(not data.get('name',{}).get(lang,'').strip() for lang in ('en','el')):
        fail(422,'LOCATION_TRANSLATIONS_REQUIRED','Active partner centres need English and Greek names.')

@router.get('/public/partner-locations',response_model=list[Result])
async def public_locations():
    rows=await db.partner_locations.find({'status':'active'},{'_id':0}).sort([('city.en',1),('name.en',1)]).to_list(500)
    return [public_location(row) for row in rows]

@router.get('/cms/partner-locations',response_model=list[Result])
async def admin_locations(user=Depends(current_user)):
    await require(user,'cms.write')
    return await db.partner_locations.find({},{'_id':0}).sort([('status',1),('city.en',1),('name.en',1)]).to_list(500)

@router.post('/cms/partner-locations',response_model=Result)
async def create_location(body:PartnerLocation,user=Depends(current_user)):
    await require(user,'cms.write')
    data=body.model_dump(exclude={'revision'});validate_location(data)
    row=document(**data,created_by=user['id'],updated_by=user['id'])
    try:await db.partner_locations.insert_one(row.copy())
    except DuplicateKeyError:fail(409,'LOCATION_SLUG_EXISTS','A partner centre already uses this URL slug.')
    await audit(user,'cms.partner_location_created','partner_location',row['id'],after={'status':row['status']})
    return row

@router.put('/cms/partner-locations/{location_id}',response_model=Result)
async def update_location(location_id:str,body:PartnerLocation,user=Depends(current_user)):
    await require(user,'cms.write')
    data=body.model_dump(exclude={'revision'});validate_location(data)
    old=await db.partner_locations.find_one({'id':location_id},{'_id':0})
    if not old:fail(404,'NOT_FOUND','Partner centre not found.')
    try:
        result=await db.partner_locations.update_one({'id':location_id,'revision':body.revision},
            {'$set':{**data,'updated_at':now(),'updated_by':user['id']},'$inc':{'revision':1}})
    except DuplicateKeyError:fail(409,'LOCATION_SLUG_EXISTS','A partner centre already uses this URL slug.')
    if not result.matched_count:fail(409,'VERSION_CONFLICT','This partner centre changed. Reload before saving.')
    await audit(user,'cms.partner_location_updated','partner_location',location_id,
        before={'status':old.get('status')},after={'status':data['status']})
    return await db.partner_locations.find_one({'id':location_id},{'_id':0})
