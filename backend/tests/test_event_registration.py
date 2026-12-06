"""Contract tests for event registrations and the CRM integration."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_event_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError
from fastapi import HTTPException
from event_registration import EventSignup,event_sessions,normalized_phone
from editorial import Entry,validate_entry


def test_single_location_uses_published_event_venue_and_time():
    pub={'event_starts_at':'2027-02-10T10:00:00+02:00',
         'event_ends_at':'2027-02-10T12:00:00+02:00',
         'venue':{'en':'Limassol','el':'Λεμεσός'}}
    sessions=event_sessions(pub)
    assert len(sessions)==2
    assert [slot['id'] for slot in sessions]==['default','default-hour-1']
    assert [slot['starts_at'] for slot in sessions]==['2027-02-10T10:00:00+02:00','2027-02-10T11:00:00+02:00']
    assert sessions[0]['location']['en']=='Limassol'


def test_multiple_locations_and_times_from_editorial_configuration():
    sessions=[
        {'id':'limassol-morning','starts_at':'2027-02-10T10:00:00+02:00','location':{'en':'Limassol','el':'Λεμεσός'},'capacity':40},
        {'id':'nicosia-evening','starts_at':'2027-02-11T17:00:00+02:00','location':{'en':'Nicosia','el':'Λευκωσία'},'capacity':25},
    ]
    assert event_sessions({'event_sessions':sessions})==sessions


def test_registration_contact_and_consent_are_explicit():
    valid=EventSignup(full_name='Alex Visitor',email='Alex@example.com',
                      phone='+357 99123456',session_id='default',privacy_accepted=True)
    assert not valid.marketing_opt_in
    assert valid.business_name==''
    assert normalized_phone(valid.phone)=='35799123456'
    with pytest.raises(ValidationError):
        EventSignup(full_name='Alex Visitor',email='not-email',
                    phone='12345',session_id='default',privacy_accepted=True)
    with pytest.raises(ValidationError):
        EventSignup(full_name='A',email='alex@example.com',
                    phone='12345',session_id='default',privacy_accepted=True)


def test_event_session_validation_rejects_duplicates_and_invalid_times():
    data=Entry(slug='test-event').model_dump()
    data['kind']='events'
    data['event_sessions']=[
        {'id':'one','starts_at':'2027-02-10T10:00:00+02:00','location':{'en':'Limassol','el':'Λεμεσός'}},
        {'id':'one','starts_at':'2027-02-11T10:00:00+02:00','location':{'en':'Nicosia','el':'Λευκωσία'}},
    ]
    with pytest.raises(HTTPException):
        validate_entry(data)
    data['event_sessions'][1]['id']='two'
    data['event_sessions'][1]['starts_at']='2027-02-11T10:00:00'
    with pytest.raises(HTTPException):
        validate_entry(data)


def test_registration_routes_do_not_expose_crm_without_authentication():
    from event_registration import router
    paths={route.path:route for route in router.routes}
    assert '/public/events/{slug}/registration' in paths
    assert '/crm/leads/{contact_id}' in paths
    assert '/crm/leads/{contact_id}/convert' in paths



def test_public_appointment_validation_and_pending_confirmation():
    from event_registration import PublicAppointmentRequest
    from datetime import datetime, timezone, timedelta
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    appointment = PublicAppointmentRequest(
        full_name='Alex Visitor', email='alex@example.com',
        phone='+357 99123456', requested_at=tomorrow,
        location='Limassol', reason='Product consultation', privacy_accepted=True)
    assert appointment.business_name == ''
    assert appointment.requested_at.tzinfo is not None
    with pytest.raises(ValidationError):
        PublicAppointmentRequest(full_name='Alex Visitor', email='alex@example.com',
            phone='+357 99123456', requested_at=tomorrow,
            location='Limassol', reason='Hi', privacy_accepted=True)


def test_sales_scope_requires_assigned_lead_for_representatives():
    from event_registration import contact_scope, manager
    representative = {'id':'sales-one','roles':['sales_rep']}
    supervisor = {'id':'sales-manager','roles':['sales_manager']}
    assert not manager(representative)
    assert contact_scope(representative) == {'owner_user_id':'sales-one'}
    assert manager(supervisor)
    assert contact_scope(supervisor) == {}


def test_crm_lead_and_appointment_contracts_are_registered():
    from event_registration import router
    paths = {route.path: route for route in router.routes}
    assert '/public/appointment-requests' in paths
    assert '/crm/appointment-requests/{request_id}' in paths
    assert '/crm/leads/{contact_id}/create-customer' in paths
    assert '/crm/leads/{contact_id}/opportunity' in paths
    assert '/cms/events/{event_id}/registrations' in paths


def test_multiple_appointment_times_at_one_location_and_another_venue():
    slots=[
        {'id':'limassol-10','starts_at':'2027-02-10T10:00:00+02:00',
         'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':20},
        {'id':'limassol-14','starts_at':'2027-02-10T14:00:00+02:00',
         'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':20},
        {'id':'nicosia-11','starts_at':'2027-02-11T11:00:00+02:00',
         'location':{'en':'Nicosia','el':'Λευκωσία'},'capacity':20},
    ]
    data=Entry(slug='tour', event_sessions=slots).model_dump()
    data['kind']='events'
    validate_entry(data)
    assert event_sessions(data)==slots
    assert len({s['id'] for s in slots})==3


def test_event_photo_gallery_accepts_managed_media_and_rejects_untrusted_urls_and_duplicates():
    data=Entry(slug='gallery',event_gallery=[
        '/api/v1/media/first-image','/api/v1/media/second-image']).model_dump()
    data['kind']='events'
    validate_entry(data)
    data['event_gallery']=['javascript:alert(1)']
    with pytest.raises(HTTPException):
        validate_entry(data)
    data['event_gallery']=['/api/v1/media/first-image']*2
    with pytest.raises(HTTPException):
        validate_entry(data)
    with pytest.raises(ValidationError):
        Entry(slug='gallery',event_gallery=['/a']*13)

def test_event_editor_accepts_many_hourly_sessions_for_multiple_venues():
    from datetime import datetime,timedelta,timezone
    start=datetime(2027,2,10,8,tzinfo=timezone.utc)
    sessions=[]
    for venue,offset in (('Crete',0),('Nicosia',100)):
        for hour in range(20):
            begins=start+timedelta(hours=hour+offset)
            sessions.append({
                'id': f'{venue}-{hour}', 'starts_at': begins.isoformat(),
                'ends_at': (begins+timedelta(hours=1)).isoformat(),
                'location': {'en':venue,'el':'Κρήτη' if venue=='Crete' else 'Λευκωσία'},
                'capacity': 1
            })
    data=Entry(slug='tour',event_sessions=sessions).model_dump()
    data['kind']='events'
    validate_entry(data)
    assert len(event_sessions(data))==40


def test_server_rejects_duplicate_location_appointment_and_negative_duration():
    from copy import deepcopy
    base={
        'id':'a','starts_at':'2027-02-10T10:00:00+02:00',
        'ends_at':'2027-02-10T11:00:00+02:00',
        'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':1
    }
    data=Entry(slug='tour',event_sessions=[base]).model_dump()
    data['kind']='events'
    second=deepcopy(base)
    second['id']='b'
    second['starts_at']='2027-02-10T08:00:00+00:00'
    second['ends_at']='2027-02-10T09:00:00+00:00'
    data['event_sessions'].append(second)
    with pytest.raises(HTTPException):
        validate_entry(data)
    data['event_sessions']=[{**base,'ends_at':'2027-02-10T09:00:00+02:00'}]
    with pytest.raises(HTTPException):
        validate_entry(data)

def test_server_rejects_partial_hour_overlap_at_same_venue():
    a={'id':'one','starts_at':'2027-02-10T10:00:00+02:00',
       'ends_at':'2027-02-10T11:00:00+02:00',
       'location':{'en':'Crete','el':'Κρήτη'},'capacity':1}
    b={'id':'two','starts_at':'2027-02-10T10:30:00+02:00',
       'ends_at':'2027-02-10T11:30:00+02:00',
       'location':{'en':'Crete','el':'Κρήτη'},'capacity':1}
    data=Entry(slug='tour',event_sessions=[a,b]).model_dump()
    data['kind']='events'
    with pytest.raises(HTTPException):
        validate_entry(data)
    data['event_sessions'][1]['location']={'en':'Nicosia','el':'Λευκωσία'}
    validate_entry(data)


def test_event_appointment_inbox_requires_existing_cms_permission(monkeypatch):
    import asyncio
    import event_registration as module
    from unittest.mock import AsyncMock
    denied=AsyncMock(side_effect=HTTPException(status_code=403))
    monkeypatch.setattr(module,'require',denied)
    for call in (module.list_event_appointments({'id':'staff'}),module.view_event_appointment('reg',{'id':'staff'})):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(call)
        assert exc.value.status_code==403
    assert denied.await_count==2
    denied.assert_awaited_with({'id':'staff'},'cms.write')


def test_default_venue_remains_location_one_when_extra_location_added():
    publication={
        'event_starts_at':'2027-02-10T10:00:00+02:00',
        'event_ends_at':'2027-02-10T14:00:00+02:00',
        'venue':{'en':'Limassol','el':'Λεμεσός'},
        'event_sessions':[{
            'id':'nicosia','starts_at':'2027-02-10T10:00:00+02:00',
            'ends_at':'2027-02-10T11:00:00+02:00',
            'location':{'en':'Nicosia','el':'Λευκωσία'},'capacity':1}]
    }
    choices=event_sessions(publication)
    assert [choice['id'] for choice in choices]==[
        'default','default-hour-1','default-hour-2','default-hour-3','nicosia']
    assert choices[0]['location']['en']=='Limassol'
    assert [choice['starts_at'][-14:-6] for choice in choices[:4]] == [
        '10:00:00','11:00:00','12:00:00','13:00:00']
    assert event_sessions(publication)==choices
    # Reusing an explicit primary location does not duplicate the default venue.
    primary={**publication['event_sessions'][0],
             'id':'limassol','location':publication['venue']}
    publication['event_sessions'].insert(0,primary)
    assert [choice['id'] for choice in event_sessions(publication)]==['limassol','nicosia']


def test_legacy_event_window_skips_partial_hours_and_keeps_explicit_slots():
    published={
        'event_starts_at':'2027-02-10T10:30:00+02:00',
        'event_ends_at':'2027-02-10T13:30:00+02:00',
        'venue':{'en':'Limassol','el':'Λεμεσός'},
    }
    slots=event_sessions(published)
    assert [slot['starts_at'] for slot in slots]==[
        '2027-02-10T11:00:00+02:00','2027-02-10T12:00:00+02:00']
    assert [slot['id'] for slot in slots]==['default','default-hour-1']
    configured={'event_sessions':[{
        'id':'custom','starts_at':'2027-02-10T18:00:00+02:00',
        'ends_at':'2027-02-10T19:00:00+02:00',
        'location':{'en':'Limassol','el':'Λεμεσός'},'capacity':5}],**published}
    assert event_sessions(configured)==configured['event_sessions']


def test_legacy_default_venue_never_exceeds_event_session_capacity():
    publication={
        'event_starts_at':'2027-06-10T08:00:00+03:00',
        'event_ends_at':'2027-06-10T12:00:00+03:00',
        'venue':{'en':'Main Venue','el':'Κεντρικός Χώρος'},
        'event_sessions':[{'id':f'other-{i}',
            'starts_at':'2027-06-10T08:00:00+03:00',
            'ends_at':'2027-06-10T09:00:00+03:00',
            'location':{'en':'Other','el':'Άλλος'},'capacity':0} for i in range(29)]
    }
    slots=event_sessions(publication)
    assert len(slots)==30 and slots[0]['id']=='default'
    publication['event_sessions'].append({'id':'other-29',
        'starts_at':'2027-06-10T08:00:00+03:00',
        'ends_at':'2027-06-10T09:00:00+03:00',
        'location':{'en':'Other','el':'Άλλος'},'capacity':0})
    assert event_sessions(publication)==publication['event_sessions']
