"""One device-specific technical coverage rule for the portal and support form."""

UNAVAILABLE = ('inactive', 'retired', 'transferred')


def technical_query(cid, tool):
    return {'customer_id': cid, 'tool_id': tool, 'type': {'$in': ['support', 'Support']},
            'issuer': {'$ne': 'manufacturer'}, 'migrated_to': {'$exists': False},
            '$or': [{'categories': {'$exists': False}}, {'categories': 'technical'}]}


def support_state(row, at):
    status = row.get('status')
    start, end = row.get('starts_at'), row.get('ends_at')
    if status == 'active' and start and end and end > at:
        return 'active' if start <= at else 'scheduled'
    if status == 'suspended':
        return 'suspended'
    if status == 'expired' or (status == 'active' and end and end <= at):
        return 'expired'
    return 'missing'


async def add_device_coverage(db, cid, rows, at):
    """Batch by current page, with the same priority order as tool_coverage."""
    tools = {row['id']: row for row in rows}
    selectable = [key for key, row in tools.items() if row.get('status') not in UNAVAILABLE]
    for row in rows:
        row['support_license_status'] = 'unavailable' if row.get('status') in UNAVAILABLE else 'missing'
    fields = {'_id': 0, 'tool_id': 1, 'starts_at': 1, 'ends_at': 1, 'status': 1}
    priority = {'active': 4, 'scheduled': 3, 'suspended': 2, 'expired': 1, 'missing': 0}
    if not selectable:
        return
    async for licence in db.entitlements.find(technical_query(cid, {'$in': selectable}), fields):
        row = tools.get(licence.get('tool_id'))
        if not row or row.get('status') in UNAVAILABLE:
            continue
        state = support_state(licence, at)
        previous = row['support_license_status']
        if priority[state] < priority[previous]:
            continue
        if state == previous and state == 'active' and licence['ends_at'] <= row['support_until']:
            continue
        row['support_license_status'] = state
        if state == 'active':
            row['support_until'] = licence['ends_at']
