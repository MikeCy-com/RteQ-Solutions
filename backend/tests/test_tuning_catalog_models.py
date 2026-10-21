"""Focused validation and fitment precedence checks for the tuning catalogue."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_tuning_catalog_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

import pytest
from pydantic import ValidationError

from core import permissions
from tuning_catalog import CompatibilityRule, ControlUnit, Make, Variant, _key, choose_rule


def test_make_requires_a_vehicle_type_and_normalizes_duplicate_aliases():
    make = Make(name='Example', slug='example', aliases=['Ex', ' Ex '])
    assert make.aliases == ['Ex']
    assert make.vehicle_types == ['car']
    with pytest.raises(ValidationError):
        Make(name='Example', slug='example', vehicle_types=[])


def test_variant_rejects_reversed_model_year_range():
    with pytest.raises(ValidationError):
        Variant(model_id='model-1', name='2.0 TDI', model_year_start=2024, model_year_end=2018)


def test_confirmed_control_unit_requires_traceable_evidence():
    with pytest.raises(ValidationError):
        ControlUnit(variant_id='variant-1', unit_type='ecu', manufacturer='Bosch', verification_state='confirmed')
    row = ControlUnit(variant_id='variant-1', unit_type='ecu', manufacturer='Bosch',
                      verification_state='confirmed', source_reference='https://example.test/ref', verified_on='2026-10-20')
    assert row.verified_on == '2026-10-20'
    with pytest.raises(ValidationError):
        ControlUnit(variant_id='variant-1', unit_type='ecu', manufacturer='Bosch', verification_state='unsupported')


def test_confirmed_compatibility_requires_traceable_evidence():
    payload = {'service_id': 'svc-1', 'variant_id': 'variant-1', 'state': 'confirmed'}
    with pytest.raises(ValidationError):
        CompatibilityRule(**payload)
    row = CompatibilityRule(**payload, source_reference='https://example.test/fitment', verified_on='2026-10-20')
    assert row.state == 'confirmed'
    with pytest.raises(ValidationError):
        CompatibilityRule(service_id='svc-1', variant_id='variant-1', state='restricted')


def test_exact_control_unit_rule_takes_precedence_over_variant_wide_rule():
    rules = [
        {'control_unit_id': None, 'state': 'confirmed'},
        {'control_unit_id': 'ecu-1', 'state': 'restricted'},
    ]
    assert choose_rule(rules, 'ecu-1')['state'] == 'restricted'
    assert choose_rule(rules, 'ecu-2')['state'] == 'confirmed'
    assert choose_rule(rules, None)['state'] == 'confirmed'
    assert choose_rule([], 'ecu-1') is None


def test_catalogue_key_uses_unambiguous_normalized_parts():
    assert _key('AUDI', 'A4') == _key('audi', 'a4')
    assert _key('a|b', 'c') != _key('a', 'b|c')


def test_catalogue_permissions_are_limited_to_staff_roles():
    assert 'tuning.catalog.read' in permissions({'roles': ['technician']})
    assert 'tuning.catalog.manage' not in permissions({'roles': ['technician']})
    assert {'tuning.catalog.read', 'tuning.catalog.manage'} <= permissions({'roles': ['admin']})
    assert 'tuning.catalog.read' not in permissions({'roles': ['customer']})
