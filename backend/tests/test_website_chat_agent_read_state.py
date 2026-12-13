"""Staff's own chat reply must not turn an answered website conversation unread."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_website_chat_agent_read_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import website_chat as chat

def mocks(monkeypatch,fail_read=False):
    messages=[];updates=[];reads=[]
    async def staff_chat(*args,**kwargs):
        return {'id':'chat-1','language':'en','status':'human'}
    async def audit(*args,**kwargs):return None
    async def transaction(callback):return await callback(None)
    monkeypatch.setattr(chat,'chat_transaction',transaction)
    monkeypatch.setattr(chat,'staff_chat',staff_chat)
    monkeypatch.setattr(chat,'audit',audit)
    monkeypatch.setattr(chat,'now',lambda:'2026-11-25T14:22:00+00:00')
    class Messages:
        async def insert_one(self,row,session=None):messages.append(row)
    class Chats:
        async def update_one(self,q,update,session=None):
            updates.append(update)
            return SimpleNamespace(matched_count=1)
    class Reads:
        async def update_one(self,q,update,upsert=False):
            if fail_read:raise RuntimeError('temporary read marker failure')
            assert upsert is True
            reads.append((q,update))
    monkeypatch.setattr(chat,'db',SimpleNamespace(
        website_chat_messages=Messages(),website_chats=Chats(),
        website_chat_reads=Reads()))
    return messages,updates,reads


def test_agent_outgoing_message_is_marked_read_at_same_timestamp(monkeypatch):
    messages,updates,reads=mocks(monkeypatch)
    out=asyncio.run(chat.staff_reply('chat-1',
        chat.AgentReply(text='We will help with this issue.'),
        {'id':'agent-1','name':'RTEQ Agent'}))
    assert out['body']=='We will help with this issue.'
    assert len(messages)==1
    assert len(reads)==1
    assert reads[0][0]=={'chat_id':'chat-1','user_id':'agent-1'}
    assert reads[0][1]['$max']['read_at']==updates[0]['$set']['last_message_at']


def test_chat_read_marker_outage_cannot_make_sent_reply_fail_and_invite_duplicates(monkeypatch):
    messages,updates,reads=mocks(monkeypatch,fail_read=True)
    out=asyncio.run(chat.staff_reply('chat-1',
        chat.AgentReply(text='Your reply was received.'),
        {'id':'agent-1','name':'RTEQ Agent'}))
    assert out['body']=='Your reply was received.'
    assert len(messages)==1
    assert len(updates)==1
    assert reads==[]
