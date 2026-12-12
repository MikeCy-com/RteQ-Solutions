"""Focused validation and fitment precedence checks for the tuning catalogue."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_tuning_catalog_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import tuning_catalog
import file_workflow
from content_data import initial_config
from core import permissions
from tuning_catalog import (CompatibilityRule, ControlUnit, Make, Variant, _key, canonical_vehicle_variant_id,
    choose_rule, compatibility_rule_key, control_unit_dedupe_key, merge_aliases, normalize_vehicle_import_row,
    variant_dedupe_key, variant_identity_key, vehicle_matches_catalog, variant_provider_id_keys, public_control_unit_view)
from file_workflow import CustomerRevisionRequest, CustomerRevisionQuote, EscalationAction, EscalationResolution, HoldAction, QualityDecision, ResumeAction, completed_customer_revision_requests, customer_revision_review_only, file_asset_matches_item, is_included_customer_revision, order_status_after_items, pending_refund_total, quality_approval_capture_plan, order_skill_configuration_error, technician_tuning_order_query, tuning_order_summary, tuning_unassigned_summary, file_history_page, _tuning_queue_cursor_context, _encode_tuning_queue_cursor, _decode_tuning_queue_cursor, _after_tuning_queue_cursor, _file_history_cursor_context, _encode_file_history_cursor, _decode_file_history_cursor, _after_file_history_cursor
import finance_files
from finance_files import FileOrder, Service, combine_control_unit_fitments, resolve_file_order_fitments, visible_file_order, visible_item_quality_reviews, _file_order_cursor_context, _encode_file_order_cursor, _decode_file_order_cursor, _after_file_order_cursor, customer_vehicle_technical_snapshot, normalize_file_asset_category, file_asset_category, has_clean_original_upload, is_return_file_asset, visible_file_assets, can_access_internal_file_assets
from storage import validated_content_type
from customer360_models import Vehicle


def test_make_requires_a_vehicle_type_and_normalizes_duplicate_aliases():
    make = Make(name='Example', slug='example', aliases=['Ex', ' Ex '])
    assert make.aliases == ['Ex']
    assert make.vehicle_types == ['car']
    with pytest.raises(ValidationError):
        Make(name='Example', slug='example', vehicle_types=[])


def test_staff_must_continue_work_inside_customer_requested_file_order(monkeypatch):
    monkeypatch.setattr(finance_files, 'staff', lambda user: True)

    with pytest.raises(HTTPException) as exc:
        finance_files.require_customer_file_order_request({'id': 'staff-1', 'roles': ['admin']})

    assert exc.value.status_code == 403


def test_file_services_has_one_shared_staff_navigation_entry():
    entries = [item for item in initial_config()['admin_nav'] if item['path'] in ('/workspace/files', '/workspace/tuning')]

    assert len(entries) == 1
    assert entries[0]['id'] == 'files'
    assert set(entries[0]['permissions']) == {'file.read', 'tuning.orders.read'}


def test_catalogue_quality_report_counts_active_completeness_gaps_and_checks_access(monkeypatch):
    class Cursor:
        async def to_list(self, limit):
            assert limit == 1
            return [{'count': 4}]

    class Collection:
        def __init__(self, count_values):
            self.count_values = iter(count_values)
            self.queries = []
            self.pipeline = None

        async def count_documents(self, query):
            self.queries.append(query)
            return next(self.count_values)

        def aggregate(self, pipeline):
            self.pipeline = pipeline
            return Cursor()

    makes = Collection([2])
    models = Collection([3])
    variants = Collection([5, 1, 2, 1, 2, 3, 1])
    units = Collection([6, 2, 3, 1])
    compatibility = Collection([1, 2])
    monkeypatch.setattr(tuning_catalog, 'db', SimpleNamespace(
        vehicle_makes=makes, vehicle_models=models, vehicle_variants=variants,
        vehicle_control_units=units, file_service_compatibility=compatibility,
    ))
    seen_users = []

    async def access(user):
        seen_users.append(user)

    monkeypatch.setattr(tuning_catalog, '_access', access)
    user = {'id': 'catalogue-manager'}
    report = asyncio.run(tuning_catalog.quality_report(user))

    assert seen_users == [user]
    assert report['counts'] == {
        'active_makes': 2,
        'active_models': 3,
        'active_variants': 5,
        'variants_missing_model_years': 1,
        'variants_missing_engine_codes': 2,
        'variants_missing_fuel_types': 1,
        'variants_missing_markets': 2,
        'variants_needs_review': 3,
        'variants_confirmed_missing_evidence': 1,
        'variants_without_control_units': 4,
        'active_control_units': 6,
        'control_units_needs_review': 2,
        'control_units_missing_hardware_ids': 3,
        'control_units_missing_software_ids': 1,
        'compatibility_needs_review': 1,
        'compatibility_missing_evidence': 2,
    }
    assert all(query.get('status') == 'active' for query in [*makes.queries, *models.queries, *variants.queries, *units.queries])
    assert variants.pipeline[0] == {'$match': {'status': 'active'}}
    lookup = variants.pipeline[1]['$lookup']
    assert lookup['from'] == 'vehicle_control_units'
    assert lookup['pipeline'][0]['$match']['$expr']['$and'][1] == {'$eq': ['$status', 'active']}
    assert report['scope'] == 'active catalogue records; no compatibility or lawful-service approval implied'
    assert report['generated_at']


def test_variant_rejects_reversed_model_year_range():
    with pytest.raises(ValidationError):
        Variant(model_id='model-1', name='2.0 TDI', model_year_start=2024, model_year_end=2018)


def test_variant_data_provenance_and_external_provider_ids_are_validated_separately_from_fitment():
    with pytest.raises(ValidationError):
        Variant(model_id='model-1', name='2.0 TDI', verification_state='confirmed')
    with pytest.raises(ValidationError):
        Variant(model_id='model-1', name='2.0 TDI', provider_ids={'Bad Provider':'v-1'})
    with pytest.raises(ValidationError):
        Variant(model_id='model-1', name='2.0 TDI',
            provider_ids={'example':'v-1','EXAMPLE':'v-2'})
    variant=Variant(model_id='model-1',name='2.0 TDI',verification_state='confirmed',
        source_reference='https://provider.example/variant/17',confidence=92,verified_on='2026-10-23',
        provider_ids={' Example ':' V-17 '})
    assert variant.verification_state=='confirmed'
    assert variant.provider_ids=={'example':'V-17'}
    assert variant_provider_id_keys(variant.provider_ids)==['example:v-17']


def test_catalogue_merge_keys_preserve_natural_identity_and_control_unit_scope():
    variant={'model_id':'model-a','generation':'B8','name':'2.0 TDI','model_year_start':2010,
        'model_year_end':2015,'market':'EU','engine_code':'CGLC'}
    assert variant_dedupe_key(variant)==_key('model-a','B8','2.0 TDI','2010','2015','EU','CGLC')
    unit={'variant_id':'variant-a','unit_type':'ecu','manufacturer':'Bosch','model':'EDC17',
        'hardware_ids':['HW-2','HW-1'],'software_ids':['SW-1'],'calibration_ids':['CAL-1']}
    assert control_unit_dedupe_key(unit,'variant-b')==_key('variant-b','ecu','Bosch','EDC17',
        'hw','HW-1','HW-2','sw','SW-1','cal','CAL-1')
    rule={'service_id':'svc-1','variant_id':'variant-a','control_unit_id':None}
    assert compatibility_rule_key(rule,'variant-b')==_key('svc-1','variant-b','*')
    same_fitment_elsewhere={**variant,'model_id':'model-b'}
    assert variant_identity_key(variant)==variant_identity_key(same_fitment_elsewhere)


def test_catalogue_merge_aliases_keep_both_names_and_enforce_the_existing_limit():
    aliases=merge_aliases('Volkswagen',['VW'],'Volkswagen AG','volkswagen-ag',['VAG','VW'])
    assert aliases==['VW','Volkswagen AG','volkswagen-ag','VAG']
    with pytest.raises(HTTPException) as exc:
        merge_aliases('Target',[f'alias-{index}' for index in range(30)],'Source','source',[])
    assert exc.value.status_code==409
    assert exc.value.detail['code']=='MERGE_ALIAS_LIMIT'


def test_merged_variant_ids_resolve_for_existing_order_fitment(monkeypatch):
    records={
        'old-variant':{'id':'old-variant','status':'archived','merged_into':'current-variant'},
        'current-variant':{'id':'current-variant','status':'active'},
        'archived-variant':{'id':'archived-variant','status':'archived'},
    }

    class Variants:
        async def find_one(self, query, projection, session=None):
            return records.get(query['id'])

    monkeypatch.setattr(tuning_catalog,'db',SimpleNamespace(vehicle_variants=Variants()))
    assert asyncio.run(canonical_vehicle_variant_id('old-variant'))=='current-variant'
    assert asyncio.run(canonical_vehicle_variant_id('archived-variant')) is None
    assert asyncio.run(canonical_vehicle_variant_id('missing')) is None


def test_vehicle_catalogue_import_normalizes_hierarchy_and_never_imports_fitment_approval():
    row=normalize_vehicle_import_row({
        'make': {'name':'Example Motors','slug':'example-motors','vehicle_types':['car']},
        'model': {'name':'Roadster','slug':'roadster'},
        'variant': {'name':'2.0 Turbo','generation':'R1','engine_code':'EX20',
            'verification_state':'confirmed','provider_ids':{' Example ':' P-100 '}},
    })
    assert row['make']['slug']=='example-motors'
    assert row['model']['slug']=='roadster'
    assert row['variant']['verification_state']=='needs_review'
    assert row['variant']['provider_ids']=={'example':'P-100'}
    with pytest.raises(ValidationError):
        normalize_vehicle_import_row({
            'make': {'name':'Example Motors','slug':'example-motors'},
            'model': {'name':'Roadster','slug':'roadster'},
            'variant': {'name':'2.0 Turbo','unsafe_field':'unexpected'},
        })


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
    assert row.control_unit_ids == ['ecu-1']


def test_order_accepts_multiple_catalogue_control_units_as_structured_ids():
    with pytest.raises(ValidationError):
        FileOrder(service_ids=['svc-1'], vehicle='Manual vehicle', control_unit_ids=['ecu-1','tcu-1'])
    row=FileOrder(service_ids=['svc-1'],vehicle='Manual vehicle',catalog_variant_id='variant-1',
        control_unit_ids=['ecu-1','tcu-1'])
    assert row.control_unit_ids==['ecu-1','tcu-1']


def test_combined_fitment_needs_every_selected_control_unit_to_be_confirmed():
    combined=combine_control_unit_fitments(['ecu-1','tcu-1'],[
        {'svc-1':{'state':'confirmed','verified_on':'2026-10-20','confidence':95}},
        {'svc-1':{'state':'needs_review','verified_on':None,'confidence':None}},
    ])
    assert combined['svc-1']['state']=='needs_review'
    assert combined['svc-1']['verified_on'] is None
    assert combined['svc-1']['control_units']==[
        {'id':'ecu-1','state':'confirmed'},{'id':'tcu-1','state':'needs_review'}]


def test_submission_fitment_rechecks_every_selected_control_unit(monkeypatch):
    calls=[]

    class Cursor:
        async def to_list(self, length):
            assert length==2
            return [{'id':'ecu-1'},{'id':'tcu-1'}]

    class ControlUnits:
        def find(self, query, projection, session=None):
            assert query=={'id':{'$in':['ecu-1','tcu-1']},'variant_id':'variant-1','status':'active'}
            assert projection=={'_id':0,'id':1}
            assert session=='transaction-session'
            return Cursor()

    async def resolve(service_ids, variant_id, unit_ids, session=None, report=None):
        calls.append((service_ids,variant_id,unit_ids,session))
        return [{'svc-1':{'state':'confirmed','verified_on':'2026-10-20','confidence':95}},
                {'svc-1':{'state':'needs_review','verified_on':None,'confidence':None}}]

    monkeypatch.setattr(finance_files,'db',SimpleNamespace(vehicle_control_units=ControlUnits()))
    monkeypatch.setattr(finance_files,'resolve_compatibility_matrix',resolve)

    result=asyncio.run(resolve_file_order_fitments(['svc-1'],'variant-1',['ecu-1','tcu-1'],'transaction-session'))

    assert calls==[(['svc-1'],'variant-1',['ecu-1','tcu-1'],'transaction-session')]
    assert result['svc-1']['state']=='needs_review'
    assert result['svc-1']['control_units']==[
        {'id':'ecu-1','state':'confirmed'},{'id':'tcu-1','state':'needs_review'}]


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
    assert order_status_after_items([{'state': 'working'}], current_status='on_hold') == 'on_hold'
    assert order_status_after_items([{'state': 'draft'}], current_status='submitted') == 'submitted'
    assert order_status_after_items([{'state':'fulfilled','customer_revision_requests':[{'status':'pending'}]}],
        current_status='working') == 'revision_requested'


def test_customer_revision_request_moves_delivered_order_to_review_and_quote_does_not_start_work():
    request=CustomerRevisionRequest(reason='The delivered file has the wrong calibration result.')
    assert len(request.reason)>=5
    with pytest.raises(ValidationError):
        CustomerRevisionRequest(reason='     ')
    assert order_status_after_items([{'state':'fulfilled','customer_revision_requests':[{'status':'pending'}]}])=='revision_requested'
    assert order_status_after_items([{'state':'fulfilled','customer_revision_requests':[{'status':'awaiting_quote'}]}])=='fulfilled'
    assert order_status_after_items([{'state':'revision_requested','customer_revision_requests':[{'status':'approved'}]}])=='revision_requested'
    assert is_included_customer_revision({'customer_revision_requests':[{'status':'approved','included':True,'billing_status':'included'}]})
    assert not is_included_customer_revision({'customer_revision_requests':[{'status':'awaiting_quote','included':False,'billing_status':'quote_required'}]})
    quote=CustomerRevisionQuote(amount_tokens=350,reason='Additional calibration work for the requested changes.')
    assert quote.amount_tokens==350
    with pytest.raises(ValidationError):CustomerRevisionQuote(amount_tokens=0,reason='Invalid quote amount.')
    quoted_item={'token_price':900,'captured_tokens':900,'refunded_tokens':100,
        'customer_revision_requests':[{'status':'accepted','billing_status':'reserved','quote_amount_tokens':350}]}
    assert quality_approval_capture_plan(quoted_item,900)=={
        'additional_charge_tokens':350,'captured_tokens':1250,'refunded_tokens':100}
    completed_quote=completed_customer_revision_requests(quoted_item,'asset-quoted',3,'now')
    assert completed_quote[-1]['status']=='completed'
    assert completed_quote[-1]['billing_status']=='captured'
    assert quality_approval_capture_plan({'captured_tokens':900,'refunded_tokens':200,
        'customer_revision_requests':[{'status':'approved','included':True,'billing_status':'included'}]},900)=={
            'additional_charge_tokens':0,'captured_tokens':900,'refunded_tokens':200}
    assert quality_approval_capture_plan({},900)=={'additional_charge_tokens':900,'captured_tokens':900,'refunded_tokens':0}
    assert quality_approval_capture_plan({'captured_tokens':100,
        'customer_revision_requests':[{'status':'approved','included':True,'billing_status':'included'}]},900) is None
    assert pending_refund_total([{'amount_tokens':200},{'amount_tokens':'300'},{'amount_tokens':'invalid'}])==500
    completed=completed_customer_revision_requests({'customer_revision_requests':[{'status':'approved','included':True,
        'billing_status':'included','revision_number':1}]},'asset-2',2,'now')
    assert completed[0]['status']=='completed'
    assert completed[0]['completed_output_version_no']==2
    assert customer_revision_review_only({'items':[{'state':'fulfilled','customer_revision_requests':[{'status':'pending'}]}]})
    assert not customer_revision_review_only({'items':[{'state':'fulfilled','customer_revision_requests':[{'status':'pending'}]},
        {'state':'working'}]})


def test_customer_revision_request_redacts_review_identifiers_and_internal_decision_notes():
    row={'id':'order-1','customer_id':'customer-1','items':[{'id':'item-1','state':'fulfilled',
        'customer_revision_requests':[{'id':'request-1','status':'declined','reason':'The output does not match the requested result.',
            'requested_at':'now','output_version_no':2,'included':False,'billing_status':'no_work_authorized',
            'reviewed_by':'staff-secret','review_reason':'Internal review note.','output_asset_id':'asset-secret'}]}]}
    visible=visible_file_order(row,{'roles':['customer'],'permissions':['file.read']})
    request=visible['items'][0]['customer_revision_requests'][0]
    assert request=={'id':'request-1','status':'declined','reason':'The output does not match the requested result.',
        'requested_at':'now','output_version_no':2,'included':False,'billing_status':'no_work_authorized'}


def test_customer_support_order_summary_omits_financial_vehicle_and_file_details():
    row={'id':'order-1','order_no':'FS-1','customer_name':'Garage','status':'working','created_at':'now',
        'updated_at':'now','assigned_user_id':'tech-1','items':[{'id':'item-1','state':'working','token_price':400,
        'answers':{'vin':'private'},'review_asset_id':'asset-secret'}],'customer_id':'customer-1','vehicle':'private vehicle',
        'ecu':'private ECU','token_total':400,'escalation_status':'open','escalation_reason':'Unexpected ECU response.'}
    summary=tuning_order_summary(row,{'tech-1':'Technician'},support_only=True)
    assert summary['assigned_user_name']=='Technician'
    assert summary['service_count']==1
    assert summary['escalation_status']=='open'
    assert 'escalation_reason' not in summary
    assert not {'customer_id','items','vehicle','ecu','token_total'} & summary.keys()


def test_hold_and_escalation_reasons_are_internal_order_fields(monkeypatch):
    row={'id':'order-1','status':'on_hold','held_from_status':'working','hold_reason':'Waiting for a safe test window.',
        'held_by':'manager-1','held_at':'now','escalation_status':'open','escalation_reason':'Unexpected ECU response.',
        'escalated_by':'tech-1','escalated_at':'now','escalation_history':[{'reason':'Unexpected ECU response.'}],
        'escalation_resolution':'','escalation_resolved_by':'','escalation_resolved_at':''}
    monkeypatch.setattr(finance_files,'staff',lambda user:False)
    customer=visible_file_order(row,{'permissions':[],'roles':[]})
    assert customer['status']=='on_hold'
    assert not {'held_from_status','hold_reason','held_by','held_at','escalation_status','escalation_reason',
        'escalated_by','escalated_at','escalation_history','escalation_resolution','escalation_resolved_by',
        'escalation_resolved_at'} & set(customer)

    monkeypatch.setattr(finance_files,'staff',lambda user:True)
    restricted_staff=visible_file_order(row,{'permissions':[],'roles':['customer_support']})
    assert restricted_staff['escalation_status']=='open'
    assert 'hold_reason' not in restricted_staff and 'escalation_reason' not in restricted_staff
    manager=visible_file_order(row,{'permissions':['tuning.orders.manage'],'roles':['tuning_manager']})
    assert manager['hold_reason']=='Waiting for a safe test window.'
    assert manager['escalation_reason']=='Unexpected ECU response.'


def test_hold_and_escalation_actions_reject_whitespace_reasons():
    for action in (HoldAction,ResumeAction,EscalationAction,EscalationResolution):
        with pytest.raises(ValidationError):action(reason='     ')


def test_file_asset_categories_keep_original_supporting_diagnostic_working_and_return_files_distinct():
    assert normalize_file_asset_category('input')=='original'
    assert normalize_file_asset_category('output')=='return_file'
    assert normalize_file_asset_category('input','diagnostic_report')=='diagnostic_report'
    assert normalize_file_asset_category('output','working_version')=='working_version'
    with pytest.raises(ValueError):normalize_file_asset_category('input','return_file')
    with pytest.raises(ValueError):normalize_file_asset_category('output','diagnostic_report')
    with pytest.raises(ValueError):normalize_file_asset_category('input','unknown')
    assert file_asset_category({'role':'input','category':'unknown'})=='other'
    assert has_clean_original_upload([{'role':'input','category':'supporting_attachment','status':'clean'}]) is False
    assert has_clean_original_upload([{'role':'input','category':'original','status':'quarantined'}]) is False
    assert has_clean_original_upload([{'role':'input','category':'other','status':'clean'}]) is False
    assert has_clean_original_upload([{'role':'input','status':'clean','is_deleted':True}]) is False
    assert has_clean_original_upload([{'role':'input','status':'clean'}]) is True
    assert is_return_file_asset({'role':'output','status':'clean'}) is True
    assert is_return_file_asset({'role':'output','category':'working_version'}) is False


def test_customer_file_order_response_hides_internal_working_files_but_keeps_deliveries():
    assert can_access_internal_file_assets({'permissions':['tuning.files.work']}) is True
    assert can_access_internal_file_assets({'permissions':['tuning.quality.review']}) is True
    assert can_access_internal_file_assets({'permissions':['file.read']}) is False
    order={'items':[{'id':'item-1','state':'fulfilled','delivery_asset_id':'return-1'},
        {'id':'item-2','state':'working'}]}
    assets=[{'id':'original-1','role':'input','category':'original'},
        {'id':'diagnostic-1','role':'input','category':'diagnostic_report'},
        {'id':'working-1','role':'output','category':'working_version'},
        {'id':'return-1','role':'output','category':'return_file'},
        {'id':'other-return','role':'output','category':'return_file'}]
    customer_assets=visible_file_assets(assets,order,{'permissions':['file.read'],'roles':['customer']})
    assert [asset['id'] for asset in customer_assets]==['original-1','diagnostic-1','return-1']
    technician_assets=visible_file_assets(assets,order,{'permissions':['file.read','tuning.files.work'],'roles':['technician']})
    assert technician_assets==assets


def test_upload_content_type_is_server_derived_and_text_files_are_validated():
    assert validated_content_type('.pdf',b'%PDF-1.7')=='application/pdf'
    assert validated_content_type('.png',b'\x89PNG\r\n\x1a\n')=='image/png'
    assert validated_content_type('.csv',b'part,version\nA,1\n')=='text/csv'
    assert validated_content_type('.bin',b'\x00\x01')=='application/octet-stream'
    with pytest.raises(HTTPException):validated_content_type('.txt',b'\xff')
    with pytest.raises(HTTPException):validated_content_type('.log',b'bad\x00data')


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


def test_technician_queue_query_only_includes_skill_qualified_unassigned_orders():
    assert technician_tuning_order_query('tech-1') == {'assigned_user_id':'tech-1'}
    assert technician_tuning_order_query('tech-1',include_unassigned=True) == {'assigned_user_id':'tech-1'}
    query=technician_tuning_order_query('tech-1',include_unassigned=True,technician_skills=['ECU calibration','bench work'])
    assert query['$or'][0] == {'assigned_user_id':'tech-1'}
    assert query['$or'][1]['$and'][0]['status']['$in'] == ('submitted','working','revision_requested','partially_fulfilled')
    assert query['$or'][1]['$and'][1]['$or'] == [{'assigned_user_id':None},{'assigned_user_id':{'$exists':False}}]
    assert query['$or'][1]['$and'][2] == {'technician_skills_configured':True}
    assert query['$or'][1]['$and'][3] == {'$expr':{'$cond':[{'$isArray':'$technician_skills'},
        {'$and':[{'$gt':[{'$size':'$technician_skills'},0]},
            {'$setIsSubset':['$technician_skills',['bench work','ecu calibration']]}]},False]}}


def test_service_technician_skills_are_normalized_and_bounded():
    base={'name':{'en':'Diagnostics','el':'Διαγνωστικά'},'description':{'en':'','el':''},
          'token_price':0,'category':'Diagnostics'}
    assert Service(**base).technician_skills==[]
    assert Service(**base,technician_skills=[' ECU calibration ','bench work','ECU CALIBRATION']).technician_skills==[
        'bench work','ecu calibration']
    with pytest.raises(ValidationError):Service(**base,technician_skills=['invalid; tag'])
    with pytest.raises(ValidationError):Service(**base,technician_skills=[f'skill {index}' for index in range(31)])


def test_only_configured_matching_technicians_can_self_claim():
    order={'technician_skills':['ecu calibration','bench work'],'technician_skills_configured':True}
    assert order_skill_configuration_error(order,{'technician_skills':['ECU Calibration','bench work']}) is None
    assert order_skill_configuration_error(order,{'technician_skills':['ecu calibration']})=='TECHNICIAN_SKILL_MISMATCH'
    assert order_skill_configuration_error({'technician_skills_configured':False},{'technician_skills':['ecu calibration']})=='TECHNICIAN_SKILLS_UNCONFIGURED'


def test_customer_file_order_hides_internal_technician_skill_metadata():
    row={'id':'order-1','items':[{'id':'item-1','technician_skills':['ecu calibration']}],
         'technician_skills':['ecu calibration'],'technician_skills_configured':True}
    visible=visible_file_order(row,{'roles':['customer'],'permissions':['file.read']})
    assert 'technician_skills' not in visible
    assert 'technician_skills_configured' not in visible
    assert 'technician_skills' not in visible['items'][0]


def test_file_order_cursor_is_bound_to_user_scope_and_page_size():
    user_id = 'file-user-1'
    row = {'id': 'file-order-1', 'created_at': '2026-10-21T09:30:00+00:00'}
    context = _file_order_cursor_context(['customer-2', 'customer-1'], None, 50, user_id)
    token = _encode_file_order_cursor(row, context, user_id)
    assert _decode_file_order_cursor(token, context, user_id)['id'] == row['id']

    with pytest.raises(HTTPException) as user_error:
        _decode_file_order_cursor(token, context, 'file-user-2')
    assert user_error.value.status_code == 400

    changed_scope = _file_order_cursor_context(['customer-1'], None, 50, user_id)
    with pytest.raises(HTTPException) as scope_error:
        _decode_file_order_cursor(token, changed_scope, user_id)
    assert scope_error.value.status_code == 400

    changed_page_size = _file_order_cursor_context(['customer-1', 'customer-2'], None, 100, user_id)
    with pytest.raises(HTTPException) as page_size_error:
        _decode_file_order_cursor(token, changed_page_size, user_id)
    assert page_size_error.value.status_code == 400


def test_file_order_keyset_filter_uses_created_at_then_id():
    assert _after_file_order_cursor('2026-10-21T09:30:00+00:00', 'file-order-1') == {
        '$or': [
            {'created_at': {'$lt': '2026-10-21T09:30:00+00:00'}},
            {'created_at': '2026-10-21T09:30:00+00:00', 'id': {'$lt': 'file-order-1'}},
        ]
    }


def test_tuning_queue_cursor_is_bound_to_user_scope_and_claim_access():
    user_id = 'technician-1'
    row = {'id': 'file-order-2', 'updated_at': '2026-10-21T10:30:00+00:00'}
    context = _tuning_queue_cursor_context(user_id, ['customer-2', 'customer-1'], False, False, False, 50)
    token = _encode_tuning_queue_cursor(row, context, user_id)
    assert _decode_tuning_queue_cursor(token, context, user_id)['id'] == row['id']

    changed_access = _tuning_queue_cursor_context(user_id, ['customer-2', 'customer-1'], True, True, False, 50)
    with pytest.raises(HTTPException) as access_error:
        _decode_tuning_queue_cursor(token, changed_access, user_id)
    assert access_error.value.status_code == 400

    changed_skills = _tuning_queue_cursor_context(user_id, [], True, True, False, 50, ['ecu calibration'])
    skills_token = _encode_tuning_queue_cursor(row, changed_skills, user_id)
    changed_profile = _tuning_queue_cursor_context(user_id, [], True, True, False, 50, ['bench work'])
    with pytest.raises(HTTPException) as skills_error:
        _decode_tuning_queue_cursor(skills_token, changed_profile, user_id)
    assert skills_error.value.status_code == 400

    with pytest.raises(HTTPException) as user_error:
        _decode_tuning_queue_cursor(token, context, 'technician-2')
    assert user_error.value.status_code == 400


def test_tuning_queue_keyset_filter_uses_updated_at_then_id():
    assert _after_tuning_queue_cursor('2026-10-21T10:30:00+00:00', 'file-order-2') == {
        '$or': [
            {'updated_at': {'$lt': '2026-10-21T10:30:00+00:00'}},
            {'updated_at': '2026-10-21T10:30:00+00:00', 'id': {'$lt': 'file-order-2'}},
        ]
    }


def test_file_order_history_cursor_is_bound_to_order_user_scope_and_page_size():
    user_id='audit-user-1'
    row={'id':'audit-event-1','created_at':'2026-10-21T10:30:00+00:00'}
    context=_file_history_cursor_context('order-1',user_id,50)
    token=_encode_file_history_cursor(row,context,user_id)
    assert _decode_file_history_cursor(token,context,user_id)['id']==row['id']

    changed_order=_file_history_cursor_context('order-2',user_id,50)
    with pytest.raises(HTTPException) as order_error:
        _decode_file_history_cursor(token,changed_order,user_id)
    assert order_error.value.status_code==400

    with pytest.raises(HTTPException) as user_error:
        _decode_file_history_cursor(token,context,'audit-user-2')
    assert user_error.value.status_code==400

    changed_page_size=_file_history_cursor_context('order-1',user_id,100)
    with pytest.raises(HTTPException) as page_size_error:
        _decode_file_history_cursor(token,changed_page_size,user_id)
    assert page_size_error.value.status_code==400


def test_file_order_history_keyset_filter_uses_created_at_then_id():
    assert _after_file_history_cursor('2026-10-21T10:30:00+00:00','audit-event-1')=={
        '$or':[{'created_at':{'$lt':'2026-10-21T10:30:00+00:00'}},
            {'created_at':'2026-10-21T10:30:00+00:00','id':{'$lt':'audit-event-1'}}]
    }


def test_file_order_audit_history_is_staff_only():
    with pytest.raises(HTTPException) as access_error:
        asyncio.run(file_history_page('order-1',50,None,{'id':'customer-1','roles':['customer']}))
    assert access_error.value.status_code==403


def test_tuning_orders_page_enforces_scoped_keyset_query_and_returns_cursor(monkeypatch):
    rows = [
        {'id': 'order-3', 'customer_id': 'customer-1', 'customer_name': 'Customer', 'status': 'submitted', 'updated_at': '2026-10-21T12:00:00+00:00', 'items': []},
        {'id': 'order-2', 'customer_id': 'customer-1', 'customer_name': 'Customer', 'status': 'working', 'updated_at': '2026-10-21T11:00:00+00:00', 'items': []},
        {'id': 'order-1', 'customer_id': 'customer-1', 'customer_name': 'Customer', 'status': 'working', 'updated_at': '2026-10-21T10:00:00+00:00', 'items': []},
    ]

    class Cursor:
        def sort(self, fields):
            self.sort_fields = fields
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        async def to_list(self, limit):
            return rows[:limit]

    class FileOrders:
        def __init__(self):
            self.queries = []
            self.cursor = None

        def find(self, query, projection):
            self.queries.append(query)
            self.cursor = Cursor()
            return self.cursor

    class Customers:
        async def distinct(self, field, scope):
            assert field == 'id'
            assert scope == {'owner_org_id': 'rteq'}
            return ['customer-1']

    file_orders = FileOrders()
    async def customer_scope(user, permission):
        assert permission == 'tuning.orders.read'
        return {'owner_org_id': 'rteq'}

    async def require(user, permission):
        assert permission == 'tuning.orders.read'

    monkeypatch.setattr(file_workflow, 'staff', lambda user: True)
    monkeypatch.setattr(file_workflow, 'require', require)
    monkeypatch.setattr(file_workflow, 'customer_scope', customer_scope)
    monkeypatch.setattr(file_workflow, 'db', SimpleNamespace(customers=Customers(), file_orders=file_orders))
    user = {'id': 'manager-1', 'roles': ['tuning_manager'], 'name': 'Manager'}

    page = asyncio.run(file_workflow.tuning_orders_page(limit=2, cursor=None, user=user))

    assert [row['id'] for row in page['items']] == ['order-3', 'order-2']
    assert page['next_cursor']
    assert file_orders.queries[0] == {'customer_id': {'$in': ['customer-1']}}
    assert file_orders.cursor.sort_fields == [('updated_at', -1), ('id', -1)]
    assert file_orders.cursor.limit_value == 3
    decoded = _decode_tuning_queue_cursor(page['next_cursor'], _tuning_queue_cursor_context('manager-1', ['customer-1'], False, False, False, 2), 'manager-1')
    assert decoded['id'] == 'order-2'


def test_customer_vehicle_supports_multiple_reported_control_units():
    vehicle = Vehicle(
        make='Audi', model='A4', ecu_identifier='legacy-ecu', tcu_identifier='legacy-tcu',
        technical_control_units=[
            {'unit_type': 'ecu', 'manufacturer': 'Bosch', 'model': 'MD1',
             'hardware_ids': [' H001 ', 'H002', 'h001'], 'software_ids': ['SW-1'],
             'calibration_ids': ['CAL-1']},
            {'unit_type': 'tcu', 'manufacturer': 'ZF', 'model': '8HP',
             'hardware_ids': ['TCU-HW-1'], 'software_ids': ['TCU-SW-1']},
        ],
    )
    assert vehicle.ecu_identifier == 'legacy-ecu'
    assert vehicle.tcu_identifier == 'legacy-tcu'
    assert len(vehicle.technical_control_units) == 2
    assert vehicle.technical_control_units[0].hardware_ids == ['H001', 'H002']
    assert vehicle.technical_control_units[1].unit_type == 'tcu'
    with pytest.raises(ValidationError):
        Vehicle(make='Audi', model='A4', technical_control_units=[
            {'unit_type': 'other', 'hardware_ids': ['x' * 161]},
        ])


def test_file_order_vehicle_snapshot_keeps_customer_units_separate_from_catalog_and_excludes_registration_ids():
    snapshot = customer_vehicle_technical_snapshot({
        'make': 'Audi', 'model': 'A4', 'year': 2022, 'vin': 'WVWZZZ12345678901',
        'license_plate': 'ABC-123', 'technical_control_units': [{
            'unit_type': 'ecu', 'manufacturer': 'Bosch', 'model': 'MD1',
            'hardware_ids': ['HW-1'], 'software_ids': ['SW-1'],
            'calibration_ids': ['CAL-1'], 'unexpected': 'discard me',
        }],
    })
    assert snapshot['technical_control_units'] == [{
        'unit_type': 'ecu', 'manufacturer': 'Bosch', 'model': 'MD1',
        'hardware_ids': ['HW-1'], 'software_ids': ['SW-1'],
        'calibration_ids': ['CAL-1'],
    }]
    assert 'vin' not in snapshot
    assert 'license_plate' not in snapshot
    assert customer_vehicle_technical_snapshot(None) is None


def test_file_order_preserves_structured_customer_report_without_confusing_it_with_catalog_fitment():
    order = FileOrder(service_ids=['service-1'], vehicle='Audi A4', technical_intake={
        'vehicle': {
            'vehicle_type': 'car', 'make': 'Audi', 'model': 'A4', 'generation': 'B9',
            'model_year': 2020, 'production_year': 2019, 'market': 'EU', 'body_style': 'sedan',
            'drivetrain': 'AWD', 'fuel_type': 'diesel', 'displacement_cc': 2967,
            'engine_code': 'EA897', 'cylinders': 6, 'power_kw': 210, 'transmission': 'automatic',
            'registration_country': 'CY', 'mileage_km': 85000, 'modifications': 'Upgraded intercooler',
            'technical_notes': 'Customer reports bench read.',
        },
        'control_units': [{
            'unit_type': 'ecu', 'manufacturer': 'Bosch', 'model': 'MD1',
            'hardware_ids': [' HW-1 ', 'hw-1'], 'software_ids': ['SW-1'], 'calibration_ids': ['CAL-1'],
        }, {'unit_type': 'tcu', 'manufacturer': 'ZF', 'model': '8HP'}],
    })
    report = order.technical_intake.model_dump(exclude_none=True)
    assert report['vehicle']['engine_code'] == 'EA897'
    assert report['vehicle']['power_kw'] == 210
    assert report['control_units'][0]['unit_type'] == 'ecu'
    assert report['control_units'][0]['hardware_ids'] == ['HW-1']
    assert report['control_units'][1]['unit_type'] == 'tcu'
    with pytest.raises(ValidationError):
        FileOrder(service_ids=['service-1'], vehicle='Audi A4', technical_intake={
            'vehicle': {'vin': 'WVWZZZ12345678901'},
        })
    with pytest.raises(ValidationError):
        FileOrder(service_ids=['service-1'], vehicle='Audi A4', technical_intake={
            'vehicle': {'vehicle_type': 'spaceship'},
        })
def test_file_retention_audit_fields_are_hidden_from_file_order_asset_views():
    asset={'id':'original-1','role':'input','category':'original','retention_policy':'retain_until_manual_review',
        'retention_review_status':'reviewed_retained','retention_review_decision':'retain',
        'retention_reviewed_by':'admin-secret','retention_review_reason':'private review notes'}
    visible=visible_file_assets([asset],{'items':[]},{'permissions':['file.read'],'roles':['customer']})
    assert visible==[{'id':'original-1','role':'input','category':'original'}]

def test_directory_names_are_unique_typed_and_never_technical_approvals():
    from vehicle_directory import directory_rows, STARTER_MAKES
    groups = {slug: types.split(',') for slug, _, types in STARTER_MAKES}
    rows = list(directory_rows())
    assert len(groups) == len(STARTER_MAKES) >= 96
    assert len(rows) >= 520
    assert len({(make,slug) for make, _, _, slug in rows}) == len(rows)
    assert sum(kind == 'truck' for _, kind, _, _ in rows) >= 95
    for make, kind, name, slug in rows:
        assert kind in groups[make]
        tuning_catalog.Model(make_id=make,name=name,slug=slug,vehicle_types=[kind])
    assert ('daf','truck','XG+','xg-plus') in rows
    assert ('mercedes-benz','truck','Actros','actros') in rows
    assert ('mercedes-benz','van','Sprinter','sprinter') in rows
    assert ('mercedes-benz','car','Actros','actros') not in rows


def test_model_classification_and_bounded_fitment_requests():
    assert tuning_catalog.model_categories({'vehicle_types':['truck']},{})==['truck']
    for make, model in [(['car','truck'],{}),(['car'],{'vehicle_types':['truck']})]:
        with pytest.raises(ValueError):
            tuning_catalog.model_categories({'vehicle_types':make},model)
    with pytest.raises(ValidationError):
        tuning_catalog.FitmentBatch(variant_id='v',service_ids=['s','s'])
    with pytest.raises(ValidationError):
        tuning_catalog.FitmentBatch(variant_id='v',service_ids=['s'],control_unit_ids=[str(i) for i in range(21)])

def test_csv_import_stages_variants_and_handles_multicategory_makes():
    upload=tuning_catalog.VehicleImportPreviewRequest.model_validate({'csv':(
        '\ufeffmake,model,vehicle_type,variant,model_year_start,source_reference,verified_on\r\n'
        'Example,T-1,truck,"Heavy, 2",2021,test,2026-01-01\r\n'
        'Example,B-2,bus,City,,,\r\n')})
    truck,bus=map(normalize_vehicle_import_row,upload.rows)
    assert truck['make']['vehicle_types']==['truck','bus']
    assert truck['model']['vehicle_types']==['truck'] and bus['model']['slug']=='b-2'
    assert truck['variant']['name']=='Heavy, 2' and truck['variant']['model_year_start']==2021
    assert bus['variant']['model_year_start'] is None
    assert truck['variant']['verification_state']=='needs_review'


@pytest.mark.parametrize('csv_text', [
    'make,model,vehicle_type,variant,verification_state\nX,Y,truck,A,confirmed',
    'make,model,vehicle_type,variant,variant\nX,Y,truck,A,B',
    'make,model,variant\nX,Y,A',
    'make,model,vehicle_type,variant\nX,Y,truck',
    'make,model,vehicle_type,variant\nX,Y,truck,"A',
    'make,model,vehicle_type,variant\n'+'X,Y,truck,A\n'*501])
def test_csv_rejects_bad_headers_quoting_and_excess_rows(csv_text):
    with pytest.raises(ValidationError):
        tuning_catalog.VehicleImportPreviewRequest.model_validate({'csv':csv_text})


def test_reported_vehicle_cannot_cross_make_model_or_type():
    make={'name':'Example Motors','aliases':['EM'],'vehicle_types':['bus','truck']}
    model={'name':'T-1','vehicle_types':['truck']}
    report={'make':'EM','model':'T-1','vehicle_type':'truck'}
    matches=tuning_catalog.report_matches_hierarchy
    assert matches(report,make,model) and matches({},make,model)
    for conflict in ({'make':'Other'},{'model':'B-1'},{'vehicle_type':'bus'}):
        assert not matches({**report,**conflict},make,model)
    assert not matches(report,make,{'name':'T-1'})

def test_optional_storage_diagnostics_and_denied_startup_are_isolated(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from pymongo.errors import OperationFailure
    import feature_storage as storage

    def privileges(name, actions):
        return {'authenticatedUserPrivileges':[{'resource':{'db':'test','collection':name},'actions':list(actions)}]}

    assert storage.missing_access(privileges('workshop_jobs',storage.ACTIONS),'test','editor_recovery')
    assert storage.missing_access(privileges('editor_recovery',storage.ACTIONS),'test','editor_recovery')
    assert not storage.missing_access(privileges('editor_recovery',storage.ACTIONS|{'remove'}),'test','editor_recovery')
    assert not storage.valid_indexes('editor_recovery', {'index':{'key':[('expires_at',1)],'expireAfterSeconds':3600}})
    assert not storage.valid_indexes('editor_recovery', {'index':{'key':[('expires_at',1)],'expireAfterSeconds':0,'sparse':True}})
    monkeypatch.setattr(storage,'_unavailable',set())
    db=MagicMock()
    denied=AsyncMock()
    denied.create_index.side_effect=OperationFailure('not authorized',code=13)
    permitted=AsyncMock()
    db.__getitem__.side_effect={'workshop_jobs':denied,'editor_recovery':permitted,'shop_saved_carts':AsyncMock()}.__getitem__
    asyncio.run(storage.prepare_optional_storage(db,True))
    assert storage._unavailable=={'workshop_jobs'}
    permitted.create_index.assert_awaited_once()
    with pytest.raises(HTTPException) as unavailable:
        storage.ensure_available('workshop_jobs')
    assert unavailable.value.status_code==503
    with pytest.raises(OperationFailure):
        asyncio.run(storage.prepare_optional_storage(db,False))
    denied.create_index.side_effect=OperationFailure('index conflict',code=85)
    with pytest.raises(OperationFailure):
        asyncio.run(storage.prepare_optional_storage(db,True))

def test_guided_languages_and_ticket_topics_are_advisory():
    from customer_assistance import guide, classify
    from assistant_policy import rank_public
    config={'hours':'09–17','location':'Limassol'}
    for question in ('[de] Öffnungszeiten','[fr] Horaires','[es] Horario','[it] Orari','[bg] Работно време'):
        text,escalate,links,sources=guide(question,config)
        assert not escalate and '09–17' in text and not links and not sources
    assert guide('[de] Adresse',config)[1] is False
    assert guide('[es] Dirección',{})[1] is True
    assert guide('[bg] Подновяване на лиценз',config)[1] is False
    assert guide('[fr] ECU diagnostic',config)[1] is True
    assert guide('[it] operatore',config)[1] is True
    assert guide('ordinary message',config) is None
    assert classify('Ανανέωση άδειας','')['topic']=='licence'
    assert classify('Invoice','Payment')['topic']=='billing'
    assert classify('ECU error','')['specialist'] is True
    source={'kind':'knowledge','content_hash':'hash','article_id':'a','language':'en','resolution_origin':True,
            'text':'Open your order list to check delivery progress.'}
    assert not rank_public([source],{},'en')
    assert rank_public([source],{'use_approved_resolutions':True},'en')==[source]
    assert not rank_public([source],{'use_approved_resolutions':True},'el')
