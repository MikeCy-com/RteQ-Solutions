"""Rate-limit public payment verification by existing, canonical payment record."""
from datetime import datetime, timezone, timedelta
from ipaddress import ip_address, ip_network
import re

POLL_COOLDOWN_SECONDS=30
PUBLIC_STATUS_IP_LIMIT=60
PROVIDER_STATUS_LIMIT=120


def status_client_key(host):
    try:
        address=ip_address(host)
    except (ValueError, TypeError):
        return 'unknown'
    if address.version==6 and address.ipv4_mapped:
        address=address.ipv4_mapped
    if address.version==6:
        return str(ip_network(f'{address}/64',strict=False))
    return str(address)


def valid_public_session_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,200}',value))


async def claim_provider_poll(collection,row,state_key,allowed_states,moment=None):
    """One atomic cooldown per stored record, regardless of redirect ID aliases."""
    if state_key not in ('status','payment_status'):
        raise ValueError('Unsupported payment state field.')
    if not row.get('id') or not row.get('provider_session_id') or row.get('provider') not in ('stripe','revolut'):
        return False
    if row.get(state_key) not in allowed_states:
        return False
    moment=moment or datetime.now(timezone.utc)
    result=await collection.update_one({
        'id':row['id'],
        'provider':row['provider'],
        'provider_session_id':row['provider_session_id'],
        state_key:row[state_key],
        '$or':[{'status_poll_after':{'$exists':False}},
               {'status_poll_after':{'$lte':moment}}],
    },{'$set':{'status_poll_after':moment+timedelta(seconds=POLL_COOLDOWN_SECONDS)}})
    return result.modified_count==1
