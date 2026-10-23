"""Bounded, idempotent effects for durable domain events; no automatic model calls."""
from core import db,now,document

CONTEXT_EVENTS={'customer.created','customer.updated','tools.updated','devices.updated','vehicles.updated','licenses.updated','entitlements.created',
    'verification.changed','support.ticket.created','support.ticket.updated','support.ticket.assigned','consent.updated','wallet.credited','file_order.created','file_order.completed'}

async def consume(event_doc,session=None):
    kind=event_doc['kind'];cid=event_doc.get('customer_id')
    if kind in ('knowledge.approved','knowledge.updated','knowledge.withdrawn'):
        from ai_knowledge import index_article
        row=await db.knowledge_articles.find_one({'id':event_doc.get('entity_id')},{'_id':0})
        if row:await index_article(row)
        else:await db.ai_knowledge_chunks.delete_many({'article_id':event_doc.get('entity_id')})
    if kind in CONTEXT_EVENTS and cid:
        await db.ai_context_versions.update_one({'customer_id':cid},{'$inc':{'version':1},'$set':{'last_event':kind,'updated_at':now()}},upsert=True,session=session)
    # Per-consumer status does not mark email/notification consumers as delivered.
    effect='knowledge_index_updated' if kind.startswith('knowledge.') else 'context_invalidated' if cid and kind in CONTEXT_EVENTS else 'no_ai_action'
    await db.outbox_events.update_one({'id':event_doc['id']},{'$set':{
        'consumers.ai.status':'processed','consumers.ai.processed_at':now(),'consumers.ai.effect':effect,
    },'$unset':{'consumers.ai.lease_until':'','consumers.ai.retry_at':''}},session=session)

async def emit(kind,cid=None,entity_id=None):
    row=document(kind=kind,customer_id=cid,entity_id=entity_id,state='pending',attempts=0)
    await db.outbox_events.insert_one(row.copy())
    from outbox_worker import process_ai_event_once
    await process_ai_event_once(row['id'])
    return row['id']

