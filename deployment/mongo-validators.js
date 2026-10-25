// Runs only in the privileged, one-shot MongoDB deployment initializer.
const schemas = JSON.parse(require('fs').readFileSync(process.env.RTEQ_SCHEMA_FILE, 'utf8'));
const appDb = db.getSiblingDB(process.env.DB_NAME || 'rteq');
const existing = new Set(appDb.getCollectionNames());
function commandWorked(result) {
  if (result.ok !== 1) throw new Error(result.errmsg || 'MongoDB validator initialization failed');
}
for (const [name, schema] of Object.entries(schemas)) {
  const options = {
    validator: {$jsonSchema: {bsonType: 'object', ...schema}},
    validationLevel: 'strict',
    validationAction: 'error',
  };
  if (existing.has(name)) {
    commandWorked(appDb.runCommand({collMod: name, ...options}));
  } else {
    commandWorked(appDb.createCollection(name, options));
  }
}
print(`Installed strict validators for ${Object.keys(schemas).length} collections.`);
