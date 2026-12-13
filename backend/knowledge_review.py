"""Shared predicates for the knowledge library and aggregate review counts."""
from datetime import datetime, timedelta, timezone
from ai_text import redact


def queue_condition(queue):
    if queue=='due':
        cutoff=(datetime.now(timezone.utc)-timedelta(days=180)).isoformat()
        return {'ai_approval.state':'approved','website_visible':True,
                'approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None,
                '$or':[{'ai_approval.approved_at':{'$lt':cutoff}},{'ai_approval.approved_at':None}]}
    if queue=='pending':
        return {'status':'draft'}
    if queue=='changes':
        return {'status':'draft','ai_approval.state':'approved'}
    if queue=='resolutions':
        return {'status':'draft','resolution_origin':{'$ne':None}}
    if queue=='all':
        return {}
    raise ValueError('Unknown review queue')


def review_texts(row):
    fields=('title','content','description','alt','seo_title','seo_description')
    yield from (row.get(key) or '' for key in (*fields,'category','source_url','image','slug'))
    yield from row.get('tags') or []
    for translation in (row.get('translations') or {}).values():
        if isinstance(translation,dict):
            yield from (value for value in translation.values() if isinstance(value,str))


def approval_issue(row,user_id):
    texts=list(review_texts(row))
    if row.get('resolution_origin'):
        from assistant_policy import restricted_guidance
        if user_id in (row.get('created_by'),row.get('resolution_editor')):
            return 'SECOND_REVIEWER'
        if any(restricted_guidance(text) for text in texts if text):
            return 'SPECIALIST_REQUIRED'
    if any(redact(text)!=text for text in texts if text):
        return 'SENSITIVE_CONTENT_DETECTED'
    return None
