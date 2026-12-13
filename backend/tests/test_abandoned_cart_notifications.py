"""Abandoned Shop cart ownership and scheduled-trigger safety contracts."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_abandoned_cart_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
os.environ.setdefault('WEBHOOK_CRON_SECRET','test-cron-secret')

import pytest
from fastapi import HTTPException, BackgroundTasks
from pymongo.errors import DuplicateKeyError

import shop_assistance as shop


class SavedCartCollection:
    def __init__(self):
        self.query = None
        self.update = None
    async def update_one(self, query, update, upsert=False):
        self.query, self.update, self.upsert = query, update, upsert
        return SimpleNamespace(matched_count=1, upserted_id=None)


class CronCollection:
    def __init__(self, duplicate=False):
        self.row = None
        self.duplicate = duplicate
    async def insert_one(self, row):
        self.row = row
        if self.duplicate:
            raise DuplicateKeyError('duplicate run')
        return SimpleNamespace(inserted_id=row['id'])


class Request:
    def __init__(self, authorization='Bearer test-cron-secret', body=None, webhook_id=None):
        self.headers={'authorization':authorization}
        if webhook_id:
            self.headers['x-webhook-id']=webhook_id
        self.body=body or {'event':'schedule.triggered','run_id':'schedule-run-1'}
    async def json(self):
        return self.body


def test_saved_cart_revision_persists_exact_portal_owner(monkeypatch):
    carts=SavedCartCollection()
    monkeypatch.setattr(shop,'db',SimpleNamespace(shop_saved_carts=carts))
    monkeypatch.setattr(shop,'key_for',lambda user:'hashed-cart-key')
    async def no_limit(*_args,**_kwargs): return None
    async def published(items): return items
    monkeypatch.setattr(shop,'rate_limit',no_limit)
    monkeypatch.setattr(shop,'published_lines',published)
    monkeypatch.setattr(shop,'uid',lambda:'cart-revision-2')
    body=shop.CartEdit(owner='portal-user-1',tag='cart-revision-1',
        items=[{'product_id':'product-1','quantity':2}])
    result=asyncio.run(shop.save_cart(body,{'id':'portal-user-1','roles':['customer']}))
    assert result=={'tag':'cart-revision-2'}
    assert carts.query=={'_id':'hashed-cart-key','tag':'cart-revision-1'}
    saved=carts.update['$set']
    assert saved['owner_user_id']=='portal-user-1'
    assert saved['tag']=='cart-revision-2'
    assert saved['items']==[{'product_id':'product-1','quantity':2}]
    assert carts.upsert is False


def test_saved_cart_cannot_be_written_for_another_portal_user(monkeypatch):
    carts=SavedCartCollection()
    monkeypatch.setattr(shop,'db',SimpleNamespace(shop_saved_carts=carts))
    monkeypatch.setattr(shop,'key_for',lambda user:'hashed-cart-key')
    body=shop.CartEdit(owner='other-user',items=[])
    with pytest.raises(HTTPException) as error:
        asyncio.run(shop.save_cart(body,{'id':'portal-user-1','roles':['customer']}))
    assert error.value.status_code==409
    assert carts.update is None


def test_abandoned_cart_cron_requires_secret_and_schedule_envelope(monkeypatch):
    monkeypatch.setenv('WEBHOOK_CRON_SECRET','test-cron-secret')
    cron=CronCollection()
    monkeypatch.setattr(shop,'db',SimpleNamespace(cron_runs=cron))
    background=BackgroundTasks()
    accepted=asyncio.run(shop.abandoned_cart_cron(Request(),background))
    assert accepted=={'accepted':True}
    assert cron.row['kind']=='abandoned_cart_notifications'
    assert cron.row['state']=='queued'
    assert len(background.tasks)==1

    with pytest.raises(HTTPException) as denied:
        asyncio.run(shop.abandoned_cart_cron(Request(authorization='Bearer wrong'),BackgroundTasks()))
    assert denied.value.status_code==401

    with pytest.raises(HTTPException) as invalid:
        asyncio.run(shop.abandoned_cart_cron(Request(body={'event':'schedule.triggered','run_id':'bad','data':{}}),BackgroundTasks()))
    assert invalid.value.status_code==400


def test_abandoned_cart_cron_acknowledges_duplicate_run_without_scheduling(monkeypatch):
    monkeypatch.setenv('WEBHOOK_CRON_SECRET','test-cron-secret')
    cron=CronCollection(duplicate=True)
    monkeypatch.setattr(shop,'db',SimpleNamespace(cron_runs=cron))
    background=BackgroundTasks()
    result=asyncio.run(shop.abandoned_cart_cron(Request(),background))
    assert result=={'accepted':True,'duplicate':True}
    assert not background.tasks


def test_saved_cart_read_returns_only_safe_catalogue_labels(monkeypatch):
    class CartRows:
        async def find_one(self, query):
            assert query['_id']=='hashed-cart-key'
            return {'tag':'cart-revision-1','updated':'2026-12-13T10:00:00+00:00',
                    'expires_at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc)+__import__('datetime').timedelta(days=1),
                    'items':[{'product_id':'product-1','quantity':1}]}
    class Cursor:
        def __init__(self, rows): self.rows=rows
        def sort(self, *_args): return self
        def limit(self, _limit): return self
        async def to_list(self, limit): return self.rows[:limit]
    class CheckoutOrders:
        def find(self, *_args, **_kwargs): return Cursor([])
    class Products:
        def find(self, query, projection):
            assert query=={'id':{'$in':['product-1']}}
            assert 'publication.title' in projection and 'publication.sku' in projection
            assert 'publication.price_minor' not in projection
            return Cursor([{'id':'product-1','publication':{
                'title':{'en':'Diagnostic Tool','el':'Διαγνωστικό εργαλείο'},
                'sku':'RQ-TOOL-1','variants':[]}}])
    async def visible(items):
        return items
    monkeypatch.setattr(shop,'db',SimpleNamespace(shop_saved_carts=CartRows(),products=Products(),checkout_orders=CheckoutOrders()))
    monkeypatch.setattr(shop,'key_for',lambda user:'hashed-cart-key')
    monkeypatch.setattr(shop,'published_lines',visible)
    from fastapi import Response
    result=asyncio.run(shop.read_cart(Response(),{'id':'portal-user-1','roles':['customer']}))
    assert result['items']==[{'product_id':'product-1','quantity':1,
        'title':{'en':'Diagnostic Tool','el':'Διαγνωστικό εργαλείο'},
        'sku':'RQ-TOOL-1','variant_name':{}}]
    assert 'price_minor' not in result['items'][0]


def test_abandoned_cart_worker_targets_only_the_cart_owner_and_reuses_delivery_pipeline(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import notification_policy, customer360_notifications, mobile_push

    stamp=datetime.now(timezone.utc)
    cart={'owner_user_id':'portal-user-1','tag':'cart-revision-1',
          'updated':(stamp-timedelta(hours=2)).isoformat(),
          'expires_at':stamp+timedelta(days=5),
          'items':[{'product_id':'product-1','quantity':2}]}
    owner={'id':'portal-user-1','roles':['customer'],'customer_ids':['customer-1'],
           'notification_preferences':{'in_app':True,'email':True,'push':True}}
    customer={'id':'customer-1','notification_in_app':True,'notification_email':True}

    class Cursor:
        def __init__(self, rows): self.rows=rows
        def sort(self, *_args): return self
        def limit(self, _limit): return self
        async def to_list(self, limit): return self.rows[:limit]
        def __aiter__(self):
            async def iterate():
                for row in self.rows: yield row
            return iterate()

    class SavedCarts:
        def find(self, query, projection):
            assert query['owner_user_id']=={'$type':'string'}
            assert query['updated']['$lte'] < stamp.isoformat()
            return Cursor([cart])
        async def find_one(self, query, projection):
            assert query['owner_user_id']=='portal-user-1'
            assert query['tag']=='cart-revision-1'
            return cart

    class Users:
        async def find_one(self, query, projection):
            assert query=={'id':'portal-user-1','status':'active'}
            return owner

    class Orders:
        def find(self, *_args, **_kwargs): return Cursor([])

    class Customers:
        def find(self, query, projection):
            assert query['$and'][1]['id']['$in']==['customer-1']
            return Cursor([customer])

    class Notices:
        def __init__(self): self.inserted=None
        async def update_one(self, query, update, upsert=False):
            self.inserted=update['$setOnInsert']
        async def find_one(self, query, projection):
            assert query['dedupe_key'].startswith('abandoned-cart:portal-user-1:customer-1:')
            return self.inserted

    class Cron:
        async def update_one(self, query, update):
            assert query=={'id':'scheduler-run-1'}
            self.update=update

    notices=Notices()
    monkeypatch.setattr(shop,'db',SimpleNamespace(
        shop_saved_carts=SavedCarts(),users=Users(),checkout_orders=Orders(),
        customers=Customers(),notifications=notices,cron_runs=Cron()))
    async def scope(_owner, permission):
        assert permission=='message.read'
        return {'status':'active'}
    async def visible(items): return items
    monkeypatch.setattr(shop,'customer_scope',scope)
    monkeypatch.setattr(shop,'published_lines',visible)
    monkeypatch.setattr(notification_policy,'notification_preferences',
                        lambda _user:{'in_app':True,'email':True,'push':True})
    email_calls=[];push_calls=[]
    async def email(notice, target): email_calls.append((notice,target))
    async def push(notice, customer_id): push_calls.append((notice,customer_id))
    monkeypatch.setattr(customer360_notifications,'queue_customer_notice_email',email)
    monkeypatch.setattr(mobile_push,'queue_notice_push',push)

    asyncio.run(shop.generate_abandoned_cart_notices('scheduler-run-1'))

    notice=notices.inserted
    assert notice['kind']=='abandoned_cart'
    assert notice['recipient_user_id']=='portal-user-1'
    assert notice['customer_id']=='customer-1'
    assert notice['cart_item_count']==1
    assert notice['cart_url']=='/portal/shop/cart'
    assert email_calls==[(notice,customer)]
    assert push_calls==[(notice,'customer-1')]
