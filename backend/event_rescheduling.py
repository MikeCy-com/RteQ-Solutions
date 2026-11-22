"""Published event changes create staff follow-up work; never invent or send messages."""
import hashlib
from core import db, now
from event_registration import event_sessions

def session_identity(session):
    """Fields that affect the time/place a registrant accepted."""
    if not session:return None
    return (session.get('starts_at') or '',session.get('ends_at') or '',
            (session.get('location') or {}).get('en') or '',
            (session.get('location') or {}).get('el') or '')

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
