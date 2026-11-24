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
MAX_HISTORY=220
LOOKBACK_DAYS=365
MIN_HOURS=36
QA_BUFFER_HOURS=12
PERCENTILE=0.90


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


def estimate_item_hours(service_id,technician_id,history,clock):
    tech_samples=[]
    service_samples=[]
    for order in history:
        for item in order.get('items',[]):
            if item.get('service_id')!=service_id or item.get('state')!='fulfilled':continue
            hours=completed_hours(order,item,clock)
            if hours is None:continue
            service_samples.append(hours)
            if technician_id and order.get('assigned_user_id')==technician_id:
                tech_samples.append(hours)
    if len(tech_samples)>=MIN_TECH_SAMPLES:
        return percentile_90(tech_samples),len(tech_samples),'technician'
    if len(service_samples)>=MIN_SERVICE_SAMPLES:
        return percentile_90(service_samples),len(service_samples),'service'
    return None,0,'insufficient_data'


def estimate_delivery(order,history,at=None):
    clock=at or datetime.now(timezone.utc)
    if order.get('status') in ('fulfilled','cancelled'):
        return {'status':'completed','estimated_from':None,'estimated_by':None}
    if order.get('status')=='draft':
        return {'status':'not_submitted','estimated_from':None,'estimated_by':None}
    if order.get('status') in ('on_hold','revision_requested'):
        return {'status':'being_reviewed','estimated_from':None,'estimated_by':None}
    submitted=parse_timestamp(order.get('submitted_at'))
    if not submitted:return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
    active=[item for item in order.get('items',[])
            if item.get('state') not in COMPLETE]
    if not active:
        return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
    total=0
    bases=[]
    for item in active:
        p90,count,source=estimate_item_hours(item.get('service_id'),
            order.get('assigned_user_id'),history,clock)
        if p90 is None:
            return {'status':'being_confirmed','estimated_from':None,'estimated_by':None}
        # A statistically conservative estimate with a QA/revision buffer.
        # Multiple unfinished services are added, not optimistically overlapped.
        total+=max(MIN_HOURS,p90*1.35+QA_BUFFER_HOURS)
        bases.append(source)
    total=ceil(total/6)*6
    due=submitted+timedelta(hours=total)
    if due<=clock:
        # Never silently move a promised deadline on each page refresh.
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
    if status in ('on_hold','revision_requested'):
        return 'additional_review'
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
            },{'_id':0,'status':1,'submitted_at':1,'assigned_user_id':1,
               'items.service_id':1,'items.fulfilled_at':1,'items.state':1}
            ).sort('submitted_at',-1).limit(MAX_HISTORY).to_list(MAX_HISTORY)
        else:history=[]
        eta=estimate_delivery(order,history)
    # No WinOLS, provider identity, agent state, source project or unverified claims.
    return {'stage':stage,'delivery':eta}
