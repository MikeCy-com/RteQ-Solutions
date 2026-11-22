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
