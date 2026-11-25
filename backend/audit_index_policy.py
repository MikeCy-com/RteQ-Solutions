"""Runtime checks for pre-provisioned append-only audit storage."""
from os import environ

def restricted_database_mode():
    return environ.get('RTEQ_RESTRICTED_DB_ROLE','').strip()=='1'

def validate_audit_indexes(indexes):
    def matches(fields, *, unique=False, partial=None):
        for spec in indexes.values():
            if list(spec.get('key',[]))!=fields:continue
            if unique and spec.get('unique') is not True:continue
            if spec.get('partialFilterExpression')!=partial:continue
            if spec.get('expireAfterSeconds') is not None:continue
            if (spec.get('collation') or {}).get('locale','simple')!='simple':continue
            return True
        return False
    if any('expireAfterSeconds' in spec for spec in indexes.values()):
        raise RuntimeError('Audit collection must not have automatic expiration.')
    required=[
        matches([('id',1)],unique=True),
        matches([('entity_id',1),('created_at',-1),('id',-1)]),
        matches([('action',1),('created_at',-1)]),
        matches([('action',1),('entity_id',1)],unique=True,
                partial={'action':'pos.cash_movement_recorded'}),
    ]
    if not all(required):
        raise RuntimeError('Required audit indexes must be provisioned by the database administrator.')
