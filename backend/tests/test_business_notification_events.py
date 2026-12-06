"""Business notifications never turn a committed sale into an ambiguous retry."""
import os,asyncio
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_business_notification_events_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import business_notification_events


def test_emitted_business_notifications_use_the_shared_outbox(monkeypatch):
    calls=[]
    async def emit(kind,cid,entity_id):calls.append((kind,cid,entity_id))
    monkeypatch.setattr(business_notification_events,'event',emit)
    asyncio.run(business_notification_events.emit_business_notice(
        'sales.opportunity.created','customer-1','opportunity-1'))
    assert calls==[('sales.opportunity.created','customer-1','opportunity-1')]


def test_notification_outage_does_not_duplicate_already_committed_business_actions(monkeypatch):
    async def broken(*args,**kwargs):raise RuntimeError('Outbox temporarily unavailable')
    monkeypatch.setattr(business_notification_events,'event',broken)
    # If storage fails after an accepted sale, clients should not receive
    # an ambiguous 500 that encourages repeating the same non-idempotent sale.
    assert asyncio.run(business_notification_events.emit_business_notice(
        'shop.return_requested','customer-1','return-1')) is None
