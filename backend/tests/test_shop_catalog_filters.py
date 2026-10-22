"""Product-catalog filters support commercial discovery without exposing cost fields."""
import os

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_catalog_filter_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException

from shop_catalog import _products_query


def test_product_query_filters_catalog_taxonomy_channel_and_currency():
    query = _products_query(q='Phoenix+', status='published', product_type='physical',
        brand_id='brand-1', category_id='category-1', channel='dealer', currency='EUR')
    clauses = query['$and']
    assert {'status': 'published'} in clauses
    assert {'product_type': 'physical'} in clauses
    assert {'brand_id': 'brand-1'} in clauses
    assert {'category_ids': 'category-1'} in clauses
    assert {'channels': 'dealer'} in clauses
    assert {'currency': 'EUR'} in clauses
    assert clauses[0]['$or'][0]['title.en']['$regex'] == r'Phoenix\+'


def test_product_price_filter_matches_base_or_active_variant_in_same_currency():
    query = _products_query(currency='EUR', price_min_minor=1000, price_max_minor=5000)
    price_clause = query['$and'][-1]
    assert price_clause == {'$or': [
        {'price_minor': {'$gte': 1000, '$lte': 5000}},
        {'variants': {'$elemMatch': {'price_minor': {'$gte': 1000, '$lte': 5000}, 'status': {'$ne': 'archived'}}}},
    ]}


def test_product_price_filter_requires_currency_and_ordered_range():
    with pytest.raises(HTTPException) as missing_currency:
        _products_query(price_min_minor=100)
    assert missing_currency.value.status_code == 422
    with pytest.raises(HTTPException) as invalid_range:
        _products_query(currency='EUR', price_min_minor=501, price_max_minor=500)
    assert invalid_range.value.status_code == 422


def test_product_channel_and_price_remain_optional():
    assert _products_query() == {}
    assert _products_query(channel='website') == {'$and': [{'channels': 'website'}]}
