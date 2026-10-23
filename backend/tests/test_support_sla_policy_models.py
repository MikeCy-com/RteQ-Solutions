import os

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_support_sla_model_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError
from support import SupportSLAPolicy,ticket_view


def policy(**overrides):
    target={'first_response_minutes':60,'resolution_minutes':480}
    values={'enabled':True,'timezone':'Europe/Nicosia',
        'business_hours':{day:{'start':'09:00','end':'17:00'} for day in ('mon','tue','wed','thu','fri')},
        'holidays':['2026-12-25'],
        'targets':{category:{priority:target for priority in ('normal','high','urgent')}
            for category in ('technical','sales')},
        'pause_resolution_when_waiting':True,'record_version':0}
    values.update(overrides)
    return SupportSLAPolicy(**values)


def test_enabled_support_policy_requires_complete_explicit_targets_and_hours():
    saved=policy()
    assert saved.enabled is True
    assert set(saved.targets)=={'technical','sales'}
    with pytest.raises(ValidationError):policy(business_hours={})
    with pytest.raises(ValidationError):policy(targets={'technical':{'normal':{'first_response_minutes':60,'resolution_minutes':480}}})


def test_support_policy_rejects_invalid_timezone_windows_and_holiday_dates():
    with pytest.raises(ValidationError):policy(timezone='Nicosia')
    with pytest.raises(ValidationError):policy(business_hours={'mon':{'start':'17:00','end':'09:00'}})
    with pytest.raises(ValidationError):policy(holidays=['25/12/2026'])


def test_disabled_policy_can_be_saved_without_business_hours_or_targets():
    saved=policy(enabled=False,business_hours={},targets={})
    assert saved.enabled is False
    assert not saved.business_hours and not saved.targets


def test_customer_ticket_projection_hides_the_policy_snapshot_but_shows_due_status():
    ticket={'id':'ticket-1','status':'open','roles':['customer'],
        'sla_snapshot':{'policy_version':2,'timezone':'Europe/Nicosia','business_hours':{'mon':{'start':'09:00','end':'17:00'}}},
        'sla_first_response_due_at':'2026-10-05T10:00:00+00:00',
        'sla_resolution_due_at':'2026-10-05T12:00:00+00:00'}
    visible=ticket_view(ticket,{'roles':['customer'],'permissions':[]})
    assert visible['sla']['configured'] is True
    assert visible['sla']['first_response_due_at']=='2026-10-05T10:00:00+00:00'
    assert 'sla_snapshot' not in visible
    assert 'sla_first_response_due_at' not in visible
    assert 'business_hours' not in visible['sla']
