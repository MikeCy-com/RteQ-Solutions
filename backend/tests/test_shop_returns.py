"""Return request privacy and quantity rules remain separate from refunds and stock."""
import os
import asyncio

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_returns_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

import shop_returns
from content_data import initial_config


def test_remaining_returnable_quantities_subtract_active_requests_by_variant():
    order = {'items': [
        {'product_id': 'p1', 'variant_id': 'red', 'quantity': 1},
        {'product_id': 'p1', 'variant_id': 'red', 'quantity': 2},
        {'product_id': 'p1', 'variant_id': 'blue', 'quantity': 2},
    ]}
    previous = [
        {'status': 'approved', 'items': [{'product_id': 'p1', 'variant_id': 'red', 'requested_quantity': 1}]},
        {'status': 'declined', 'items': [{'product_id': 'p1', 'variant_id': 'red', 'requested_quantity': 2}]},
        {'status': 'closed', 'items': [{'product_id': 'p1', 'variant_id': 'blue', 'requested_quantity': 2, 'received_quantity': 1}]},
    ]

    assert shop_returns.remaining_returnable_quantities(order, previous) == {('p1', 'red'): 2, ('p1', 'blue'): 1}


def test_customer_projection_never_exposes_payment_or_idempotency_metadata():
    row = {
        'id': 'return-1', 'return_no': 'RET-1', 'order_id': 'order-1', 'status': 'requested',
        'items': [{'product_id': 'p1', 'requested_quantity': 1, 'received_quantity': 0}],
        'payment_intent': 'pi_private', 'idempotency_key': 'private-key', 'request_hash': 'private-hash',
        'active_order_id': 'order-1', 'refund_event_id': 'evt_private',
    }

    projected = shop_returns.customer_return_projection(row)

    assert projected['id'] == 'return-1'
    assert projected['items'][0]['requested_quantity'] == 1
    assert not {'payment_intent', 'idempotency_key', 'request_hash', 'active_order_id', 'refund_event_id'} & set(projected)


def test_customer_sales_order_projection_shows_selected_snapshot_and_keeps_internal_fields_private():
    row = {
        'id': 'sales-order-1', 'customer_id': 'customer-1', 'owner_user_id': 'staff-1',
        'source_quote_id': 'private-quote-1', 'source_quote_option_title': 'Premium package',
        'created_at': '2026-10-24T10:00:00+00:00', 'accepted_at': '2026-10-24T10:00:00+00:00',
        'status': 'pending_tax_review', 'tax_status': 'pending_review', 'payment_status': 'not_requested',
        'fulfillment_status': 'blocked_pending_tax_review', 'currency': 'EUR',
        'subtotal_minor': 45000, 'discount_minor': 5000, 'net_subtotal_minor': 40000,
        'internal_notes': 'staff only', 'commercial_terms': {'payment_terms': 'staff quote terms'},
        'lines': [{'product_id': 'private-product-id', 'title': 'Premium tool', 'sku': 'PREMIUM',
                   'quantity': 1, 'unit_price_minor': 45000, 'subtotal_minor': 45000}],
    }

    projected = shop_returns.customer_sales_order_projection(row)

    assert projected['is_sales_order'] is True
    assert projected['sales_order_option_title'] == 'Premium package'
    assert projected['payment_status'] == 'not_requested'
    assert projected['fulfilment_status'] == 'blocked_pending_tax_review'
    assert projected['tax_minor'] is None and projected['total_minor'] is None
    assert projected['net_subtotal_minor'] == 40000
    assert projected['items'][0] == {
        'title': 'Premium tool', 'quantity': 1,
        'unit_price_minor': 45000, 'line_total_minor': 45000,
    }
    assert not {'customer_id', 'owner_user_id', 'source_quote_id', 'internal_notes',
                'commercial_terms', 'lines'} & projected.keys()


class FakeOrderCursor:
    def __init__(self, rows):
        self.rows = rows
    def sort(self, *_args):
        return self
    def limit(self, count):
        self.rows = self.rows[:count]
        return self
    async def to_list(self, count):
        return self.rows[:count]


class FakeOrders:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.queries = []
    def find(self, query, _projection=None):
        self.queries.append(query)
        return FakeOrderCursor(self.rows)


def test_customer_order_list_includes_only_linked_direct_sales_orders(monkeypatch):
    shop_orders = FakeOrders()
    sales_orders = FakeOrders([{
        'id': 'sales-order-1', 'customer_id': 'customer-1', 'created_at': '2026-10-24',
        'status': 'pending_tax_review', 'lines': [], 'source_quote_id': 'private-quote',
    }])
    monkeypatch.setattr(shop_returns, 'db', type('Database', (), {
        'checkout_orders': shop_orders, 'sales_orders': sales_orders,
    })())
    async def own_scope(_user, _permission):
        return {'customer_id': {'$in': ['customer-1']}, 'dealer_org_id': None}
    monkeypatch.setattr(shop_returns, 'order_scope', own_scope)

    result = asyncio.run(shop_returns.customer_shop_orders(
        {'id': 'user-1', 'roles': ['customer'], 'customer_ids': ['customer-1']}))

    assert sales_orders.queries == [{'customer_id': {'$in': ['customer-1']}}]
    assert len(result) == 1 and result[0]['id'] == 'sales-order-1'
    assert result[0]['is_sales_order'] is True
    assert 'source_quote_id' not in result[0]


def test_dealer_portal_does_not_include_direct_customer_sales_orders(monkeypatch):
    shop_orders = FakeOrders()
    sales_orders = FakeOrders([{'id': 'sales-order-1', 'customer_id': 'customer-1'}])
    monkeypatch.setattr(shop_returns, 'db', type('Database', (), {
        'checkout_orders': shop_orders, 'sales_orders': sales_orders,
    })())
    async def own_scope(_user, _permission):
        return {'dealer_org_id': 'dealer-1'}
    monkeypatch.setattr(shop_returns, 'order_scope', own_scope)

    result = asyncio.run(shop_returns.customer_shop_orders(
        {'id': 'dealer-user', 'roles': ['dealer'], 'customer_ids': ['customer-1'],
         'organization_id': 'dealer-1'}))

    assert result == []
    assert sales_orders.queries == []


def test_staff_projection_hides_provider_identifiers_without_refund_permission():
    row = {'id': 'return-1', 'refund_event_id': 'evt_private', 'provider_event_amount_refunded_minor': 1800, 'status': 'closed'}

    projected = shop_returns.staff_return_projection(row, {'roles': [], 'grants': ['shop.returns.view']})

    assert projected['refund_linked'] is True
    assert 'refund_event_id' not in projected
    assert 'provider_event_amount_refunded_minor' not in projected


def test_staff_projection_exposes_confirmed_refund_details_only_to_finance_permission():
    row = {'id': 'return-1', 'refund_event_id': 'evt_123', 'provider_event_amount_refunded_minor': 1800, 'status': 'closed'}

    projected = shop_returns.staff_return_projection(row, {'roles': [], 'grants': ['shop.returns.view', 'shop.refunds.view']})

    assert projected['refund_event_id'] == 'evt_123'
    assert projected['provider_event_amount_refunded_minor'] == 1800


def test_staff_cannot_use_customer_return_portal(monkeypatch):
    monkeypatch.setattr(shop_returns, 'staff', lambda user: True)

    with pytest.raises(HTTPException) as exc:
        shop_returns.require_customer_portal({'roles': ['admin']})

    assert exc.value.status_code == 403


def test_restock_plan_uses_received_quantity_and_variant_stock_key():
    item={'product_id':'p1','variant_id':'blue','product_type':'physical','received_quantity':2,'restocking_decision':'restock'}
    product={'id':'p1','product_type':'physical','stock_tracking':False,'title':{'en':'Pump'},'variants':[
        {'id':'blue','stock_tracking':True,'sku':'PUMP-B','name':{'en':'Blue'}}]}

    plan=shop_returns._restock_plan(item,product)

    assert plan['stock_key']=='p1:variant:blue'
    assert plan['quantity']==2
    assert plan['sku']=='PUMP-B'
    assert plan['product_name']=='Pump · Blue'


def test_restock_plan_rejects_untracked_and_unreceived_items():
    product={'id':'p1','product_type':'digital','stock_tracking':True,'variants':[]}
    with pytest.raises(HTTPException) as exc:
        shop_returns._restock_plan({'product_id':'p1','product_type':'digital','received_quantity':1,'restocking_decision':'restock'},product)
    assert exc.value.status_code==409

    product['product_type']='physical'
    with pytest.raises(HTTPException) as exc:
        shop_returns._restock_plan({'product_id':'p1','product_type':'physical','received_quantity':0,'restocking_decision':'restock'},product)
    assert exc.value.status_code==409

    product['stock_tracking']=False
    with pytest.raises(HTTPException) as exc:
        shop_returns._restock_plan({'product_id':'p1','product_type':'physical','received_quantity':1,'restocking_decision':'restock'},product)
    assert exc.value.status_code==409


def test_return_restock_movement_key_is_scoped_by_return_and_stock_line():
    first=shop_returns._restock_request_key('return-1','p1:variant:red')
    assert first==shop_returns._restock_request_key('return-1','p1:variant:red')
    assert first!=shop_returns._restock_request_key('return-1','p1:variant:blue')
    assert first!=shop_returns._restock_request_key('return-2','p1:variant:red')


def test_customer_portal_has_one_shop_orders_entry():
    entries = [row for row in initial_config()['portal_nav'] if row['path'] == '/portal/shop/orders']

    assert len(entries) == 1
    assert entries[0]['id'] == 'shop_orders'
    assert entries[0]['label_key'] == 'orders'



def test_direct_sales_does_not_reuse_revoked_raw_memberships(monkeypatch):
    shop_orders = FakeOrders()
    sales_orders = FakeOrders()
    monkeypatch.setattr(shop_returns, 'db', type('Database', (), {
        'checkout_orders': shop_orders, 'sales_orders': sales_orders,
    })())
    async def own_scope(_user, _permission):
        return {'customer_id': {'$in': []}, 'dealer_org_id': None}
    monkeypatch.setattr(shop_returns, 'order_scope', own_scope)
    result = asyncio.run(shop_returns.customer_shop_orders({
        'id':'user-1','roles':['customer'],'customer_ids':['revoked-customer']}))
    assert result == []
    assert not sales_orders.queries
