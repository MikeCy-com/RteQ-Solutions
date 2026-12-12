"""Exercise the API's real database initializer with the CI replica set."""
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from pymongo import MongoClient


STRICT_ID_COLLECTIONS = (
    "provider_payouts", "provider_settlement_evidence", "pos_returns",
    "shop_supplier_invoices", "shop_purchase_orders", "delivery_provider_settings",
)


@pytest.mark.parametrize("previous_indexes", [False, True], ids=["empty", "existing"])
def test_database_startup_preserves_id_constraints(previous_indexes):
    uri = os.environ.get("RTEQ_TEST_MONGO_URI")
    if not uri:
        pytest.skip("Provide the disposable CI replica set with RTEQ_TEST_MONGO_URI.")
    assert uri.startswith(("mongodb://127.0.0.1:", "mongodb://localhost:")) and "@" not in uri
    with MongoClient(uri) as client:
        database = client["rteq_startup_test_" + uuid4().hex]
        env = {
            **os.environ,
            "MONGO_URL": uri, "DB_NAME": database.name,
            "APP_ORIGIN": "https://example.test",
            "ENCRYPTION_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
            "RTEQ_RESTRICTED_DB_ROLE": "0",
            "RTEQ_AI_DAILY_REQUESTS": "100", "RTEQ_AI_MAX_OUTPUT_TOKENS": "2000",
            "RTEQ_AI_TIMEOUT_SECONDS": "30",
            "AI_OPENAI_BASE_URL": "https://openai.example.test",
            "AI_ANTHROPIC_BASE_URL": "https://anthropic.example.test",
            "AI_GEMINI_BASE_URL": "https://gemini.example.test",
        }
        try:
            if previous_indexes:
                # Reuse an existing strict index regardless of its name. Retain any
                # older sparse index while building a stronger index alongside it.
                for name in STRICT_ID_COLLECTIONS:
                    if name == "provider_settlement_evidence":
                        database[name].create_index("id", unique=True)
                    else:
                        database[name].create_index("id", unique=True, sparse=True)
                database.delivery_provider_settings.create_index(
                    "id", unique=True, name="delivery_provider_id_unique"
                )
                database.shop_purchase_orders.create_index("id", unique=True, name="custom_unique")
                database.pos_returns.insert_one({"id": "existing-return"})
            database.products.insert_many([
                {'id':'blank-a','sku':'blank-a','slug':'blank-a','barcode_keys':[]},
                {'id':'blank-b','sku':'blank-b','slug':'blank-b','barcode_keys':[]},
                {'id':'coded','sku':'coded','slug':'coded','barcode':'XYZ-1'},
            ])
            for _ in range(2):
                subprocess.run(
                    [sys.executable, "-c",
                     "import asyncio; from initialize import initialize; asyncio.run(initialize())"],
                    cwd=Path(__file__).resolve().parents[1], env=env, check=True, timeout=120,
                )
            assert database.products.count_documents({'id':{'$in':['blank-a','blank-b']},
                                                       'barcode_keys':{'$exists':False}})==2
            assert database.products.find_one({'id':'coded'})['barcode_keys']==['xyz-1']
            for name in STRICT_ID_COLLECTIONS:
                indexes = database[name].index_information()
                strict = [idx for idx in indexes.values() if idx["key"] == [("id", 1)]
                          and idx.get("unique") and not idx.get("sparse")
                          and "partialFilterExpression" not in idx]
                assert len(strict) == 1, (name, indexes)
                if previous_indexes and name != "provider_settlement_evidence":
                    assert indexes["id_1"]["sparse"]
            if previous_indexes:
                assert "custom_unique" in database.shop_purchase_orders.index_information()
                assert database.pos_returns.count_documents({"id": "existing-return"}) == 1
        finally:
            client.drop_database(database.name)
