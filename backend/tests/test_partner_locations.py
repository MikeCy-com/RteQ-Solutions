import os

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_partner_location_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from partner_locations import PartnerLocation, public_location, validate_location


def location_payload(**overrides):
    values = {
        'name': {'en': 'Nicosia Diagnostic Centre', 'el': 'Κέντρο Διαγνωστικής Λευκωσίας'},
        'slug': 'nicosia-diagnostics',
        'description': {'en': 'Automotive diagnostics and ECU support.', 'el': 'Διαγνωστικός έλεγχος και υποστήριξη ECU.'},
        'address': {'en': '12 Workshop Road', 'el': 'Οδός Συνεργείου 12'},
        'city': {'en': 'Nicosia', 'el': 'Λευκωσία'},
        'latitude': 35.18,
        'longitude': 33.36,
        'phone': '+35722000000',
        'email': 'service@example.cy',
        'website': 'https://example.cy',
        'status': 'active',
    }
    values.update(overrides)
    return values


def test_partner_centre_accepts_bilingual_cyprus_location_and_contact_links():
    centre = PartnerLocation(**location_payload())
    validate_location(centre.model_dump())

    assert centre.latitude == 35.18
    assert centre.longitude == 33.36
    assert centre.email == 'service@example.cy'
    assert centre.website == 'https://example.cy'
    assert centre.partner_type == 'workshop_centre'


def test_partner_centre_distinguishes_distributors_and_workshop_centres():
    distributor = PartnerLocation(**location_payload(partner_type='distributor'))
    projected = public_location({**location_payload(partner_type='distributor'), 'id': 'dist-1'})
    assert distributor.partner_type == 'distributor'
    assert projected['partner_type'] == 'distributor'


def test_partner_centre_rejects_coordinates_outside_cyprus_bounds():
    with pytest.raises(ValidationError):
        PartnerLocation(**location_payload(latitude=33.9))
    with pytest.raises(ValidationError):
        PartnerLocation(**location_payload(longitude=35.0))


def test_partner_centre_rejects_non_https_external_websites_and_invalid_emails():
    with pytest.raises(ValidationError):
        PartnerLocation(**location_payload(website='http://example.cy'))
    with pytest.raises(ValidationError):
        PartnerLocation(**location_payload(email='service team@example.cy'))


def test_active_partner_centre_requires_english_and_greek_names():
    with pytest.raises(HTTPException) as exc:
        validate_location(location_payload(name={'en': 'Nicosia Centre'}))

    assert exc.value.status_code == 422
    assert exc.value.detail['code'] == 'LOCATION_TRANSLATIONS_REQUIRED'


def test_public_projection_excludes_internal_status_and_audit_fields():
    projected = public_location({
        **location_payload(),
        'id': 'centre-1',
        'revision': 4,
        'created_by': 'admin-1',
        'updated_by': 'admin-2',
    })

    assert projected['id'] == 'centre-1'
    assert projected['name']['en'] == 'Nicosia Diagnostic Centre'
    assert 'status' not in projected
    assert 'revision' not in projected
    assert 'created_by' not in projected
    assert 'updated_by' not in projected
