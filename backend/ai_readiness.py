"""Versioned, explainable completeness/readiness; scores never authorize an action."""
from core import db,now,customer_record,permissions,fail,require
from ai_data import FIELDS,OPTIONAL,COLLECTIONS,IDENTITY_FIELDS,current_verification,field_valid,value_hash,record_value
from sensitive_data import mask_identifier

POLICY_VERSION='rteq-readiness-v1'
WEIGHTS={'customer':20,'tools':20,'licenses':20,'communications':20,'vehicles':20}

async def vat_verified(customer):
    evidence=customer.get('vat_validation',{})
    if evidence.get('state')!='valid' or not evidence.get('lookup_id'):return False
    row=await db.vies_checks.find_one({'id':evidence['lookup_id'],'state':'valid','environment':'production','expires_at':{'$gt':now()},
        'full_vat_number':customer.get('vat_number'),'crm_country_code':customer.get('country_code')},{'_id':0,'id':1})
    return bool(row)

def fields_for(record,kind,vat_ok=False,include_values=False):
    results=[];optional=OPTIONAL[kind].copy()
    if kind=='customer' and record.get('customer_type')=='individual':optional|={'business_name','legal_name','vat_number','tax_office','industry','website'}
    for key in FIELDS[kind]:
        value=record_value(record,key)
        valid=field_valid(kind,key,value) and value!='unknown'
        verified=valid and (vat_ok if kind=='customer' and key=='vat_number' else current_verification(record,key))
        if kind=='customer' and key in ('primary_first_name','primary_last_name') and record.get('primary_first_name') and record.get('primary_last_name'):
            if (record['primary_first_name']+' '+record['primary_last_name']).strip()!=str(record.get('name','')).strip():verified=False
        proofs=record.get('ai_verification')
        proof=proofs.get(key) if isinstance(proofs,dict) else None
        if not isinstance(proof,dict):proof=None
        state='verified' if verified else 'missing' if not valid else 'stale' if proof and proof.get('state')=='verified' else 'unverified'
        row={'key':key,'state':state,'complete':valid,'verified':verified,'required':key not in optional,'provider_required':key=='vat_number',
            'reviewed_at':proof.get('reviewed_at') if proof else None}
        if include_values:row['value']=mask_identifier(value) if kind=='vehicles' and key in ('vin','license_plate') else value
        results.append(row)
    return results

def group_score(rows,applicable=True):
    fields=[f for r in rows for f in r['fields'] if f['required']]
    total=len(fields)
    return {'applicable':applicable,'complete':round(100*sum(f['complete'] for f in fields)/total) if total else 0,
        'verified':round(100*sum(f['verified'] for f in fields)/total) if total else 0,
        'missing':sum(not f['complete'] for f in fields),'unverified':sum(f['complete'] and not f['verified'] for f in fields),
        'records':rows,'record_count':len(rows)}

async def readiness(user,cid,include_values=False):
    customer=await customer_record(user,cid,'customer.read')
    fields=fields_for(customer,'customer',await vat_verified(customer),include_values)
    main=[f for f in fields if f['key'] not in ('preferred_language','communication_channel')]
    comm=[f for f in fields if f['key'] in ('preferred_language','communication_channel')]
    groups={'customer':group_score([{'id':cid,'kind':'customer','title':customer.get('business_name') or customer.get('name'),
        'revision':customer.get('record_version',1),'fields':main}]),'communications':group_score([{'id':cid,'kind':'customer','title':'Communication preferences','revision':customer.get('record_version',1),'fields':comm}])}
    all_records={}
    for kind in ('tools','licenses','devices','vehicles'):
        from customer360_policy import allowed
        permitted=await allowed(user,cid,'licenses.read' if kind=='licenses' else 'remote.read' if kind=='devices' else 'tools.read')
        records=[]
        if permitted:
            if kind=='devices':
                async for tool in db.customer_tools.find({'customer_id':cid},{'_id':0,'remote_endpoints':1,'record_version':1}):
                    records.extend([{**e,'record_version':tool.get('record_version',1)} for e in tool.get('remote_endpoints',[])])
            else:
                query={'customer_id':cid}
                if kind=='licenses':query.update(type={'$in':['support','Support']},migrated_to={'$exists':False})
                records=await db[COLLECTIONS[kind]].find(query,{'_id':0}).limit(100).to_list(100)
        all_records[kind]=records
        rows=[{'id':r['id'],'kind':kind,'title':r.get('name') or ' '.join(str(r.get(k,'')) for k in ('brand','model','make')).strip() or kind,
            'revision':r.get('record_version',1),'fields':fields_for(r,kind,False,include_values)} for r in records]
        groups[kind]=group_score(rows,applicable=permitted and (bool(records) if kind in ('vehicles','devices') else True))
    # Devices are an explicit subdimension. Live connection claims remain unavailable,
    # rather than treating absent provider integration as "offline" or verified.
    groups['devices']['provider_status']='not_connected'
    # Device registration belongs to the tool-data dimension. The provider's live
    # connection status is not inferred and is not a fabricated completeness field.
    tool_fields=[f for r in groups['tools']['records'] for f in r['fields'] if f['required']]
    device_fields=[f for r in groups['devices']['records'] for f in r['fields'] if f['required']]
    if not tool_fields:tool_fields=fields_for({},'tools')
    if not device_fields:device_fields=fields_for({},'devices')
    combined=tool_fields+device_fields
    groups['tools']['complete']=round(100*sum(f['complete'] for f in combined)/len(combined))
    groups['tools']['verified']=round(100*sum(f['verified'] for f in combined)/len(combined))
    groups['tools']['includes_device_registration']=True
    applicable=[k for k in WEIGHTS if groups[k]['applicable']]
    denominator=sum(WEIGHTS[k] for k in applicable)
    overall_complete=round(sum(groups[k]['complete']*WEIGHTS[k] for k in applicable)/denominator) if denominator else 0
    overall_verified=round(sum(groups[k]['verified']*WEIGHTS[k] for k in applicable)/denominator) if denominator else 0
    critical=IDENTITY_FIELDS+(['business_name'] if customer.get('customer_type')=='business' else [])
    fieldmap={f['key']:f for f in fields}
    identity_ok=all(fieldmap[k]['verified'] for k in critical)
    marketing_event=await db.customer_consents.find_one({'customer_id':cid,'sender_org_id':'rteq','channel':'email','purpose':'marketing'},{'_id':0,'allowed':1},sort=[('created_at',-1)])
    # Consent alone does not override a partner's marketing ownership. No automatic
    # transfer of rights occurs when a dealer contract expires.
    rteq_marketing=bool(customer.get('owner_org_id')=='rteq' and marketing_event and marketing_event.get('allowed') is True and customer.get('marketing_consent') is True)
    snapshot={'customer':[(f['key'],value_hash(customer.get(f['key'])),f['verified']) for f in fields]}
    for kind,rows in all_records.items():snapshot[kind]=[(r['id'],r.get('record_version'),[(k,value_hash(record_value(r,k)),current_verification(r,k)) for k in FIELDS[kind]]) for r in rows]
    core_fields=[f for f in main if f['required']]
    dependencies=[{'key':'registered_tools','complete':bool(all_records['tools'])},{'key':'support_license','complete':any(x.get('type')=='support' for x in all_records['licenses'])},
        {'key':'teamviewer_record','complete':any(bool(x.get('teamviewer_id')) for x in all_records['devices'])}]
    profile_complete=round(100*(sum(f['complete'] for f in core_fields)+sum(x['complete'] for x in dependencies))/(len(core_fields)+len(dependencies)))
    return {'customer_id':cid,'customer_name':customer.get('business_name') or customer.get('name'),'policy_version':POLICY_VERSION,
        'profile_completeness':profile_complete,'profile_dependencies':dependencies,'overall_completeness':overall_complete,'overall_readiness':overall_verified,
        'groups':groups,'identity_verified':identity_ok,'identity_gaps':[k for k in critical if not fieldmap[k]['verified']],
        'snapshot_hash':value_hash(snapshot),'relationship':{'type':'direct' if customer.get('owner_org_id')=='rteq' else 'partner','owner_org_id':customer.get('owner_org_id'),'rteq_marketing_allowed':rteq_marketing},
        'can_verify':'ai.verify' in permissions(user),'can_edit':'customer.write' in permissions(user),'checked_at':now()}
