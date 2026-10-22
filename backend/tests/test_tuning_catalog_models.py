"""Focused validation and fitment precedence checks for the tuning catalogue."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_tuning_catalog_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

import pytest
from pydantic import ValidationError

from core import permissions
from tuning_catalog import CompatibilityRule, ControlUnit, Make, Variant, _key, choose_rule, vehicle_matches_catalog
from file_workflow import QualityDecision, file_asset_matches_item, order_status_after_items, technician_tuning_order_query, tuning_order_summary, tuning_unassigned_summary
from finance_files import FileOrder, visible_file_order, visible_item_quality_reviews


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


def test_customer_vehicle_must_match_catalogue_make_and_model_with_aliases():
    make = {'name': 'Škoda', 'aliases': ['Skoda']}
    model = {'name': 'Octavia', 'aliases': ['Octavia III']}
    variant = {'model_year_start': 2017, 'model_year_end': 2020, 'engine_code': 'EA288', 'fuel_type': 'diesel'}
    assert vehicle_matches_catalog({'make': 'SKODA', 'model': 'Octavia III', 'year': 2019, 'engine': 'EA288', 'fuel_type': 'Diesel'}, make, model, variant)
    assert not vehicle_matches_catalog({'make': 'SKODA', 'model': 'Octavia III', 'year': 2022}, make, model, variant)
    assert not vehicle_matches_catalog({'make': 'SKODA', 'model': 'Octavia III', 'engine': 'EA211'}, make, model, variant)
    assert not vehicle_matches_catalog({'make': 'Audi', 'model': 'Octavia'}, make, model)


def test_order_control_unit_requires_a_catalogue_variant():
    with pytest.raises(ValidationError):
        FileOrder(service_ids=['svc-1'], vehicle='Manual vehicle', control_unit_id='ecu-1')
    row = FileOrder(service_ids=['svc-1'], vehicle='Manual vehicle', catalog_variant_id='variant-1', control_unit_id='ecu-1')
    assert row.catalog_variant_id == 'variant-1'


def test_output_asset_must_match_item_and_legacy_unlinked_files_are_single_item_only():
    assert file_asset_matches_item({'item_id': 'item-1'}, 'item-1', 3)
    assert not file_asset_matches_item({'item_id': 'item-2'}, 'item-1', 3)
    assert file_asset_matches_item({}, 'item-1', 1)
    assert not file_asset_matches_item({}, 'item-1', 2)


def test_revision_request_requires_unique_guided_checklist_entries():
    decision = QualityDecision(action='request_revision', reason='Please correct these issues.',
        checklist=['  Confirm the ECU software ID  ', 'Recheck the output checksum'])
    assert decision.checklist == ['Confirm the ECU software ID', 'Recheck the output checksum']
    with pytest.raises(ValidationError):
        QualityDecision(action='request_revision', reason='Please correct these issues.')
    with pytest.raises(ValidationError):
        QualityDecision(action='request_revision', reason='Please correct these issues.',
            checklist=['Verify checksum', ' verify checksum '])
    assert QualityDecision(action='approve', reason='Quality checks passed.').checklist == []


def test_customer_revision_history_keeps_guidance_but_hides_staff_and_file_ids():
    source = [{'id': 'item-1', 'quality_review': {
        'submitted_by': 'tech-1', 'asset_id': 'asset-1', 'technician_note': 'Checksum verified.', 'revision_number': 1,
    }, 'quality_review_history': [{
        'action': 'request_revision', 'reason': 'Correct the calibration values.', 'checklist': ['Verify torque limit'],
        'reviewer_id': 'reviewer-1', 'asset_id': 'asset-2', 'reviewed_at': '2026-10-22T10:00:00+00:00',
        'additional_charge_tokens': 0, 'billing_status': 'no_additional_charge', 'output_version_no': 3,
    }]}]

    customer_view = visible_item_quality_reviews(source)
    staff_view = visible_item_quality_reviews(source, include_internal=True)

    assert customer_view[0]['quality_review'] == {'technician_note': 'Checksum verified.', 'revision_number': 1}
    assert customer_view[0]['quality_review_history'] == [{
        'action': 'request_revision', 'reason': 'Correct the calibration values.',
        'checklist': ['Verify torque limit'], 'reviewed_at': '2026-10-22T10:00:00+00:00',
        'additional_charge_tokens': 0, 'billing_status': 'no_additional_charge', 'output_version_no': 3,
    }]
    assert staff_view[0] == source[0]


def test_customer_order_list_and_detail_use_the_same_staff_data_redaction():
    row = {'id': 'order-1', 'cancel_reason': 'internal detail',
        'status_history': [{'customer_visible': True, 'to_status': 'revision_requested',
            'actor_user_id': 'reviewer-1', 'reason': 'internal reason', 'evidence': {'asset_id': 'asset-1'}}],
        'items': [{'id': 'item-1', 'quality_review_history': [{
            'action': 'request_revision', 'reason': 'Fix the checksum.', 'checklist': ['Run checksum validation'],
            'reviewer_id': 'reviewer-1', 'asset_id': 'asset-1',
        }]}]}
    customer = visible_file_order(row, {'roles': ['customer'], 'permissions': ['file.read']})

    assert 'cancel_reason' not in customer
    assert customer['status_history'] == [{'customer_visible': True, 'to_status': 'revision_requested'}]
    assert customer['items'][0]['quality_review_history'] == [{
        'action': 'request_revision', 'reason': 'Fix the checksum.', 'checklist': ['Run checksum validation'],
    }]


def test_catalogue_key_uses_unambiguous_normalized_parts():
    assert _key('AUDI', 'A4') == _key('audi', 'a4')
    assert _key('a|b', 'c') != _key('a', 'b|c')


def test_catalogue_permissions_are_limited_to_staff_roles():
    assert 'tuning.catalog.read' in permissions({'roles': ['technician']})
    assert 'tuning.catalog.manage' not in permissions({'roles': ['technician']})
    assert {'tuning.catalog.read', 'tuning.catalog.manage'} <= permissions({'roles': ['admin']})
    assert 'tuning.catalog.read' not in permissions({'roles': ['customer']})


def test_tuning_roles_follow_least_privilege_boundaries():
    tuning_manager = permissions({'roles': ['tuning_manager']})
    assert {'tuning.orders.manage', 'tuning.orders.assign', 'tuning.quality.review', 'tuning.pricing.manage'} <= tuning_manager
    assert 'finance.approve' not in tuning_manager

    technician = permissions({'roles': ['technician']})
    assert 'file.write' in technician
    assert 'tuning.catalog.manage' not in technician
    assert 'tuning.quality.review' not in technician

    catalogue_manager = permissions({'roles': ['catalogue_manager']})
    assert 'tuning.catalog.manage' in catalogue_manager
    assert 'tuning.pricing.manage' not in catalogue_manager
    assert 'tuning.orders.manage' not in catalogue_manager

    finance_manager = permissions({'roles': ['finance_manager']})
    assert {'tuning.wallet.manage', 'tuning.wallet.approve', 'finance.approve'} <= finance_manager
    assert 'tuning.files.download' not in finance_manager

    auditor = permissions({'roles': ['auditor']})
    assert {'tuning.reports.read', 'tuning.audit.read'} <= auditor
    assert not any(permission.endswith(('.manage', '.write', '.approve')) for permission in auditor)

    customer_support = permissions({'roles': ['customer_support']})
    assert 'tuning.orders.read' in customer_support
    assert 'file.read' not in customer_support
    assert 'finance.read' not in customer_support


def test_explicit_permission_denials_override_tuning_role_grants():
    user = {'roles': ['tuning_manager'], 'denials': ['tuning.quality.review']}
    assert 'tuning.quality.review' not in permissions(user)


def test_order_status_tracks_quality_review_revision_and_partial_delivery():
    assert order_status_after_items([{'state': 'fulfilled'}, {'state': 'cancelled'}]) == 'fulfilled'
    assert order_status_after_items([{'state': 'cancelled'}]) == 'cancelled'
    assert order_status_after_items([{'state': 'quality_review'}, {'state': 'working'}]) == 'quality_review'
    assert order_status_after_items([{'state': 'revision_requested'}]) == 'revision_requested'
    assert order_status_after_items([{'state': 'fulfilled'}, {'state': 'working'}]) == 'partially_fulfilled'


def test_customer_support_order_summary_omits_financial_vehicle_and_file_details():
    row={'id':'order-1','order_no':'FS-1','customer_name':'Garage','status':'working','created_at':'now',
        'updated_at':'now','assigned_user_id':'tech-1','items':[{'id':'item-1','state':'working','token_price':400,
        'answers':{'vin':'private'},'review_asset_id':'asset-secret'}],'customer_id':'customer-1','vehicle':'private vehicle',
        'ecu':'private ECU','token_total':400}
    summary=tuning_order_summary(row,{'tech-1':'Technician'},support_only=True)
    assert summary['assigned_user_name']=='Technician'
    assert summary['service_count']==1
    assert not {'customer_id','items','vehicle','ecu','token_total'} & summary.keys()


def test_technician_unassigned_queue_preview_only_exposes_service_level_details():
    row={'id':'order-1','order_no':'FS-1','status':'submitted','customer_id':'customer-secret',
        'customer_name':'Private Garage','vehicle':'Private vehicle','ecu':'Private ECU','token_total':900,
        'notes':'Private customer notes','items':[{'id':'item-1','service_id':'service-1','name':{'en':'ECU calibration'},
            'state':'draft','token_price':900,'answers':{'vin':'private'},'fitment':{'state':'confirmed','variant_id':'variant-1'}}]}
    preview=tuning_unassigned_summary(row)

    assert preview['queue_state']=='unassigned'
    assert preview['items']==[{'id':'item-1','service_id':'service-1','name':{'en':'ECU calibration'},
        'state':'draft','fitment_state':'confirmed'}]
    assert not {'customer_id','customer_name','vehicle','ecu','token_total','notes'} & set(preview)
    assert not {'token_price','answers','fitment'} & set(preview['items'][0])


def test_technician_queue_query_includes_only_self_assigned_and_unassigned_claimable_orders():
    assert technician_tuning_order_query('tech-1') == {'assigned_user_id':'tech-1'}
    query=technician_tuning_order_query('tech-1',include_unassigned=True)
    assert query['$or'][0] == {'assigned_user_id':'tech-1'}
    assert query['$or'][1]['$and'][0]['status']['$in'] == ('submitted','working','revision_requested','partially_fulfilled')
    assert query['$or'][1]['$and'][1]['$or'] == [{'assigned_user_id':None},{'assigned_user_id':{'$exists':False}}]
