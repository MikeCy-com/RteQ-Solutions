"""Focused schema and lifecycle checks for the first Sales pipeline increment."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_sales_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from fastapi import HTTPException

from sales import OpportunityCreate, OpportunityUpdate, opportunity_status, project, validate_stage_transition


def test_opportunity_create_defaults_and_values():
    row = OpportunityCreate(title='Workshop scanner', company_name='Example Garage', estimated_value_minor=125000)
    assert row.source == 'manual'
    assert row.currency == 'EUR'
    assert row.contact_name == ''
    assert row.estimated_value_minor == 125000


@pytest.mark.parametrize('payload', [
    {'title': 'x', 'company_name': 'Example', 'contact_name': 'Alex'},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'estimated_value_minor': -1},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'probability': 101},
    {'title': 'Opportunity', 'company_name': 'Example', 'contact_name': 'Alex', 'source': 'unknown'},
])
def test_opportunity_create_rejects_invalid_data(payload):
    with pytest.raises(ValidationError):
        OpportunityCreate(**payload)


def test_update_requires_optimistic_revision():
    with pytest.raises(ValidationError):
        OpportunityUpdate(stage='qualified')
    assert OpportunityUpdate(revision=2, stage='qualified').revision == 2


@pytest.mark.parametrize(('stage', 'status'), [('new', 'open'), ('negotiation', 'open'), ('won', 'won'), ('lost', 'lost')])
def test_stage_status_lifecycle(stage, status):
    assert opportunity_status(stage) == status


def test_closed_outcome_cannot_be_switched_without_reopening():
    with pytest.raises(HTTPException) as error:
        validate_stage_transition('lost', 'won', manager=True)
    assert error.value.status_code == 409


def test_only_manager_can_reopen_closed_opportunity():
    with pytest.raises(HTTPException) as error:
        validate_stage_transition('won', 'qualified', manager=False)
    assert error.value.status_code == 409
    validate_stage_transition('won', 'qualified', manager=True)


def test_projection_never_returns_mongo_internal_id():
    assert project({'id': 'opp-1', '_id': 'private', 'title': 'Opportunity'}) == {'id': 'opp-1', 'title': 'Opportunity'}
