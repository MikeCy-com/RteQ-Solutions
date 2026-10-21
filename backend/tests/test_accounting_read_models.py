"""Focused scope and pagination contract checks for Finance read models."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_accounting_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from accounting import ExpenseDraft, RECORDS, _cursor_context, _decode_cursor, _encode_cursor, _date


def test_finance_read_models_use_explicit_record_allowlists():
    assert set(RECORDS) == {'invoices', 'payments', 'allocations', 'credit_notes', 'expenses', 'funding_requests', 'refund_requests'}
    for collection, fields in RECORDS.values():
        assert 'id' in fields and 'customer_id' in fields
        assert not {'_id', 'request_key', 'request_hash', 'storage_path', 'provider_secret', 'client_secret'} & set(fields)


def test_accounting_cursor_is_bound_to_user_and_filters():
    user_id = 'finance-user-1'
    row = {'id': 'invoice-1', 'created_at': '2026-10-21T09:30:00+00:00'}
    context = _cursor_context('invoices', 'issued', 'ACME', '2026-10-01', '2026-10-31', 100, user_id)
    token = _encode_cursor(row, context, user_id)
    assert _decode_cursor(token, context, user_id)['id'] == row['id']
    with pytest.raises(HTTPException) as user_error:
        _decode_cursor(token, context, 'finance-user-2')
    assert user_error.value.status_code == 400
    other_context = _cursor_context('invoices', 'paid', 'ACME', '2026-10-01', '2026-10-31', 100, user_id)
    with pytest.raises(HTTPException) as filter_error:
        _decode_cursor(token, other_context, user_id)
    assert filter_error.value.status_code == 400


@pytest.mark.parametrize('value', ['2026-02-30', '21-10-2026', '2026/10/21'])
def test_accounting_date_filter_rejects_ambiguous_or_invalid_dates(value):
    with pytest.raises(HTTPException) as error:
        _date(value, 'start')
    assert error.value.status_code == 422


def test_accounting_date_filter_accepts_iso_date():
    assert _date('2026-10-21', 'start') == '2026-10-21'


def test_expense_draft_is_minor_unit_and_requires_a_real_date():
    row = ExpenseDraft(vendor_name='Supplier', category='Parts', description='Replacement sensor', amount_minor=1250, expense_date='2026-10-21')
    assert row.amount_minor == 1250 and row.currency == 'EUR'
    with pytest.raises(ValidationError):
        ExpenseDraft(vendor_name='Supplier', category='Parts', description='Replacement sensor', amount_minor=0, expense_date='2026-10-21')
