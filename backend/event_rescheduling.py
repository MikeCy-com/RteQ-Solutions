"""Published event changes create staff follow-up work; never invent or send messages."""
import asyncio
import hashlib
import logging
from core import db, now, fail
from event_registration import event_sessions

def session_identity(session):
    """Fields that affect the time/place a registrant accepted."""
    if not session:return None
    return (session.get('starts_at') or '',session.get('ends_at') or '',
            (session.get('location') or {}).get('en') or '',
            (session.get('location') or {}).get('el') or '')

async def ensure_published_capacity(event_id,sessions):
    """Do not publish a limited slot with fewer seats than accepted bookings."""
    capped={session['id']:session.get('capacity',0)
            for session in (sessions or []) if session.get('capacity',0)>0}
    if not capped:return
    counts=await db.event_registrations.aggregate([
        {'$match':{'event_id':event_id,'session_id':{'$in':list(capped)},
                   'status':{'$in':['registered','attended','no_show']}}},
        {'$group':{'_id':'$session_id','booked':{'$sum':1}}},
    ]).to_list(len(capped))
    for row in counts:
        if row['booked']>capped[row['_id']]:
            fail(409,'EVENT_CAPACITY_BELOW_BOOKINGS',
                 'An event session already has more accepted registrations than the proposed capacity. Increase its capacity or coordinate the existing bookings before publishing.')


def publication_for_followup(action,publication):
    """Withdrawing or archiving is a cancellation of all remaining bookings."""
    if action in ('withdraw','archive'):
        return {'event_status':'cancelled','event_sessions':[]}
    return publication

def appointment_change(snapshot,current,old_status='scheduled',new_status='scheduled'):
    if old_status!=new_status and new_status!='scheduled':
        return 'event_'+new_status
    if current is None:return 'session_removed'
    if session_identity(snapshot)!=session_identity(current):return 'session_changed'
    return None

async def reconcile_published_event(event_id,old_publication,new_publication):
    """Create an auditable contact-required list for affected real registrations.

    Idempotent on repeated publication; never marks a user contacted nor sends
    marketing/operational email. The event email sender also independently
    validates the published session immediately before sending.
    """
    if not old_publication:return 0
    current={s['id']:s for s in event_sessions(new_publication)}
    old_status=old_publication.get('event_status','scheduled')
    new_status=new_publication.get('event_status','scheduled')
    changed=0
    async for registration in db.event_registrations.find(
        {'event_id':event_id,'status':'registered'},{'_id':0}):
        reason=appointment_change(registration.get('session_snapshot'),
            current.get(registration.get('session_id')),old_status,new_status)
        if not reason:continue
        # Preserve the originally accepted appointment. Do NOT overwrite its
        # snapshot as that could falsely represent agreement to the new date.
        stamp=now()
        signature=hashlib.sha256(repr((reason,new_status,session_identity(current.get(registration.get('session_id'))))).encode()).hexdigest()
        response=await db.event_registrations.update_one(
            {'id':registration['id'],'status':'registered',
             'contact_signature':{'$ne':signature}},
            {'$set':{'contact_required':True,'contact_signature':signature,'contact_reason':reason,
                     'contact_requested_at':stamp,'schedule_acceptance_status':'pending',
                     'schedule_notification_pending':False,'updated_at':stamp},
             '$unset':{'contacted_at':'','contacted_by':'','schedule_offer':'',
                       'schedule_response_id':'','schedule_notifications_scheduled_at':''}})
        # Stop pending reminders even for records already flagged in earlier
        # publications. In-flight SMTP remains covered by sender revalidation.
        await db.event_automation_jobs.update_many(
            {'event_id':event_id,'registration_id':registration['id'],
             'status':'pending'},
            {'$set':{'status':'needs_review','review_reason':'event_schedule_changed',
                     'updated_at':stamp}})
        changed+=int(response.modified_count)
    return changed


async def reconcile_pending_event(event_id):
    """Replay a stored event-publication change without delivering any emails.

    The pending marker is recorded atomically with the publication revision.
    Only clear that exact revision: a newer publication may have replaced it
    while this reconciliation was in progress.
    """
    row=await db.events.find_one(
        {'id':event_id,'reconciliation_pending':{'$exists':True}},
        {'_id':0,'publication':1,'reconciliation_pending':1})
    if not row:return 0
    pending=row['reconciliation_pending']
    new_publication=publication_for_followup(pending['action'],row.get('publication'))
    changed=await reconcile_published_event(
        event_id,{'event_status':pending['old_status']},new_publication)
    await db.events.update_one(
        {'id':event_id,'reconciliation_pending.revision':pending['revision']},
        {'$unset':{'reconciliation_pending':''}})
    return changed


async def run_event_reconciliation_worker():
    """Recover failed follow-ups after restarts; bounded per pass.

    No notification is sent automatically; affected registrations are flagged
    for staff review by reconcile_published_event.
    """
    while True:
        try:
            pending=await db.events.find(
                {'reconciliation_pending.revision':{'$exists':True}},
                {'_id':0,'id':1}).sort('updated_at',1).limit(100).to_list(100)
            for row in pending:
                try:
                    await reconcile_pending_event(row['id'])
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logging.warning('event_reconciliation_retry_failed error_type=%s',
                                    type(exc).__name__)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning('event_reconciliation_scan_failed error_type=%s',
                            type(exc).__name__)
        await asyncio.sleep(60)
