"""Dashboard last-visit counts are real, staff-scoped and not reset on refresh."""
import asyncio
import os
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_operations_away_briefing_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import admin

class VisitCollection:
    def __init__(self):self.rows={}
    async def find_one(self,query,projection):
        assert set(query)=={'_id'}
        return self.rows.get(query['_id'])
    async def update_one(self,query,update,upsert=False):
        assert upsert is True
        assert set(query)=={'_id'}
        assert 'last_opened_at' in update['$max']
        old=self.rows.get(query['_id'],{}).get('last_opened_at','')
        saved=max(old,update['$max']['last_opened_at'])
        self.rows[query['_id']]={'_id':query['_id'],'last_opened_at':saved}
        return SimpleNamespace(modified_count=1)

class CountCollection:
    def __init__(self,count):self.count=count;self.queries=[]
    async def count_documents(self,query):
        self.queries.append(query)
        return self.count

def setup(monkeypatch,perms,roles=['admin']):
    checks=[]
    async def require(user,perm):
        checks.append(('require',perm))
        if perm not in perms:raise HTTPException(status_code=403)
    async def scoped(user,perm=None):
        checks.append(('scope',perm))
        return {'scope':'allowed-customer'}
    async def ids(scope):return ['customer-1']
    timestamps=iter([
        '2026-11-25T08:00:00+00:00',
        '2026-11-25T14:00:00+00:00'
    ])
    monkeypatch.setattr(admin,'require',require)
    monkeypatch.setattr(admin,'staff',lambda user:'admin' in user['roles'] or 'technician' in user['roles'])
    monkeypatch.setattr(admin,'permissions',lambda user:set(perms))
    monkeypatch.setattr(admin,'customer_scope',scoped)
    monkeypatch.setattr(admin,'_operation_customer_ids',ids)
    monkeypatch.setattr(admin,'now',lambda:next(timestamps))
    visits=VisitCollection()
    tickets=CountCollection(3)
    files=CountCollection(2)
    enquiries=CountCollection(4)
    monkeypatch.setattr(admin,'db',SimpleNamespace(dashboard_visits=visits,
        tickets=tickets,file_orders=files,contact_enquiries=enquiries))
    return SimpleNamespace(visits=visits,tickets=tickets,files=files,
        enquiries=enquiries,checks=checks,user={'id':'staff-1','roles':roles})

def test_first_visit_has_no_fabricated_since_counts(monkeypatch):
    c=setup(monkeypatch,{'customer.read','support.read','file.read','message.read'})
    first=asyncio.run(admin.dashboard_visit(c.user))
    assert first['has_previous_visit'] is False
    assert first['since'] is None
    assert first['support_new_open'] is None
    assert first['files_new_open'] is None
    assert first['website_unread_new'] is None
    assert c.tickets.queries==[]
    assert c.files.queries==[]
    assert c.enquiries.queries==[]

def test_second_visit_counts_open_requests_since_saved_time(monkeypatch):
    c=setup(monkeypatch,{'customer.read','support.read','file.read','message.read'})
    asyncio.run(admin.dashboard_visit(c.user))
    second=asyncio.run(admin.dashboard_visit(c.user))
    assert second['has_previous_visit'] is True
    assert second['since']=='2026-11-25T08:00:00+00:00'
    assert second['support_new_open']==3
    assert second['files_new_open']==2
    assert second['revisions_new_open']==2
    assert second['website_unread_new']==4
    ticket_query=c.tickets.queries[0]
    assert ticket_query['customer_id']=={'$in':['customer-1']}
    assert ticket_query['created_at']=={
        '$gt':'2026-11-25T08:00:00+00:00',
        '$lte':'2026-11-25T14:00:00+00:00'
    }
    assert ticket_query['status']=={'$nin':['resolved','closed']}
    file_query=c.files.queries[0]
    assert file_query['status']['$in'] and 'revision_requested' in file_query['status']['$in']
    assert 'submitted_at' in str(file_query)
    assert c.enquiries.queries[0]['read_at']=={'$exists':False}

def test_technician_counts_only_assigned_work_and_never_reads_website_without_permission(monkeypatch):
    c=setup(monkeypatch,{'customer.read','support.read','file.read'},['technician'])
    asyncio.run(admin.dashboard_visit(c.user))
    second=asyncio.run(admin.dashboard_visit(c.user))
    assert second['website_unread_new'] is None
    assert c.enquiries.queries==[]
    assert c.tickets.queries[0]['assigned_user_id']=='staff-1'
    assert all(q['assigned_user_id']=='staff-1' for q in c.files.queries)

def test_no_read_permissions_produce_no_query_or_leaked_count(monkeypatch):
    c=setup(monkeypatch,{'customer.read'})
    asyncio.run(admin.dashboard_visit(c.user))
    second=asyncio.run(admin.dashboard_visit(c.user))
    assert second['support_new_open'] is None
    assert second['files_new_open'] is None
    assert second['website_unread_new'] is None
    assert c.tickets.queries==[]
    assert c.files.queries==[]

def test_customer_cannot_create_a_staff_visit(monkeypatch):
    c=setup(monkeypatch,{'customer.read'})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(admin.dashboard_visit({'id':'customer-1','roles':['customer']}))
    assert exc.value.status_code==403
    assert c.visits.rows=={}


def test_failed_scope_count_does_not_advance_previous_visit_time(monkeypatch):
    c=setup(monkeypatch,{'customer.read','support.read','file.read','message.read'})
    first=asyncio.run(admin.dashboard_visit(c.user))
    assert first['has_previous_visit'] is False
    original=c.visits.rows['staff-1']['last_opened_at']
    async def broken(query):raise RuntimeError('Mongo counting temporarily unavailable')
    c.tickets.count_documents=broken
    with pytest.raises(RuntimeError):
        asyncio.run(admin.dashboard_visit(c.user))
    assert c.visits.rows['staff-1']['last_opened_at']==original


def test_visit_timestamp_monotonic_on_simultaneous_retries():
    visits=VisitCollection()
    asyncio.run(visits.update_one({'_id':'staff-1'},
        {'$max':{'last_opened_at':'2026-11-25T16:00:00+00:00'}},upsert=True))
    asyncio.run(visits.update_one({'_id':'staff-1'},
        {'$max':{'last_opened_at':'2026-11-25T12:00:00+00:00'}},upsert=True))
    assert visits.rows['staff-1']['last_opened_at']=='2026-11-25T16:00:00+00:00'
