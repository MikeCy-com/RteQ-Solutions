'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {buildRuntimePrivileges}=require('./mongo-runtime-role.js');
test('no inherited role or database-wide data permission',()=>{
  const grants=buildRuntimePrivileges('rteq',['customers','audit_events']);
  assert.deepEqual(grants[0],{resource:{db:'rteq',collection:''},actions:['listCollections']});
  assert.equal(grants.length,3);
  for(const grant of grants){
    for(const forbidden of ['dropDatabase','dropCollection','renameCollectionSameDB',
      'collMod','bypassDocumentValidation','createUser','grantRole','anyAction']){
      assert.ok(!grant.actions.includes(forbidden));
    }
  }
});
test('audit records only permit read and append, and index inspection',()=>{
  const grants=buildRuntimePrivileges('rteq',['audit_events','customers']);
  assert.deepEqual(grants.find(g=>g.resource.collection==='audit_events').actions,
    ['find','insert','listIndexes']);
});
test('business collections retain CRUD and startup index migration',()=>{
  const grant=buildRuntimePrivileges('rteq',['audit_events','orders'])
    .find(g=>g.resource.collection==='orders');
  assert.deepEqual(grant.actions,['find','insert','update','remove','createCollection','createIndex','dropIndex','listIndexes']);
});
test('reject privileged databases and wildcard or unknown inventory shape',()=>{
  for(const db of ['admin','local','config','','*'])assert.throws(()=>buildRuntimePrivileges(db,['audit_events','orders']));
  for(const names of [[],['orders'],['audit_events',''],['audit_events','*'],
    ['audit_events','system.users'],['audit_events','audit_events'],['audit_events',42]]){
    assert.throws(()=>buildRuntimePrivileges('rteq',names));
  }
});
