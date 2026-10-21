from datetime import date

import pytest
from pydantic import ValidationError

from shop_management import OrderInternalNote, _order_query


def test_shop_order_filters_keep_the_server_scope_and_use_escaped_search():
    scope = {'dealer_org_id': 'dealer-1', 'buyer_customer_id': {'$in': ['customer-1']}}
    query = _order_query(scope, q='A+[B]', payment_status='paid', fulfilment_status='shipped',
                         product_id='product-1', assigned_user_id='staff-1')
    assert query['$and'][0] == scope
    assert query['$and'][1]['$or'][1]['order_no']['$regex'] == r'A\+\[B\]'
    assert {'payment_status': 'paid'} in query['$and']
    assert {'fulfilment_status': 'shipped'} in query['$and']
    assert {'items.product_id': 'product-1'} in query['$and']
    assert {'assigned_user_id': 'staff-1'} in query['$and']


def test_shop_order_date_filters_are_utc_and_end_date_is_inclusive():
    query = _order_query({}, start_date=date(2026, 1, 2), end_date=date(2026, 1, 3))
    assert query['$and'][1]['created_at']['$gte'] == '2026-01-02T00:00:00+00:00'
    assert query['$and'][2]['created_at']['$lt'] == '2026-01-04T00:00:00+00:00'


def test_internal_order_notes_require_revision_and_trim_whitespace():
    payload = OrderInternalNote(revision=0, note='  Return call requested  ')
    assert payload.note == 'Return call requested'
    with pytest.raises(ValidationError):
        OrderInternalNote(note='Missing revision')
