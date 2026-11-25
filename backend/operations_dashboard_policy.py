"""Single source of truth for pending registration and paid Shop fulfilment queues.

Never count unverified, pending-payment or completed orders as ready to ship.
"""
from datetime import datetime,timezone

PREPARE_STATES=('not_started','pending','processing','partially_fulfilled',None)
STOPPED_STATES=('cancelled','canceled','expired','review_required')

def registration_review_query(created_window=None,at=None):
    q={'status':'pending','purge_at':{'$gt':at or datetime.now(timezone.utc)}}
    if created_window is not None:q['created_at']=created_window
    return q

def shop_orders_to_prepare_query(scope,verified_window=None):
    filters=[
        scope,
        {'payment_status':'paid','verified_source':'provider_api'},
        {'fulfilment_status':{'$in':list(PREPARE_STATES)}},
        {'status':{'$nin':list(STOPPED_STATES)}},
    ]
    if verified_window is not None:filters.append({'verified_at':verified_window})
    return {'$and':filters}
