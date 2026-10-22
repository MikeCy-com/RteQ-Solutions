"""Focused schema and accounting arithmetic checks for the POS foundation."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_pos_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from pydantic import ValidationError

from core import permissions
from pos import TerminalCreate, TerminalStatus, ShiftOpen, ShiftClose, CashMovement, CartLine, CartUpdate, expected_cash, normalize_query, checkout_blockers, cash_movement_idempotency_key, terminal_status_blocker


def test_terminal_is_cyprus_only_and_defaults_to_nicosia_time():
    terminal = TerminalCreate(name='Front counter', location_name='Nicosia shop')
    assert terminal.location_country == 'CY'
    assert terminal.timezone == 'Europe/Nicosia'
    assert terminal.receipt_width_mm == 80


@pytest.mark.parametrize('payload', [
    {'name': 'x', 'location_name': 'Nicosia'},
    {'name': 'Counter', 'location_name': 'Nicosia', 'location_country': 'GR'},
    {'name': 'Counter', 'location_name': 'Nicosia', 'timezone': 'UTC'},
    {'name': 'Counter', 'location_name': 'Nicosia', 'receipt_width_mm': 76},
])
def test_terminal_rejects_unsupported_or_incomplete_configuration(payload):
    with pytest.raises(ValidationError):
        TerminalCreate(**payload)


def test_terminal_status_changes_require_a_revision_and_reason():
    with pytest.raises(ValidationError):
        TerminalStatus(status='disabled', reason='Moved')
    with pytest.raises(ValidationError):
        TerminalStatus(status='disabled', revision=1, reason='')
    assert TerminalStatus(status='disabled', revision=2, reason='Counter retired').revision == 2


@pytest.mark.parametrize('amount', [-1, 10000000001])
def test_opening_float_rejects_invalid_minor_units(amount):
    with pytest.raises(ValidationError):
        ShiftOpen(opening_float_minor=amount)


def test_expected_cash_counts_cash_movements_but_not_card_tenders():
    assert expected_cash(5000, cash_sales_minor=12000, cash_in_minor=3500, cash_out_minor=2000) == 18500


def test_cash_variance_reason_is_collected_for_auditable_close():
    close = ShiftClose(counted_cash_minor=9800, revision=4, reason='Short by ten euros')
    assert close.counted_cash_minor == 9800
    with pytest.raises(ValidationError):
        ShiftClose(counted_cash_minor=-1, revision=1)


@pytest.mark.parametrize('payload', [
    {'direction': 'card', 'amount_minor': 200, 'reason': 'Correction'},
    {'direction': 'in', 'amount_minor': 0, 'reason': 'Correction'},
    {'direction': 'out', 'amount_minor': 200, 'reason': 'x'},
])
def test_cash_movements_reject_invalid_direction_amount_or_reason(payload):
    with pytest.raises(ValidationError):
        CashMovement(**payload)


def test_cart_update_requires_a_positive_quantity_and_optimistic_revision():
    with pytest.raises(ValidationError):
        CartUpdate(lines=[{'product_id': 'p-1', 'quantity': 1}])
    with pytest.raises(ValidationError):
        CartUpdate(revision=1, lines=[{'product_id': 'p-1', 'quantity': 0}])
    request = CartUpdate(revision=3, lines=[CartLine(product_id='p-1', quantity=2)])
    assert request.lines[0].quantity == 2
    assert CartUpdate(revision=4, lines=[]).lines == []
    with pytest.raises(ValidationError):
        CartUpdate(revision=5, lines=[
            CartLine(product_id='p-1', quantity=1), CartLine(product_id='p-1', quantity=2),
        ])


def test_catalog_search_input_is_escaped_before_becoming_a_regex():
    assert normalize_query(' a.*[b] ') == r'a\.\*\[b\]'


def test_cash_movement_retry_keys_are_hashed_and_user_scoped():
    first = cash_movement_idempotency_key('cashier-1', 'request-key-123')
    assert first == cash_movement_idempotency_key('cashier-1', 'request-key-123')
    assert first != cash_movement_idempotency_key('cashier-2', 'request-key-123')
    assert len(first) == 64
    assert 'request-key-123' not in first


def test_checkout_remains_blocked_until_sale_posting_is_implemented():
    gates = {'gates': [
        {'id': 'cyprus_vat', 'ready': True}, {'id': 'hardware', 'ready': True},
        {'id': 'receipt_archive', 'ready': True}, {'id': 'accounting_reconciliation', 'ready': True},
        {'id': 'database_transactions', 'ready': True}, {'id': 'financial_approvals', 'ready': True},
        {'id': 'checkout_implementation', 'ready': False},
    ]}
    assert checkout_blockers(gates) == ['checkout_implementation']


def test_pos_permissions_are_mapped_to_existing_staff_roles():
    cashier = permissions({'roles': ['sales_rep']})
    manager = permissions({'roles': ['sales_manager']})
    finance = permissions({'roles': ['finance']})
    customer = permissions({'roles': ['customer']})
    assert {'pos.read', 'pos.sell'} <= cashier
    assert 'pos.manage' not in cashier
    assert {'pos.read', 'pos.sell', 'pos.manage'} <= manager
    assert 'pos.read' in finance and 'pos.sell' not in finance
    finance_manager = permissions({'roles': ['finance_manager']})
    assert {'pos.read', 'pos.report.read'} <= finance_manager
    assert not (customer & {'pos.read', 'pos.sell', 'pos.manage'})


def test_terminal_cannot_be_disabled_while_a_cashier_shift_is_open():
    assert terminal_status_blocker('disabled', True)
    assert terminal_status_blocker('disabled', False) is None
    assert terminal_status_blocker('active', True) is None
