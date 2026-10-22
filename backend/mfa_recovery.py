"""Pure helpers for one-time MFA recovery codes."""
import hashlib
import re
import secrets

RECOVERY_CODE_COUNT = 10
_RECOVERY_CODE_PATTERN = re.compile(r"^[0-9A-F]{24}$")


def normalize_recovery_code(value):
    """Normalize a displayed recovery code, rejecting anything but its hex payload."""
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper().replace("-", "").replace(" ", "")
    return normalized if _RECOVERY_CODE_PATTERN.fullmatch(normalized) else None


def recovery_code_hash(user_id, value):
    normalized = normalize_recovery_code(value)
    if not normalized:
        return None
    return hashlib.sha256(f"rteq-mfa-recovery-v1:{user_id}:{normalized}".encode()).hexdigest()


def generate_recovery_codes(count=RECOVERY_CODE_COUNT):
    """Return display codes and their user-independent normalized payloads."""
    codes = []
    for _ in range(count):
        raw = secrets.token_hex(12).upper()
        codes.append("-".join(raw[i:i + 6] for i in range(0, len(raw), 6)))
    return codes
