import pytest
from pydantic import ValidationError

from shop_inventory import InventoryAdjustment, _stock_status, stock_key


def test_stock_key_separates_product_and_variant_counts():
    assert stock_key('product-1') == 'product-1:base'
    assert stock_key('product-1', 'variant-1') == 'product-1:variant:variant-1'


def test_inventory_status_uses_available_quantity_and_threshold():
    assert _stock_status(0, 5) == 'out_of_stock'
    assert _stock_status(2, 2) == 'low_stock'
    assert _stock_status(3, 2) == 'in_stock'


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
