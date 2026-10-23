"""Only minimized, authorized and verified projections can cross into model context."""
import json
from core import db,now,permissions,staff,customer_record,fail,require
from ai_data import current_verification,value_hash
from ai_readiness import readiness
from ai_text import redact,terms

def verified(record,keys):return all(current_verification(record,k) for k in keys)
def safe_fields(record,keys):return {k:redact(record[k]) if isinstance(record[k],str) else record[k] for k in keys if current_verification(record,k)}
def source(id,title,data):
    text=json.dumps(data,ensure_ascii=False,sort_keys=True)
    return {'id':id,'kind':'structured','title':title,'text':text,'content_hash':value_hash(data)}

async def read_context(user,cid=None,tool_id=None):
    await require(user,'ai.use')
    if tool_id and not cid:fail(422,'CUSTOMER_REQUIRED','A registered tool requires an authorized customer context.')
    if not cid:
        return {'customer_id':None,'customer_name':None,'readiness':None,'sources':[],'facts':{'scope':'approved_shared_knowledge_only'},
            'tools':[],'checks':[],'can_escalate':False,'escalation_reason':'customer_required','snapshot_hash':value_hash({'customer':None,'permissions':sorted(permissions(user))})}
    c=await customer_record(user,cid,'customer.read')
    if c['status'] in ('blocked','suspended','inactive'):fail(403,'CUSTOMER_INACTIVE','Account-specific AI is unavailable for this customer status.')
    report=await readiness(user,cid)
    from customer360_policy import allowed
    tools=await db.customer_tools.find({'customer_id':cid},{'_id':0}).limit(100).to_list(100) if await allowed(user,cid,'tools.read') else []
    chosen=next((r for r in tools if r['id']==tool_id),None) if tool_id else None
    if tool_id and not chosen:fail(404,'NOT_FOUND','Tool not found in this customer account.')
    tool_choices=[{'id':r['id'],'name':r.get('name') or ((r.get('brand') or '')+' '+(r.get('model') or '')).strip() or 'Registered tool',
        'verified':verified(r,['brand','model','serial_number'])} for r in tools]
    checks=[{'key':'customer_identity','state':'verified' if report['identity_verified'] else 'needs_verification','missing':report['identity_gaps']}]
    result={'customer_id':cid,'customer_name':c.get('business_name'),'readiness':report,'sources':[],'facts':{'data_policy':'Only current verified fields are available.'},
        'tools':tool_choices,'checks':checks,'can_escalate':False,'escalation_reason':'identity_unverified','snapshot_hash':report['snapshot_hash']}
    if not report['identity_verified']:return result
    customer=safe_fields(c,['customer_type','business_name','country_code','status','support_enabled'])
    # Exact contact details, VAT, address and notes are intentionally not sent to a model.
    customer['marketing_permissions']={'rteq_marketing_allowed':report['relationship']['rteq_marketing_allowed'],'relationship_type':report['relationship']['type']}
    result['sources'].append(source('account:current','Verified customer context',customer))
    result['facts']['customer_identity']='verified'
    tool_ok=not chosen or verified(chosen,['brand','model','serial_number'])
    if chosen:
        checks.append({'key':'registered_tool','state':'verified' if tool_ok else 'needs_verification','missing':[k for k in ('brand','model','serial_number') if not current_verification(chosen,k)]})
        if tool_ok:
            # Serial number verifies identity, but only a suffix is disclosed to the model.
            data=safe_fields(chosen,['brand','model','purchase_date','warranty_date','support_status','technician_group'])
            serial=str(chosen['serial_number']);data['serial_suffix']=serial[-4:] if redact(serial)==serial else '[redacted]'
            result['sources'].append(source('tool:'+chosen['id'],'Verified registered tool',data))
    else:
        registered=[{**safe_fields(r,['brand','model','support_status']),'serial_suffix':str(r['serial_number'])[-4:] if redact(r['serial_number'])==str(r['serial_number']) else '[redacted]'} for r in tools if verified(r,['brand','model','serial_number'])]
        if registered:result['sources'].append(source('tools:registered','Verified registered tools',{'tools':registered[:5],'choose_a_tool_for_model_specific_checks':True}))
    licenses=await db.entitlements.find({'customer_id':cid,'type':{'$in':['support','Support']},'migrated_to':{'$exists':False}},{'_id':0}).sort('ends_at',-1).limit(100).to_list(100) if await allowed(user,cid,'licenses.read') else []
    eligible=False;license_data=[]
    for lic in licenses:
        if lic.get('tool_id') and (not chosen or lic['tool_id']!=chosen['id']):continue
        if not verified(lic,['name','type','starts_at','ends_at','status','issuer']):continue
        if lic.get('issuer')!='rteq':
            # Manufacturer activation has no verified provider connector in this phase.
            checks.append({'key':'manufacturer_license','state':'provider_required','missing':['manufacturer_activation_evidence']});continue
        data=safe_fields(lic,['name','type','tier','starts_at','ends_at','status','issuer'])
        effective='expired' if lic['ends_at']<=now() else 'not_started' if lic['starts_at']>now() else lic['status']
        data['effective_status']=effective;data['scope']='selected_tool' if lic.get('tool_id') else 'customer_wide'
        license_data.append(data)
        if lic['type']=='support' and effective=='active':eligible=True
    if license_data:result['sources'].append(source('licenses:current','Verified RTEQ entitlements',{'licenses':license_data[:5],'active_support_found':eligible}))
    checks.append({'key':'support_license','state':'active' if eligible else 'expired' if license_data and all(x['effective_status']=='expired' for x in license_data) else 'not_active' if license_data else 'needs_verification','missing':[] if eligible else ['verified_active_support_entitlement']})
    vehicles=await db.vehicles.find({'customer_id':cid},{'_id':0}).limit(100).to_list(100) if await allowed(user,cid,'tools.read') else []
    verified_vehicles=[safe_fields(v,['make','model','year','engine','fuel_type']) for v in vehicles if verified(v,['make','model','year','engine','fuel_type'])]
    if verified_vehicles:result['sources'].append(source('vehicles:current','Verified vehicle records',verified_vehicles[:5]))
    support_flag=current_verification(c,'support_enabled') and c.get('support_enabled') is True
    result['can_escalate']=bool(eligible and tool_ok and support_flag and ('support.write' in permissions(user) if staff(user) else 'self.write' in permissions(user)))
    result['escalation_reason']='ready' if result['can_escalate'] else 'support_disabled_or_unverified' if not support_flag else 'tool_unverified' if not tool_ok else 'license_required'
    for kind,coll,perm,fields in [('tickets','tickets','support.read',['ticket_no','status','priority']),('file_orders','file_orders','file.read',['order_no','status','token_total'])]:
        if staff(user) and perm not in permissions(user):continue
        await customer_record(user,cid,perm)
        query={'customer_id':cid}
        if 'technician' in user['roles'] and not set(user['roles'])&{'admin','super_admin'}:query['assigned_user_id']=user['id']
        rows=await db[coll].find(query,{'_id':0,**{k:1 for k in fields}}).sort('created_at',-1).limit(8).to_list(8)
        if rows:result['sources'].append(source(kind+':current','Current '+kind.replace('_',' ')+' status',rows))
    if not staff(user) or 'finance.read' in permissions(user):
        await customer_record(user,cid,'finance.read')
        wallet=await db.wallets.find_one({'customer_id':cid},{'_id':0,'available':1,'reserved':1})
        entries=await db.wallet_entries.find({'customer_id':cid},{'_id':0,'type':1,'amount_tokens':1}).limit(10000).to_list(10000)
        available=reserved=0;valid=len(entries)<10000
        for e in entries:
            amount=e.get('amount_tokens');kind=e.get('type')
            if not isinstance(amount,int) or amount<0 or kind not in ('credit','debit','hold','release','refund'):valid=False;break
            if kind in ('credit','refund'):available+=amount
            elif kind=='debit':available-=amount
            elif kind=='hold':available-=amount;reserved+=amount
            elif kind=='release':available+=amount;reserved-=amount
        if wallet and valid and available==wallet['available'] and reserved==wallet['reserved'] and min(available,reserved)>=0:
            result['sources'].append(source('wallet:current','Reconciled token wallet',{'available_tokens':available,'reserved_tokens':reserved,'basis':'posted_ledger','currency_conversion':'not_assumed'}))
        else:checks.append({'key':'wallet','state':'unverified','missing':['ledger_reconciliation']})
    result['facts'].update(support_eligible=result['can_escalate'],remote_access='not_available_to_ai',financial_writes='prohibited',manufacturer_activation='provider_evidence_required')
    result['snapshot_hash']=value_hash({'readiness':report['snapshot_hash'],'sources':[(s['id'],s['content_hash']) for s in result['sources']],
        'permissions':sorted(permissions(user)),'marketing':customer['marketing_permissions'],'can_escalate':result['can_escalate']})
    return result

async def catalogue_sources(question,language):
    tokens=terms(question,True)[:12]
    if not tokens:return []
    import re
    pattern='|'.join(re.escape(t) for t in tokens if len(t)>2)
    if not pattern:return []
    rows=await db.products.find({'publication':{'$type':'object'},'reviewed_by':{'$type':'string'},
        '$or':[{f'publication.title.{language}':{'$regex':pattern,'$options':'i'}},{'publication.brand':{'$regex':pattern,'$options':'i'}}]},
        {'_id':0,'id':1,'publication':1}).limit(3).to_list(3)
    result=[]
    for row in rows:
        p=row['publication']
        localized=[p.get(field,{}).get(language,'') for field in ('description','body')]
        content_language=language if any(localized) else 'en'
        content=localized if any(localized) else [p.get(field,{}).get('en','') for field in ('description','body')]
        text=redact('\n'.join(part for part in content if part))
        result.append({'id':'product:'+row['id'],'kind':'catalogue','title':redact(p['title'].get(language) or p['title'].get('en','')),
            'text':text[:1500],'content_hash':value_hash(p),'product_id':row['id'],'language':content_language})
    return result