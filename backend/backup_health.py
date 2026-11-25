"""Privacy-safe status of the external encrypted backup job."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path

STALE_AFTER=timedelta(hours=26)
MAX_RUNNING=timedelta(hours=3)
CLOCK_SKEW=timedelta(minutes=5)


def _timestamp(value):
    if not isinstance(value,str) or len(value)>48:
        raise ValueError('Invalid status timestamp')
    stamp=datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError('Timezone required')
    return stamp.astimezone(timezone.utc)


def backup_health(path, moment=None):
    if not path:
        return 'not_configured'
    moment=moment or datetime.now(timezone.utc)
    try:
        with Path(path).open('rb') as stream:
            raw=stream.read(4097)
        if len(raw)>4096:return 'invalid'
        row=json.loads(raw)
        if not isinstance(row,dict):return 'invalid'
        state=row.get('state')
        if state not in ('success','running','failed'):return 'invalid'
        updated=_timestamp(row.get('updated_at'))
        started=_timestamp(row.get('started_at'))
        if updated>moment+CLOCK_SKEW or started>updated:
            return 'invalid'
        if state=='failed':return 'failed'
        if state=='running' and moment-started>MAX_RUNNING:return 'stalled'
        if not row.get('last_success_at'):
            return 'running' if state=='running' else 'invalid'
        last=_timestamp(row['last_success_at'])
        if last>updated or last>moment+CLOCK_SKEW:return 'invalid'
        if state=='success' and last<started:return 'invalid'
        if moment-last>STALE_AFTER:return 'stale'
        return state
    except FileNotFoundError:
        return 'missing'
    except (OSError,ValueError,TypeError,OverflowError):
        return 'invalid'
