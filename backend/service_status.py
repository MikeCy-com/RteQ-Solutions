"""One shared service sample per minute. Store no personal details or request bodies."""
import asyncio
import os
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends

from auth import current_user
from core import Result, db, fail, permissions, staff

router = APIRouter(prefix='/system-status')
LEVELS = ('operational', 'warning', 'unavailable')
PREFIX = 'status:'
DAYS = 30
SLOW_MS = 1000
STALE_SECONDS = 150
# Use a separate key range in the existing indexed, expiring monitoring collection.
# Plain ISO minute keys and their eight-day API error counters remain untouched.
READS = {
    'platform': 'users', 'support': 'tickets', 'remote': 'remote_authorizations',
    'devices': 'customer_tools', 'licences': 'entitlements', 'wallet': 'wallets',
    'orders': 'checkout_orders', 'messages': 'conversations', 'files': 'file_orders',
    'sales': 'sales_order_attributions', 'customers': 'customers', 'events': 'events',
    'assistant': 'website_chats', 'payments': 'payment_events', 'reports': 'report_exports',
    'inventory': 'inventory_accounts', 'pos': 'products',
}
OPERATIONS = {'backups', 'authentication', 'database'}
STAFF = {
    'shop': ('shop.products.view','catalog.write','marketing.write','cms.write'),
    'orders': ('shop.orders.view','shop.orders.fulfil','shop.orders.manage'),
    'devices': ('tools.read',), 'licences': ('licenses.read',),
    'wallet': ('finance.read','tuning.wallet.read'), 'files': ('file.read','tuning.orders.read'),
    'support': ('support.read',), 'remote': ('remote.read','remote.manage','remote.start'),
    'messages': ('message.read',), 'assistant': ('ai.use','ai.manage'),
    'payments': ('finance.read','payments.events.view','shop.orders.view'),
    'inventory': ('shop.inventory.view','shop.inventory.manage'),
    'reports': ('report.read','sales.reports.view'), 'sales': ('sales.view',),
    'pos': ('pos.read',), 'customers': ('customer.read',), 'vat': ('customer.write',),
    'seo': ('cms.write','marketing.write'), 'events': ('marketing.write','cms.write'),
    'email': ('marketing.write','customer.write','settings.write'),
}
ALL = frozenset(READS) | set(STAFF) | OPERATIONS | {'storage','scanner'}
PORTAL = {'wallet': 'finance.read', 'orders': 'finance.read', 'payments': 'finance.write',
          'devices': 'tools.read', 'licences': 'licenses.read', 'messages': 'message.read',
          'files': 'file.read', 'remote': 'remote.read', 'support': 'support.read'}
REASONS = {'ok','slow','offline','timeout','queue','errors','review','unknown','disabled',
           'not_configured','stale','failed','stalled','invalid','missing','running','noindex',
           'configured','ready','not_checked','partial','chat_disabled','handoff'}
VIES = 'https://ec.europa.eu/taxation_customs/vies/rest-api/'
_vat_check = None


def now():
    return datetime.now(timezone.utc)


def result(state='operational', reason='ok', ms=None):
    return {'state': state, 'reason': reason, 'ms': ms}


def operations_access(user):
    return bool(set(user.get('roles', [])) & {'admin', 'super_admin'}
                and 'operations.alerts.read' in permissions(user)
                and user.get('_session', {}).get('mfa_verified'))


async def visible_services(user):
    grants = permissions(user)
    visible = {'platform'}
    if staff(user):
        if operations_access(user):
            return ALL
        visible.update(k for k, required in STAFF.items() if grants.intersection(required))
    else:
        if 'self.read' not in grants:
            return visible
        visible.add('shop')
        if 'ai.use' in grants:
            visible.add('assistant')
        limited = user.get('account_type') == 'individual' or (
            user.get('account_type') == 'business' and user.get('business_approval_state') != 'approved')
        ids = set(user.get('customer_ids') or [])
        delegated = {}
        if 'dealer' in user.get('roles',[]) and 'dealer.read' in grants and user.get('organization_id'):
            # Check live contract dates and delegated permissions, including dealer-only accounts.
            stamp = now().isoformat()
            org = user['organization_id']
            contracts = await db.dealer_contracts.distinct('id',{'dealer_org_id':org,'status':'active',
                'starts_at':{'$lte':stamp},'ends_at':{'$gt':stamp}})
            async for grant in db.dealer_grants.find({'dealer_org_id':org,'active':True,
                    'contract_id':{'$in':contracts},'ends_at':{'$gt':stamp}},
                    {'customer_id':1,'permissions':1}):
                delegated.setdefault(grant['customer_id'],set()).update(grant.get('permissions') or [])
        linked = ids | set(delegated)
        if linked:
            accounts = await db.customers.find({'id': {'$in': list(linked)}, 'status':{'$nin':['blocked','suspended','archived']},
                'onboarding_state':{'$ne':'pending'}, 'portal_enabled':{'$ne':False}},
                {'_id':0,'id':1,'wallet_enabled':1,'support_enabled':1,'file_services_enabled':1}).to_list(len(linked))
            access = {a['id']: set(PORTAL.values()) if a['id'] in ids else set() for a in accounts}
            async for c in db.customer_contacts.find({'customer_id':{'$in':list(access)}, 'portal_user_id':user['id']},
                    {'_id':0,'customer_id':1,'portal_enabled':1,'portal_permissions':1}):
                access[c['customer_id']].intersection_update((c.get('portal_permissions') or []) if c.get('portal_enabled') else [])
            for account in accounts:
                allowed = access[account['id']].union(delegated.get(account['id'],())).difference(user.get('denials', []))
                for key, perm in PORTAL.items():
                    if perm not in allowed or (limited and key not in ('orders','payments')):
                        continue
                    if key == 'payments' and ('self.write' not in grants or 'finance.read' not in allowed):
                        continue
                    flag = {'wallet':'wallet_enabled','files':'file_services_enabled','support':'support_enabled'}.get(key)
                    if not flag or account.get(flag) is not False:
                        visible.add(key)
    if visible.intersection({'files','support'}):
        visible.update(('storage','scanner'))
    return visible


async def timed(check):
    start = time.perf_counter()
    try:
        item = await asyncio.wait_for(check(), timeout=4)
    except asyncio.TimeoutError:
        return result('unavailable','timeout')
    except Exception:
        return result('unavailable','offline')
    elapsed = round((time.perf_counter()-start)*1000)
    item['ms'] = elapsed
    if elapsed >= SLOW_MS and item['state'] == 'operational':
        return result('warning','slow',elapsed)
    return item


async def probe(key):
    if key == 'database':
        await db.command('ping')
    elif key == 'shop':
        cfg = await db.shop_settings.find_one({'id':'shop'}, {'storefront_enabled':1})
        if cfg and cfg.get('storefront_enabled') is False:
            return result('unavailable','disabled')
        await db.products.find_one({'publication.channels':'website'}, {'_id':1})
    elif key == 'assistant':
        if await db.website_chat_settings.find_one({'id':'default','enabled':False},{'_id':1}):
            return result('unavailable','chat_disabled')
        await db.website_chats.find_one({}, {'_id':1})
        policy = await db.ai_settings.find_one({'id':'gateway'}, {'enabled':1,'knowledge_only_enabled':1})
        if not policy or not (policy.get('enabled') or policy.get('knowledge_only_enabled',True)):
            return result('warning','handoff')
    elif key == 'seo':
        site = await db.settings.find_one({'id':'site'}, {'composition.seo.index_enabled':1})
        enabled = ((site or {}).get('composition') or {}).get('seo',{}).get('index_enabled')
        if enabled is not True:
            return result('warning','noindex' if enabled is False else 'not_configured')
    else:
        # A read probe checks access to the relevant data source, never submits a transaction.
        await db[READS[key]].find_one({}, {'_id':1})
    return result()


async def vat_readiness():
    global _vat_check
    if os.getenv('VIES_API_URL') != VIES+'check-vat-number':
        return result('warning','not_configured')
    if _vat_check and time.monotonic() - _vat_check[0] < 300:
        return _vat_check[1]

    async def check():
        async with httpx.AsyncClient(timeout=3, follow_redirects=False) as client:
            response = await client.get(VIES+'check-status')
            response.raise_for_status()
            body = response.json()
            if not isinstance(body,dict) or not body:
                return result('warning','unknown')
            if body.get('vow',{}).get('available') is False:
                return result('unavailable','offline')
            if body.get('vow',{}).get('available') is not True:
                return result('warning','unknown')
            if any(country.get('availability') != 'Available' for country in body.get('countries',[])):
                return result('warning','partial')
            return result()
    item = await timed(check)
    _vat_check = time.monotonic(), item
    return item


def apply_metrics(items, metrics, dependencies, moment):
    from operational_alerts import API_ERROR_THRESHOLD, AUTH_FAILURE_THRESHOLD, queue_needs_attention
    def mark(key, state, reason):
        current = items.get(key)
        if not current or LEVELS.index(state) > LEVELS.index(current['state']):
            items[key] = result(state, reason, current and current.get('ms'))

    if metrics is None:
        for key in ('platform','authentication','backups','payments','events','reports','files','assistant'):
            mark(key,'warning','not_checked')
        metrics = {}
    if metrics.get('api_errors',0) >= API_ERROR_THRESHOLD:
        mark('platform','warning','errors')
    if metrics.get('auth_failures',0) >= AUTH_FAILURE_THRESHOLD:
        mark('authentication','warning','review')
    items.setdefault('authentication',result())
    backup = metrics.get('backup_health','not_configured')
    if backup == 'success':
        mark('backups','operational','ok')
    else:
        mark('backups','unavailable' if backup in ('failed','stalled') else 'warning',
             backup if backup in REASONS else 'unknown')
    for key in ('scanner','storage','email'):
        state = dependencies.get(key,{}).get('status')
        if state in ('available','ready','configured'):
            mark(key,'operational','configured' if key=='email' else 'ready')
        elif key == 'email' and state == 'unconfigured':
            # Configuration needs attention, but is not evidence that the
            # running platform has failed. Keep the reason visible to admins.
            mark(key,'warning','not_configured')
        elif state in ('unavailable','unconfigured'):
            mark(key,'unavailable','offline' if state=='unavailable' else 'not_configured')
        else:
            mark(key,'warning','not_checked')
    if metrics.get('scanner_unavailable'):
        mark('scanner','unavailable','offline')
    if metrics.get('failed_file_scans'):
        mark('scanner','warning','review')
    if metrics.get('failed_payments'):
        mark('payments','warning','review')
    if any(v for k,v in metrics.items() if k.startswith('event_')):
        mark('events','warning','review')
    for queue,key in [('email','email'),('ai','assistant'),('payment_webhooks','payments'),
                      ('report_exports','reports'),('file_scans','scanner')]:
        if queue_needs_attention(metrics.get('queues',{}).get(queue,{}),moment):
            mark(key,'warning','queue')
    return items


async def capture(metrics):
    from operational_alerts import dependency_readiness
    moment = now()
    minute = moment.replace(second=0,microsecond=0)
    key = PREFIX+minute.isoformat()
    buckets = db.operational_error_buckets
    if await buckets.find_one({'bucket_start':key},{'_id':1}):
        return
    async def dependencies():
        try:
            return await asyncio.wait_for(dependency_readiness(), 7)
        except Exception:
            return {}
    keys = [*READS,'shop','seo','database']
    deps,vat,*probes = await asyncio.gather(dependencies(),vat_readiness(),
        *(timed(lambda k=k: probe(k)) for k in keys))
    items = apply_metrics(dict(zip(keys,probes)),metrics,deps,moment)
    items['vat'] = vat
    await buckets.update_one({'bucket_start':key},{'$setOnInsert':{
        'id':key, 'at':moment.isoformat(), 'services':items, 'purge_at':minute+timedelta(days=DAYS+1)
    }},upsert=True)


def project(row, allowed):
    output = {}
    for key in sorted(allowed & ALL):
        raw = row.get('services',{}).get(key,{})
        ms = raw.get('ms')
        if raw.get('state') not in LEVELS or raw.get('reason') not in REASONS:
            output[key] = result('warning','not_checked')
        else:
            output[key] = result(raw['state'],raw['reason'],ms if type(ms) is int and ms>=0 else None)
    return output


def worst(services):
    return max((item['state'] for item in services.values()), key=LEVELS.index, default='warning')


def security(user):
    return {'email':bool(user.get('email_verified')), 'mfa':bool(user.get('mfa_enabled')),
            'recovery':bool(user.get('recovery_code_hashes')), 'session':bool(user.get('_session',{}).get('mfa_verified'))}


def sample_time(row):
    """Malformed/legacy monitoring timestamps mean unknown, not an API failure."""
    try:
        stamp = datetime.fromisoformat((row or {}).get('at', ''))
        return stamp if stamp.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


@router.get('',response_model=Result)
async def current(user=Depends(current_user)):
    allowed = await visible_services(user)
    row = await db.operational_error_buckets.find_one({'bucket_start':{'$gte':PREFIX,'$lt':'status;'}},
        {'_id':0,'at':1,'services':1},sort=[('bucket_start',-1)])
    stamp = sample_time(row)
    stale = stamp is None or not 0 <= (now()-stamp).total_seconds() <= STALE_SECONDS
    items = project({} if stale else row,allowed)
    return {'at':stamp.isoformat() if stamp else None, 'stale':stale, 'services':items, 'state':worst(items),
            'security':security(user), 'operations':operations_access(user)}


def timeline(rows, allowed, end):
    # A missing sample is never treated as proof of availability or recovery.
    open_issues, incidents, gaps = {}, [], []
    previous = None
    samples = 0
    operational = 0
    first = rows[0]['at'] if rows else None
    for row in rows:
        at = datetime.fromisoformat(row['at'])
        if previous and (at-previous).total_seconds() > STALE_SECONDS:
            gaps.append({'from':previous.isoformat(),'to':row['at']})
            open_issues.clear()
        previous = at
        samples += 1
        scoped = project(row,allowed)
        operational += int(worst(scoped)=='operational')
        for key,item in scoped.items():
            active = open_issues.get(key)
            if active and (active['state'],active['reason']) != (item['state'],item['reason']):
                active['until'] = row['at']
                active['resolved'] = item['state']=='operational'
                del open_issues[key]
            if item['state']=='operational':
                continue
            if key not in open_issues:
                issue = {'key':key,'state':item['state'],'reason':item['reason'],'from':row['at'],
                         'until':None,'resolved':False}
                incidents.append(issue)
                open_issues[key] = issue
            open_issues[key]['last'] = row['at']
    if previous and (end-previous).total_seconds() > STALE_SECONDS:
        gaps.append({'from':previous.isoformat(),'to':end.isoformat()})
    return {'samples':samples,'operational':operational,'first':first,'last':rows[-1]['at'] if rows else None,
            'gaps':gaps,'incidents':list(reversed(incidents))}


@router.get('/history',response_model=Result)
async def history(day: date, user=Depends(current_user)):
    moment = now()
    if not 0 <= (moment.date()-day).days < DAYS:
        fail(422,'OUTSIDE_HISTORY','Choose one of the last 30 UTC dates.')
    allowed = await visible_services(user)
    start = datetime.combine(day,datetime.min.time(),timezone.utc)
    end = start+timedelta(days=1)
    fields = {'_id':0,'at':1,**{'services.'+key:1 for key in allowed}}
    rows = await db.operational_error_buckets.find({'bucket_start':{
        '$gte':PREFIX+start.isoformat(),'$lt':PREFIX+end.isoformat()}},fields).sort('bucket_start',1).limit(1440).to_list(1440)
    return {'day':day.isoformat(),**timeline(rows,allowed,min(end,moment))}
