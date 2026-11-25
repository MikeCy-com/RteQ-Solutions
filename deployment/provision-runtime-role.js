// Operator-only migration. Run in mongosh with an authorized administrator.
// Does not modify the live application user or automatically authorize unknown collections.
'use strict';
const fs = require('fs');
const path = require('path');
const {ROLE_NAME,buildRuntimePrivileges} = require(path.join(
  process.env.RTEQ_ROLE_POLICY_DIR || '/scripts','mongo-runtime-role.js'));
const database=process.env.DB_NAME;
const inventory=JSON.parse(fs.readFileSync(process.env.RTEQ_APPROVED_COLLECTIONS_FILE,'utf8'));
const privileges=buildRuntimePrivileges(database,inventory);
const appDb=db.getSiblingDB(database);
const existing=appDb.getCollectionNames().filter(name=>!name.startsWith('system.'));
if(existing.some(name=>!inventory.includes(name))) {
  throw new Error('An existing collection is missing from the reviewed inventory. No role changes made.');
}
if(!existing.includes('audit_events'))throw new Error('Initialize and validate audit indexes before provisioning.');
// Refuse to rewrite an existing role, as it might already be assigned in production.
if(appDb.getRole(ROLE_NAME))throw new Error('Restricted role exists. Review changes and migrate explicitly.');
appDb.createRole({role:ROLE_NAME,privileges,roles:[]});
print('Restricted application role created; no user assignments changed.');
