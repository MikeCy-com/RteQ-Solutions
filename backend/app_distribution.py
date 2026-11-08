"""Administrator-managed download links for signed and verified RTEQ desktop/mobile releases.

A source-code repo is not a safe installer. Unreleased products have no
working download link, and user-supplied arbitrary distribution domains fail.
"""
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter,Depends
from pydantic import Field, model_validator
from auth import current_user
from core import db,Input,Result,audit,require,now,fail,permissions,staff

router=APIRouter(prefix='/admin')
CHANNELS=('pos_windows','technician_android','technician_ios')
DEFAULT_ITEM={'status':'unavailable','version':'','url':'','signed':False,'verified':False,'notes_en':'','notes_el':''}

def trusted_download_url(url):
    if not url:return True
    try:p=urlsplit(url)
    except ValueError:return False
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.port or p.query or p.fragment:return False
    hostname=p.hostname.lower()
    if hostname=='rteqsolutions.com' or hostname.endswith('.rteqsolutions.com'):return True
    # Official release assets only, not arbitrary GitHub users/repos or raw downloads.
    return hostname=='github.com' and p.path.startswith('/MikeCy-com/RteQ-Solutions/releases/download/')

class AppRelease(Input):
    status:Literal['unavailable','testing','released']='unavailable'
    version:str=Field(default='',max_length=40)
    url:str=Field(default='',max_length=600)
    signed:bool=False
    verified:bool=False
    notes_en:str=Field(default='',max_length=800)
    notes_el:str=Field(default='',max_length=800)

    @model_validator(mode='after')
    def check_release(self):
        if not trusted_download_url(self.url):
            raise ValueError('Download URL must use the approved RTEQ HTTPS domain or official GitHub release.')
        if self.status=='released' and (not self.url or not self.version or not self.signed or not self.verified):
            raise ValueError('A release requires a verified installer URL, version, signing and device testing.')
        return self

class DistributionSettings(Input):
    pos_windows:AppRelease=Field(default_factory=AppRelease)
    technician_android:AppRelease=Field(default_factory=AppRelease)
    technician_ios:AppRelease=Field(default_factory=AppRelease)
    revision:int=Field(default=1,ge=1)

def safe_settings(raw):
    raw=raw or {}
    return {**{name:{**DEFAULT_ITEM,**raw.get(name,{})} for name in CHANNELS},
        'revision':raw.get('revision',1)}

@router.get('/software-distribution',response_model=Result)
async def get_distribution(user=Depends(current_user)):
    if not staff(user) or not ({'settings.write','pos.read','pos.manage','pos.sell','customer.read'}&permissions(user)):
        fail(403,'FORBIDDEN','Software distribution is available to authorized staff.')
    return safe_settings(await db.software_distribution_settings.find_one({'id':'global'},{'_id':0}))

@router.put('/software-distribution',response_model=Result)
async def put_distribution(body:DistributionSettings,user=Depends(current_user)):
    await require(user,'settings.write')
    if 'super_admin' not in user.get('roles',[]):fail(403,'OWNER_REQUIRED','Only Super Admin can publish installer links.')
    old=await db.software_distribution_settings.find_one({'id':'global'},{'_id':0})
    version=old.get('revision',1) if old else 1
    if body.revision!=version:fail(409,'VERSION_CONFLICT','Distribution settings changed. Refresh and retry.')
    data=body.model_dump(exclude={'revision'})
    if old:
        result=await db.software_distribution_settings.update_one({'id':'global','revision':version},
            {'$set':{**data,'updated_at':now(),'updated_by':user['id']},'$inc':{'revision':1}})
        if not result.modified_count:fail(409,'VERSION_CONFLICT','Refresh distribution settings.')
    else:
        from core import document
        await db.software_distribution_settings.insert_one(document(id='global',**data,revision=1,
                                                                   updated_by=user['id']))
    await audit(user,'admin.software_distribution_updated','settings','global',
        after={'releases':{name:{'status':data[name]['status'],'version':data[name]['version']}
                           for name in CHANNELS}})
    return safe_settings(await db.software_distribution_settings.find_one({'id':'global'},{'_id':0}))
