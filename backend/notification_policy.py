"""Default and validation helpers for self-managed portal notifications."""

from core import customer_scope, permissions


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


PORTAL_NOTICE_PERMISSIONS = {
    'file_order_status': 'file.read',
    'file_order_question': 'file.read',
    'license_expiry': 'licenses.read',
    'shop_shipment_update': 'shop.orders.view',
    'support_ticket_reply': 'support.read',
}


def portal_notice_permission(kind):
    """Return the live account permission required to receive a notice category."""
    return PORTAL_NOTICE_PERMISSIONS.get(kind)


async def portal_notice_customer_scope(user, kind):
    """Build the same live customer scope used by the underlying business feature."""
    permission = portal_notice_permission(kind)
    if kind == "abandoned_cart":
        return await customer_scope(user, "message.read")
    if not permission or permission in user.get("denials", []):
        return None
    if permission == "shop.orders.view":
        if permission not in permissions(user):
            return None
        from shop_policy import order_scope
        return await order_scope(user, permission)
    return await customer_scope(user, permission)
