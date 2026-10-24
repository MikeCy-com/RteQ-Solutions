import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inventory_migration import ensure_stock_location_index


class FakeCollection:
    def __init__(self, indexes=None):
        self.indexes = indexes or {}
        self.dropped = []
        self.created = []

    async def index_information(self):
        return self.indexes.copy()

    async def drop_index(self, name):
        self.dropped.append(name)
        self.indexes.pop(name, None)

    async def create_index(self, keys, **options):
        self.created.append((keys, options))


def run(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError('Fake collection unexpectedly yielded during the test.')


class InventoryIndexMigrationTests(unittest.TestCase):
    def test_replaces_only_the_legacy_unique_stock_key_index(self):
        collection = FakeCollection({
            '_id_': {'key': [('_id', 1)], 'unique': True},
            'id_1': {'key': [('id', 1)], 'unique': True, 'sparse': True},
            'stock_key_1': {'key': [('stock_key', 1)], 'unique': True},
            'stock_history': {'key': [('stock_key', 1), ('created_at', -1)]},
        })
        run(ensure_stock_location_index(collection))
        self.assertEqual(collection.dropped, ['stock_key_1'])
        self.assertEqual(collection.created, [(
            [('stock_key', 1), ('location_id', 1)],
            {'unique': True, 'name': 'inventory_stock_location_unique'},
        )])

    def test_is_idempotent_after_compound_index_is_present(self):
        collection = FakeCollection({
            'inventory_stock_location_unique': {
                'key': [('stock_key', 1), ('location_id', 1)], 'unique': True,
            },
            'stock_key_1': {'key': [('stock_key', 1)], 'unique': True},
        })
        run(ensure_stock_location_index(collection))
        self.assertEqual(collection.dropped, ['stock_key_1'])
        self.assertEqual(collection.created, [])

    def test_preserves_an_unrelated_index_using_the_expected_name(self):
        collection = FakeCollection({
            'inventory_stock_location_unique': {'key': [('status', 1)]},
            'stock_key_1': {'key': [('stock_key', 1)], 'unique': True},
        })
        run(ensure_stock_location_index(collection))
        self.assertEqual(collection.dropped, ['stock_key_1'])
        self.assertEqual(collection.created, [(
            [('stock_key', 1), ('location_id', 1)],
            {'unique': True, 'name': 'inventory_stock_location_unique_1'},
        )])


if __name__ == '__main__':
    unittest.main()
