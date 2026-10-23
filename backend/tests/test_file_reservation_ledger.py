import pytest

from file_reservations import cancel_file_order_item,outstanding_reserved_tokens


def test_cancellation_releases_only_unconsumed_order_reservation():
    entries = [
        {'type': 'hold', 'amount_tokens': 1000},
        {'type': 'release', 'amount_tokens': 300},
        {'type': 'debit', 'amount_tokens': 300},
    ]
    assert outstanding_reserved_tokens(entries) == 700


def test_quote_reservation_is_counted_until_its_capture_release():
    entries = [
        {'type': 'hold', 'amount_tokens': 1000},
        {'type': 'release', 'amount_tokens': 1000},
        {'type': 'hold', 'amount_tokens': 75},
        {'type': 'release', 'amount_tokens': 30},
    ]
    assert outstanding_reserved_tokens(entries) == 45


def test_fully_captured_order_has_no_reservation_to_release():
    entries = [
        {'type': 'hold', 'amount_tokens': 1000},
        {'type': 'release', 'amount_tokens': 1000},
    ]
    assert outstanding_reserved_tokens(entries) == 0


def test_cancelling_accepted_revision_restores_prior_delivery_and_marks_hold_released():
    item = {'id': 'item-1', 'state': 'revision_requested', 'delivery_asset_id': 'output-v1',
        'customer_revision_requests': [{'id': 'request-1', 'status': 'accepted',
            'billing_status': 'reserved', 'quote_amount_tokens': 75}]}
    cancelled = cancel_file_order_item(item, '2026-10-23T10:00:00Z', 'manager-1', 'Customer withdrew')
    assert cancelled['state'] == 'fulfilled'
    assert cancelled['delivery_asset_id'] == 'output-v1'
    assert cancelled['customer_revision_requests'][-1]['status'] == 'cancelled'
    assert cancelled['customer_revision_requests'][-1]['billing_status'] == 'released'
    assert cancelled['customer_revision_requests'][-1]['cancelled_by'] == 'manager-1'


def test_cancelling_unfulfilled_work_marks_only_the_active_item_cancelled():
    item = {'id': 'item-2', 'state': 'working', 'customer_revision_requests': []}
    cancelled = cancel_file_order_item(item, '2026-10-23T10:00:00Z', 'manager-1', 'Order stopped')
    assert cancelled['state'] == 'cancelled'
    assert cancelled['customer_revision_requests'] == []


def test_cancelling_included_revision_preserves_original_delivery_without_changing_billing():
    item = {'id': 'item-1', 'state': 'revision_requested', 'delivery_asset_id': 'output-v1',
        'customer_revision_requests': [{'id': 'request-1', 'status': 'approved', 'included': True,
            'billing_status': 'included'}]}
    cancelled = cancel_file_order_item(item, '2026-10-23T10:00:00Z', 'manager-1', 'Customer withdrew')
    assert cancelled['state'] == 'fulfilled'
    assert cancelled['customer_revision_requests'][-1]['status'] == 'cancelled'
    assert cancelled['customer_revision_requests'][-1]['billing_status'] == 'included'


@pytest.mark.parametrize('entries', [
    [{'type': 'release', 'amount_tokens': 1}],
    [{'type': 'hold', 'amount_tokens': 10}, {'type': 'release', 'amount_tokens': 11}],
    [{'type': 'hold', 'amount_tokens': True}],
    [{'type': 'hold', 'amount_tokens': -1}],
])
def test_invalid_or_inconsistent_reservation_ledger_fails_closed(entries):
    with pytest.raises(ValueError):
        outstanding_reserved_tokens(entries)
