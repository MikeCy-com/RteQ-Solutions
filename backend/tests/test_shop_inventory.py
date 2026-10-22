import pytest
from pydantic import ValidationError

from shop_inventory import InventoryAdjustment, _stock_status, _tracked_product_query, stock_items_pipeline, stock_key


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
    assert pipeline[3]['$lookup'] == {'from': 'inventory_accounts', 'localField': 'stock_items.stock_key', 'foreignField': 'stock_key', 'as': 'stock_account'}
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
