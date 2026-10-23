"""Pure wallet-ledger calculations for file-service reservation settlement."""


def outstanding_reserved_tokens(entries):
    """Return held tokens not yet released or captured for one order.

    Wallet capture records use a ``release`` entry when reserved tokens are
    consumed. Quote acceptance adds another ``hold`` entry, so this ledger
    calculation also handles revision quotes and included revisions without
    guessing from the order's current item states.
    """
    held = 0
    released = 0
    for entry in entries:
        kind = entry.get('type', entry.get('_id'))
        if kind not in ('hold', 'release'):
            continue
        amount = entry.get('amount_tokens', entry.get('total'))
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise ValueError('Reservation ledger contains an invalid token amount.')
        if kind == 'hold':
            held += amount
        else:
            released += amount
    if held <= 0:
        raise ValueError('Reservation ledger has no original order hold.')
    if released > held:
        raise ValueError('Reservation ledger releases exceed its holds.')
    return held - released


def cancel_file_order_item(item, cancelled_at, actor_user_id, reason):
    """Cancel active work while preserving any previously delivered output."""
    result = dict(item)
    requests = result.get('customer_revision_requests', [])
    requests = list(requests) if isinstance(requests, list) else []
    if requests and isinstance(requests[-1], dict):
        latest = requests[-1]
        if latest.get('status') in ('accepted', 'approved'):
            request = {**latest, 'status': 'cancelled', 'cancelled_at': cancelled_at,
                'cancelled_by': actor_user_id, 'cancellation_reason': reason}
            if latest.get('status') == 'accepted' and latest.get('billing_status') == 'reserved':
                request['billing_status'] = 'released'
            requests[-1] = request
            result['customer_revision_requests'] = requests
    result['state'] = 'fulfilled' if result.get('delivery_asset_id') else 'cancelled'
    return result
