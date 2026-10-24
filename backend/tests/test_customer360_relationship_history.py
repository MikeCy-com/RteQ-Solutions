import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_relationship_history_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import customer360_records


class Cursor:
    def __init__(self,rows):self.rows=rows
    def sort(self,*_args):return self
    def limit(self,_limit):return self
    async def to_list(self,length):return self.rows[:length]


class Collection:
    def __init__(self,rows):self.rows=rows
    def find(self,query,_projection=None):
        if 'customer_id' in query:
            rows=[row for row in self.rows if row.get('customer_id')==query['customer_id']]
        else:
            allowed=set(query.get('id',{}).get('$in',[]))
            rows=[row for row in self.rows if row.get('id') in allowed]
        return Cursor(rows)


def test_relationship_history_is_scoped_and_returns_only_safe_display_fields(monkeypatch):
    rows=[
        {'id':'change-1','customer_id':'customer-1','previous_org':'rteq','owner_org_id':'dealer-1',
         'actor_id':'staff-1','reason':'Contract transfer','created_at':'2026-10-01T10:00:00+00:00','private_secret':'omit'},
        {'id':'other-customer-change','customer_id':'customer-2','previous_org':'rteq','owner_org_id':'dealer-2',
         'actor_id':'staff-2','reason':'other tenant','created_at':'2026-10-02T10:00:00+00:00'},
    ]
    monkeypatch.setattr(customer360_records,'db',SimpleNamespace(
        customer_relationship_history=Collection(rows),
        organizations=Collection([{'id':'rteq','name':'RTEQ'},{'id':'dealer-1','name':'Dealer One'}]),
        users=Collection([{'id':'staff-1','name':'Reviewer'}])))
    authorizations=[]
    async def authorize(user,cid,permission):authorizations.append((user['id'],cid,permission));return {'id':cid}
    monkeypatch.setattr(customer360_records,'authorize',authorize)

    result=asyncio.run(customer360_records.relationship_history('customer-1',{'id':'staff-user'}))

    assert authorizations==[('staff-user','customer-1','customer.settings.write')]
    assert result==[{'id':'change-1','previous_org_id':'rteq','previous_org_name':'RTEQ',
        'owner_org_id':'dealer-1','owner_org_name':'Dealer One','actor_name':'Reviewer',
        'reason':'Contract transfer','created_at':'2026-10-01T10:00:00+00:00'}]
