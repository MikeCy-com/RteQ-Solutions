#!/usr/bin/env bash
set -Eeuo pipefail

mongo_url="${MONGO_ROOT_URL:?MONGO_ROOT_URL is required}"
db_name="${DB_NAME:-rteq}"
app_user="${MONGO_APP_USERNAME:?MONGO_APP_USERNAME is required}"
app_password="${MONGO_APP_PASSWORD:?MONGO_APP_PASSWORD is required}"

if [[ ! "$db_name" =~ ^[A-Za-z0-9_-]+$ || ! "$app_user" =~ ^[A-Za-z0-9_-]+$ || ! "$app_password" =~ ^[[:xdigit:]]{64}$ ]]; then
  echo "MongoDB database and application credentials must use the documented safe format." >&2
  exit 1
fi

for attempt in $(seq 1 60); do
  if mongosh "$mongo_url" --quiet --eval 'db.adminCommand({ ping: 1 }).ok' >/dev/null 2>&1; then
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    echo "MongoDB did not become available for replica-set initialization." >&2
    exit 1
  fi
  sleep 2
done

mongosh "$mongo_url" --quiet --eval '
try {
  rs.status();
  print("MongoDB replica set already initialized.");
} catch (err) {
  if (err.code === 94 || err.codeName === "NotYetInitialized") {
    rs.initiate({ _id: "rs0", members: [{ _id: 0, host: "mongo:27017" }] });
  } else {
    throw err;
  }
}'

for attempt in $(seq 1 60); do
  state="$(mongosh "$mongo_url" --quiet --eval 'rs.status().myState' 2>/dev/null || true)"
  if [ "$state" = "1" ]; then
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    echo "MongoDB replica set did not become PRIMARY." >&2
    exit 1
  fi
  sleep 2
done

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export RTEQ_SCHEMA_FILE="${script_dir}/../backend/collection_validators.json"
mongosh "$mongo_url" --quiet --file "${script_dir}/mongo-validators.js"

# Avoid embedding the application password into JavaScript command arguments.
# Restricted mode requires a separately provisioned and reviewed custom role.
mongosh "$mongo_url" --quiet --eval '
const appDb=db.getSiblingDB(process.env.DB_NAME || "rteq");
const username=process.env.MONGO_APP_USERNAME;
const password=process.env.MONGO_APP_PASSWORD;
const restricted=process.env.RTEQ_RESTRICTED_DB_ROLE || "0";
if (!["0","1"].includes(restricted)) throw new Error("Invalid restricted database mode.");
const role=restricted==="1" ? "rteq_runtime_restricted" : "readWrite";
const current=appDb.getUser(username);
if (restricted==="1" && !appDb.getRole(role)) throw new Error("Provision reviewed restricted role first.");
if (restricted==="0" && current && current.roles.some(r=>r.role==="rteq_runtime_restricted")) {
  throw new Error("Refusing to silently restore broad database permissions. Review migration configuration.");
}
const roles=[{role,db:appDb.getName()}];
if(current) appDb.updateUser(username,{pwd:password,roles});
else appDb.createUser({user:username,pwd:password,roles});
'

echo "MongoDB replica set is PRIMARY and the scoped application user is ready."
