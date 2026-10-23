from datetime import datetime,timezone

from support_sla import add_business_minutes,business_minutes_between,deadlines_for_snapshot,sla_projection,sla_report,snapshot_for_policy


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


def test_sla_report_aggregates_only_metrics_and_subtracts_waiting_minutes():
    snapshot={'policy_version':2,'timezone':'UTC','business_hours':WEEKDAYS,'holidays':[]}
    rows=[
        {'id':'private-ticket-1','customer_id':'private-customer','category':'technical','priority':'high','status':'resolved',
         'created_at':dt('2026-10-05T09:00:00'),'sla_snapshot':snapshot,
         'sla_first_response_due_at':dt('2026-10-05T10:00:00'),'sla_resolution_due_at':dt('2026-10-05T11:00:00'),
         'sla_first_response_at':dt('2026-10-05T09:30:00'),'sla_resolved_at':dt('2026-10-05T10:00:00'),
         'sla_resolution_pause_minutes_total':30},
        {'id':'private-ticket-2','customer_id':'private-customer','category':'technical','priority':'high','status':'resolved',
         'created_at':dt('2026-10-05T09:00:00'),'sla_snapshot':snapshot,
         'sla_first_response_due_at':dt('2026-10-05T10:00:00'),'sla_resolution_due_at':dt('2026-10-05T11:00:00'),
         'sla_first_response_at':dt('2026-10-05T10:30:00'),'sla_resolved_at':dt('2026-10-05T11:30:00'),
         'sla_resolution_pause_minutes_total':0},
        {'id':'private-ticket-3','customer_id':'private-customer','category':'sales','priority':'urgent','status':'open',
         'created_at':dt('2026-10-05T09:00:00'),'sla_snapshot':snapshot,
         'sla_first_response_due_at':dt('2026-10-05T10:00:00'),'sla_resolution_due_at':dt('2026-10-05T11:00:00')},
    ]
    report=sla_report(rows,dt('2026-10-05T12:00:00'))
    assert report['tickets']==3
    assert report['first_response']=={'measured':2,'on_time':1,'breached':1,'currently_overdue':1,
        'compliance_percent':50.0,'average_business_minutes':60.0}
    assert report['resolution']=={'measured':2,'on_time':1,'breached':1,'currently_overdue':1,
        'compliance_percent':50.0,'average_business_minutes':90.0}
    assert report['by_category_priority'][0]['category']=='sales'
    assert 'customer_id' not in report and 'id' not in report
