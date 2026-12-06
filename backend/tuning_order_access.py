"""Explicit and auditable permissions for returned tuning-file work."""
from core import permissions


def admin_file_override(user):
    roles=set(user.get('roles') or [])
    effective=permissions(user)
    session=user.get('_session') or {}
    return (
        bool(roles & {'admin','super_admin'})
        and {'tuning.files.work','tuning.orders.manage','file.write'}.issubset(effective)
        and session.get('mfa_verified') is True
    )


def can_work_on_file_order(order,user):
    """Assignment is normal; MFA-verified admin override is exceptional."""
    if order.get('assigned_user_id')==user.get('id'):
        return True
    return admin_file_override(user)
