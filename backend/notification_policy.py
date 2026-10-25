"""Default and validation helpers for self-managed portal notifications."""


def notification_preferences(user):
    saved = user.get("notification_preferences") or {}
    if not isinstance(saved, dict):
        saved = {}
    return {
        "in_app": saved.get("in_app") is not False,
        "email": saved.get("email") is True,
        "push": saved.get("push") is True,
    }


def notification_email_eligible(user, customer_id, accessible_customer_ids=(), contact_email_allowed=True):
    roles = set(user.get("roles") or [])
    return bool(
        user.get("status") == "active"
        and user.get("email_verified") is True
        and user.get("email")
        and roles
        and roles.issubset({"customer", "dealer"})
        and customer_id in accessible_customer_ids
        and contact_email_allowed
        and notification_preferences(user)["email"]
    )
