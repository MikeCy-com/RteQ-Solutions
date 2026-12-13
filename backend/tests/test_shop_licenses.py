import asyncio
from types import SimpleNamespace

import shop_licenses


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


class Collection:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.query = None
        self.projection = None
        self.cursor = Cursor(self.rows)

    async def count_documents(self, query):
        self.query = query
        return len(self.rows)

    def find(self, query, projection):
        self.query = query
        self.projection = projection
        self.cursor = Cursor([{k:v for k,v in row.items() if projection.get(k)} for row in self.rows])
        return self.cursor


class Customers(Collection):
    async def distinct(self, field, query):
        if field == 'id' and self.rows and 'business_name' not in query:
            return [row['id'] for row in self.rows]
        return [row['id'] for row in self.rows]


def test_support_license_query_excludes_migrated_records_and_filters_effective_status():
    query = shop_licenses._record_query(['c1'], 'support-licenses', 'active', '', '2026-10-24T00:00:00+00:00')
    assert {'type': {'$in': ['support', 'Support']}} in query['$and']
    assert {'migrated_to': {'$exists': False}} in query['$and']
    assert {'ends_at': {'$gt': '2026-10-24T00:00:00+00:00'}} in query['$and']


def test_license_projection_is_scoped_and_omits_private_activation_fields(monkeypatch):
    updates = Collection([{
        'id': 'license-1', 'customer_id': 'customer-1', 'name': 'Updates', 'license_type': 'annual',
        'tool_id': 'tool-1', 'starts_at': '2026-01-01T00:00:00+00:00', 'ends_at': '2027-01-01T00:00:00+00:00',
        'status': 'active', 'purchase_reference': 'INV-1', 'created_at': '2026-01-01T00:00:00+00:00',
        'activation_reference': 'SECRET-KEY', 'internal_notes': 'private',
    }])
    support = Collection()
    subscriptions = Collection()
    customers = Customers([{'id': 'customer-1', 'business_name': 'Workshop One'}])

    async def allow(_user, _permission):
        return None

    async def customer_access(_user, _permission):
        return {'id': {'$in': ['customer-1']}}

    monkeypatch.setattr(shop_licenses, 'action', allow)
    monkeypatch.setattr(shop_licenses, 'customer_scope', customer_access)
    monkeypatch.setattr(shop_licenses, 'now', lambda: '2026-10-24T00:00:00+00:00')
    class Database(SimpleNamespace):
        def __getitem__(self, key):
            return getattr(self, key)
    tools = Collection([{'id':'tool-1','customer_id':'customer-1','name':'My device'},
                        {'id':'tool-1','customer_id':'unrelated','name':'Other device'}])
    monkeypatch.setattr(shop_licenses, 'db', Database(
        customers=customers, update_licenses=updates, entitlements=support, subscriptions=subscriptions,
        customer_tools=tools,
    ))

    result = asyncio.run(shop_licenses.shop_license_records(kind='updates', q='', skip=0, limit=50, user={'id': 'staff', 'roles': ['technician']}))

    assert result['items'][0]['tool_name']=='My device'
    assert tools.query == {'$or':[{'customer_id':'customer-1','id':'tool-1'}]}
    assert result['total'] == 1
    assert result['items'][0]['customer_name'] == 'Workshop One'
    assert result['items'][0]['effective_status'] == 'active'
    assert 'activation_reference' not in result['items'][0]
    assert 'internal_notes' not in result['items'][0]
    assert 'activation_reference' not in updates.projection
    assert 'internal_notes' not in updates.projection
    assert 'serial_number' not in tools.projection
    assert updates.projection == shop_licenses.LICENSE_FIELDS
    assert updates.cursor.sort_fields == [('created_at', -1), ('id', -1)]


def test_scheduled_and_expired_status_are_derived_from_dates():
    at = '2026-10-24T00:00:00+00:00'
    assert shop_licenses._effective_status({'status': 'active', 'starts_at': '2026-11-01T00:00:00+00:00'}, at) == 'scheduled'
    assert shop_licenses._effective_status({'status': 'active', 'ends_at': '2026-10-23T00:00:00+00:00'}, at) == 'expired'


def test_expiring_status_filters_include_only_started_active_licences():
    for days in (7,30,60,90):
        from datetime import datetime, timedelta
        at='2026-12-01T10:00:00+00:00'
        end=(datetime.fromisoformat(at)+timedelta(days=days)).isoformat()
        query=shop_licenses._record_query(['one'],'updates','expiring_'+str(days),'',at)['$and']
        assert {'customer_id':{'$in':['one']}} in query
        assert {'status':'active'} in query
        assert {'starts_at':{'$lte':at}} in query
        assert {'ends_at':{'$gt':at,'$lte':end}} in query
