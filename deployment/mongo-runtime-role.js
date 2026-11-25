// Explicit collection-scoped runtime privileges. No inherited readWrite role.
// Pure policy builder; also imported by offline Node tests.
'use strict';
const ROLE_NAME = 'rteq_runtime_restricted';
const AUDIT = 'audit_events';
const NORMAL_ACTIONS = ['find','insert','update','remove','createCollection',
  'createIndex','dropIndex','listIndexes'];
const AUDIT_ACTIONS = ['find','insert','listIndexes'];

function buildRuntimePrivileges(database, names) {
  if (typeof database !== 'string' || !/^[A-Za-z0-9_-]{1,48}$/.test(database)
      || ['admin','local','config'].includes(database)) {
    throw new Error('An application database is required.');
  }
  if (!Array.isArray(names) || names.length < 2 || names.length > 512
      || names.some(name => typeof name !== 'string' || !/^[a-z][a-z0-9_]{0,79}$/.test(name))
      || new Set(names).size !== names.length || !names.includes(AUDIT)) {
    throw new Error('Review an explicit, unique application collection inventory including audit_events.');
  }
  return [
    {resource:{db:database,collection:''},actions:['listCollections']},
    ...[...names].sort().map(name => ({
      resource:{db:database,collection:name},
      actions:[...(name === AUDIT ? AUDIT_ACTIONS : NORMAL_ACTIONS)]
    }))
  ];
}
module.exports = {ROLE_NAME,AUDIT,buildRuntimePrivileges};
