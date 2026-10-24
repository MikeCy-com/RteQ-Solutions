import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_shop_pricing_target_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import shop_pricing


class Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.sort_fields = None
        self.limit_value = None

    def sort(self, fields):
        self.sort_fields = fields
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    async def to_list(self, length):
        return self.rows[:length]


class Organizations:
    def __init__(self):
        self.query = None
        self.projection = None
        self.rows = [
            {'id': 'dealer-1', 'name': 'Workshop One', 'type': 'dealer'},
            {'id': 'dealer-2', 'name': 'Workshop Two', 'type': 'reseller'},
        ]
        self.find_one_query = None
        self.cursor = Cursor(self.rows)

    def find(self, query, projection):
        self.query = query
        self.projection = projection
        return self.cursor

    async def find_one(self, query, projection):
        self.find_one_query = query
        return next((row for row in self.rows if row['id'] == query.get('id')), None)


def test_pricing_dealer_selector_returns_only_dealer_identity_fields(monkeypatch):
    organizations = Organizations()

    async def allow(_user, _permission):
        return None

    monkeypatch.setattr(shop_pricing, 'db', SimpleNamespace(organizations=organizations))
    monkeypatch.setattr(shop_pricing, 'action', allow)
    user = {'id': 'pricing-user', 'roles': ['admin'], 'permissions': ['shop.pricing.view']}

    result = asyncio.run(shop_pricing.pricing_dealer_targets(user))

    assert result == organizations.rows
    assert organizations.query == {'type': {'$in': ['dealer', 'reseller']}}
    assert organizations.projection == {'_id': 0, 'id': 1, 'name': 1, 'type': 1}
    assert organizations.cursor.sort_fields == [('name', 1), ('id', 1)]
    assert organizations.cursor.limit_value == 500


def test_dealer_pricing_selector_only_returns_the_current_dealers_organization(monkeypatch):
    organizations = Organizations()

    async def allow(_user, _permission):
        return None

    monkeypatch.setattr(shop_pricing, 'db', SimpleNamespace(organizations=organizations))
    monkeypatch.setattr(shop_pricing, 'action', allow)
    user = {'id': 'dealer-user', 'roles': ['dealer'], 'organization_id': 'dealer-2',
            'permissions': ['shop.pricing.view']}

    result = asyncio.run(shop_pricing.pricing_dealer_targets(user))

    assert result == [{'id': 'dealer-2', 'name': 'Workshop Two', 'type': 'reseller'}]
    assert organizations.find_one_query == {'id': 'dealer-2', 'type': {'$in': ['dealer', 'reseller']}}
