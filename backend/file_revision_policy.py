"""Pure state checks for customer requested file-service revisions."""

OPEN_CUSTOMER_REVISION_STATUSES = frozenset({
    'pending', 'approved', 'awaiting_quote', 'quote_issued', 'accepted',
})


def customer_revision_request_is_open(item):
    requests = item.get('customer_revision_requests', [])
    if not isinstance(requests, list) or not requests or not isinstance(requests[-1], dict):
        return False
    return requests[-1].get('status') in OPEN_CUSTOMER_REVISION_STATUSES


def quote_version_matches(request, quote_version):
    stored_version = request.get('quote_version') if isinstance(request, dict) else None
    return (isinstance(quote_version, int) and not isinstance(quote_version, bool)
        and isinstance(stored_version, int) and not isinstance(stored_version, bool)
        and quote_version == stored_version)
