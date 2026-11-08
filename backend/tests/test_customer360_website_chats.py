"""Account-owned website chats appear in customer360 only with scoped message permissions."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_website_chat_profile_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import pytest
from fastapi import HTTPException
import customer360_communications as c360

def test_website_chat_profile_list_is_scoped_to_requested_customer(monkeypatch):
 calls=[]
 async def authorize(user,cid,permission):
    calls.append(('permission',user['id'],cid,permission))
 class Cursor:
    def sort(self,*_):return self
    def limit(self,*_):return self
    async def to_list(self,n):return [{'id':'chat-1','user_id':'user-1','customer_id':'cust-1'}]
 class Collection:
    def find(self,filter,projection):
        calls.append(('filter',filter,projection))
        return Cursor()
 monkeypatch.setattr(c360,'authorize',authorize)
 monkeypatch.setattr(c360,'db',SimpleNamespace(website_chats=Collection()))
 result=asyncio.run(c360.customer_website_chats('cust-1',{'id':'admin-1'}))
 assert result['conversations'][0]['id']=='chat-1'
 assert ('permission','admin-1','cust-1','message.read') in calls
 assert calls[1][1]=={'customer_id':'cust-1','user_id':{'$type':'string'}}

def test_website_chat_profile_detail_never_returns_cross_customer_thread(monkeypatch):
 async def authorize(user,cid,permission):pass
 class Collection:
    async def find_one(self,filter,projection):
        assert filter=={'id':'chat-other','customer_id':'cust-1','user_id':{'$type':'string'}}
        return None
 monkeypatch.setattr(c360,'authorize',authorize)
 monkeypatch.setattr(c360,'db',SimpleNamespace(website_chats=Collection()))
 with pytest.raises(HTTPException) as failure:
    asyncio.run(c360.customer_website_chat_detail('cust-1','chat-other',{'id':'admin-1'}))
 assert failure.value.status_code==404
