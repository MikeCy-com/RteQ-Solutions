from datetime import datetime,timezone

from support_sla import add_business_minutes,business_minutes_between,deadlines_for_snapshot,sla_projection,snapshot_for_policy


WEEKDAYS={day:{'start':'09:00','end':'17:00'} for day in ('mon','tue','wed','thu','fri')}


def dt(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def test_business_minutes_skip_weekends_and_configured_holidays():
    friday=dt('2026-10-09T16:30:00')
    assert add_business_minutes(friday,60,'UTC',WEEKDAYS)==dt('2026-10-12T09:30:00')
    tuesday_holiday=dt('2026-10-06T08:00:00')
    assert add_business_minutes(tuesday_holiday,60,'UTC',WEEKDAYS,['2026-10-06'])==dt('2026-10-07T10:00:00')


def test_business_minute_difference_counts_only_open_hours():
    assert business_minutes_between(dt('2026-10-05T16:00:00'),dt('2026-10-06T10:00:00'),
        'UTC',WEEKDAYS)==120
    assert business_minutes_between(dt('2026-10-05T16:00:00'),dt('2026-10-06T10:00:00'),
        'UTC',WEEKDAYS,['2026-10-06'])==60


def test_new_ticket_sla_uses_snapshotted_category_priority_targets():
    targets={'normal':{'first_response_minutes':60,'resolution_minutes':480},
        'high':{'first_response_minutes':30,'resolution_minutes':240},
        'urgent':{'first_response_minutes':15,'resolution_minutes':120}}
    policy={'enabled':True,'record_version':3,'timezone':'UTC','business_hours':WEEKDAYS,
        'holidays':[],'pause_resolution_when_waiting':True,'targets':{'technical':targets}}
    snapshot=snapshot_for_policy(policy,'technical','high')
    assert snapshot['policy_version']==3
    assert snapshot['priority']=='high'
    assert deadlines_for_snapshot(dt('2026-10-05T16:30:00'),snapshot)=={
        'sla_first_response_due_at':dt('2026-10-05T17:00:00'),
        'sla_resolution_due_at':dt('2026-10-06T12:30:00')}


def test_customer_sla_projection_exposes_status_without_policy_internals():
    ticket={'sla_snapshot':{'policy_version':2},'sla_first_response_due_at':dt('2026-10-05T10:00:00'),
        'sla_resolution_due_at':dt('2026-10-05T12:00:00'),'sla_resolution_paused_at':dt('2026-10-05T09:00:00')}
    view=sla_projection(ticket,dt('2026-10-05T11:00:00'))
    assert view['first_response_state']=='breached'
    assert view['resolution_state']=='paused'
    assert view['resolution_paused'] is True
    assert 'business_hours' not in view
    ticket['sla_first_response_at']=dt('2026-10-05T09:30:00')
    ticket['sla_resolved_at']=dt('2026-10-05T11:30:00')
    assert sla_projection(ticket,dt('2026-10-05T13:00:00'))['first_response_state']=='met'
    assert sla_projection(ticket,dt('2026-10-05T13:00:00'))['resolution_state']=='met'


def test_sla_projection_is_unconfigured_for_legacy_tickets():
    assert sla_projection({'status':'open'})=={'configured':False}
