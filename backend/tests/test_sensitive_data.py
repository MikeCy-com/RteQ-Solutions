import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sensitive_data_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest

import customer360_records
from customer360_policy import technical_view
from customer360_models import Vehicle
from core import permissions
from ai_data import current_verification,value_hash
from ai_readiness import fields_for
from sensitive_data import SensitiveDataError, decrypt_identifier, encrypt_identifier, mask_identifier, migrate_vehicle_identifiers, protect_vehicle_identifiers


VIN = 'WVWZZZ1KZ6W000001'
PLATE = 'ABC123'


def test_vehicle_identifiers_are_encrypted_at_rest_and_masked_in_record_views():
    encrypted_vin = encrypt_identifier(VIN)
    encrypted_plate = encrypt_identifier(PLATE)
    row = {'id': 'vehicle-1', 'vin_encrypted': encrypted_vin, 'license_plate_encrypted': encrypted_plate}

    view = technical_view(row, {'roles': ['customer'], 'permissions': []})

    assert encrypted_vin != VIN
    assert encrypted_plate != PLATE
    assert decrypt_identifier(row, 'vin') == VIN
    assert decrypt_identifier(row, 'license_plate') == PLATE
    assert view['vin'] == mask_identifier(VIN)
    assert view['license_plate'] == mask_identifier(PLATE)
    assert view['vin_available'] is True
    assert view['license_plate_available'] is True
    assert 'vin_encrypted' not in view and 'license_plate_encrypted' not in view


def test_vehicle_record_updates_preserve_masked_values_and_encrypt_changes():
    old = {'vin_encrypted': encrypt_identifier(VIN), 'license_plate_encrypted': encrypt_identifier(PLATE)}
    unchanged = {'vin': mask_identifier(VIN), 'license_plate': mask_identifier(PLATE)}
    protected = protect_vehicle_identifiers(unchanged, old, {'vin', 'license_plate'})
    assert decrypt_identifier(protected, 'vin') == VIN
    assert decrypt_identifier(protected, 'license_plate') == PLATE
    assert 'vin' not in unchanged and 'license_plate' not in unchanged

    changed = {'vin': 'WVWZZZ1KZ6W000002', 'license_plate': ''}
    protected = protect_vehicle_identifiers(changed, old, {'vin', 'license_plate'})
    assert protected['vin_encrypted'] != changed.get('vin')
    assert decrypt_identifier(protected, 'vin') == 'WVWZZZ1KZ6W000002'
    assert protected['license_plate_encrypted'] is None
    parsed = Vehicle.model_validate({'make': 'Volkswagen', 'model': 'Golf', 'transmission': 'DSG',
        'ecu_identifier': '03L906023', 'tcu_identifier': '0AM300049', 'registration_country': 'CY',
        'mileage_km': 125000, 'modifications': 'Aftermarket intercooler', 'vin': mask_identifier(VIN)})
    assert parsed.mileage_km==125000 and parsed.registration_country=='CY'
    round_trip = protect_vehicle_identifiers(parsed.model_dump(), old, parsed.model_fields_set)
    assert decrypt_identifier(round_trip, 'vin') == VIN


def test_vehicle_plaintext_migration_encrypts_and_unsets_legacy_fields():
    update = migrate_vehicle_identifiers({'vin': VIN, 'license_plate': PLATE})
    assert set(update['$unset']) == {'vin', 'license_plate'}
    assert decrypt_identifier(update['$set'] | {'id': 'vehicle-1'}, 'vin') == VIN
    assert decrypt_identifier(update['$set'] | {'id': 'vehicle-1'}, 'license_plate') == PLATE


def test_vehicle_sensitive_reveal_requires_permission_and_audits_field_names(monkeypatch):
    events = []
    required = []
    row = {'id': 'vehicle-1', 'customer_id': 'customer-1', 'vin_encrypted': encrypt_identifier(VIN),
           'license_plate_encrypted': encrypt_identifier(PLATE)}

    async def authorize(user, customer_id, permission):
        assert (customer_id, permission) == ('customer-1', 'tools.read')

    async def require(user, permission):
        required.append(permission)

    async def audit(user, action, entity_type, entity_id, after=None):
        events.append((action, entity_type, entity_id, after))

    class Vehicles:
        async def find_one(self, query, projection):
            assert query == {'id': 'vehicle-1', 'customer_id': 'customer-1'}
            return row

    monkeypatch.setattr(customer360_records, 'authorize', authorize)
    monkeypatch.setattr(customer360_records, 'require', require)
    monkeypatch.setattr(customer360_records, 'audit', audit)
    monkeypatch.setattr(customer360_records, 'db', SimpleNamespace(vehicles=Vehicles()))
    user = {'id': 'technician-1', 'roles': ['technician']}

    revealed = asyncio.run(customer360_records.vehicle_identifiers('customer-1', 'vehicle-1', user))

    assert required == ['vehicles.sensitive.read']
    assert revealed == {'vin': VIN, 'license_plate': PLATE}
    assert events == [('customer360.vehicle_identifiers_revealed', 'vehicle', 'vehicle-1',
                       {'customer_id': 'customer-1', 'fields': ['license_plate', 'vin']})]
    assert VIN not in repr(events) and PLATE not in repr(events)


def test_vehicle_sensitive_reveal_fails_closed_on_corrupt_ciphertext():
    with pytest.raises(SensitiveDataError):
        decrypt_identifier({'vin_encrypted': 'not-a-fernet-token'}, 'vin')


def test_sensitive_identifier_reveal_is_not_granted_to_technicians_by_default():
    assert 'vehicles.sensitive.read' not in permissions({'roles': ['technician']})
    assert 'vehicles.sensitive.read' in permissions({'roles': ['admin']})


def test_ai_readiness_uses_encrypted_identifiers_without_returning_full_values():
    record = {'vin_encrypted': encrypt_identifier(VIN), 'license_plate_encrypted': encrypt_identifier(PLATE),
              'ai_verification': {'vin': {'state': 'verified', 'value_hash': value_hash(VIN),
                  'expires_at': '2999-01-01T00:00:00+00:00', 'reviewed_by': 'staff-1', 'reviewed_at': '2026-01-01T00:00:00+00:00'}}}
    fields = {item['key']: item for item in fields_for(record, 'vehicles', include_values=True)}

    assert fields['vin']['complete'] is True
    assert fields['vin']['verified'] is True
    assert fields['vin']['value'] == mask_identifier(VIN)
    assert fields['license_plate']['value'] == mask_identifier(PLATE)
    assert current_verification(record, 'vin') is True

