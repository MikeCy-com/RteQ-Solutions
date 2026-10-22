"""Contract tests for catalog bundles and their public, non-commercial snapshot."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_bundle_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from shop_catalog import Product, _public_bundle_component


def product(product_type='bundle', **values):
    return Product(
        title={'en': 'Workshop kit', 'el': 'Σετ συνεργείου'},
        slug='workshop-kit',
        sku='KIT-01',
        product_type=product_type,
        **values,
    )


def test_bundle_accepts_unique_components_with_bounded_quantities():
    bundle = product(bundle_components=[
        {'product_id': 'product-1', 'quantity': 2},
        {'product_id': 'product-2', 'variant_id': 'variant-2', 'quantity': 1},
    ])

    assert [item.quantity for item in bundle.bundle_components] == [2, 1]


def test_bundle_rejects_duplicate_components_and_invalid_quantity():
    with pytest.raises(ValidationError):
        product(bundle_components=[{'product_id': 'product-1'}, {'product_id': 'product-1'}])
    with pytest.raises(ValidationError):
        product(bundle_components=[{'product_id': 'product-1', 'quantity': 100}])


def test_non_bundle_products_cannot_carry_bundle_components():
    with pytest.raises(ValidationError):
        product('physical', bundle_components=[{'product_id': 'product-1'}])


def test_public_component_snapshot_exposes_only_selected_product_details():
    component = {'product_id': 'product-1', 'variant_id': 'variant-1', 'quantity': 2}
    source = {
        'id': 'product-1',
        'title': {'en': 'Diagnostic tool', 'el': 'Διαγνωστικό εργαλείο'},
        'slug': 'diagnostic-tool',
        'image': '/media/tool.jpg',
        'sku': 'TOOL-01',
        'cost_price_minor': 100,
        'variants': [{
            'id': 'variant-1', 'sku': 'TOOL-01-EU', 'name': {'en': 'EU edition'},
            'attributes': {'region': 'EU'}, 'status': 'active', 'cost_price_minor': 50,
        }],
    }

    public = _public_bundle_component(component, source)

    assert public == {
        'product_id': 'product-1',
        'title': {'en': 'Diagnostic tool', 'el': 'Διαγνωστικό εργαλείο'},
        'slug': 'diagnostic-tool',
        'path': '/products/diagnostic-tool',
        'image': '/media/tool.jpg',
        'sku': 'TOOL-01',
        'quantity': 2,
        'variant_id': 'variant-1',
        'variant_name': {'en': 'EU edition'},
        'variant_sku': 'TOOL-01-EU',
        'variant_attributes': {'region': 'EU'},
    }
    assert 'cost_price_minor' not in public


def test_public_component_snapshot_rejects_archived_or_unknown_variant():
    with pytest.raises(HTTPException) as error:
        _public_bundle_component(
            {'product_id': 'product-1', 'variant_id': 'archived', 'quantity': 1},
            {'id': 'product-1', 'slug': 'tool', 'variants': [{'id': 'archived', 'status': 'archived'}]},
        )

    assert error.value.status_code == 422
