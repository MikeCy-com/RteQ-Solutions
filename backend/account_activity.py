"""Private, permission-specific customer activity and approved download pages."""
import re
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, Response
from pydantic import Field
from auth import current_user
from core import Input, Result, audit, db, fail, now, permissions, customer_record, staff
from customer360_policy import allowed
from customer360_records import public_licence_events, query_for
from portal_devices import LICENCES, portal_only
from shop_policy import order_scope

router=APIRouter()


class DeliveryPage(Input):
    url:str=Field(max_length=500)
    revision:int=Field(ge=0)


def vendor_page(value):
    # A public HTTPS vendor page only. No signed links, credentials, port or query.
    if not isinstance(value,str) or not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9._~+/-]*)?',value):
        return False
    host=urlsplit(value).hostname or ''
    return (len(host)<=253 and bool(re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host))
            and not host.endswith(('.internal','.local','.localhost','.invalid','.test')))


@router.put('/shop/management/orders/{order_id}/download-page',response_model=Result)
async def set_page(order_id:str,body:DeliveryPage,user=Depends(current_user)):
    if 'super_admin' not in user.get('roles',[]):
        fail(403,'SUPER_ADMIN_REQUIRED','Super Admin required.')
    scope=await order_scope(user,'shop.orders.manage')
    if body.url and not vendor_page(body.url):
        fail(422,'INVALID_PAGE','Enter a public HTTPS vendor page without parameters.')
    query={'id':order_id,'download_revision':body.revision or {'$in':[None,0]}}
    if body.url:
        query.update(payment_status='paid',verified_source='provider_api')
    result=await db.checkout_orders.update_one({'$and':[scope,query]},
        {'$set':{'download_page':body.url,'updated_at':now()},'$inc':{'download_revision':1}})
    if not result.matched_count:
        fail(409,'REVIEW_ORDER','Check the payment and reload this order before saving.')
    await audit(user,'shop.download_page','checkout_order',order_id,after={'enabled':bool(body.url)})
    return {'download_revision':body.revision+1,'download_page':body.url}


@router.get('/portal/account-activity',response_model=Result)
async def activity(customer_id:str,response:Response,user=Depends(current_user)):
    portal_only(user)
    response.headers['Cache-Control']='private, no-store'
    cid=customer_id
    async def visible(permission):
        return permission not in user.get('denials',[]) and await allowed(user,cid,permission)
    licences=await visible('licenses.read')
    if not licences and not await visible('tools.read'):
        fail(404,'NOT_FOUND','Account not available.')
    events=[]
    downloads=[]
    if await visible('customer.documents.read'):
        docs=await db.customer_documents.find({'customer_id':cid,'visibility':'customer','is_deleted':False,
            'category':{'$in':['purchase','support','warranty','manual','software']},'status':'clean'},
            {'_id':0,'id':1,'original_filename':1,'created_at':1}).sort([('created_at',-1),('id',-1)]).limit(100).to_list(100)
        downloads.extend({'id':row['id'],'title':row['original_filename'],'kind':'document'} for row in docs)
    if 'shop.orders.view' in permissions(user) and cid in user.get('customer_ids',[]) and await visible('finance.read'):
        scope=await order_scope(user)
        account={'customer_id':cid} if 'dealer' not in user['roles'] else {'$or':[{'buyer_customer_id':cid},{'customer_id':cid}]}
        query={'$and':[scope,account]}
        fields={'_id':0,'order_no':1,'id':1,'created_at':1}
        orders=await db.checkout_orders.find(query,fields).sort([('created_at',-1),('id',-1)]).limit(50).to_list(50)
        for row in orders:
            events.append({'at':row.get('created_at'),'kind':'order','id':row['id'],'name':row.get('order_no') or row['id']})
        available={**query,'payment_status':'paid','verified_source':'provider_api','download_page':{'$gt':''}}
        pages=await db.checkout_orders.find(available,{'_id':0,'order_no':1,'id':1,'download_page':1}).sort('created_at',-1).limit(100).to_list(100)
        downloads.extend({'id':row['id'],'title':row.get('order_no') or row['id'],'kind':'software','url':row['download_page']}
                         for row in pages if vendor_page(row.get('download_page')))
    if licences:
        for kind,collection in LICENCES.items():
            fields={'_id':0,'id':1,'name':1,'history':{'$slice':-50},'created_at':1}
            records=await db[collection].find(query_for(cid,kind),fields).sort([('updated_at',-1),('id',-1)]).limit(50).to_list(50)
            for row in records:
                changes=public_licence_events(row)
                if not changes and row.get('created_at'):
                    changes=[{'at':row['created_at'],'action':'registered'}]
                events.extend({'at':item['at'],'action':item['action'],'kind':kind,'name':row.get('name') or kind} for item in changes)
    events=[e for e in events if isinstance(e.get('at'),str)]
    events.sort(key=lambda e:e['at'],reverse=True)
    return {'events':events[:50],'downloads':downloads}


class Registration(Input):
    language:Literal['en','el']='en'
    name:str=Field(min_length=2,max_length=100)
    brand:str=Field(min_length=1,max_length=60)
    serial_number:str=Field(min_length=2,max_length=160,pattern=r'^[A-Za-z0-9][A-Za-z0-9._/ -]+$')
    request_id:str=Field(min_length=8,max_length=80,pattern=r'^[a-zA-Z0-9-]+$')


@router.post('/portal/device-requests/{cid}',response_model=Result)
async def register(cid:str,body:Registration,user=Depends(current_user)):
    from support import Ticket, open_ticket
    from sensitive_data import mask_identifier
    portal_only(user)
    await customer_record(user,cid,'tools.read')
    await customer_record(user,cid,'support.read')
    if '://' in body.serial_number or any(c in body.brand+body.name for c in '\r\n'):
        fail(422,'INVALID_DEVICE','Check the device details.')
    el=body.language=='el'
    title='Εγγραφή συσκευής' if el else 'Device registration'
    prompt=('Επιβεβαιώστε την ιδιοκτησία πριν από την εγγραφή της συσκευής.' if el else
            'Please verify ownership before registering this device.')
    ticket=Ticket(customer_id=cid,category='sales',subject=title+' · '+body.name,
                  description=prompt+' '+body.brand+' · '+body.name+
                              ' · '+mask_identifier(body.serial_number))
    result=await open_ticket(ticket,user,idempotency_key=body.request_id,source='device_registration',registration=body)
    return {'id':result['id'],'ticket_no':result['ticket_no']}


@router.get('/support/tickets/{ticket_id}/registration',response_model=Result)
async def review_device(ticket_id:str,response:Response,user=Depends(current_user)):
    from support import get_ticket
    from sensitive_data import decrypt_identifier
    from customer360_policy import authorize
    response.headers['Cache-Control']='private, no-store'
    if not staff(user):
        fail(403,'STAFF_REQUIRED','Staff review required.')
    ticket=await get_ticket(user,ticket_id)
    if ticket.get('_skill_claimable') or not ticket.get('registration') or ticket.get('source')!='device_registration':
        fail(404,'NOT_FOUND','Registration unavailable.')
    cid=ticket['customer_id']
    await authorize(user,cid,'tools.read')
    await authorize(user,cid,'tools.write')
    await authorize(user,cid,'support.write')
    serial=decrypt_identifier(ticket,'registration_serial')
    device=ticket['registration']
    if not serial:
        fail(409,'INVALID_DEVICE','Serial number unavailable.')
    match=await db.customer_tools.find_one({'serial_number':{'$regex':'^'+re.escape(serial)+'$','$options':'i'},
        'brand':{'$regex':'^'+re.escape(device['brand'])+'$','$options':'i'}},{'_id':0,'id':1})
    await audit(user,'device.registration_reviewed','ticket',ticket_id)
    return {'customer_id':cid,'brand':device['brand'],'name':device['name'],'serial_number':serial,'possible_duplicate':bool(match)}
