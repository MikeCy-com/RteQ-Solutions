"""Optional application collections. No role changes, sample writes or user data in diagnostics."""
import asyncio
from pymongo.errors import PyMongoError, OperationFailure

INDEXES = {
    'shop_saved_carts': (
        ([('expires_at', 1)], {'expireAfterSeconds': 0, 'name': 'saved_cart_expiry'}),
        ([('owner_user_id', 1), ('updated', 1)], {'name': 'saved_cart_owner_idle'}),
    ),
    'workshop_jobs': (
        ([('id', 1)], {'unique': True}),
        ([('customer_id', 1), ('vehicle_id', 1), ('updated_at', -1)], {}),
        ([('customer_id', 1), ('status', 1), ('due', 1)], {}),
    ),
    'editor_recovery': (
        ([('expires_at', 1)], {'expireAfterSeconds': 0, 'name': 'editor_recovery_expiry'}),
    ),
}
ACTIONS = {'find', 'insert', 'update', 'listIndexes', 'createIndex'}
_unavailable = set()


def missing_access(auth_info, database, name):
    """The reviewed restricted policy assigns named collections, never database-wide data grants."""
    actions = set()
    for privilege in auth_info.get('authenticatedUserPrivileges', []):
        if privilege.get('resource') == {'db':database, 'collection':name}:
            actions.update(privilege.get('actions', []))
    required = ACTIONS | ({'remove'} if name == 'editor_recovery' else set())
    return not required <= actions


async def prepare_optional_storage(database, restricted):
    for name, specs in INDEXES.items():
        try:
            # Creating the first index also initializes an approved, empty collection.
            for keys, options in specs:
                await database[name].create_index(keys, **options)
        except OperationFailure as exc:
            if not restricted or exc.code != 13:
                raise
            # This feature remains disabled until its inventory is reviewed and startup repeats.
            _unavailable.add(name)
        else:
            _unavailable.discard(name)


def ensure_available(name):
    if name in _unavailable:
        from core import fail
        fail(503, 'STORAGE_NOT_READY', 'This feature is unavailable. Ask an administrator to check storage readiness.')


def valid_indexes(name, actual):
    def matches(keys, options, found):
        return (list(found.get('key', [])) == keys and not found.get('sparse')
                and 'partialFilterExpression' not in found and not found.get('hidden')
                and all(found.get(key) == value for key, value in options.items() if key != 'name'))
    return all(any(matches(keys, options, found) for found in actual.values()) for keys, options in INDEXES[name])


async def inspect_storage(database, restricted):
    auth = None
    if restricted:
        try:
            status = await database.command({'connectionStatus':1, 'showPrivileges':True})
            auth = status.get('authInfo', {})
            if 'authenticatedUserPrivileges' not in auth:
                return {name:'unknown' for name in INDEXES}
        except PyMongoError:
            return {name:'unknown' for name in INDEXES}

    async def check(name):
        if auth is not None and missing_access(auth, database.name, name):
            return 'access'
        if name in _unavailable:
            return 'restart'
        try:
            actual = await database[name].index_information()
        except OperationFailure as exc:
            return {13:'access', 26:'indexes'}.get(exc.code, 'unknown')
        except PyMongoError:
            return 'unknown'
        return 'ready' if valid_indexes(name, actual) else 'indexes'

    return dict(zip(INDEXES, await asyncio.gather(*(check(name) for name in INDEXES))))
