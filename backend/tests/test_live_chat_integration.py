"""Exercise ownership and history against the disposable replica set used in CI."""
import asyncio
import os
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient


@pytest.mark.parametrize('operation',['claim','reply'])
def test_chat_contention_and_private_history(operation,monkeypatch):
    import core
    import website_chat as chat
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client=AsyncIOMotorClient(uri)
        db=client['rteq_live_chat_test_'+uuid4().hex]
        monkeypatch.setattr(core,'db',db)
        monkeypatch.setattr(chat,'db',db)
        monkeypatch.setattr(chat,'learn_from_reply',AsyncMock())
        agents=[{'id':name,'roles':['customer_support'],'grants':['message.read','message.write']}
                for name in ('one','two')]
        customer={'id':'buyer','roles':['customer']}
        data={'id':'chat','user_id':'buyer','language':'en','category':'general','recipient_roles':['customer_support'],
              'assigned_user_id':None,'status':'waiting_agent','queued_at':'2026-01-01','updated_at':'2026-01-01'}
        claim=chat.ChatAssignment(action='claim',assignment_revision=0)
        reply=chat.AgentReply(request_id='same-retry-id',text='I can help.',assignment_revision=0)
        async def take(agent):
            if operation=='claim':
                return await chat.assign_chat('chat',claim,agent)
            return await chat.staff_reply('chat',reply,agent)
        try:
            await db.website_chats.insert_one(data.copy())
            await db.website_chats.insert_many([dict(data,id=str(i),status='bot',updated_at='2026-02-01') for i in range(125)])
            await db.website_chats.insert_one(dict(data,id='private',recipient_roles=['sales_rep']))
            await db.website_chat_messages.insert_many([
                {'id':f'm{i:03}','role':'user','chat_id':'chat','body':str(i),'source_ids':['private'],
                 'created_at':'2026-01-01'} for i in range(185)])
            await db.website_chat_messages.insert_one({'id':'other','chat_id':'private','created_at':'2025'})
            await db.website_chat_reads.create_index([('user_id',1),('chat_id',1)],unique=True)
            await db.create_collection('audit_events')
            queue=await chat.staff_chats(agents[0],'waiting_agent')
            assert [row['id'] for row in queue]==['chat']
            assert len(await chat.staff_chats(agents[0],'all',120))==6
            with pytest.raises(HTTPException) as denied:
                await take(dict(agents[0],denials=['message.write']))
            assert denied.value.status_code==403
            results=await asyncio.gather(*(take(agent) for agent in agents),return_exceptions=True)
            assert sum(isinstance(result,dict) for result in results)==1,results
            loser=next(r for r in results if not isinstance(r,dict))
            assert isinstance(loser,HTTPException) and loser.status_code in (403,409)
            saved=await db.website_chats.find_one({'id':'chat'})
            winner=next(a for a in agents if a['id']==saved['assigned_user_id'])
            assert saved['status']=='human' and saved['assignment_revision']==1
            assert not await chat.staff_chats(winner,'waiting_agent')
            assert [r['id'] for r in await chat.staff_chats(winner,'mine')]==['chat']
            if operation=='claim':
                reply.assignment_revision=1
            first=await chat.staff_reply('chat',reply,winner)
            assert await chat.staff_reply('chat',reply,winner)==first
            assert await db.website_chat_messages.count_documents({'role':'agent'})==1
            assert await db.audit_events.count_documents({'action':'website_chat.agent_replied'})==1
            chat.learn_from_reply.assert_awaited_once()
            assert not (await chat.staff_chat_read('chat',winner,through='old'))['ok']
            page=await chat.account_chat_detail('chat',customer)
            assert page['has_earlier'] and len(page['messages'])==180 and page['messages'][-1]==first
            assert 'source_ids' not in str(page) and 'assigned_user_id' not in page['chat'] and 'agent_id' not in first
            older=await chat.account_chat_detail('chat',customer,before=page['messages'][0]['id'])
            assert not older['has_earlier']
            assert [m['body'] for m in (older['messages']+page['messages'])[:-1]]==[str(i) for i in range(185)]
            with pytest.raises(HTTPException) as wrong:
                await chat.account_chat_detail('chat',customer,before='other')
            assert wrong.value.status_code==404
            await chat.assign_chat('chat',chat.ChatAssignment(action='release',assignment_revision=1),winner)
            with pytest.raises(HTTPException) as stale:
                await chat.staff_reply('chat',chat.AgentReply(text='Stale',assignment_revision=1),winner)
            assert stale.value.status_code==409
            assert await db.website_chat_messages.count_documents({'role':'agent'})==1
            assert (await chat.staff_chats(winner,'waiting_agent'))[0]['assignment_revision']==2
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())
