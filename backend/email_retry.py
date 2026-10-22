"""Bounded retry schedule for transactional email dispatch."""


def retry_delay_seconds(attempt, initial=15, maximum=3600):
    attempt = max(1, int(attempt))
    return min(maximum, initial * (2 ** (attempt - 1)))
