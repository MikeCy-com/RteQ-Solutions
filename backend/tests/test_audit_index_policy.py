import pytest
from audit_index_policy import validate_audit_indexes

def indexes():
    return {
        'id_1':{'key':[('id',1)],'unique':True,'sparse':True},
        'entity':{'key':[('entity_id',1),('created_at',-1),('id',-1)]},
        'action':{'key':[('action',1),('created_at',-1)]},
        'pos':{'key':[('action',1),('entity_id',1)],'unique':True,
               'partialFilterExpression':{'action':'pos.cash_movement_recorded'}},
    }

def test_expected_indexes():
    validate_audit_indexes(indexes())

def test_missing_index_rejected():
    for name in indexes():
        values=indexes()
        del values[name]
        with pytest.raises(RuntimeError):validate_audit_indexes(values)

def test_audit_ttl_forbidden():
    with pytest.raises(RuntimeError):validate_audit_indexes({**indexes(),'ttl':{'key':[('created_at',1)],'expireAfterSeconds':0}})

def test_nonunique_and_wrong_partial_index_rejected():
    for name,change in [('id_1',{'unique':False}),('pos',{'partialFilterExpression':{'action':'other'}})]:
        values=indexes()
        values[name].update(change)
        with pytest.raises(RuntimeError):validate_audit_indexes(values)
