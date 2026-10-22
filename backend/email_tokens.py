"""Small helpers for one-time account email actions."""

import hashlib
import secrets


def new_email_action_token():
    """Return a 256-bit URL-safe bearer token. Store only its digest."""
    return secrets.token_urlsafe(32)


def email_action_token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
