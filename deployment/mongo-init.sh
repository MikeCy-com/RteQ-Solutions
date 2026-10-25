#!/usr/bin/env bash
set -Eeuo pipefail

mongo_url="${MONGO_URL:?MONGO_URL is required}"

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
    echo "MongoDB replica set is PRIMARY."
    exit 0
  fi
  sleep 2
done

echo "MongoDB replica set did not become PRIMARY." >&2
exit 1
