"""Customer-safe File Services progress and conservative historical delivery windows.

Internal SLAs, WinOLS search states, project paths and technician identities are
never included in the customer projection. Unreliable samples mean *no ETA*,
not a fabricated short deadline.
"""
from datetime import datetime, timedelta, timezone
from math import ceil

COMPLETE={'fulfilled','cancelled'}
MIN_TECH_SAMPLES=8
MIN_SERVICE_SAMPLES=16
MIN_MATCH_TECH_SAMPLES=8
MIN_MATCH_SERVICE_SAMPLES=12
MAX_HISTORY=220
LOOKBACK_DAYS=365
MIN_HOURS=36
QA_BUFFER_HOURS=12
PERCENTILE=0.90
MAX_BACKLOG_JOBS=20
BACKLOG_HOURS_PER_JOB=12
MIN_REMAINING_HOURS=12


def parse_timestamp(value):
    if not value:return None
    try:
        stamp=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc)
    except (TypeError,ValueError,OverflowError):return None


def completed_hours(row,item,now_value):
    """Use verified end-to-end delivery history, not configured target hours."""
    submitted=parse_timestamp(row.get('submitted_at') or item.get('submitted_at'))
    finished=parse_timestamp(item.get('fulfilled_at'))
    if not submitted or not finished or finished>now_value:return None
    age=(now_value-finished).total_seconds()/86400
    hours=(finished-submitted).total_seconds()/3600
    if age>LOOKBACK_DAYS or hours<1 or hours>24*45:return None
    return hours


def percentile_90(values):
    if not values:return None
    ordered=sorted(values)
    return ordered[ceil(len(ordered)*PERCENTILE)-1]


def estimate_item_hours(service_id,technician_id,history,clock,match_pairs=None,matched_only=False):
    tech_samples=[]
    service_samples=[]
    for order in history:
        for item in order.get('items',[]):
            if item.get('service_id')!=service_id or item.get('state')!='fulfilled':continue
            if matched_only and (order.get('id'),item.get('id')) not in (match_pairs or set()):
                continue
            hours=completed_hours(order,item,clock)
            if hours is None:continue
            service_samples.append(hours)
            if technician_id and order.get('assigned_user_id')==technician_id:
                tech_samples.append(hours)
    if len(tech_samples)>=(MIN_MATCH_TECH_SAMPLES if matched_only else MIN_TECH_SAMPLES):
        return percentile_90(tech_samples),len(tech_samples),'technician'
    if len(service_samples)>=(MIN_MATCH_SERVICE_SAMPLES if matched_only else MIN_SERVICE_SAMPLES):
        return percentile_90(service_samples),len(service_samples),'service'
    return None,0,'insufficient_data'


def estimate_delivery(order,history,at=None,verified_items=None,history_verified=None,backlog_count=0):
    clock=at or datetime.now(timezone.utc)
    if order.get('status') in ('fulfilled','cancelled'):
        return {'status':'completed','estimated_from':None,'estimated_by':None}
    if order.get('status')=='draft':
        return {'status':'not_submitted','estimated_from':None,'estimated_by':None}
    if order.get('status') in ('on_hold','revision_requested'):
        return {'status':'being_reviewed','estimated_from':None,'estimated_by':None}
    submitted=parse_timestamp(order.get('submitted_at'))
    if not submitted or not order.get('assigned_user_id'):
        return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
    active=[item for item in order.get('items',[])
            if item.get('state') not in COMPLETE]
    if not active:
        return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
    total=0
    bases=[]
    for item in active:
        p90,count,source=estimate_item_hours(item.get('service_id'),
            order.get('assigned_user_id'),history,clock)
        # A possible WinOLS similarity is NEVER enough. Only an independently
        # staff-verified match plus enough completed matched jobs can use a
        # shorter observed historical distribution.
        confirmed=bool(item.get('id') and item['id'] in (verified_items or set()))
        matched_p90=None
        if confirmed:
            matched_p90,_,_=estimate_item_hours(item.get('service_id'),
                order.get('assigned_user_id'),history,clock,
                match_pairs=history_verified,matched_only=True)
        if p90 is None and matched_p90 is None:
            return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
        regular=max(MIN_HOURS,p90*1.35+QA_BUFFER_HOURS) if p90 is not None else None
        accelerated=max(24,matched_p90*1.35+QA_BUFFER_HOURS) if matched_p90 is not None else None
        if accelerated is not None and (regular is None or accelerated<regular):
            total+=accelerated
        elif regular is not None:
            total+=regular
        bases.append(source)
    # Guard against optimistic estimates for an already-busy technician.
    # Only count submitted jobs actually ahead in that technician's queue.
    total+=min(MAX_BACKLOG_JOBS,max(0,int(backlog_count)))*BACKLOG_HOURS_PER_JOB
    total=ceil(total/6)*6
    due=submitted+timedelta(hours=total)
    if due<=clock:
        # Never silently move a promised deadline on each page refresh.
        return {'status':'needs_update','estimated_from':None,'estimated_by':None}
    if due-clock<timedelta(hours=MIN_REMAINING_HOURS):
        # A late stage in a long-running order must not display an overly
        # precise "delivery in one hour" promise without human confirmation.
        return {'status':'needs_update','estimated_from':None,'estimated_by':None}
    start=due-timedelta(hours=12)
    if start<=clock:start=clock
    return {'status':'estimated','estimated_from':start.isoformat(),
            'estimated_by':due.isoformat(),'basis':(
                'technician_history' if all(v=='technician' for v in bases)
                else 'service_history')}


def progress_stage(order,assets):
    status=order.get('status')
    if status=='cancelled':return 'cancelled'
    if status=='fulfilled':return 'ready'
    if status in ('quality_review','partially_fulfilled'):
        return 'quality_check'
    if status=='on_hold':return 'additional_review'
    if status=='revision_requested':return 'revision_processing'
    if status=='working':return 'processing'
    if status=='submitted':
        return 'received_by_technician' if order.get('assigned_user_id') else 'received'
    if any(a.get('role')=='input' and a.get('is_deleted') is not True for a in assets or []):
        return 'upload_received'
    return 'awaiting_upload'


async def customer_progress(order,assets,database):
    """A bounded history fetch. No customer details, staff names, or match data leave."""
    stage=progress_stage(order,assets)
    if stage in ('ready','cancelled','awaiting_upload','upload_received'):
        eta=estimate_delivery(order,[])
    else:
        services=list({item.get('service_id') for item in order.get('items',[])
                       if item.get('service_id')})
        if services:
            history=await database.file_orders.find({
                'status':'fulfilled','items.service_id':{'$in':services},
                'submitted_at':{'$exists':True},
                **({'organization_id':order['organization_id']}
                    if order.get('organization_id') else {}),
            },{'_id':0,'id':1,'status':1,'submitted_at':1,'assigned_user_id':1,
               'items.id':1,'items.service_id':1,'items.fulfilled_at':1,'items.state':1}
            ).sort('submitted_at',-1).limit(MAX_HISTORY).to_list(MAX_HISTORY)
        else:history=[]
        current_verified=set()
        history_verified=set()
        if history and order.get('id') and assets:
            eligible={asset.get('id'):asset.get('sha256') for asset in assets
                if asset.get('role')=='input' and asset.get('status')=='clean'
                and asset.get('is_deleted') is not True}
            if eligible:
                current=await database.winols_search_jobs.find({
                    'order_id':order['id'],'match_verified':True,
                    'original_asset_id':{'$in':list(eligible)},
                },{'_id':0,'item_id':1,'original_asset_id':1,'original_sha256':1}
                ).limit(100).to_list(100)
                current_verified={row['item_id'] for row in current if row.get('item_id')
                    and eligible.get(row.get('original_asset_id'))==row.get('original_sha256')}
            if current_verified:
                historical_ids=[entry['id'] for entry in history if entry.get('id')]
                matched=await database.winols_search_jobs.find({
                    'match_verified':True,'order_id':{'$in':historical_ids},
                },{'_id':0,'order_id':1,'item_id':1}).limit(MAX_HISTORY*4).to_list(MAX_HISTORY*4)
                history_verified={(row['order_id'],row['item_id']) for row in matched
                    if row.get('order_id') and row.get('item_id')}
        backlog=0
        assigned=order.get('assigned_user_id')
        submitted=order.get('submitted_at')
        # If backlog cannot be measured, decline an exact-looking customer
        # estimate rather than assume the technician has no other work.
        backlog_unavailable=False
        if assigned and submitted and history and hasattr(database.file_orders,'count_documents'):
            try:
                backlog=await database.file_orders.count_documents({
                    'assigned_user_id':assigned,
                    'id':{'$ne':order.get('id')},
                    'submitted_at':{'$lt':submitted},
                    'status':{'$in':['submitted','working','quality_review',
                                      'revision_requested','partially_fulfilled','on_hold']},
                })
            except Exception:
                backlog_unavailable=True
        eta=estimate_delivery(order,history,verified_items=current_verified,
                              history_verified=history_verified,backlog_count=backlog)
        if (backlog_unavailable or backlog>MAX_BACKLOG_JOBS) and eta.get('status')=='estimated':
            # A queue too large to model safely is a reason to confirm a time
            # manually, never to claim the configured backlog cap is the truth.
            eta={'status':'being_confirmed','estimated_from':None,'estimated_by':None}
        if order.get('id') and order.get('status') in (
                'submitted','working','quality_review','partially_fulfilled'):
            # An unsuccessful internal lookup changes the expected manual
            # workload. Hide the earlier prediction rather than leave a
            # misleading short promise visible to the customer.
            failed=await database.winols_search_jobs.find({
                'order_id':order['id'],
                'status':{'$in':['no_match','failed']},
            },{'_id':0,'action_status':1}).limit(20).to_list(20)
            if failed:
                needs_action=any(j.get('action_status')!='resolved' for j in failed)
                eta={'status':'being_reviewed' if needs_action else 'being_confirmed',
                     'estimated_from':None,'estimated_by':None}
                if not needs_action and history:
                    # After staff handles the exception, use ONLY completed
                    # manual-path history. Normal fast-path examples could
                    # otherwise under-promise manual delivery.
                    past_ids=[row['id'] for row in history if row.get('id')]
                    past_manual=await database.winols_search_jobs.find({
                        'order_id':{'$in':past_ids},
                        'status':{'$in':['no_match','failed']},
                        'action_status':'resolved',
                    },{'_id':0,'order_id':1,'item_id':1}).limit(MAX_HISTORY*4).to_list(MAX_HISTORY*4)
                    manual_pairs={(job['order_id'],job['item_id']) for job in past_manual
                        if job.get('order_id') and job.get('item_id')}
                    manual_history=[{**row,'items':[item for item in row.get('items',[])
                        if (row.get('id'),item.get('id')) in manual_pairs]}
                        for row in history if row.get('id')]
                    eta=estimate_delivery(order,manual_history)
    # No WinOLS, provider identity, agent state, source project or unverified claims.
    return {'stage':stage,'delivery':eta}
