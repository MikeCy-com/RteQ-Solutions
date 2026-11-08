"""Shared bilingual product specification definitions and selectable preset values."""
import re
from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field
from pymongo.errors import DuplicateKeyError
from auth import current_user
from core import db,Input,Result,document,uid,now,fail,audit
from shop_policy import action

router=APIRouter(prefix='/shop')

class Option(Input):
    id:str|None=None
    title:dict=Field(default_factory=dict)

class Definition(Input):
    code:str=Field(min_length=2,max_length=80)
    title:dict=Field(default_factory=dict)
    description:dict=Field(default_factory=dict)
    values:list[Option]=Field(default_factory=list,max_length=60)
    status:Literal['active','archived']='active'
    order:int=Field(default=0,ge=0,le=10000)
    revision:int=Field(default=1,ge=1)

def translations(value,required=True):
    if not isinstance(value,dict) or set(value)-{'en','el'}:fail(422,'SPEC_TRANSLATION','Use English and Greek values.')
    out={}
    for lang in ('en','el'):
        text=value.get(lang,'')
        if not isinstance(text,str) or len(text)>500:fail(422,'SPEC_TRANSLATION','Invalid specification text.')
        out[lang]=text.strip()
        if required and not out[lang]:fail(422,'SPEC_TRANSLATION','Provide English and Greek names and preset values.')
    return out

@router.get('/specifications',response_model=list[Result])
async def listing(user=Depends(current_user)):
    await action(user,'shop.products.view')
    return await db.product_specifications.find({},{'_id':0}).sort([('order',1),('title.en',1)]).limit(500).to_list(500)

async def save(body,user,id=None):
    await action(user,'shop.products.edit')
    old=await db.product_specifications.find_one({'id':id},{'_id':0}) if id else None
    if id and not old:fail(404,'SPEC_NOT_FOUND','Specification not found.')
    data=body.model_dump(exclude={'revision'})
    data['code']=data['code'].strip().lower()
    if not re.fullmatch(r'[a-z][a-z0-9_-]{1,79}',data['code']):
        fail(422,'SPEC_CODE','Use lowercase ASCII letters, numbers, underscores or dashes.')
    data['title']=translations(data['title'])
    data['description']=translations(data['description'],False)
    previous={row['id'] for row in (old or {}).get('values',[])}
    choices=[];used=set()
    for choice in data['values']:
        selected=choice.get('id') or uid()
        if selected in used or (choice.get('id') and selected not in previous):
            fail(422,'INVALID_SPEC_OPTION','A preset option is duplicated or does not belong to this specification.')
        used.add(selected);choices.append({'id':selected,'title':translations(choice['title'])})
    data['values']=choices
    if await db.product_specifications.find_one({'code':data['code'],'id':{'$ne':id}},{'_id':0,'id':1}):
        fail(409,'SPEC_CODE_EXISTS','This specification code is already in use.')
    if old:
        result=await db.product_specifications.update_one({'id':id,'revision':body.revision},
            {'$set':{**data,'updated_at':now()},'$inc':{'revision':1}})
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Specification changed. Refresh before saving.')
        row=await db.product_specifications.find_one({'id':id},{'_id':0})
    else:
        row=document(**data,revision=1,created_by=user['id'])
        try:await db.product_specifications.insert_one(row.copy())
        except DuplicateKeyError:fail(409,'SPEC_CODE_EXISTS','This specification code is already in use.')
    await audit(user,'shop.specification_saved','product_specification',row['id'],after={'code':data['code'],'status':data['status']})
    return row

@router.post('/specifications',response_model=Result)
async def create(body:Definition,user=Depends(current_user)):
    return await save(body,user)

@router.put('/specifications/{id}',response_model=Result)
async def update(id:str,body:Definition,user=Depends(current_user)):
    return await save(body,user,id)
