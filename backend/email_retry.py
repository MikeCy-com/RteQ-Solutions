"""Bounded retry schedule for transactional email dispatch."""

from datetime import datetime, timezone

MAX_EMAIL_ATTEMPTS = 8
MAX_MANUAL_NOTIFICATION_RETRIES = 3


def retries_exhausted(attempt):
    return int(attempt) >= MAX_EMAIL_ATTEMPTS


def retry_delay_seconds(attempt, initial=15, maximum=3600):
    attempt = max(1, int(attempt))
    return min(maximum, initial * (2 ** (attempt - 1)))


def manual_notification_retry_allowed(job, current=None):
    """Only permit bounded retries of live, dead customer-notice jobs.

    Verification and password-reset jobs contain short-lived bearer links and
    are deliberately excluded: after automatic retries are exhausted, their
    encrypted token is erased and a fresh user-initiated link is required.
    """
    if not isinstance(job, dict) or job.get("kind") != "notification" or job.get("state") != "dead":
        return False
    try:
        manual_retries = int(job.get("manual_retry_count", 0))
    except (TypeError, ValueError):
        return False
    if manual_retries < 0 or manual_retries >= MAX_MANUAL_NOTIFICATION_RETRIES:
        return False
    value = job.get("token_expires_at")
    if isinstance(value, datetime):
        expires_at = value
    elif isinstance(value, str):
        try:
            expires_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return False
    else:
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    current = current or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return expires_at.astimezone(timezone.utc) > current.astimezone(timezone.utc)
