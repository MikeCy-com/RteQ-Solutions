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
    'abandoned_cart': 'message.read',
}


def portal_notice_permission(kind):
    """Return the live account permission required to receive a notice category."""
    return PORTAL_NOTICE_PERMISSIONS.get(kind)


async def portal_notice_customer_scope(user, kind):
    """Return a CUSTOMER predicate, never an order-collection predicate.

    Listing, email and push callers apply this filter to ``db.customers``.
    Reuse the Shop's live financial/contact policy without returning its
    ``customer_id``/``dealer_org_id`` order fields against customer documents.
    """
    permission = portal_notice_permission(kind)
    if not permission or permission in user.get("denials", []):
        return None
    if permission == "shop.orders.view":
        if permission not in permissions(user) or "finance.read" in user.get("denials", []):
            return None
        from shop_policy import portal_order_customer_scope
        return await portal_order_customer_scope(user, permission)
    return await customer_scope(user, permission)


async def _shipment_order_scope(user):
    """Use Shop authorization, including dealer ownership, without staff scope."""
    roles = set(user.get("roles") or [])
    if (not roles or not roles.issubset({"customer", "dealer"})
            or "shop.orders.view" not in permissions(user)
            or "finance.read" in user.get("denials", [])):
        return None
    from shop_policy import order_scope
    return await order_scope(user, "shop.orders.view")


def _shipment_customer_filter(customer_id):
    # Match the canonical recipient chosen by create_shop_shipment_notice:
    # buyer_customer_id first, customer_id only for orders without a buyer.
    return {"$or": [
        {"buyer_customer_id": customer_id},
        {"buyer_customer_id": {"$in": [None, ""]}, "customer_id": customer_id},
    ]}


async def portal_shipment_notice_filter(user, customer_ids, *, database, session=None):
    """Notification predicate bound to live, accessible (customer, order) pairs.

    Shared by web/mobile listing and all read mutations. Customer access alone
    must never disclose another dealer's shipment on the same account.
    """
    denied = {"order_id": {"$in": []}}
    if not customer_ids:
        return denied
    scope = await _shipment_order_scope(user)
    if scope is None:
        return denied
    clauses = []
    for customer_id in dict.fromkeys(customer_ids):
        if not isinstance(customer_id, str) or not customer_id:
            continue
        order_ids = await database.checkout_orders.distinct(
            "id", {"$and": [scope, _shipment_customer_filter(customer_id)]},
            session=session,
        )
        # Do not let malformed/legacy order identifiers match orphan notices.
        order_ids = [value for value in order_ids if isinstance(value, str) and value]
        if order_ids:
            clauses.append({"customer_id": customer_id, "order_id": {"$in": order_ids}})
    return {"$or": clauses} if clauses else denied


async def portal_notice_record_allowed(user, notice, *, database, session=None):
    """Additional per-order check for shipment queueing and actual delivery.

    Other categories retain their existing account/category authorization.
    Re-read the order rather than trusting ownership copied into an old notice.
    """
    if notice.get("kind") != "shop_shipment_update":
        return True
    order_id = notice.get("order_id")
    customer_id = notice.get("customer_id")
    if (not isinstance(order_id, str) or not order_id
            or not isinstance(customer_id, str) or not customer_id):
        return False
    scope = await _shipment_order_scope(user)
    if scope is None:
        return False
    return bool(await database.checkout_orders.find_one(
        {"$and": [scope, {"id": order_id}, _shipment_customer_filter(customer_id)]},
        {"_id": 0, "id": 1}, session=session,
    ))
