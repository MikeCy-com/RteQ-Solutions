import pytest
from pydantic import ValidationError

from shop_inventory import InventoryAdjustment, InventoryLocationCreate, InventoryReceipt, InventoryTransfer, _stock_status, _tracked_product_query, stock_items_pipeline, stock_key
from shop_policy import product_projection


def test_stock_key_separates_product_and_variant_counts():
    assert stock_key('product-1') == 'product-1:base'
    assert stock_key('product-1', 'variant-1') == 'product-1:variant:variant-1'


def test_inventory_status_uses_available_quantity_and_threshold():
    assert _stock_status(0, 5) == 'out_of_stock'
    assert _stock_status(2, 2) == 'low_stock'
    assert _stock_status(3, 2) == 'in_stock'


def test_inventory_pipeline_expands_tracked_variants_and_joins_authoritative_counts():
    pipeline = stock_items_pipeline(_tracked_product_query('scope'))
    assert pipeline[0]['$match'] == _tracked_product_query('scope')
    assert pipeline[1]['$project']['stock_items']['$concatArrays'][1]['$map']['input']['$filter']['cond'] == {'$eq': ['$$variant.stock_tracking', True]}
    lookup = pipeline[3]['$lookup']
    assert lookup['from'] == 'inventory_accounts'
    assert lookup['let'] == {'stock_key': '$stock_items.stock_key'}
    assert lookup['pipeline'][0] == {'$match': {'$expr': {'$eq': ['$stock_key', '$$stock_key']}}}
    assert lookup['pipeline'][1] == {'$match': {'location_id': 'main'}}
    assert pipeline[5]['$set']['stock_items.location_id'] == 'main'
    status = pipeline[5]['$set']['stock_items.status']['$switch']['branches']
    assert status[0]['then'] == 'out_of_stock'
    assert status[1]['then'] == 'low_stock'


def test_inventory_adjustment_requires_nonzero_change_revision_and_reason():
    payload = {'product_id': 'product-1', 'quantity_delta': -2, 'revision': 3, 'reason': 'Cycle count correction'}
    adjustment = InventoryAdjustment(**payload)
    assert adjustment.quantity_delta == -2
    with pytest.raises(ValidationError):
        InventoryAdjustment(**{**payload, 'quantity_delta': 0})
    with pytest.raises(ValidationError):
        InventoryAdjustment(**{key: value for key, value in payload.items() if key != 'revision'})
    with pytest.raises(ValidationError):
        InventoryAdjustment(**{**payload, 'reason': 'No'})


def test_inventory_locations_normalize_codes_and_trim_names():
    location = InventoryLocationCreate(code='  WEST-STORE ', name='  West store  ')
    assert location.code == 'west-store'
    assert location.name == 'West store'
    with pytest.raises(ValidationError):
        InventoryLocationCreate(code='invalid code', name='West store')


def test_inventory_transfer_requires_distinct_locations_and_valid_quantity():
    transfer = InventoryTransfer(product_id='product-1', source_location_id='main', destination_location_id='west',
                                 quantity=3, source_revision=2, destination_revision=0, reason='Replenish west shop')
    assert transfer.quantity == 3
    with pytest.raises(ValidationError):
        InventoryTransfer(product_id='product-1', source_location_id='main', destination_location_id='main',
                          quantity=1, source_revision=1, destination_revision=1, reason='Move stock')
    with pytest.raises(ValidationError):
        InventoryTransfer(product_id='product-1', source_location_id='main', destination_location_id='west',
                          quantity=0, source_revision=1, destination_revision=0, reason='Move stock')


def test_inventory_receipt_requires_positive_quantity_and_normalizes_reference():
    receipt = InventoryReceipt(product_id='product-1', quantity=4, revision=0,
                               reference='  PO-1042  ', reason='Supplier delivery')
    assert receipt.quantity == 4
    assert receipt.reference == 'PO-1042'
    assert receipt.location_id == 'main'
    with pytest.raises(ValidationError):
        InventoryReceipt(product_id='product-1', quantity=0, revision=0, reason='Supplier delivery')
    with pytest.raises(ValidationError):
        InventoryReceipt(product_id='product-1', quantity=1, revision=0, reason='No')


def test_product_projection_hides_selling_prices_without_pricing_view_permission():
    row = {
        'id': 'product-1',
        'price_minor': 15900,
        'list_price_minor': 17900,
        'variants': [{'id': 'variant-1', 'price_minor': 12900, 'list_price_minor': 13900}],
        'publication': {
            'price_minor': 15900,
            'list_price_minor': 17900,
            'variants': [{'id': 'published-variant', 'price_minor': 12900}],
        },
    }
    catalogue_user = {'roles': ['super_admin'], '_role_capability_overrides': {'super_admin': {'shop.products.view'}}}
    projection = product_projection(row, catalogue_user)
    assert 'price_minor' not in projection
    assert 'list_price_minor' not in projection
    assert 'price_minor' not in projection['variants'][0]
    assert 'list_price_minor' not in projection['variants'][0]
    assert 'price_minor' not in projection['publication']
    assert 'list_price_minor' not in projection['publication']
    assert 'price_minor' not in projection['publication']['variants'][0]

    pricing_user = {'roles': ['super_admin'], 'grants': ['shop.pricing.view']}
    pricing_projection = product_projection(row, pricing_user)
    assert pricing_projection['price_minor'] == 15900
    assert pricing_projection['variants'][0]['price_minor'] == 12900
