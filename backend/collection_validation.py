"""Shared MongoDB validators, installed by the privileged deployment initializer."""

import json
from pathlib import Path


COLLECTION_VALIDATORS = json.loads(
    Path(__file__).with_name("collection_validators.json").read_text(encoding="utf-8")
)


async def ensure_collection_validators(database, names=None):
    """Leave matching validators untouched so a readWrite application user can boot.

    A deployment with schema changes must run the database initializer first.
    Existing privileged installations retain their automatic migration behavior.
    Permission failures on a mismatched schema deliberately fail startup.
    """
    selected = COLLECTION_VALIDATORS if names is None else {
        name: COLLECTION_VALIDATORS[name] for name in names
    }
    result = await database.command({
        "listCollections": 1,
        "filter": {"name": {"$in": list(selected)}},
        "nameOnly": False,
    })
    options_by_name = {
        item["name"]: item.get("options", {})
        for item in result["cursor"]["firstBatch"]
    }
    for name, schema in selected.items():
        validator = {"$jsonSchema": {"bsonType": "object", **schema}}
        options = options_by_name.get(name, {})
        if (
            options.get("validator") == validator
            and options.get("validationLevel", "strict") == "strict"
            and options.get("validationAction", "error") == "error"
        ):
            continue
        await database.command({
            "collMod": name,
            "validator": validator,
            "validationLevel": "strict",
            "validationAction": "error",
        })
