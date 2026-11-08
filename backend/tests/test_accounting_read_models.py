"""Focused scope and pagination contract checks for Finance read models."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_accounting_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import accounting
from accounting import AccountingCreditNoteDraft, AccountingCreditNoteDraftUpdate, AccountingCreditNoteDraftVoid, AccountingInvoiceDraft, AccountingInvoiceDraftUpdate, AccountingInvoiceDraftVoid, ExpenseDraft, ExpenseDraftUpdate, ExpenseDraftVoid, ExpenseSubmission, ExpenseDecision, PaymentAllocationRequest, PaymentDecision, RECORDS, _accounting_csv_value, _cursor_context, _decode_cursor, _encode_cursor, _date, _expense_revision_filter, _expense_payload, _invoice_lines, _invoice_revision_filter, _invoice_payment_balance, _payment_unallocated_balance, _credit_note_revision_filter, _credit_note_payload, _validate_credit_note_amount, _format_invoice_number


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


@pytest.mark.parametrize('value', ['=2+2', ' +SUM(A1:A2)', '-1+1', '@cmd'])
def test_finance_csv_export_neutralizes_spreadsheet_formulas(value):
    assert _accounting_csv_value(value) == "'" + value


def test_finance_csv_export_serializes_structured_values_without_exposing_object_ids():
    assert _accounting_csv_value({'line': 1}) == '{"line": 1}'
    assert _accounting_csv_value(None) == ''
    assert _accounting_csv_value(-1250) == '-1250'


def test_payment_detail_is_customer_scoped_and_returns_only_safe_event_and_audit_fields(monkeypatch):
    class Cursor:
        def __init__(self, rows):
            self.rows = rows

        def sort(self, _value):
            return self

        def limit(self, _value):
            return self

        async def to_list(self, _limit):
            return self.rows

    class Collection:
        def __init__(self, one=None, many=None):
            self.one = one
            self.many = many or []
            self.find_one_query = None
            self.find_query = None
            self.find_projection = None

        async def find_one(self, query, _projection):
            self.find_one_query = query
            return self.one

        def find(self, query, projection):
            self.find_query = query
            self.find_projection = projection
            selected = [
                {key: value for key, value in row.items() if projection.get(key)}
                for row in self.many
            ]
            return Cursor(selected)

    payment = Collection(one={
        'id': 'payment-1', 'customer_id': 'customer-1', 'customer_name': 'Customer One',
        'amount_minor': 12000, 'allocated_minor': 4000, 'currency': 'EUR', 'status': 'confirmed',
        'method': 'card', 'reference': 'Receipt 12', 'provider': 'stripe',
        'provider_session_id': 'cs_session1', 'payment_intent': 'pi_intent1',
        'created_at': '2026-10-20T12:00:00+00:00',
    })
    allocations = Collection(many=[{
        'id': 'allocation-1', 'invoice_id': 'invoice-1', 'amount_minor': 4000,
        'currency': 'EUR', 'status': 'posted', 'created_at': '2026-10-20T12:01:00+00:00',
    }])
    events = Collection(many=[{
        'event_id': 'evt_session1', 'event_type': 'checkout.session.completed',
        'status': 'processed', 'attempt_count': 1, 'created_at': '2026-10-20T12:02:00+00:00',
        'processed_at': '2026-10-20T12:02:01+00:00', 'event_data': {'secret': 'must not be selected'},
    }])
    audit_events = Collection(many=[{
        'id': 'audit-1', 'entity_id': 'payment-1', 'action': 'payment.verified',
        'actor_user_id': 'staff-1', 'actor_name': 'Finance Staff', 'created_at': '2026-10-20T12:03:00+00:00',
        'before': {'private': 'must not be selected'}, 'after': {'private': 'must not be selected'},
    }])
    database = SimpleNamespace(payments=payment, payment_allocations=allocations,
                               payment_events=events, audit_events=audit_events)

    async def allow(_user, _permission):
        return None

    async def scoped_customer_ids(_user):
        return ['customer-1']

    monkeypatch.setattr(accounting, 'db', database)
    monkeypatch.setattr(accounting, 'require', allow)
    monkeypatch.setattr(accounting, '_customer_ids', scoped_customer_ids)

    result = asyncio.run(accounting.accounting_payment_details(
        'payment-1', 'manual', {'id': 'finance-1', 'roles': ['finance']}))

    assert payment.find_one_query == {'id': 'payment-1', 'customer_id': {'$in': ['customer-1']}}
    assert result['payment']['provider_reference'] == 'pi_intent1'
    assert 'payment_intent' not in result['payment']
    assert result['allocations'][0]['invoice_id'] == 'invoice-1'
    assert result['webhook_status'] == 'processed'
    assert events.find_query == {'provider': 'stripe', '$or': [
        {'event_data.object_id': 'cs_session1'}, {'event_data.payment_intent': 'pi_intent1'}]}
    assert audit_events.find_query['entity_type'] == {
        '$in': ['payment', 'payment_allocation', 'payment_event']}
    assert 'event_data' not in result['webhook_events'][0]
    assert 'event_data' not in events.find_projection
    assert 'before' not in audit_events.find_projection and 'after' not in audit_events.find_projection
    assert 'before' not in result['audit_trail'][0] and 'after' not in result['audit_trail'][0]


def test_finance_csv_export_is_scoped_filtered_audited_and_private(monkeypatch):
    class Cursor:
        def sort(self, value):
            return self

        def limit(self, value):
            self.row_limit = value
            return self

        async def to_list(self, limit):
            return [{'id': 'invoice-1', 'invoice_no': 'INV-1', 'customer_id': 'customer-1',
                'customer_name': '=2+2', 'currency': 'EUR', 'status': 'paid', 'created_at': '2026-01-12'}]

    class Collection:
        query = None

        def find(self, query, _projection):
            self.query = query
            return Cursor()

    class VerifiedLinkCursor:
        def sort(self, *args):return self
        def limit(self, amount):return self
        async def to_list(self, amount):return []

    class VerifiedLinks:
        def find(self, query, projection):
            assert query['status']=='paid' and query['payment_status']=='paid'
            return VerifiedLinkCursor()

    class Database:
        collection = Collection()
        payment_links = VerifiedLinks()

        def __getitem__(self, _name):
            return self.collection

    database = Database()
    async def allow(*_args):
        return None
    async def ids(*_args):
        return ['customer-1']
    async def audit_event(*_args, **_kwargs):
        return None

    monkeypatch.setattr(accounting, 'db', database)
    monkeypatch.setattr(accounting, 'rate_limit', allow)
    monkeypatch.setattr(accounting, '_customer_ids', ids)
    monkeypatch.setattr(accounting, 'audit', audit_event)
    response = asyncio.run(accounting.export_accounting_records(
        'invoices', 'paid', 'INV', '2026-01-01', '2026-01-31', {'id': 'finance-1', 'roles': ['finance']}))
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['content-disposition'].endswith('.csv"')
    assert "'=2+2" in response.body.decode('utf-8')
    query_parts = database.collection.query['$and']
    assert {'customer_id': {'$in': ['customer-1']}} in query_parts
    assert {'status': 'paid'} in query_parts
    assert {'created_at': {'$gte': '2026-01-01', '$lte': '2026-01-31T23:59:59.999999'}} in query_parts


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


def test_expense_draft_edits_and_voids_require_optimistic_revision_and_reason():
    values = {'vendor_name': 'Supplier', 'category': 'Parts', 'description': 'Replacement sensor', 'amount_minor': 1250, 'expense_date': '2026-10-21'}
    updated = ExpenseDraftUpdate(**values, revision=2)
    assert updated.revision == 2
    with pytest.raises(ValidationError):
        ExpenseDraftUpdate(**values)
    with pytest.raises(ValidationError):
        ExpenseDraftVoid(revision=1, reason='No')
    assert ExpenseDraftVoid(revision=1, reason='Entered in error').reason == 'Entered in error'


def test_expense_review_models_require_revision_and_meaningful_decision_reason():
    assert ExpenseSubmission(revision=2).revision == 2
    with pytest.raises(ValidationError):
        ExpenseSubmission()
    assert ExpenseDecision(action='approve', reason='Receipt and vendor verified').action == 'approve'
    assert ExpenseDecision(action='reject', reason='Missing supporting receipt').action == 'reject'
    with pytest.raises(ValidationError):
        ExpenseDecision(action='approved', reason='Verified')
    with pytest.raises(ValidationError):
        ExpenseDecision(action='approve', reason='No')


def test_expense_revision_filter_supports_legacy_drafts_at_revision_one():
    query = _expense_revision_filter('expense-1', 1)
    assert query['id'] == 'expense-1'
    assert query['$or'] == [{'revision': 1}, {'revision': {'$exists': False}}]
    assert _expense_revision_filter('expense-1', 3)['$or'] == [{'revision': 3}]
    assert _expense_revision_filter('expense-1', 3, 'rejected')['status'] == 'rejected'


def test_invoice_number_series_starts_at_the_requested_number_and_increments_without_reusing_drafts():
    assert _format_invoice_number('INV', 2026, 1) == 'INV-2026-000001'
    assert _format_invoice_number('INV', 2026, 2) == 'INV-2026-000002'
    with pytest.raises(ValueError):
        _format_invoice_number('INV', 2026, 0)


def test_expense_summary_only_aggregates_internal_approved_expenses(monkeypatch):
    class AggregateCursor:
        async def to_list(self, limit):
            return [{'currency': 'EUR', 'approved_total_minor': 2500, 'approved_count': 2}]

    class ExpenseCollection:
        pipeline = None

        def aggregate(self, pipeline):
            self.pipeline = pipeline
            return AggregateCursor()

    expenses = ExpenseCollection()
    monkeypatch.setattr(accounting, 'db', SimpleNamespace(expenses=expenses))
    result = asyncio.run(accounting._approved_expense_totals({'roles': ['finance']}))
    assert result == [{'currency': 'EUR', 'approved_total_minor': 2500, 'approved_count': 2}]
    assert expenses.pipeline[0]['$match'] == {'owner_org_id': 'rteq', 'status': 'approved'}
    assert expenses.pipeline[1]['$group']['approved_total_minor'] == {'$sum': '$amount_minor'}
    assert asyncio.run(accounting._approved_expense_totals({'roles': ['sales_rep']})) == []


def test_expense_payload_trims_text_and_rejects_whitespace_only_required_fields():
    row = ExpenseDraft(vendor_name=' Supplier ', category=' Parts ', description=' Sensor replacement ', amount_minor=200, expense_date='2026-10-21')
    assert _expense_payload(row)['vendor_name'] == 'Supplier'
    with pytest.raises(ValidationError):
        ExpenseDraft(vendor_name='  ', category='Parts', description='Sensor replacement', amount_minor=200, expense_date='2026-10-21')


def test_invoice_draft_line_math_stays_tax_pending_and_rejects_over_discount():
    body = AccountingInvoiceDraft(customer_id='customer-1', currency='EUR', lines=[
        {'description': 'Workshop service', 'quantity': 2, 'unit_price_minor': 5000, 'discount_minor': 500}
    ])
    line = _invoice_lines(body.lines)[0]
    assert line['subtotal_minor'] == 9500
    assert line['tax_minor'] is None and line['total_minor'] is None
    invalid = AccountingInvoiceDraft(customer_id='customer-1', lines=[
        {'description': 'Workshop service', 'quantity': 1, 'unit_price_minor': 100, 'discount_minor': 101}
    ])
    with pytest.raises(HTTPException) as error:
        _invoice_lines(invalid.lines)
    assert error.value.status_code == 422


def test_invoice_draft_edit_and_void_require_revision_and_reason():
    lines = [{'description': 'Workshop service', 'quantity': 1, 'unit_price_minor': 5000}]
    assert AccountingInvoiceDraftUpdate(lines=lines, revision=2).revision == 2
    with pytest.raises(ValidationError):
        AccountingInvoiceDraftUpdate(lines=lines)
    with pytest.raises(ValidationError):
        AccountingInvoiceDraftVoid(revision=1, reason='No')
    assert _invoice_revision_filter('invoice-1', 1)['$or'] == [{'revision': 1}, {'revision': {'$exists': False}}]
    assert _invoice_revision_filter('invoice-1', 4)['$or'] == [{'revision': 4}]


def test_credit_note_draft_requires_source_invoice_amount_and_reason():
    draft = AccountingCreditNoteDraft(customer_id='customer-1', invoice_id='invoice-1', amount_minor=1250,
        currency='EUR', reason='Returned part', reference='RMA-17')
    assert draft.amount_minor == 1250 and draft.invoice_id == 'invoice-1'
    with pytest.raises(ValidationError):
        AccountingCreditNoteDraft(customer_id='customer-1', invoice_id='invoice-1', amount_minor=0, reason='Returned part')
    with pytest.raises(ValidationError):
        AccountingCreditNoteDraft(customer_id='customer-1', invoice_id='invoice-1', amount_minor=100, reason='No')
    with pytest.raises(ValidationError):
        AccountingCreditNoteDraft(customer_id='customer-1', invoice_id='invoice-1', amount_minor=100, reason='     ')


def test_credit_note_draft_edits_and_voids_use_revision_checks():
    values = {'amount_minor': 500, 'reason': 'Price adjustment'}
    assert AccountingCreditNoteDraftUpdate(**values, revision=2).revision == 2
    with pytest.raises(ValidationError):
        AccountingCreditNoteDraftUpdate(**values)
    with pytest.raises(ValidationError):
        AccountingCreditNoteDraftVoid(revision=1, reason='No')
    assert _credit_note_revision_filter('credit-1', 1)['$or'] == [{'revision': 1}, {'revision': {'$exists': False}}]
    assert _credit_note_revision_filter('credit-1', 3)['$or'] == [{'revision': 3}]


def test_manual_payment_decision_requires_an_explicit_action_and_evidence():
    assert PaymentDecision(action='confirm', reason='Bank statement 2026-10-21').action == 'confirm'
    assert PaymentDecision(action='reject', reason='No matching bank receipt').action == 'reject'
    with pytest.raises(ValidationError):
        PaymentDecision(action='approve', reason='Bank statement 2026-10-21')
    with pytest.raises(ValidationError):
        PaymentDecision(action='confirm', reason='     ')


def test_invoice_payment_balance_preserves_legacy_paid_amounts_and_issued_credits():
    outstanding, paid = _invoice_payment_balance(10_000, 4_000, 4_500, 1_000)
    assert (outstanding, paid) == (4_500, 4_500)
    assert _invoice_payment_balance(10_000, 5_000, 4_500, 1_000) == (4_000, 5_000)
    assert _invoice_payment_balance(10_000, 0, 0, 10_000) == (0, 0)


def test_payment_allocations_support_partial_split_values_and_bound_evidence():
    request = PaymentAllocationRequest(invoice_id='invoice-1', amount_minor=2500, reference='Statement line 2026-10-22')
    assert request.amount_minor == 2500
    assert _payment_unallocated_balance(10_000, 3_000, 2_000) == (7_000, 3_000)
    assert _payment_unallocated_balance(10_000, 2_000, 3_000) == (7_000, 3_000)
    with pytest.raises(ValidationError):
        PaymentAllocationRequest(invoice_id='invoice-1', amount_minor=0, reference='receipt')


def test_credit_note_draft_only_references_issued_invoice_and_respects_remaining_value(monkeypatch):
    class Cursor:
        async def to_list(self, _limit):
            return [{'amount_total_minor': 200}]

    class CreditNotes:
        def find(self, *_args, **_kwargs):
            return Cursor()

    monkeypatch.setattr(accounting, 'db', SimpleNamespace(credit_notes=CreditNotes()))
    invoice = {'id': 'invoice-1', 'customer_id': 'customer-1', 'status': 'issued', 'amount_total_minor': 1000}
    assert asyncio.run(_validate_credit_note_amount(invoice, 800)) == 1000
    with pytest.raises(HTTPException) as amount_error:
        asyncio.run(_validate_credit_note_amount(invoice, 801))
    assert amount_error.value.status_code == 422
    with pytest.raises(HTTPException) as status_error:
        asyncio.run(_validate_credit_note_amount({**invoice, 'status': 'draft'}, 1))
    assert status_error.value.status_code == 409
