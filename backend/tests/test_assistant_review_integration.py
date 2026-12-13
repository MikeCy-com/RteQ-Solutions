"""Queue results and the Super Admin report must match, without exposing messages."""
import asyncio
import os
from uuid import uuid4

import pytest
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient


def test_ai_review_and_monitoring_scope(monkeypatch):
    import core
    import ai_settings
    import ai_knowledge
    from knowledge_store import snapshot,content_hash
    uri=os.environ.get('RTEQ_TEST_MONGO_URI')
    if not uri:
        pytest.skip('Requires the disposable CI replica set')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def verify():
        client=AsyncIOMotorClient(uri)
        db=client['rteq_assistant_review_'+uuid4().hex]
        for module in (core,ai_settings,ai_knowledge):
            monkeypatch.setattr(module,'db',db)
        root={'id':'root','roles':['super_admin'],'_session':{'mfa_verified':True}}
        writer={'id':'writer','roles':['editor'],'grants':['knowledge.write']}
        try:
            draft={'title':'Article','category':'Help','visibility':'customer','language':'en','updated_at':core.now(),
                   'content':'Approved public version','customer_id':None,'status':'draft','revision':2}
            live=snapshot(draft)
            approved={'approved_snapshot':live,'website_visible':True,
                      'ai_approval':{'state':'approved','content_hash':content_hash(live),'approved_at':'2020-01-01'}}
            await db.knowledge_articles.insert_many([
                dict(draft,id='a',resolution_origin={'review':True}),
                dict(draft,id='b',title='Modified',translations={'el':{'title':'Οδηγός 1.2'}},**approved),
                dict(draft,id='c',visibility='customer_specific',customer_id='private'),
                dict(draft,id='d',visibility='internal'),
                dict(draft,id='e',status='published')])
            async def queue(key,**kwargs):
                return await ai_knowledge.list_articles(user=writer,queue=key,**kwargs)
            assert [r['id'] for r in await queue('pending')]==['a','b']
            assert [r['id'] for r in await queue('pending',limit=1,skip=1)]==['b']
            assert [r['id'] for r in await queue('resolutions')]==['a']
            assert [r['id'] for r in await queue('due')]==['b']
            assert [r['id'] for r in await queue('changes')]==['b']
            assert (await queue('all',q='1.2'))[0]['approved_snapshot']['title']=='Article'
            assert not await queue('all',q='.*')
            await db.website_chats.insert_many([{'status':'waiting_agent','queued_at':'2020-01-01'},
                {'status':'waiting_agent'},{'status':'human','assigned_user_id':'private'}])
            msg={'role':'assistant','created_at':core.now(),'body':'never-return','mode':'handoff','escalation':'requested'}
            await db.website_chat_messages.insert_many([dict(msg,language='en',guide_language='ro'),
                dict(msg,language='never-return'),dict(msg,mode='guided',language='el')])
            report=await ai_settings.insights(root)
            assert report['review']=={'pending':3,'changes':1,'resolutions':1,'due':1}
            assert report['awaiting_agent']==2 and report['waiting_15m']==1 and report['assigned']==1
            assert report['languages']=={'ro':{'answers':1,'handoffs':1},'el':{'answers':1,'handoffs':0}}
            assert 'never-return' not in str(report) and 'private' not in str(report)
            assert not (await ai_settings.insights(dict(root,denials=['knowledge.write'])))['review']
            with pytest.raises(HTTPException) as denied:
                await ai_settings.insights(dict(root,roles=['admin'],grants=['ai.manage','settings.write']))
            assert denied.value.status_code==403
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(verify())
