"""Regression checks for event-registration public input and session configuration."""
import os
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_event_registration_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError
from event_registration import EventRegistrationSettings,Registration,normalize_phone

def test_registration_requires_privacy_and_real_contacts():
    valid=dict(name='Alex Example',email='alex@example.com',phone='+357 99 123456',slot_id='default')
    with pytest.raises(ValidationError):
        Registration(**valid)
    assert Registration(**valid,privacy_accepted=True).marketing_consent is False
    with pytest.raises(ValidationError):
        Registration(**{**valid,'phone':'123'},privacy_accepted=True)

def test_registration_normalizes_phone():
    assert normalize_phone('+357 (99) 123 456')=='35799123456'

def test_sessions_are_unique_and_timezone_aware():
    first=dict(id='limassol',location='Limassol',starts_at='2027-03-15T10:00:00+02:00',capacity=30)
    assert EventRegistrationSettings(slots=[first]).slots[0].capacity==30
    with pytest.raises(ValidationError):
        EventRegistrationSettings(slots=[first,first])
    with pytest.raises(ValidationError):
        EventRegistrationSettings(slots=[{**first,'starts_at':'2027-03-15T10:00:00'}])
    with pytest.raises(ValidationError):
        EventRegistrationSettings(slots=[{**first,'capacity':0}])

def test_optional_business_and_explicit_marketing_opt_in():
    row=Registration(name='Elena Example',email='elena@example.com',phone='99123456',
        business_name='',slot_id='default',privacy_accepted=True)
    assert row.business_name==''
    assert not row.marketing_consent
