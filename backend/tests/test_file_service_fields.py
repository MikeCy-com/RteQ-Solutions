"""Schema and answer validation for configurable File Service intake fields."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_file_fields_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from finance_files import (
    snapshot_file_service_order_items, order_status_history_entry, order_status_history_push, validate_fields,
    validate_file_answers, visible_order_status_history, has_clean_original_upload,
)
from customer360_notifications import file_order_status_notice_document


def fields():
    return [
        {'key': 'vehicle_type', 'label': {'en': 'Vehicle type', 'el': 'Τύπος οχήματος'},
         'type': 'select', 'options': ['car', 'van'], 'required': True},
        {'key': 'engine_code', 'label': {'en': 'Engine code', 'el': 'Κωδικός κινητήρα'},
         'type': 'text', 'required': True, 'max_length': 20,
         'show_if': {'field_key': 'vehicle_type', 'equals': 'car'}},
        {'key': 'power_kw', 'label': {'en': 'Power (kW)', 'el': 'Ισχύς (kW)'},
         'type': 'number', 'required': True, 'min': 1, 'max': 1500},
        {'key': 'contact_email', 'label': {'en': 'Contact email', 'el': 'Email επικοινωνίας'},
         'type': 'email', 'required': False},
        {'key': 'consent', 'label': {'en': 'I confirm', 'el': 'Επιβεβαιώνω'},
         'type': 'checkbox', 'required': True},
        {'key': 'delivery_date', 'label': {'en': 'Preferred date', 'el': 'Προτιμώμενη ημερομηνία'},
         'type': 'date', 'required': False},
        {'key': 'details', 'label': {'en': 'Additional details', 'el': 'Πρόσθετες λεπτομέρειες'},
         'type': 'textarea', 'required': False, 'max_length': 3000},
    ]


def test_field_schema_accepts_localized_typed_and_conditional_fields():
    assert validate_fields(fields()) is None


@pytest.mark.parametrize('edit', [
    lambda rows: rows[0].update(key=17),
    lambda rows: rows[0].update(options=['car', 'car']),
    lambda rows: rows[1].update(show_if={'field_key': 'missing', 'equals': 'x'}),
    lambda rows: rows[2].update(min=2000, max=1000),
    lambda rows: rows[3].update(max_length=5001),
    lambda rows: rows[4].update(required='yes'),
    lambda rows: rows[5].update(type='unknown'),
    lambda rows: rows[6].update(label={'en': 'Details'}),
])
def test_field_schema_rejects_invalid_rules(edit):
    schema = fields()
    edit(schema)
    with pytest.raises(HTTPException) as error:
        validate_fields(schema)
    assert error.value.status_code == 422


def test_answers_are_type_checked_normalized_and_scoped_to_selected_services():
    service = {'id': 'svc-1', 'fields': fields()}
    result = validate_file_answers([service], {
        'svc-1:vehicle_type': 'car', 'svc-1:engine_code': ' EA888 ',
        'svc-1:power_kw': '245', 'svc-1:contact_email': 'driver@example.com',
        'svc-1:consent': True, 'svc-1:delivery_date': '2026-11-05',
        'svc-1:details': 'Please inspect the ECU.',
    })
    assert result == {
        'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888',
        'svc-1:power_kw': 245, 'svc-1:contact_email': 'driver@example.com',
        'svc-1:consent': True, 'svc-1:delivery_date': '2026-11-05',
        'svc-1:details': 'Please inspect the ECU.',
    }


def test_hidden_conditional_fields_are_optional_and_not_saved():
    service = {'id': 'svc-1', 'fields': fields()}
    result = validate_file_answers([service], {
        'svc-1:vehicle_type': 'van', 'svc-1:power_kw': 100, 'svc-1:consent': True,
    })
    assert result == {'svc-1:vehicle_type': 'van', 'svc-1:power_kw': 100, 'svc-1:consent': True}
    with pytest.raises(HTTPException) as error:
        validate_file_answers([service], {
            'svc-1:vehicle_type': 'van', 'svc-1:engine_code': 'stale',
            'svc-1:power_kw': 100, 'svc-1:consent': True,
        })
    assert error.value.status_code == 422


def test_numeric_conditions_compare_normalized_answers():
    service = {'id': 'svc-1', 'fields': [
        {'key': 'power_kw', 'type': 'number', 'min': 1, 'max': 1500},
        {'key': 'high_power_note', 'type': 'text', 'required': True,
         'show_if': {'field_key': 'power_kw', 'equals': 245}},
    ]}
    assert validate_file_answers([service], {
        'svc-1:power_kw': '245', 'svc-1:high_power_note': 'Check transmission limits.',
    }) == {'svc-1:power_kw': 245, 'svc-1:high_power_note': 'Check transmission limits.'}


def test_status_history_keeps_actor_and_reason_for_staff_but_redacts_them_for_customers():
    actor = {'id': 'tech-1', 'name': 'Technician One'}
    event = order_status_history_entry('submitted', 'working', actor, 'Assigned to technician', evidence={'asset_id': 'asset-1'})
    assert event['from_status'] == 'submitted'
    assert event['to_status'] == 'working'
    assert event['actor_user_id'] == 'tech-1'
    assert event['reason'] == 'Assigned to technician'
    assert event['evidence'] == {'asset_id': 'asset-1'}
    assert event['occurred_at']
    assert visible_order_status_history([event], include_internal=True) == [event]
    customer_event = visible_order_status_history([event])[0]
    assert customer_event['from_status'] == 'submitted'
    assert customer_event['to_status'] == 'working'
    assert 'actor_user_id' not in customer_event
    assert 'actor_name' not in customer_event
    assert 'reason' not in customer_event
    assert 'evidence' not in customer_event
    assert order_status_history_push('working', 'working', actor) == {}


def test_file_order_status_notice_is_customer_scoped_and_deduped_by_order_version():
    order = {'id': 'order-1', 'customer_id': 'customer-1', 'order_no': 'FS-2026-001'}
    notice = file_order_status_notice_document(order, 'submitted', 'working', 4, 'Your order is being processed.')
    assert notice['kind'] == 'file_order_status'
    assert notice['customer_id'] == 'customer-1'
    assert notice['order_id'] == 'order-1'
    assert notice['from_status'] == 'submitted'
    assert notice['to_status'] == 'working'
    assert notice['dedupe_key'] == 'file-order:order-1:4'
    assert notice['customer_message'] == 'Your order is being processed.'
    assert notice['channel'] == 'in_app'
    assert notice['read_by'] == []


@pytest.mark.parametrize('answers', [
    {'svc-1:vehicle_type': 'boat', 'svc-1:power_kw': 100, 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:power_kw': 0, 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 2000, 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 'many', 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 100, 'svc-1:contact_email': 'not-email', 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 100, 'svc-1:delivery_date': '05/11/2026', 'svc-1:consent': True},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 100, 'svc-1:consent': False},
    {'svc-1:vehicle_type': 'car', 'svc-1:engine_code': 'EA888', 'svc-1:power_kw': 100, 'svc-1:consent': True, 'svc-1:unselected': 'value'},
])
def test_answers_reject_invalid_types_ranges_formats_and_unknown_fields(answers):
    with pytest.raises(HTTPException) as error:
        validate_file_answers([{'id': 'svc-1', 'fields': fields()}], answers)
    assert error.value.status_code == 422


def test_newer_original_must_be_scanned_even_when_previous_original_is_clean():
    assets=[{'id':'v1','role':'input','category':'original','version_no':1,'status':'clean'},
            {'id':'v2','role':'input','category':'original','version_no':2,'status':'quarantined'}]
    assert has_clean_original_upload(assets) is False
    assets[1]['status']='rejected'
    assert has_clean_original_upload(assets) is False
    assets[1]['status']='clean'
    assert has_clean_original_upload(assets) is True
    assets[1]['is_deleted']=True
    assert has_clean_original_upload(assets) is True
    assets[0]['is_deleted']=True
    assert has_clean_original_upload(assets) is False



def test_seeded_file_service_catalogue_has_expected_counts_safe_activation_and_valid_prices():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[1].joinpath('initialize.py').read_text()
    tree = ast.parse(source)
    assignments = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id == 'file_service_catalogue':
                    assignments[target.id] = ast.literal_eval(node.value)

    assert set(assignments) == {'file_service_catalogue'}
    catalogue = assignments['file_service_catalogue']
    assert len(catalogue) == 75
    ids = [row['id'] for row in catalogue]
    assert len(ids) == len(set(ids))
    orders = [row['catalogue_source_order'] for row in catalogue]
    assert sorted(orders) == list(range(1, 76))
    assert all(row.get('catalogue_source') == 'manager_service_list' for row in catalogue)
    assert all(isinstance(row.get('token_price'), int) and row['token_price'] >= 0 for row in catalogue)
    assert all(row.get('status') == 'inactive' for row in catalogue)
    assert all(row.get('approval_state') == 'pending_approval' for row in catalogue)
    assert all(row.get('approved_by') is None and row.get('approved_at') is None for row in catalogue)
    # Prices belong to each File Service record; no separate price-list model is seeded.
    assert all('token_price' in row for row in catalogue)
    assert all(row.get('legal_review_required') is True for row in catalogue if row.get('category') == 'emissions')



def test_catalogue_population_is_single_migration_and_never_overwrites_existing_services():
    from pathlib import Path

    source = Path(__file__).resolve().parents[1].joinpath('initialize.py').read_text()
    assert source.count("file-service-catalogue-population-20261213") == 2
    assert "price_list_services" not in source
    assert "file-service-price-list-image-20261213" not in source
    migration_start = source.index("if not await db.schema_versions.find_one({'id':'file-service-catalogue-population-20261213'}):")
    migration_end = source.index("from knowledge_migration import unify_knowledge", migration_start)
    migration = source[migration_start:migration_end]
    assert "for service in file_service_catalogue:" in migration
    assert "db.file_services.update_one({'id':service['id']}" in migration
    assert "'$setOnInsert':document(**service,created_by='catalogue_seed')" in migration
    assert "'$set':document(**service" not in migration



def test_file_service_prices_are_snapshotted_per_order_and_totalled_in_credits():
    services = [
        {'id':'svc-stage-1','name':{'en':'Stage 1'},'token_price':120,'record_version':3,
         'turnaround_target_hours':24,'technician_skills':['ECU calibration'],'fields':[],
         'requires_file':True},
        {'id':'svc-diagnostics','name':{'en':'Diagnostics'},'token_price':35,'record_version':2,
         'turnaround_target_hours':None,'technician_skills':[],'fields':[],
         'requires_file':False},
    ]
    fitments = {
        'svc-stage-1': {'state':'needs_review','final_price_available':False},
        'svc-diagnostics': {'state':'confirmed','final_price_available':False},
    }
    items, total = snapshot_file_service_order_items(services, fitments)

    assert total == 155
    assert [(item['service_id'], item['token_price'], item['schema_version']) for item in items] == [
        ('svc-stage-1', 120, 3), ('svc-diagnostics', 35, 2),
    ]
    assert items[0]['turnaround_target_hours'] == 24
    assert items[0]['technician_skills'] == ['ecu calibration']
    assert items[1]['turnaround_target_hours'] is None
    assert items[0]['fitment'] == fitments['svc-stage-1']

    # A later catalogue price edit must not mutate the already-created order snapshot.
    services[0]['token_price'] = 250
    services[0]['record_version'] = 4
    assert items[0]['token_price'] == 120
    assert items[0]['schema_version'] == 3
    assert total == 155
