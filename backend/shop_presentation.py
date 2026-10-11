from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field
from auth import current_user
from core import db,Input,Result,document,now,fail,audit,require
from shop_policy import action

router=APIRouter()

class Presentation(Input):
    title:dict
    intro:dict
    featured_product_ids:list[str]=Field(default_factory=list,max_length=100)
    collection_ids:list[str]=Field(default_factory=list,max_length=30)
    columns:int=Field(default=3,ge=2,le=4)
    spacing:Literal['compact','comfortable']='comfortable'
    show_brand_directory:bool=True
    revision:int=Field(ge=1)

@router.get('/cms/shop-presentation',response_model=Result)
async def get(user=Depends(current_user)):
    await action(user,'shop.presentation.edit')
    return await db.shop_presentations.find_one({'id':'catalogue'},{'_id':0})

@router.put('/cms/shop-presentation',response_model=Result)
async def save(body:Presentation,user=Depends(current_user)):
    from cms import validate_localized,validate_text_tree
    await action(user,'shop.presentation.edit');data=body.model_dump(exclude={'revision'});validate_text_tree(data);validate_localized(data,('title','intro'),False)
    if len(set(data['featured_product_ids']))!=len(data['featured_product_ids']):fail(422,'DUPLICATE_PRODUCT','Featured products must be unique.')
    for key,col in [('featured_product_ids','products'),('collection_ids','product_collections')]:
        for id in data[key]:
            if not await db[col].find_one({'id':id},{'_id':0,'id':1}):fail(422,'UNKNOWN_REFERENCE','Select existing Shop records.')
    old=await get(user)
    r=await db.shop_presentations.update_one({'id':'catalogue','revision':body.revision},{'$set':{'draft':data,'workflow':'draft','updated_at':now()},'$inc':{'revision':1}})
    if not r.modified_count:fail(409,'VERSION_CONFLICT','Presentation changed. Reload before saving.')
    await db.shop_presentation_history.insert_one(document(snapshot=old,actor_id=user['id']))
    await audit(user,'shop.presentation_saved','shop_presentation','catalogue');return await get(user)

class Publish(Input):
    revision:int
    reason:str=Field(min_length=3,max_length=1000)

@router.post('/cms/shop-presentation/publish',response_model=Result)
async def publish(body:Publish,user=Depends(current_user)):
    await require(user,'cms.publish');old=await get(user)
    if not all(old['draft']['title'].get(l,'').strip() for l in ('en','el')):fail(422,'TRANSLATIONS_REQUIRED','Complete both presentation titles before publication.')
    result=await db.shop_presentations.update_one({'id':'catalogue','revision':body.revision},{'$set':{'publication':old['draft'],'workflow':'published','published_at':now()},'$inc':{'revision':1}})
    if not result.modified_count:fail(409,'VERSION_CONFLICT','Presentation changed. Reload first.')
    await db.shop_presentation_history.insert_one(document(snapshot=old,actor_id=user['id']))
    await audit(user,'shop.presentation_published','shop_presentation','catalogue');return await get(user)

@router.get('/cms/shop-presentation/history',response_model=list[Result])
async def history(user=Depends(current_user)):
    await action(user,'shop.presentation.edit');return await db.shop_presentation_history.find({},{'_id':0}).sort('created_at',-1).limit(50).to_list(50)

class Restore(Input):
    revision:int
    history_id:str

@router.post('/cms/shop-presentation/restore',response_model=Result)
async def restore(body:Restore,user=Depends(current_user)):
    await action(user,'shop.presentation.edit')
    record=await db.shop_presentation_history.find_one({'id':body.history_id},{'_id':0})
    if not record:fail(404,'NOT_FOUND','Presentation revision not found.')
    return await save(Presentation(**record['snapshot']['draft'],revision=body.revision),user)

@router.get('/public/shop-presentation',response_model=Result)
async def public_presentation():
    row=await db.shop_presentations.find_one({'id':'catalogue'},{'_id':0,'publication':1})
    return (row or {}).get('publication') or {}