"""Read-only shop order progress. An issue receipt is not a live entitlement check."""
from datetime import datetime


def _timestamp(value):
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).isoformat()
        except ValueError:
            pass
    return None


def order_progress(order):
    grants = order.get('license_grants') or []
    if not grants:
        return None
    receipts = {r['grant_key']: r for r in order.get('license_fulfilments') or []
                if isinstance(r, dict) and isinstance(r.get('grant_key'), str)}
    corrections = {r['grant_key']: r for r in order.get('license_refund_corrections') or []
                   if isinstance(r, dict) and isinstance(r.get('grant_key'), str)}
    payment = order.get('payment_status')
    entries = []
    for grant in grants:
        if not isinstance(grant, dict) or not isinstance(grant.get('key'), str):
            continue
        receipt = receipts.get(grant['key'])
        correction = corrections.get(grant['key'])
        entry = {'name': grant.get('name') if isinstance(grant.get('name'), str) else '',
                 'device': grant.get('requires_tool') is True}
        if correction:
            entry.update(state='corrected', at=_timestamp(correction.get('corrected_at')))
        elif payment in ('refunded', 'partially_refunded'):
            entry['state'] = 'refund'
        elif payment != 'paid':
            entry['state'] = 'payment' if payment == 'pending' else 'unpaid'
        elif receipt:
            entry.update(state='renewed' if receipt.get('renew_license_id') else 'issued',
                         at=_timestamp(receipt.get('fulfilled_at')), ends_at=_timestamp(receipt.get('ends_at')))
        else:
            entry['state'] = 'pending'
        entries.append(entry)
    if not entries:
        return None
    if payment in ('refunded', 'partially_refunded'):
        state = 'refund'
    elif payment != 'paid':
        state = 'payment' if payment == 'pending' else 'unpaid'
    else:
        done = sum(item['state'] in ('issued', 'renewed') for item in entries)
        state = 'complete' if done == len(entries) else 'partial' if done else 'pending'
    return {'state': state, 'entries': entries}


def activation_filter(queue):
    conditions = {'payment_status': 'paid', 'license_grants.0': {'$exists': True},
                  'license_fulfilment_status': {'$in': ['awaiting_activation', 'partially_fulfilled']}}
    if queue == 'review':
        conditions['license_auto_review_required'] = True
    elif queue == 'complete':
        conditions['license_fulfilment_status'] = 'completed'
    elif queue != 'pending':
        raise ValueError('Unknown activation queue')
    return conditions
