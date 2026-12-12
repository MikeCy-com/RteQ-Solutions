"""Policy edits and validation must not silently overwrite a different revision."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_ai_policy_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

from fastapi import HTTPException
import pytest
import ai_settings as ai


def fake_store(monkeypatch):
    for name in ('admin','step_up','still_authorized','audit','rate_limit','settings'):
        monkeypatch.setattr(ai,name,AsyncMock(return_value={}))
    store=SimpleNamespace(ai_settings=AsyncMock(),ai_provider_configs=AsyncMock())
    store.ai_provider_configs.find_one.return_value={'id':'openai','revision':7,'encrypted_key':'invalid-test-data'}
    store.ai_settings.update_one.return_value=SimpleNamespace(modified_count=1)
    monkeypatch.setattr(ai,'db',store)
    return store


@pytest.mark.parametrize('provided',[{}, {'knowledge_only_enabled':False}, {'knowledge_only_enabled':True}])
def test_gateway_preserves_omitted_knowledge_mode(monkeypatch,provided):
    store=fake_store(monkeypatch)
    body=ai.GatewayEdit(current_password='test',current_code='123456',revision=9,
        active_provider='openai',enabled=False,daily_limit=10,max_output_tokens=500,timeout_seconds=30,**provided)
    asyncio.run(ai.set_gateway(body,{'id':'actor'}))
    values=store.ai_settings.update_one.await_args.args[1]['$set']
    assert values.get('knowledge_only_enabled') is provided.get('knowledge_only_enabled')
    assert not {'current_code','current_password','revision'} & set(values)
    assert 'current_password' not in ai.audit.await_args.kwargs['after']


def test_stale_failure_does_not_disable_new_provider(monkeypatch):
    store=fake_store(monkeypatch)
    store.ai_provider_configs.update_one.return_value=SimpleNamespace(matched_count=0)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ai.validate_provider('openai',{'id':'actor'}))
    assert error.value.status_code==409
    store.ai_settings.update_one.assert_not_awaited()

def test_learning_controls_require_super_admin_and_reset_is_explicit(monkeypatch):
    store=fake_store(monkeypatch)
    body=ai.GatewayEdit(current_password='test',current_code='123456',revision=9,
        active_provider='openai',enabled=False,daily_limit=10,max_output_tokens=500,timeout_seconds=30,
        learn_from_staff=True,website_faq_enabled=True,reset_learning=True)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ai.set_gateway(body,{'id':'actor','roles':['admin']}))
    assert error.value.status_code==403
    store.ai_settings.update_one.assert_not_awaited()
    asyncio.run(ai.set_gateway(body,{'id':'actor','roles':['super_admin']}))
    change=store.ai_settings.update_one.await_args.args[1]
    assert change['$unset']=={'public_signals':''}
    assert change['$set']['learn_from_staff'] and change['$set']['website_faq_enabled']
    assert 'reset_learning' not in change['$set']
