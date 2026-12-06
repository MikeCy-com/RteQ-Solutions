"""Best-effort producer for business events written after successful operations.

Actual notification delivery is durable once core.event records the outbox
row. A notification infrastructure outage must never turn a committed,
possibly non-idempotent sale or CRM action into a 500/retry duplicate.
"""
import logging
from core import event

async def emit_business_notice(kind, customer_id=None, entity_id=None):
    try:
        await event(kind,customer_id,entity_id)
    except Exception as exc:
        # Never include customer ids, private data or event payloads in logs.
        logging.warning('business_notification_enqueue_failed kind=%s error_type=%s',
                        kind[:80],type(exc).__name__)
