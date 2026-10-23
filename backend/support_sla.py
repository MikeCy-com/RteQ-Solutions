"""Business-hour support SLA calculations and safe ticket projections."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAY_KEYS=('mon','tue','wed','thu','fri','sat','sun')


def _utc(value):
    if isinstance(value,str):value=datetime.fromisoformat(value.replace('Z','+00:00'))
    if not isinstance(value,datetime):raise ValueError('Expected a datetime value.')
    if value.tzinfo is None:value=value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _calendar(timezone_name,business_hours,holidays):
    try:zone=ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError,TypeError):raise ValueError('Select a valid IANA timezone.')
    if not isinstance(business_hours,dict) or not business_hours:raise ValueError('Configure at least one business day.')
    windows={}
    for day,window in business_hours.items():
        if day not in DAY_KEYS or not isinstance(window,dict):raise ValueError('Business-hour day is invalid.')
        try:
            start=time.fromisoformat(window['start']);end=time.fromisoformat(window['end'])
        except (KeyError,TypeError,ValueError):raise ValueError('Business-hour times must use HH:MM.')
        if start.tzinfo or end.tzinfo or start.second or start.microsecond or end.second or end.microsecond or start>=end:
            raise ValueError('Each business-hours interval must end after it starts on the same day.')
        windows[day]=(start,end)
    day_off=set()
    for value in holidays or []:
        try:day_off.add(date.fromisoformat(value) if isinstance(value,str) else value)
        except (TypeError,ValueError):raise ValueError('Holiday dates must use YYYY-MM-DD.')
    return zone,windows,day_off


def add_business_minutes(start_at,minutes,timezone_name,business_hours,holidays=()):
    """Return the due time after consuming configured working minutes."""
    if isinstance(minutes,bool) or not isinstance(minutes,int) or minutes<=0:raise ValueError('SLA minutes must be a positive integer.')
    zone,windows,day_off=_calendar(timezone_name,business_hours,holidays)
    current=_utc(start_at);remaining=minutes
    for _ in range(3660):
        local_day=current.astimezone(zone).date()
        weekday=DAY_KEYS[local_day.weekday()]
        window=windows.get(weekday)
        if window and local_day not in day_off:
            start_local=datetime.combine(local_day,window[0],tzinfo=zone)
            end_local=datetime.combine(local_day,window[1],tzinfo=zone)
            opens=start_local.astimezone(timezone.utc);closes=end_local.astimezone(timezone.utc)
            if closes>opens:
                cursor=max(current,opens)
                if cursor<closes:
                    available=int((closes-cursor).total_seconds()//60)
                    if remaining<=available:return cursor+timedelta(minutes=remaining)
                    remaining-=available
        current=datetime.combine(local_day+timedelta(days=1),time.min,tzinfo=zone).astimezone(timezone.utc)
    raise ValueError('The configured calendar could not satisfy the SLA target.')


def business_minutes_between(start_at,end_at,timezone_name,business_hours,holidays=()):
    """Count whole working minutes between two instants, excluding holidays."""
    start=_utc(start_at);end=_utc(end_at)
    if end<=start:return 0
    zone,windows,day_off=_calendar(timezone_name,business_hours,holidays)
    total=0;day=start.astimezone(zone).date();last=end.astimezone(zone).date()
    while day<=last:
        window=windows.get(DAY_KEYS[day.weekday()])
        if window and day not in day_off:
            opens=datetime.combine(day,window[0],tzinfo=zone).astimezone(timezone.utc)
            closes=datetime.combine(day,window[1],tzinfo=zone).astimezone(timezone.utc)
            lower=max(start,opens);upper=min(end,closes)
            if upper>lower:total+=int((upper-lower).total_seconds()//60)
        day+=timedelta(days=1)
    return total


def snapshot_for_policy(policy,category,priority):
    category_targets=policy.get('targets',{}).get(category,{})
    if not category_targets.get(priority) or not policy.get('enabled'):return None
    return {'policy_version':policy.get('record_version',1),'timezone':policy['timezone'],
        'business_hours':policy['business_hours'],'holidays':policy.get('holidays',[]),
        'pause_resolution_when_waiting':bool(policy.get('pause_resolution_when_waiting',False)),
        'category':category,'priority':priority,'targets':category_targets}


def deadlines_for_snapshot(start_at,snapshot):
    if not snapshot:return {}
    targets=snapshot['targets'][snapshot['priority']];zone=snapshot['timezone'];hours=snapshot['business_hours'];holidays=snapshot.get('holidays',[])
    return {'sla_first_response_due_at':add_business_minutes(start_at,targets['first_response_minutes'],zone,hours,holidays),
        'sla_resolution_due_at':add_business_minutes(start_at,targets['resolution_minutes'],zone,hours,holidays)}


def sla_projection(ticket,at=None):
    snapshot=ticket.get('sla_snapshot')
    if not isinstance(snapshot,dict):return {'configured':False}
    at=_utc(at or datetime.now(timezone.utc))
    response_due=ticket.get('sla_first_response_due_at');resolution_due=ticket.get('sla_resolution_due_at')
    response=ticket.get('sla_first_response_at');resolved=ticket.get('sla_resolved_at')
    response_state='met' if response and (not response_due or _utc(response)<=_utc(response_due)) else (
        'breached' if response else ('breached' if response_due and at>_utc(response_due) else 'pending'))
    resolution_state='met' if resolved and (not resolution_due or _utc(resolved)<=_utc(resolution_due)) else (
        'breached' if resolved else ('paused' if ticket.get('sla_resolution_paused_at') else
        ('breached' if resolution_due and at>_utc(resolution_due) else 'pending')))
    return {'configured':True,'policy_version':snapshot.get('policy_version'),
        'first_response_due_at':response_due,'resolution_due_at':resolution_due,
        'first_response_at':response,'resolved_at':resolved,
        'first_response_state':response_state,'resolution_state':resolution_state,
        'resolution_paused':bool(ticket.get('sla_resolution_paused_at'))}


def sla_report(rows,at=None):
    """Build a customer-free performance summary from SLA ticket projections."""
    at=_utc(at or datetime.now(timezone.utc))
    buckets={}

    def new_metric():
        return {'measured':0,'on_time':0,'breached':0,'currently_overdue':0,'_minutes':[]}

    for ticket in rows:
        snapshot=ticket.get('sla_snapshot')
        if not isinstance(snapshot,dict):
            continue
        try:
            timezone_name=snapshot['timezone'];business_hours=snapshot['business_hours'];holidays=snapshot.get('holidays',[])
            # Validate once so malformed historical data cannot break the entire report.
            _calendar(timezone_name,business_hours,holidays)
            created=ticket['created_at']
            _utc(created)
        except (KeyError,TypeError,ValueError):
            continue
        key=(ticket.get('category','technical'),ticket.get('priority','normal'))
        bucket=buckets.setdefault(key,{'first_response':new_metric(),'resolution':new_metric(),'tickets':0})
        try:
            projection=sla_projection(ticket,at)
        except (TypeError,ValueError):
            continue
        bucket['tickets']+=1
        response=bucket['first_response']
        response_at=ticket.get('sla_first_response_at')
        response_due=ticket.get('sla_first_response_due_at')
        if response_at:
            try:
                on_time=not response_due or _utc(response_at)<=_utc(response_due)
                minutes=business_minutes_between(created,response_at,timezone_name,business_hours,holidays)
            except (TypeError,ValueError):
                pass
            else:
                response['measured']+=1
                response['on_time' if on_time else 'breached']+=1
                response['_minutes'].append(minutes)
        elif projection['first_response_state']=='breached':
            response['currently_overdue']+=1

        resolution=bucket['resolution']
        resolved_at=ticket.get('sla_resolved_at')
        resolution_due=ticket.get('sla_resolution_due_at')
        if resolved_at:
            try:
                on_time=not resolution_due or _utc(resolved_at)<=_utc(resolution_due)
                elapsed=business_minutes_between(created,resolved_at,timezone_name,business_hours,holidays)
                paused=max(0,int(ticket.get('sla_resolution_pause_minutes_total',0) or 0))
                if ticket.get('sla_resolution_paused_at'):
                    paused+=business_minutes_between(ticket['sla_resolution_paused_at'],resolved_at,timezone_name,business_hours,holidays)
            except (TypeError,ValueError):
                pass
            else:
                resolution['measured']+=1
                resolution['on_time' if on_time else 'breached']+=1
                resolution['_minutes'].append(max(0,elapsed-paused))
        elif projection['resolution_state']=='breached':
            resolution['currently_overdue']+=1

    def finish(metric):
        minutes=metric.pop('_minutes')
        return {**metric,'compliance_percent':round(100*metric['on_time']/metric['measured'],1) if metric['measured'] else None,
            'average_business_minutes':round(sum(minutes)/len(minutes),1) if minutes else None}

    items=[]
    for (category,priority),bucket in sorted(buckets.items()):
        items.append({'category':category,'priority':priority,'tickets':bucket['tickets'],
            'first_response':finish({**bucket['first_response'],'_minutes':list(bucket['first_response']['_minutes'])}),
            'resolution':finish({**bucket['resolution'],'_minutes':list(bucket['resolution']['_minutes'])})})
    total_tickets=sum(item['tickets'] for item in items)

    def combine(name):
        merged=new_metric()
        for bucket in buckets.values():
            value=bucket[name]
            for field in ('measured','on_time','breached','currently_overdue'):
                merged[field]+=value[field]
            merged['_minutes'].extend(value['_minutes'])
        return finish(merged)

    return {'tickets':total_tickets,'first_response':combine('first_response'),
        'resolution':combine('resolution'),'by_category_priority':items}
