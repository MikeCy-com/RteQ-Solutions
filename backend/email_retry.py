"""Bounded retry schedule for transactional email dispatch."""

MAX_EMAIL_ATTEMPTS = 8


def retries_exhausted(attempt):
    return int(attempt) >= MAX_EMAIL_ATTEMPTS


def retry_delay_seconds(attempt, initial=15, maximum=3600):
    attempt = max(1, int(attempt))
    return min(maximum, initial * (2 ** (attempt - 1)))
