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

user_setup="var appDb=db.getSiblingDB('${db_name}'); var roles=[{role:'readWrite',db:'${db_name}'}]; if (appDb.getUser('${app_user}')) { appDb.updateUser('${app_user}',{pwd:'${app_password}',roles:roles}); } else { appDb.createUser({user:'${app_user}',pwd:'${app_password}',roles:roles}); }"
mongosh "$mongo_url" --quiet --eval "$user_setup"

echo "MongoDB replica set is PRIMARY and the scoped application user is ready."
