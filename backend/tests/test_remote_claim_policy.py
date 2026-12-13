"""Remote-assistance claims must not take over another technician's session."""
import asyncio
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_remote_claim_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import remote_workflow


class Authorizations:
    def __init__(self,row,matched=True):
        self.row=dict(row)
        self.matched=matched
        self.query=None
        self.update=None
        self.calls=0

    async def update_one(self,query,update):
        self.calls+=1
        self.query=query
        self.update=update
        return SimpleNamespace(matched_count=int(self.matched),modified_count=int(self.matched))


def claim_setup(monkeypatch,remote):
    authorizations=Authorizations(remote)
    user={'id':'tech-one','name':'Technician One','roles':['technician']}
    seen=[]

    async def require(_user,_capability):return None
    async def scoped_rows(_user,domain,capability,query,count):
        assert domain=='remote_authorizations'
        assert capability=='remote.read'
        assert query=={'id':remote['id']}
        return [dict(remote)]
    async def get_remote(_user,_id):return {'id':remote['id'],'state':'assigned'}
    async def audit(*args,**kwargs):seen.append(args)

    monkeypatch.setattr(remote_workflow,'db',SimpleNamespace(remote_authorizations=authorizations))
    monkeypatch.setattr(remote_workflow,'require',require)
    monkeypatch.setattr(remote_workflow,'scoped_rows',scoped_rows)
    monkeypatch.setattr(remote_workflow,'get_remote',get_remote)
    monkeypatch.setattr(remote_workflow,'audit',audit)
    return user,authorizations,seen


def test_unassigned_request_claimed_once_with_consent(monkeypatch):
    remote={'id':'remote-1','state':'ready','technician_id':None,'revoked_at':None,'consented_at':'2026-11-23T00:00:00+00:00'}
    user,col,audits=claim_setup(monkeypatch,remote)
    result=asyncio.run(remote_workflow.remote_claim('remote-1',user))
    assert result['state']=='assigned'
    assert col.calls==1
    assert col.query['technician_id'] is None
    assert col.query['revoked_at'] is None
    assert col.update['$set']['technician_id']=='tech-one'
    assert audits


def test_claim_cannot_replace_other_assigned_technician(monkeypatch):
    remote={'id':'remote-1','state':'assigned','technician_id':'tech-other','revoked_at':None,'consented_at':'2026-11-23T00:00:00+00:00'}
    user,col,_=claim_setup(monkeypatch,remote)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(remote_workflow.remote_claim('remote-1',user))
    assert exc.value.status_code==409
    assert col.calls==0


def test_claim_denied_if_revoked_or_no_consent(monkeypatch):
    for state,consent,revoked in [('ready',None,None),('revoked','2026-11-23T00:00:00+00:00','2026-11-23T00:10:00+00:00')]:
        remote={'id':'remote-1','state':state,'technician_id':None,'revoked_at':revoked,'consented_at':consent}
        user,col,_=claim_setup(monkeypatch,remote)
        with pytest.raises(HTTPException) as exc:
            asyncio.run(remote_workflow.remote_claim('remote-1',user))
        assert exc.value.status_code==409
        assert col.calls==0


def test_claim_rejects_race_without_duplicate_audit(monkeypatch):
    remote={'id':'remote-1','state':'ready','technician_id':None,'revoked_at':None,'consented_at':'2026-11-23T00:00:00+00:00'}
    user,col,audits=claim_setup(monkeypatch,remote)
    col.matched=False
    with pytest.raises(HTTPException) as exc:
        asyncio.run(remote_workflow.remote_claim('remote-1',user))
    assert exc.value.status_code==409
    assert audits==[]


def test_admin_reassignment_requires_mfa_and_revalidates_scope(monkeypatch):
    remote={'id':'remote-1','state':'assigned','technician_id':'tech-old',
            'revoked_at':None,'consented_at':'2026-11-23T00:00:00+00:00'}
    async def require(*args,**kwargs):return None
    async def scoped_rows(*args,**kwargs):return [remote]
    async def get_remote(*args,**kwargs):return {'state':'assigned','technician_id':'tech-new'}
    async def audit(*args,**kwargs):pass
    class TechUsers:
        async def find_one(self,query,projection):
            assert query['id']=='tech-new'
            assert query['status']=='active'
            return {'id':'tech-new','name':'Tech New','roles':['technician']}
    col=Authorizations(remote)
    monkeypatch.setattr(remote_workflow,'db',SimpleNamespace(remote_authorizations=col,users=TechUsers()))
    monkeypatch.setattr(remote_workflow,'require',require)
    monkeypatch.setattr(remote_workflow,'scoped_rows',scoped_rows)
    monkeypatch.setattr(remote_workflow,'get_remote',get_remote)
    monkeypatch.setattr(remote_workflow,'audit',audit)
    monkeypatch.setattr(remote_workflow,'permissions',lambda actor:{'remote.start'})
    body=remote_workflow.RemoteAssignment(technician_user_id='tech-new',reason='Shift handover')
    user={'id':'manager','roles':['admin'],'_session':{'mfa_verified':False}}
    with pytest.raises(HTTPException) as err:
        asyncio.run(remote_workflow.remote_assign('remote-1',body,user))
    assert err.value.status_code==403
    assert col.calls==0
    user['_session']['mfa_verified']=True
    result=asyncio.run(remote_workflow.remote_assign('remote-1',body,user))
    assert result['technician_id']=='tech-new'
    assert col.query['technician_id']=='tech-old'
    assert col.update['$set']['technician_id']=='tech-new'


def test_admin_remote_assignment_race_and_nonmanager_denied(monkeypatch):
    remote={'id':'remote-1','state':'ready','technician_id':None,
            'revoked_at':None,'consented_at':'2026-11-23T00:00:00+00:00'}
    async def require(*args,**kwargs):return None
    async def scoped_rows(*args,**kwargs):return [remote]
    class TechUsers:
        async def find_one(self,*args,**kwargs):
            return {'id':'tech-new','name':'Tech New','roles':['technician']}
    col=Authorizations(remote,matched=False)
    monkeypatch.setattr(remote_workflow,'db',SimpleNamespace(remote_authorizations=col,users=TechUsers()))
    monkeypatch.setattr(remote_workflow,'require',require)
    monkeypatch.setattr(remote_workflow,'scoped_rows',scoped_rows)
    monkeypatch.setattr(remote_workflow,'permissions',lambda actor:{'remote.start'})
    body=remote_workflow.RemoteAssignment(technician_user_id='tech-new',reason='Available expert')
    user={'id':'manager','roles':['technician'],'_session':{'mfa_verified':True}}
    with pytest.raises(HTTPException) as err:
        asyncio.run(remote_workflow.remote_assign('remote-1',body,user))
    assert err.value.status_code==403
    assert col.calls==0
    user['roles']=['admin']
    with pytest.raises(HTTPException) as err:
        asyncio.run(remote_workflow.remote_assign('remote-1',body,user))
    assert err.value.status_code==409
    assert col.calls==1


def test_remote_controls_respect_scope_and_direct_membership(monkeypatch):
    from unittest.mock import AsyncMock
    customers=SimpleNamespace(distinct=AsyncMock(side_effect=[['own','shared','dealer'],['own','dealer']]))
    monkeypatch.setattr(remote_workflow,'db',SimpleNamespace(customers=customers))
    async def scope(user,permission):
        return {'scope':permission}
    monkeypatch.setattr(remote_workflow,'customer_scope',scope)
    user={'id':'member','roles':['dealer'],'customer_ids':['own','shared']}
    assert asyncio.run(remote_workflow.remote_access(user))=={
        'request':['own','dealer'],'consent':['own','shared']}
    first,second=[call.args[1]['$and'] for call in customers.distinct.call_args_list]
    assert first[:2]==[{'scope':'remote.read'},{'scope':'remote.write'}]
    assert second==[{'scope':'support.read'},{'scope':'support.write'},
                    {'id':{'$in':['own','shared','dealer']}}]
    for denied in (dict(user,denials=['remote.write']),dict(user,roles=['technician'])):
        assert asyncio.run(remote_workflow.remote_access(denied))=={'request':[],'consent':[]}
    assert customers.distinct.await_count==2
