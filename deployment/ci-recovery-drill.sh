#!/usr/bin/env bash
# Synthetic data in disposable, network-isolated containers. Never accept a database URI.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true && "$#" == 0 ]]
umask 077
# The release scanner supplies the ID of the exact image it just scanned.
# The separate application CI job uses its existing disposable fixture image.
drill_image=${RTEQ_DRILL_IMAGE_ID:-}
if [[ -n "$drill_image" ]]; then
  [[ "$drill_image" =~ ^sha256:[0-9a-f]{64}$ ]]
else
  drill_image=$(docker image inspect --format '{{.Id}}' mongo:7.0)
fi
echo "Checking isolated database recovery with $drill_image"
source_db="rteq-drill-source-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
restored_db="rteq-drill-restore-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
work=$(mktemp -d "$RUNNER_TEMP/rteq-drill.XXXXXX")
cleanup() {
  docker rm -fv "$source_db" "$restored_db" >/dev/null 2>&1 || true
  rm -f "$work/key" "$work/archive.age" "$work/archive.sha256"
  rmdir "$work" || true
}
trap cleanup EXIT
for container in "$source_db" "$restored_db"; do
  docker run --detach --network none --name "$container" --pull never "$drill_image" mongod --replSet rehearsal --bind_ip 127.0.0.1 >/dev/null
  for i in {1..30}; do
    if docker exec "$container" mongosh --quiet --eval 'db.adminCommand({ping:1})' >/dev/null 2>&1; then break; fi
    if [[ "$i" == 30 ]]; then echo "Database did not answer the readiness check." >&2; exit 1; fi
    sleep 1
  done
  docker exec "$container" mongosh --quiet --eval 'rs.initiate({_id:"rehearsal",members:[{_id:0,host:"localhost:27017"}]})'
  for i in {1..30}; do
    if docker exec "$container" mongosh --quiet --eval 'if(!db.hello().isWritablePrimary) quit(1)'; then break; fi
    if [[ "$i" == 30 ]]; then echo "Database did not become writable." >&2; exit 1; fi
    sleep 1
  done
done
docker exec "$source_db" mongosh rehearsal_db --quiet --eval '
  db.jobs.createIndex({id:1},{unique:true})
  db.customers.insertOne({id:"workshop"})
  db.jobs.insertOne({id:"card",customer_id:"workshop",state:"before"})
  db.drafts.createIndex({expires_at:1},{expireAfterSeconds:0})
  db.ledger.insertMany([{amount:175},{amount:-175}])'
age-keygen -o "$work/key" 2>/dev/null
recipient=$(age-keygen -y "$work/key")
docker exec "$source_db" mongodump --archive --gzip --oplog | age -r "$recipient" > "$work/archive.age"
sha256sum "$work/archive.age" > "$work/archive.sha256"
docker exec "$source_db" mongosh rehearsal_db --quiet --eval 'db.jobs.updateOne({id:"card"},{$set:{state:"after"}})'
sha256sum --check "$work/archive.sha256"
age -d -i "$work/key" "$work/archive.age" | docker exec -i "$restored_db" mongorestore --archive --gzip --oplogReplay --stopOnError
docker exec "$restored_db" mongosh rehearsal_db --quiet --eval '
  const job=db.jobs.findOne({id:"card"})
  require("node:assert/strict").equal(job.state,"before")
  require("node:assert/strict").equal(db.customers.countDocuments({id:job.customer_id}),1)
  require("node:assert/strict").ok(db.jobs.getIndexes().some(i=>i.key.id===1 && i.unique))
  require("node:assert/strict").ok(db.drafts.getIndexes().some(i=>i.key.expires_at===1 && Number(i.expireAfterSeconds)===0))
  require("node:assert/strict").equal(db.ledger.countDocuments({}),2)
  require("node:assert/strict").equal(db.ledger.aggregate([{$group:{_id:null,balance:{$sum:"$amount"}}}]).next().balance,0)'
docker exec "$source_db" mongosh rehearsal_db --quiet --eval 'require("node:assert/strict").equal(db.jobs.findOne({id:"card"}).state,"after")'
echo "Isolated encrypted backup and rollback drill passed"
