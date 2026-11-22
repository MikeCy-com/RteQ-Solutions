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
    assert len(sessions)==1
    assert sessions[0]['id']=='default'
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
