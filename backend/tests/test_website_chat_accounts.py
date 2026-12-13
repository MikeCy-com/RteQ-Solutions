"""Authenticated chat history ownership and consent regression coverage."""
import os,asyncio,inspect
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_chat_account_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
import website_chat

def test_logged_in_chat_must_confirm_recording_consent():
    with pytest.raises(ValidationError):
        website_chat.AccountChatStart(language='en',privacy_accepted=False)
    assert website_chat.AccountChatStart(language='el',privacy_accepted=True).language=='el'

def test_account_chat_history_is_user_id_scoped_and_does_not_match_email(monkeypatch):
    class Chats:
        async def find_one(self,filter,projection):
            assert filter=={'id':'thread-1','user_id':'account-a'}
            assert projection.get('token_hash')==0
            return {'id':'thread-1','user_id':'account-a'} if filter['user_id']=='account-a' else None
    monkeypatch.setattr(website_chat,'db',SimpleNamespace(website_chats=Chats()))
    row=asyncio.run(website_chat.account_owned_chat('thread-1',{'id':'account-a'}))
    assert row['user_id']=='account-a'

def test_cross_account_chat_is_not_revealed_even_if_email_matches(monkeypatch):
    class Chats:
        async def find_one(self,filter,projection):return None
    monkeypatch.setattr(website_chat,'db',SimpleNamespace(website_chats=Chats()))
    with pytest.raises(HTTPException) as error:
        asyncio.run(website_chat.account_owned_chat('private-thread',{'id':'different-account','email':'same@example.com'}))
    assert error.value.status_code==404

@pytest.mark.parametrize('name',['account_chats','account_chat_detail','start_account_chat','send_account_chat','account_key_quote'])
def test_all_account_chat_routes_require_authentication(name):
    endpoint=getattr(website_chat,name)
    param=inspect.signature(endpoint).parameters['user']
    assert param.default.dependency is website_chat.current_user


@pytest.mark.parametrize('question,language',[
    ('how to use this portal?', 'en'),
    ('Are you able to help me use my workshop.', 'en'),
    ('Πώς χρησιμοποιώ την πύλη μου;', 'el'),
])
def test_workshop_navigation_respects_gateway_and_account(monkeypatch,question,language):
    from unittest.mock import AsyncMock
    user={'roles':['customer'],'account_type':'business','business_approval_state':'approved'}
    settings=AsyncMock()
    settings.find_one.return_value={'knowledge_only_enabled':True}
    monkeypatch.setattr(website_chat,'db',SimpleNamespace(ai_settings=settings))
    monkeypatch.setattr(website_chat,'settings_view',AsyncMock(return_value={'enabled':True}))
    answer,handoff,links,sources=asyncio.run(website_chat.auto_answer(question,language,account=user))
    assert not handoff and not sources
    assert ('προφίλ' if language=='el' else 'profile') in answer
    assert [link['path'] for link in links]==['/portal/tools','/portal/support','/portal/files']
    for restricted in (None,dict(user,account_type='individual'),dict(user,business_approval_state='pending')):
        assert website_chat.workshop_guide(question,language,restricted) is None
    assert website_chat.workshop_guide(question+' reset password',language,user) is None
    settings.find_one.return_value={'enabled':False,'knowledge_only_enabled':False}
    assert asyncio.run(website_chat.auto_answer(question,language,account=user))[1]
    settings.find_one.return_value={'enabled':True}
    assert asyncio.run(website_chat.auto_answer(question+' ECU',language,account=user))[1]
