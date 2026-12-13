import unittest
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from id_index_migration import ensure_unique_sparse_id_index


class FakeAggregateCursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, length):
        return self.rows[:length]


class FakeCollection:
    def __init__(self, indexes=None, duplicate_rows=None):
        self.indexes = indexes or {}
        self.duplicate_rows = duplicate_rows or []
        self.aggregate_calls = []
        self.drop_calls = []
        self.create_calls = []

    async def index_information(self):
        return self.indexes.copy()

    def aggregate(self, pipeline):
        self.aggregate_calls.append(pipeline)
        return FakeAggregateCursor(self.duplicate_rows)

    async def drop_index(self, name):
        self.drop_calls.append(name)
        self.indexes.pop(name, None)

    async def create_index(self, key, **options):
        self.create_calls.append((key, options))


def run_immediate_coroutine(coroutine):
    """Run the helper with in-memory fakes without depending on an event loop."""
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("Fake collection unexpectedly yielded during the test")


class IdIndexMigrationTests(unittest.TestCase):
    def test_startup_registry_is_authoritative_for_migrated_collection_id_indexes(self):
        source = (Path(__file__).resolve().parents[1] / "initialize.py").read_text()
        match = re.search(r"DOMAIN_COLLECTIONS='([^']+)'", source)
        self.assertIsNotNone(match)
        registered = set(match.group(1).split())
        required = {
            'ai_settings', 'ai_provider_configs', 'ai_runs', 'ai_messages',
            'ai_conversations', 'ai_knowledge_chunks', 'ai_context_versions',
            'vies_checks', 'update_licenses', 'subscriptions', 'customer_notes',
            'customer_documents', 'customer_migration_review',
            'product_categories', 'product_collections', 'license_definitions',
            'price_rules', 'dealer_price_tiers', 'shop_presentations',
            'shop_presentation_history', 'shop_settings', 'shop_promotions',
            'shop_promotion_claims', 'product_revisions', 'shop_shipments',
            'shop_supplier_invoices', 'shop_purchase_orders',
            'file_scan_jobs', 'ticket_attachments', 'cron_runs', 'payment_events',
        }
        self.assertTrue(required.issubset(registered), sorted(required - registered))

    def test_existing_sparse_unique_id_index_is_reused(self):
        collection = FakeCollection({
            "id_1": {"key": [("id", 1)], "unique": True, "sparse": True},
        })

        run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.create_calls, [])
        self.assertEqual(collection.drop_calls, [])

    def test_existing_unique_non_sparse_index_is_reused(self):
        collection = FakeCollection({
            "id_1": {"key": [("id", 1)], "unique": True},
        })

        run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.create_calls, [])
        self.assertEqual(collection.drop_calls, [])

    def test_non_unique_id_index_is_replaced_consistently(self):
        collection = FakeCollection({
            "id_1": {"key": [("id", 1)]},
        })

        run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.drop_calls, ["id_1"])
        self.assertEqual(collection.create_calls, [("id", {"unique": True, "sparse": True})])
        self.assertEqual(len(collection.aggregate_calls), 1)

    def test_unrelated_index_named_id_1_does_not_block_document_id_index(self):
        collection = FakeCollection({
            "id_1": {"key": [("created_at", -1)]},
        })

        run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.drop_calls, [])
        self.assertEqual(collection.create_calls, [(
            "id", {"unique": True, "sparse": True, "name": "rteq_id_unique_sparse"}
        )])

    def test_duplicate_ids_stop_migration_before_dropping_index(self):
        collection = FakeCollection(
            {"id_1": {"key": [("id", 1)]}},
            duplicate_rows=[{"_id": "duplicate", "count": 2}],
        )

        with self.assertRaisesRegex(RuntimeError, "duplicate id values"):
            run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.drop_calls, [])
        self.assertEqual(collection.create_calls, [])

    def test_new_collection_gets_sparse_unique_index(self):
        collection = FakeCollection()

        run_immediate_coroutine(ensure_unique_sparse_id_index(collection))

        self.assertEqual(collection.create_calls, [("id", {"unique": True, "sparse": True})])


if __name__ == "__main__":
    unittest.main()
