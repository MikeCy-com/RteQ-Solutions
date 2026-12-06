"""Paid Shop licence grants use the canonical Customer360 collections.

Never manufacture a vendor activation or a purchased tool. The immutable
purchase snapshot defines the coverage; live ownership is rechecked at issue.
"""
from datetime import datetime, timezone, timedelta
from pydantic import Field
from core import Input, db, document, now, digest, fail, audit, event, transaction

KINDS={'updates':'update_licenses','support':'entitlements','subscription':'subscriptions','software':'subscriptions'}
PRODUCT_KINDS={'update_license':'updates','support_license':'support','subscription':'subscription','software':'software'}


async def snapshot_license_grants(lines):
    grants=[]
    for index,line in enumerate(lines):
        kind=PRODUCT_KINDS.get(line.get('product_type'))
        if not kind:
            continue
        product=await db.products.find_one({'id':line['product_id'],'publication':{'$type':'object'}},
            {'_id':0,'publication':1})
        publication=(product or {}).get('publication') or {}
        ids=publication.get('license_definition_ids') or []
        if not ids and kind=='software':
            # Software with no entitlement definition remains manual delivery.
            continue
        if not ids or not isinstance(ids,list) or len(ids)>10 or len(set(ids))!=len(ids):
            fail(409,'LICENSE_DEFINITION_REQUIRED','The purchased license requires a valid entitlement definition.')
        if line.get('quantity')!=1:
            fail(422,'LICENSE_QUANTITY_REVIEW','Purchase one license per line so its coverage can be assigned unambiguously.')
        definitions=await db.license_definitions.find({'id':{'$in':ids},'status':'active'},{'_id':0}).limit(10).to_list(10)
        if len(definitions)!=len(ids):
            fail(409,'LICENSE_DEFINITION_REQUIRED','A purchased license definition is unavailable.')
        for definition in sorted(definitions,key=lambda d:d['id']):
            days=definition.get('duration_days')
            title=(definition.get('title') or {}).get('en')
            scope=definition.get('support_scope','none')
            requires_tool=definition.get('requires_tool') is True or kind=='updates'
            eligible=definition.get('eligible_product_ids') or []
            if (definition.get('entitlement_kind')!=kind or type(days) is not int or not 1<=days<=3650
                    or not isinstance(title,str) or not 2<=len(title)<=180
                    or (requires_tool and not eligible)
                    or definition.get('renewal_behavior') not in ('extend','restart','manual')
                    or definition.get('activation_workflow') not in ('manual','vendor_api')
                    or (kind=='support' and scope not in ('tool','customer','both'))):
                fail(409,'LICENSE_DEFINITION_INVALID','The purchased license configuration requires review.')
            product_targets=publication.get('eligible_tool_ids') or []
            if requires_tool and product_targets:
                eligible=sorted(set(eligible)&set(product_targets))
                if not eligible:
                    fail(409,'LICENSE_TARGET_REQUIRED','No compatible purchased tool is configured.')
            # Both coverage scopes require two explicit assignments, not a guessed target.
            for coverage in (['customer','tool'] if scope=='both' else [scope]):
                tool_bound=(coverage=='tool') if kind=='support' else requires_tool
                grants.append({'key':str(index)+':'+definition['id']+':'+coverage,
                    'line_index':index,'product_id':line['product_id'],'definition_id':definition['id'],
                    'definition_revision':definition.get('revision',1),'kind':kind,'name':title,
                    'duration_days':days,'requires_tool':tool_bound,'eligible_product_ids':eligible if tool_bound else [],
                    'support_scope':coverage,'categories':definition.get('categories') or [],
                    'remote_eligible':definition.get('remote_eligible') is True,
                    'renewal_behavior':definition['renewal_behavior'],'activation_workflow':definition['activation_workflow'],
                    'provider_adapter':definition.get('provider_adapter') or ''})
    return grants


class LicenseFulfil(Input):
    grant_key:str=Field(min_length=1,max_length=240)
    tool_id:str|None=Field(default=None,max_length=128)
    renew_license_id:str|None=Field(default=None,max_length=128)
    activation_reference:str=Field(default='',max_length=200)
    reason:str=Field(min_length=5,max_length=1000)


def _expiry(value):
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (AttributeError,ValueError,TypeError):
        fail(409,'LICENSE_DATE_INVALID','Existing coverage dates require review.')


async def fulfil_paid_license(order_id, body, actor, scope, *, automatic=False):
    """One transaction owns the entitlement and its order fulfilment receipt."""
    async def commit(session):
        order=await db.checkout_orders.find_one({'$and':[scope,{'id':order_id}]},{'_id':0},session=session)
        if not order:
            fail(404,'NOT_FOUND','Order not found.')
        if order.get('payment_status')!='paid' or order.get('verified_source')!='provider_api' or order.get('livemode') is not True:
            fail(409,'LICENSE_PAYMENT_REQUIRED','Only a verified live paid order can grant coverage.')
        if order.get('dealer_org_id') or order.get('beneficiary_customer_id') not in (None,order.get('customer_id')):
            fail(409,'LICENSE_BENEFICIARY_REVIEW','Dealer or beneficiary coverage requires an explicit reviewed customer assignment.')
        grants=order.get('license_grants') or []
        grant=next((x for x in grants if x.get('key')==body.grant_key),None)
        if not grant or grant.get('kind') not in KINDS:
            fail(404,'LICENSE_GRANT_NOT_FOUND','Purchased entitlement not found.')
        saved=next((x for x in order.get('license_fulfilments',[]) if x.get('grant_key')==body.grant_key),None)
        if saved:
            if saved.get('tool_id')!=body.tool_id or saved.get('renew_license_id')!=body.renew_license_id:
                fail(409,'LICENSE_ALREADY_FULFILLED','This entitlement has already been assigned.')
            return saved
        customer_id=order['customer_id']
        customer=await db.customers.find_one({'id':customer_id,'status':'active','onboarding_state':{'$ne':'pending'}},
            {'_id':0,'id':1},session=session)
        if not customer:
            fail(409,'LICENSE_CUSTOMER_REQUIRED','The customer must be active.')
        approval=await db.launch_approvals.find_one({'gate':'shop_license_fulfilment','status':'approved',
            'evidence_reference':{'$type':'string','$ne':''}},{'_id':0},session=session)
        if not approval:
            fail(503,'LICENSE_FULFILMENT_GATED','Licence fulfilment awaits approved operational policy.')
        if automatic:
            if (grant['kind']!='support' or grant['requires_tool'] or grant['activation_workflow']!='manual'
                    or grant.get('provider_adapter') or grant['definition_id'] not in approval.get('automatic_internal_support_ids',[])
                    or body.renew_license_id or body.activation_reference):
                fail(409,'LICENSE_MANUAL_REVIEW','This purchase requires operator review.')
        elif not body.activation_reference.strip():
            fail(422,'ACTIVATION_EVIDENCE_REQUIRED','Record the completed activation or approved internal coverage reference.')
        if grant['requires_tool']:
            if not body.tool_id:
                fail(422,'TOOL_REQUIRED','Select an eligible purchased tool.')
            tool=await db.customer_tools.find_one({'id':body.tool_id,'customer_id':customer_id,'status':'active',
                'product_id':{'$in':grant['eligible_product_ids']}},{'_id':0,'id':1,'record_version':1},session=session)
            if not tool:
                fail(404,'TOOL_NOT_ELIGIBLE','An active compatible purchased tool was not found.')
            lock=await db.customer_tools.update_one({'id':tool['id'],'customer_id':customer_id,'status':'active',
                'record_version':tool.get('record_version',1)},{'$inc':{'license_assignment_revision':1}},session=session)
            if not lock.modified_count:
                fail(409,'TOOL_CHANGED','Tool ownership or status changed.')
        elif body.tool_id:
            fail(422,'TOOL_NOT_REQUIRED','This coverage is customer-wide.')
        collection=db[KINDS[grant['kind']]]
        moment=datetime.now(timezone.utc)
        stamp=moment.isoformat()
        name=grant['name']
        license_type=grant['definition_id']
        key=digest(customer_id+':'+str(body.tool_id)+':'+license_type.casefold()+':'+name.casefold())
        match={'customer_id':customer_id,'tool_id':body.tool_id,'license_definition_id':grant['definition_id']}
        history={'at':stamp,'actor_id':actor['id'],'actor_name':actor.get('name','Shop licence operator'),
            'action':'shop_renewal' if body.renew_license_id else 'shop_activation','reason':body.reason,'order_id':order_id}
        previous_coverage=None
        if body.renew_license_id:
            existing=await collection.find_one({**match,'id':body.renew_license_id,'status':{'$in':['active','expired']}},
                {'_id':0},session=session)
            if not existing or existing.get('name')!=name or existing.get('license_type')!=license_type:
                fail(409,'LICENSE_RENEWAL_MISMATCH','Select the matching eligible existing entitlement.')
            if grant['renewal_behavior']=='manual':
                fail(409,'LICENSE_MANUAL_REVIEW','This definition does not permit automatic term calculation.')
            previous_coverage={k:existing.get(k) for k in ('ends_at','status','purchase_reference','renewal_date','activation_reference')}
            old_end=_expiry(existing['ends_at'])
            if grant['renewal_behavior']=='restart' and old_end>moment:
                fail(409,'LICENSE_RENEWAL_REVIEW','Restarting must not discard remaining coverage.')
            start=max(moment,old_end) if grant['renewal_behavior']=='extend' else moment
            end=(start+timedelta(days=grant['duration_days'])).isoformat()
            if end<=existing['ends_at']:
                fail(409,'LICENSE_RENEWAL_REVIEW','Renewal must extend coverage.')
            changes={'ends_at':end,'status':'active','active_key':key,'renewal_date':stamp,
                'purchase_reference':order_id,'updated_at':stamp,'activation_reference':body.activation_reference}
            updated=await collection.update_one({'id':existing['id'],'customer_id':customer_id,
                'record_version':existing.get('record_version',1),'status':existing['status']},
                {'$set':changes,'$inc':{'record_version':1},'$push':{'history':history}},session=session)
            if not updated.modified_count:
                fail(409,'VERSION_CONFLICT','The entitlement changed.')
            license_id=existing['id']
            issued_version=existing.get('record_version',1)+1
        else:
            # Also block overlapping legacy records that have no definition ID.
            overlap=await collection.find_one({'customer_id':customer_id,'tool_id':body.tool_id,
                'status':'active','ends_at':{'$gt':stamp},'$or':[{'license_definition_id':grant['definition_id']},
                {'name':name}]},{'_id':0,'id':1},session=session)
            if overlap:
                fail(409,'LICENSE_RENEWAL_REQUIRED','Existing active coverage requires an explicit renewal.')
            await collection.update_many({'active_key':key,'ends_at':{'$lte':stamp}},
                {'$unset':{'active_key':''}},session=session)
            end=(moment+timedelta(days=grant['duration_days'])).isoformat()
            row=document(customer_id=customer_id,name=name,license_type=license_type,
                license_definition_id=grant['definition_id'],tool_id=body.tool_id,
                type='support' if grant['kind']=='support' else 'updates' if grant['kind']=='updates' else 'subscription',
                starts_at=stamp,ends_at=end,status='active',record_version=1,active_key=key,
                purchase_reference=order_id,shop_order_id=order_id,activation_reference=body.activation_reference,
                renewal_date='',renewal_price_minor=0,currency=order['currency'].upper(),
                categories=grant['categories'] if grant['kind']=='support' else [],
                remote_eligible=bool(grant['kind']=='support' and grant['remote_eligible'] and not automatic),
                alert_days=[30,14,7],history=[history],created_by=actor['id'])
            await collection.insert_one(row,session=session)
            license_id=row['id']
            issued_version=1
        receipt={'grant_key':grant['key'],'kind':grant['kind'],'license_id':license_id,
            'tool_id':body.tool_id,'renew_license_id':body.renew_license_id,'ends_at':end,'fulfilled_at':stamp,
            'issued_record_version':issued_version,'previous_coverage':previous_coverage}
        all_receipts=order.get('license_fulfilments',[])+[receipt]
        finished=len(all_receipts)==len(grants)
        # Do not mark mixed physical/digital orders completed without other fulfilment evidence.
        values={'license_fulfilment_status':'completed' if finished else 'partially_fulfilled'}
        if finished and {g['line_index'] for g in grants}==set(range(len(order['items']))):
            values['fulfilment_status']='completed'
        saved=await db.checkout_orders.update_one({'id':order_id,'payment_status':'paid',
            'license_fulfilments.grant_key':{'$ne':grant['key']}},
            {'$set':values,'$push':{'license_fulfilments':receipt},'$inc':{'fulfilment_revision':1}},session=session)
        if not saved.modified_count:
            fail(409,'LICENSE_ORDER_CHANGED','Order changed during activation.')
        await audit(actor,'shop.license_fulfilled','checkout_order',order_id,
            after={'license_id':license_id,'definition_id':grant['definition_id'],'tool_id':body.tool_id,
                   'renewal':bool(body.renew_license_id)},session=session)
        await event('licenses.updated',customer_id,license_id,session=session)
        return receipt
    return await transaction(commit)


async def auto_fulfil_paid_licenses(limit=10):
    """Bounded internal support activation; external or ambiguous grants stay pending."""
    approval=await db.launch_approvals.find_one({'gate':'shop_license_fulfilment','status':'approved',
        'evidence_reference':{'$type':'string','$ne':''}},{'_id':0,'automatic_internal_support_ids':1})
    ids=(approval or {}).get('automatic_internal_support_ids') or []
    if not ids:
        return
    rows=await db.checkout_orders.find({'payment_status':'paid','livemode':True,'verified_source':'provider_api',
        'license_fulfilment_status':{'$in':['awaiting_activation','partially_fulfilled']},
        'license_grants':{'$elemMatch':{'kind':'support','definition_id':{'$in':ids},'requires_tool':False,
            'activation_workflow':'manual','provider_adapter':''}},
        'license_auto_reviewed':{'$ne':True}}, {'_id':0,'id':1,'license_grants':1,'license_fulfilments':1}
        ).sort('verified_at',1).limit(limit).to_list(limit)
    for row in rows:
        completed={x['grant_key'] for x in row.get('license_fulfilments',[])}
        for grant in row['license_grants']:
            if (grant['key'] in completed or grant['kind']!='support' or grant['requires_tool']
                    or grant['definition_id'] not in ids or grant.get('provider_adapter')
                    or grant['activation_workflow']!='manual'):
                continue
            try:
                await fulfil_paid_license(row['id'],LicenseFulfil(grant_key=grant['key'],reason='Approved internal support activation'),
                    {'id':'system:shop-licenses','name':'Shop licence fulfilment'}, {}, automatic=True)
            except Exception:
                # A failed or conflicting automatic operation must be reviewed,
                # not silently renewed, redirected, or repeatedly attempted.
                await db.checkout_orders.update_one({'id':row['id'],'payment_status':'paid'},
                    {'$set':{'license_auto_review_required':True}})
        await db.checkout_orders.update_one({'id':row['id'],'payment_status':'paid'},
            {'$set':{'license_auto_reviewed':True}})
