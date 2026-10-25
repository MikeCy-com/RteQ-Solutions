"""Role-change policy helpers for staff administration."""

SUPER_ADMIN_CONTROLLED_ROLES = frozenset({"super_admin", "admin", "finance", "finance_manager", "accountant_read_only"})


def roles_requiring_super_admin(existing_roles, requested_roles, actor_roles):
    """Return protected role changes a non-super-admin is attempting to make."""
    changed = set(existing_roles) ^ set(requested_roles)
    if "super_admin" in actor_roles:
        return set()
    return (changed & SUPER_ADMIN_CONTROLLED_ROLES) | {role for role in changed if role.startswith("custom_")}
