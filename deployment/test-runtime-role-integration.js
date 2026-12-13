// Run only in an isolated, disposable MongoDB container with authorization enabled.
'use strict';
if (process.env.RTEQ_DISPOSABLE_DB_TEST !== '1') throw new Error('Disposable authorization fixture required.');
const {randomBytes}=require('crypto');
const check=require('node:assert/strict');
function commandWorked(result){check.equal(Number(result.ok),1);check.equal((result.writeErrors||[]).length,0);}
function denied(command){let result;try{result=runtime.runCommand(command);}catch(error){check.equal(Number(error.code),13);return;}
  check.equal(Number(result.code||result.writeErrors?.[0]?.code),13);}

const {ROLE_NAME,buildRuntimePrivileges}=require('/tmp/mongo-runtime-role.js');
const name='rteq_role_fixture';
const fixture=db.getSiblingDB(name);
if (fixture.getCollectionNames().length || fixture.getUser('runtime_fixture') || fixture.getRole(ROLE_NAME)) {
  throw new Error('Fixture must be empty; never reuse an existing database.');
}
const collections=['audit_events','customers','editor_recovery','workshop_jobs','shop_saved_carts','payment_events'];
commandWorked(fixture.runCommand({create:'audit_events'}));
commandWorked(fixture.runCommand({create:'customers'}));
commandWorked(fixture.runCommand({create:'payment_events'}));
commandWorked(fixture.runCommand({createIndexes:'audit_events',indexes:[{key:{id:1},name:'id_unique',unique:true}]}));
fixture.createRole({role:ROLE_NAME,privileges:buildRuntimePrivileges(name,collections),roles:[]});
const password=randomBytes(32).toString('hex');
fixture.createUser({user:'runtime_fixture',pwd:password,roles:[{role:ROLE_NAME,db:name}]});
const runtime=new Mongo('mongodb://runtime_fixture:'+password+'@127.0.0.1:27017/'+name+'?authSource='+name).getDB(name);
const status=runtime.runCommand({connectionStatus:1});
commandWorked(status);
const assignedRoles=status.authInfo.authenticatedUserRoles;
check.equal(assignedRoles.length,1);
check.equal(String(assignedRoles[0].role),ROLE_NAME);
check.equal(String(assignedRoles[0].db),name);
commandWorked(runtime.runCommand({insert:'customers',documents:[{id:'customer-fixture'}]}));
commandWorked(runtime.runCommand({update:'customers',updates:[{q:{id:'customer-fixture'},u:{$set:{verified:true}}}]}));
commandWorked(runtime.runCommand({createIndexes:'customers',indexes:[{key:{id:1},name:'fixture_id'}]}));
commandWorked(runtime.runCommand({createIndexes:'payment_events',indexes:[
  {key:{id:1},name:'payment_event_id',unique:true,sparse:true},
  {key:{provider:1,event_id:1},name:'payment_provider_event_unique',unique:true},
  {key:{provider:1,status:1,next_attempt_at:1,created_at:1},name:'payment_event_worker_queue'}
]}));
commandWorked(runtime.runCommand({insert:'payment_events',documents:[{
  id:'payment-event-fixture',provider:'stripe',event_id:'evt_fixture',
  status:'queued',attempt_count:0,processed:false,created_at:new Date().toISOString()
}]}));
commandWorked(runtime.runCommand({update:'payment_events',updates:[{
  q:{provider:'stripe',event_id:'evt_fixture',processed:false},
  u:{$set:{status:'processing'},$inc:{attempt_count:1}}
}]}));
check.equal(runtime.payment_events.findOne({provider:'stripe',event_id:'evt_fixture'}).attempt_count,1);

// Prove the optional collections work with collection-level grants only.
for(const collection of ['editor_recovery','workshop_jobs','shop_saved_carts']){
  commandWorked(runtime.runCommand({create:collection}));
}
commandWorked(runtime.runCommand({createIndexes:'editor_recovery',indexes:[
  {key:{expires_at:1},name:'editor_recovery_expiry',expireAfterSeconds:0}
]}));
commandWorked(runtime.runCommand({createIndexes:'workshop_jobs',indexes:[
  {key:{id:1},name:'id_1',unique:true},
  {key:{customer_id:1,vehicle_id:1,updated_at:-1},name:'vehicle_history'},
  {key:{customer_id:1,status:1,due:1},name:'jobs_by_due'}
]}));
commandWorked(runtime.runCommand({createIndexes:'shop_saved_carts',indexes:[
  {key:{expires_at:1},name:'saved_cart_expiry',expireAfterSeconds:0}
]}));
const draft={_id:'fixture',tag:'copy',expires_at:new Date(Date.now()+3600000)};
commandWorked(runtime.runCommand({insert:'editor_recovery',documents:[draft]}));
check.equal(runtime.editor_recovery.findOne({_id:'fixture'}).tag,'copy');
commandWorked(runtime.runCommand({delete:'editor_recovery',deletes:[{q:{_id:'fixture',tag:'copy'},limit:1}]}));
check.equal(runtime.editor_recovery.findOne({_id:'fixture'}),null);
commandWorked(runtime.runCommand({insert:'workshop_jobs',documents:[{id:'one',customer_id:'c1',record_version:1}]}));
commandWorked(runtime.runCommand({update:'workshop_jobs',updates:[
  {q:{id:'one',customer_id:'c1',record_version:1},u:{$set:{status:'working'},$inc:{record_version:1}}}
]}));
check.equal(runtime.workshop_jobs.findOne({id:'one'}).record_version,2);
commandWorked(runtime.runCommand({insert:'audit_events',documents:[{id:'immutable-fixture',action:'fixture.created'}]}));
commandWorked(runtime.runCommand({find:'audit_events',filter:{id:'immutable-fixture'}}));
commandWorked(runtime.runCommand({listIndexes:'audit_events'}));
for(const command of [
  {update:'audit_events',updates:[{q:{id:'immutable-fixture'},u:{$set:{action:'changed'}}}]},
  {delete:'audit_events',deletes:[{q:{},limit:0}]},
  {createIndexes:'audit_events',indexes:[{key:{created_at:1},name:'bad_ttl',expireAfterSeconds:0}]},
  {dropIndexes:'audit_events',index:'id_unique'},
  {collMod:'audit_events',validationLevel:'off'},
  {drop:'audit_events'},
  {drop:'customers'},
  {drop:'editor_recovery'},
  {drop:'workshop_jobs'},
  {insert:'unreviewed_collection',documents:[{id:'forbidden'}]},
  {dropDatabase:1}
]){
  denied(command);
}
check.deepEqual(fixture.audit_events.findOne({id:'immutable-fixture'}).action,'fixture.created');
check.deepEqual(fixture.audit_events.countDocuments({}),1);
check.deepEqual(fixture.customers.findOne({id:'customer-fixture'}).verified,true);
commandWorked(runtime.runCommand({delete:'customers',deletes:[{q:{id:'customer-fixture'},limit:1}]}));
print('Disposable MongoDB runtime authorization checks passed.');
