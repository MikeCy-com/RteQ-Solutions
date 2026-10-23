"""Normalization and eligibility checks for internal tuning technician skills."""

import re


_SKILL_TAG = re.compile(r"[\w][\w .+#/-]{0,49}", re.UNICODE)


def normalize_technician_skills(values):
    """Return stable, unique skill tags; reject malformed profile/catalogue input."""
    if values is None:
        return []
    if not isinstance(values, (list, tuple, set)):
        raise ValueError("Technician skills must be a list of skill tags.")
    normalized = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Each technician skill must be text.")
        tag = " ".join(value.strip().split()).casefold()
        if not tag:
            continue
        if len(tag) > 50 or not _SKILL_TAG.fullmatch(tag):
            raise ValueError("Technician skill tags may contain letters, numbers, spaces, and . + # / - only.")
        normalized.add(tag)
    if len(normalized) > 30:
        raise ValueError("No more than 30 technician skills may be configured.")
    return sorted(normalized)


def required_order_skills(order):
    """Read the immutable order-level skills, with an item-snapshot fallback."""
    raw = order.get("technician_skills")
    if raw is None:
        raw = [
            skill
            for item in order.get("items", [])
            if isinstance(item, dict)
            for skill in item.get("technician_skills", [])
        ]
    try:
        return normalize_technician_skills(raw)
    except (TypeError, ValueError):
        return []


def technician_is_qualified(required, actual, configured=True):
    """Only configured, non-empty requirements can be claimed or assigned by skill."""
    try:
        required_tags = normalize_technician_skills(required)
        actual_tags = set(normalize_technician_skills(actual))
    except (TypeError, ValueError):
        return False
    return bool(configured and required_tags and set(required_tags).issubset(actual_tags))


def order_skill_configuration_error(order, technician):
    """Return the safe self-claim error code, or None when this tech can claim."""
    required = required_order_skills(order)
    configured = order.get("technician_skills_configured") is True and bool(required)
    if not configured:
        return "TECHNICIAN_SKILLS_UNCONFIGURED"
    if not technician_is_qualified(required, technician.get("technician_skills", []), configured=True):
        return "TECHNICIAN_SKILL_MISMATCH"
    return None

