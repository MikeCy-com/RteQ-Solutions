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
