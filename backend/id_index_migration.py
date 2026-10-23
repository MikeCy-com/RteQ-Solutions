"""Safe, idempotent setup for the standard document id index."""


ID_INDEX_KEYS = [("id", 1)]


def _key_pattern(index):
    keys = index.get("key", ())
    return list(keys.items()) if hasattr(keys, "items") else list(keys)


def _is_full_unique_id_index(index):
    collation = index.get("collation") or {}
    return (
        _key_pattern(index) == ID_INDEX_KEYS
        and index.get("unique") is True
        and "partialFilterExpression" not in index
        and collation.get("locale", "simple") == "simple"
    )


def _available_index_name(indexes, base):
    candidate = base
    suffix = 1
    while candidate in indexes:
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


async def ensure_unique_sparse_id_index(collection):
    """Ensure unique ids, tolerating an already stricter unique id index.

    MongoDB rejects creating ``id_1`` again when its options differ. A unique,
    non-sparse index already enforces uniqueness for every present id, so it is
    compatible with this sparse contract and needs no replacement. Older
    non-unique or partial id indexes are replaced only after checking for
    duplicate id values.
    """
    indexes = await collection.index_information()
    matching = [
        (name, index)
        for name, index in indexes.items()
        if _key_pattern(index) == ID_INDEX_KEYS
    ]

    if any(_is_full_unique_id_index(index) for _, index in matching):
        return

    if matching:
        duplicates = await collection.aggregate([
            {"$match": {"id": {"$exists": True}}},
            {"$group": {"_id": "$id", "count": {"$sum": 1}}},
            {"$match": {"count": {"$gt": 1}}},
            {"$limit": 1},
        ]).to_list(length=1)
        if duplicates:
            raise RuntimeError(
                "Cannot migrate the document id index because duplicate id values exist"
            )
        for name, _ in matching:
            await collection.drop_index(name)

    indexes = await collection.index_information()
    options = {"unique": True, "sparse": True}
    if "id_1" in indexes and _key_pattern(indexes["id_1"]) != ID_INDEX_KEYS:
        options["name"] = _available_index_name(indexes, "rteq_id_unique_sparse")
    await collection.create_index("id", **options)

