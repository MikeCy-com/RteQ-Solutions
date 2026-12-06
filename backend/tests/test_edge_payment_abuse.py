"""Offline regressions for reverse-proxy trust and public payment polling."""
import asyncio
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from proxy_policy import trusted_proxy_ips
from payment_status_policy import (
    claim_provider_poll,status_client_key,valid_public_session_id,
    POLL_COOLDOWN_SECONDS,
)

@pytest.mark.parametrize('raw',[
    '*','172.16.0.0/12','0.0.0.0','::','224.0.0.1','host.example',
    '','127.0.0.1,','fe80::1%eth0','1.2.3.4,'*8+'1.2.3.4',
])
def test_proxy_rejects_wildcard_network_and_invalid_peers(raw):
    with pytest.raises(ValueError):trusted_proxy_ips(raw)

def test_proxy_exact_addresses_only():
    assert trusted_proxy_ips(' 172.18.0.2,127.0.0.1,172.18.0.2 ')=='172.18.0.2,127.0.0.1'

def test_ipv6_abuse_budget_is_shared_by_subnet():
    assert status_client_key('2001:db8:1:2::1')==status_client_key('2001:db8:1:2::ff')
    assert status_client_key('2001:db8:1:2::1')!=status_client_key('2001:db8:1:3::1')
    assert status_client_key('::ffff:192.0.2.7')=='192.0.2.7'
    assert status_client_key(None)=='unknown'

@pytest.mark.parametrize('value',['cs_test_A123','cs_live_X-y','4a6b-1234'])
def test_session_identifier_accepts_supported_redirect_ids(value):
    assert valid_public_session_id(value)

@pytest.mark.parametrize('value',['','a'*201,'a/b','a?b','a b','<invalid>',None])
def test_invalid_session_identifier(value):
    assert not valid_public_session_id(value)

NOW=datetime(2026,11,25,12,tzinfo=timezone.utc)
ROW={'id':'canonical','provider':'revolut','provider_session_id':'provider-id','status':'open'}

def test_atomic_claim_uses_canonical_record_and_current_state():
    collection=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)))
    assert asyncio.run(claim_provider_poll(collection,ROW,'status',('open',),NOW))
    query,update=collection.update_one.await_args.args
    assert query=={'id':'canonical','provider':'revolut','provider_session_id':'provider-id','status':'open',
                   '$or':[{'status_poll_after':{'$exists':False}},{'status_poll_after':{'$lte':NOW}}]}
    assert update=={'$set':{'status_poll_after':NOW+timedelta(seconds=POLL_COOLDOWN_SECONDS)}}

def test_concurrent_or_recent_claim_does_not_retrieve_provider():
    collection=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=0)))
    assert not asyncio.run(claim_provider_poll(collection,ROW,'status',('open',),NOW))

@pytest.mark.parametrize('changes',[{'status':'paid'},{'provider_session_id':None},{'provider':'unknown'}])
def test_closed_or_unconfigured_payment_never_claims(changes):
    collection=SimpleNamespace(update_one=AsyncMock())
    assert not asyncio.run(claim_provider_poll(collection,{**ROW,**changes},'status',('open',),NOW))
    collection.update_one.assert_not_awaited()

@pytest.mark.parametrize('filename',['docker-compose.yml','docker-compose.hostinger.yml'])
def test_edge_budget_and_webhooks_do_not_share_router(filename):
    source=(Path(__file__).resolve().parents[2]/filename).read_text()
    assert 'RTEQ_TRUSTED_PROXY_IPS: ${RTEQ_TRUSTED_PROXY_IPS:?' in source
    assert '172.16.0.0/12,127.0.0.1' not in source
    assert 'routers.rteq-api.middlewares=rteq-api-rate,rteq-api-concurrency' in source
    assert 'rteq-api-rate.ratelimit.average=30' in source
    assert 'rteq-api-concurrency.inflightreq.amount=64' in source
    assert 'routers.rteq-payment-webhooks.priority=120' in source
    assert 'Path(`/api/stripe/webhook`) || Path(`/api/revolut/webhook`)' in source
    assert 'Method(`POST`)' in source
    assert 'routers.rteq-payment-webhooks.service=rteq-api' in source
    assert 'routers.rteq-payment-webhooks.middlewares=rteq-webhook-rate,rteq-webhook-concurrency' in source
    assert 'rteq-webhook-rate.ratelimit.average=60' in source
    assert 'rteq-webhook-concurrency.inflightreq.amount=32' in source
    assert 'ratelimit.sourcecriterion.requestheadername' not in source
