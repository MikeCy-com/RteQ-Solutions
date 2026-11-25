// Run only in an isolated, disposable MongoDB container with authorization enabled.
'use strict';
if (process.env.RTEQ_DISPOSABLE_DB_TEST !== '1') throw new Error('Disposable authorization fixture required.');
const {randomBytes}=require('crypto');
const {ROLE_NAME,buildRuntimePrivileges}=require('/tmp/mongo-runtime-role.js');
const name='rteq_role_fixture';
const fixture=db.getSiblingDB(name);
if (fixture.getCollectionNames().length || fixture.getUser('runtime_fixture') || fixture.getRole(ROLE_NAME)) {
  throw new Error('Fixture must be empty; never reuse an existing database.');
}
const collections=['audit_events','customers'];
assert.commandWorked(fixture.runCommand({create:'audit_events'}));
assert.commandWorked(fixture.runCommand({create:'customers'}));
assert.commandWorked(fixture.runCommand({createIndexes:'audit_events',indexes:[{key:{id:1},name:'id_unique',unique:true}]}));
fixture.createRole({role:ROLE_NAME,privileges:buildRuntimePrivileges(name,collections),roles:[]});
const password=randomBytes(32).toString('hex');
fixture.createUser({user:'runtime_fixture',pwd:password,roles:[{role:ROLE_NAME,db:name}]});
const runtime=new Mongo('mongodb://runtime_fixture:'+password+'@127.0.0.1:27017/'+name+'?authSource='+name).getDB(name);
const status=runtime.runCommand({connectionStatus:1});
assert.commandWorked(status);
assert.eq(status.authInfo.authenticatedUserRoles,[{role:ROLE_NAME,db:name}]);
assert.commandWorked(runtime.runCommand({insert:'customers',documents:[{id:'customer-fixture'}]}));
assert.commandWorked(runtime.runCommand({update:'customers',updates:[{q:{id:'customer-fixture'},u:{$set:{verified:true}}}]}));
assert.commandWorked(runtime.runCommand({createIndexes:'customers',indexes:[{key:{id:1},name:'fixture_id'}]}));
assert.commandWorked(runtime.runCommand({insert:'audit_events',documents:[{id:'immutable-fixture',action:'fixture.created'}]}));
assert.commandWorked(runtime.runCommand({find:'audit_events',filter:{id:'immutable-fixture'}}));
assert.commandWorked(runtime.runCommand({listIndexes:'audit_events'}));
for(const command of [
  {update:'audit_events',updates:[{q:{id:'immutable-fixture'},u:{$set:{action:'changed'}}}]},
  {delete:'audit_events',deletes:[{q:{},limit:0}]},
  {createIndexes:'audit_events',indexes:[{key:{created_at:1},name:'bad_ttl',expireAfterSeconds:0}]},
  {dropIndexes:'audit_events',index:'id_unique'},
  {collMod:'audit_events',validationLevel:'off'},
  {drop:'audit_events'},
  {drop:'customers'},
  {insert:'unreviewed_collection',documents:[{id:'forbidden'}]},
  {dropDatabase:1}
]){
  assert.commandFailedWithCode(runtime.runCommand(command),13);
}
assert.eq(fixture.audit_events.findOne({id:'immutable-fixture'}).action,'fixture.created');
assert.eq(fixture.audit_events.countDocuments({}),1);
assert.eq(fixture.customers.findOne({id:'customer-fixture'}).verified,true);
assert.commandWorked(runtime.runCommand({delete:'customers',deletes:[{q:{id:'customer-fixture'},limit:1}]}));
print('Disposable MongoDB runtime authorization checks passed.');
