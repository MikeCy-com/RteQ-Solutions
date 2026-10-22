"""Field-level protection for high-risk customer identifiers."""
from auth import crypto


class SensitiveDataError(Exception):
    """Stored sensitive data could not be decrypted with the active key."""


def encrypt_identifier(value):
    value = str(value or '').strip()
    return crypto.encrypt(value.encode()).decode() if value else None


def decrypt_identifier(row, field):
    encrypted = row.get(f'{field}_encrypted')
    if encrypted:
        try:
            return crypto.decrypt(encrypted.encode()).decode()
        except Exception as exc:
            raise SensitiveDataError(f'Unable to decrypt {field}.') from exc
    return str(row.get(field) or '')


def mask_identifier(value):
    value = str(value or '')
    if not value:
        return ''
    visible = min(4, max(1, len(value) - 1))
    return '•' * (len(value) - visible) + value[-visible:]


def protect_vehicle_identifiers(data, old=None, fields_set=None):
    """Replace submitted VIN/plate values with ciphertext, preserving masked fields on edits."""
    old = old or {}
    fields_set = set(fields_set or ())
    protected = {}
    for field in ('vin', 'license_plate'):
        submitted = str(data.pop(field, '') or '').strip()
        previous = decrypt_identifier(old, field)
        if old and (field not in fields_set or submitted in (mask_identifier(previous), previous)):
            ciphertext = old.get(f'{field}_encrypted') or encrypt_identifier(previous)
        else:
            ciphertext = encrypt_identifier(submitted)
        protected[f'{field}_encrypted'] = ciphertext
    return protected


def migrate_vehicle_identifiers(row):
    """Return Mongo update operators that move legacy plaintext identifiers to ciphertext."""
    set_fields = {}
    unset_fields = {}
    for field in ('vin', 'license_plate'):
        if field in row:
            if row.get(field) and not row.get(f'{field}_encrypted'):
                set_fields[f'{field}_encrypted'] = encrypt_identifier(row[field])
            unset_fields[field] = ''
    update = {}
    if set_fields:
        update['$set'] = set_fields
    if unset_fields:
        update['$unset'] = unset_fields
    return update
