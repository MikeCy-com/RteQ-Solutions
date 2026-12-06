#!/usr/bin/env bash
set -euo pipefail

service=${1:?provide a service}
image=${2:?provide the verified local image}
container=rteq-promotion-test
volume=rteq-promotion-signatures
cleanup() {
    docker rm -fv "$container" >/dev/null 2>&1 || true
    if [[ "$service" == scanner ]]; then
        docker volume rm "$volume" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

case "$service" in
    mongo-server)
        export MONGO_INITDB_ROOT_USERNAME=rteq_fixture
        MONGO_INITDB_ROOT_PASSWORD="$(openssl rand -hex 32)"
        MONGO_REPLICA_KEY="$(openssl rand -hex 32)"
        export MONGO_INITDB_ROOT_PASSWORD MONGO_REPLICA_KEY
        docker run -d --network none --name "$container" --entrypoint /bin/bash \
            -e MONGO_INITDB_ROOT_USERNAME -e MONGO_INITDB_ROOT_PASSWORD -e MONGO_REPLICA_KEY "$image" -ec '
                printf "%s" "$MONGO_REPLICA_KEY" > /tmp/mongo-keyfile
                chown mongodb:mongodb /tmp/mongo-keyfile
                chmod 0400 /tmp/mongo-keyfile
                printf "storage:\n  dbPath: /data/db\n" > /tmp/test.yaml
                exec /usr/local/bin/docker-entrypoint.sh mongod --config /tmp/test.yaml \
                    --replSet rs0 --bind_ip 127.0.0.1 --keyFile /tmp/mongo-keyfile
            '
        for attempt in $(seq 1 90); do
            if docker exec "$container" sh -ec '
                test "$(cat /proc/1/comm)" = mongod
                mongosh --quiet --norc -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" \
                    --authenticationDatabase admin --eval "quit(db.adminCommand({ping:1}).ok === 1 ? 0 : 1)"
            ' >/dev/null 2>&1; then
                exit 0
            fi
            sleep 2
        done
        echo 'MongoDB did not start its authenticated replica-set daemon.' >&2
        exit 1
        ;;
    scanner)
        docker volume create "$volume" >/dev/null
        limits=(--memory 4g --cpus 2 --pids-limit 128 --security-opt no-new-privileges)
        timeout 8m docker run --rm "${limits[@]}" -v "$volume:/var/lib/clamav" "$image" freshclam --foreground --stdout
        docker run -d --name "$container" "${limits[@]}" -v "$volume:/var/lib/clamav" \
            -p 127.0.0.1:13310:3310 -e TZ=Etc/UTC -e CLAMAV_NO_FRESHCLAMD=false -e CLAMAV_NO_MILTERD=true \
            -e FRESHCLAM_CHECKS=12 -e CLAMD_CONF_MaxThreads=2 -e CLAMD_CONF_MaxQueue=8 \
            -e CLAMD_CONF_StreamMaxLength=25M -e CLAMD_CONF_MaxFileSize=25M -e CLAMD_CONF_MaxScanSize=100M \
            -e CLAMD_CONF_AlertExceedsMax=yes -e CLAMD_CONF_AlertEncrypted=yes "$image"
        PYTHONPATH=backend python3 - <<'PY'
import base64
import time

from clamav_client import ScannerUnavailable, check_health, scan_remote

address = ("127.0.0.1", 13310)
for attempt in range(120):
    try:
        check_health(address)
        break
    except ScannerUnavailable:
        time.sleep(5)
else:
    raise SystemExit("ClamAV did not become ready with fresh signed definitions")

eicar = base64.b64decode("WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNULUZJTEUhJEgrSCo=")
if scan_remote(address, b"RTEQ scanner health check") != "clean" or scan_remote(address, eicar) != "rejected":
    raise SystemExit("Unexpected ClamAV verdict")
PY
        ;;
    *) echo "Unrecognized runtime service: $service" >&2; exit 2 ;;
esac
