"""Compatibility migration from one stock count per item to per-location counts."""


def index_keys(spec):
    return [tuple(pair) for pair in spec.get('key', [])]


async def ensure_stock_location_index(collection):
    """Replace the legacy unique stock_key index without touching unrelated indexes."""
    base_name = 'inventory_stock_location_unique'
    expected_keys = [('stock_key', 1), ('location_id', 1)]
    indexes = await collection.index_information()
    target_exists = False
    for name, spec in indexes.items():
        if name == '_id_':
            continue
        if index_keys(spec) == [('stock_key', 1)] and spec.get('unique'):
            await collection.drop_index(name)
        elif index_keys(spec) == expected_keys:
            compatible = spec.get('unique') and not spec.get('sparse') and not spec.get('partialFilterExpression')
            if compatible:
                target_exists = True
            else:
                # This exact key pattern is ours to replace; unlike a same-name
                # index on other fields, it cannot be an unrelated application index.
                await collection.drop_index(name)

    if not target_exists:
        indexes = await collection.index_information()
        name = base_name
        suffix = 1
        while name in indexes:
            name = f'{base_name}_{suffix}'
            suffix += 1
        await collection.create_index(expected_keys, unique=True, name=name)
