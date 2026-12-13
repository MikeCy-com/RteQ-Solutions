#!/usr/bin/env bash
# Run from the reviewed checkout with the same Docker account and Compose
# environment as Hostinger. Never recreate, stop or update the project here.
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -f docker-compose.hostinger.yml)
candidate=${1:-}
[[ $candidate =~ ^[0-9a-f]{40}$ ]] || { echo "Expected a reviewed 40-character commit SHA." >&2; exit 2; }
grep -q 'RTEQ_PREFLIGHT_ONLY: "0"' docker-compose.hostinger.yml || { echo "Upgrade the preflight profile first." >&2; exit 2; }
command -v timeout >/dev/null
command -v flock >/dev/null
exec 9<docker-compose.hostinger.yml
flock -n 9 || { echo "Another preflight is running." >&2; exit 1; }
# A separate checkout must coordinate with the actual VPS project. Never
# create the live lock or run shell commands from its environment file.
if [[ -n ${RTEQ_PROJECT_DIR:-} ]]; then
  project=$RTEQ_PROJECT_DIR
  [[ $project = /* && -f $project/.env && -f $project/.deployment.lock ]] || {
    echo "Expected absolute project path with .env and .deployment.lock" >&2
    exit 2
  }
  exec 8<"$project/.deployment.lock"
  flock -n 8 || { echo "A project update is in progress." >&2; exit 1; }
  compose+=(--env-file "$project/.env")
fi
export RTEQ_SOURCE_REF="$candidate"
echo "Checking required settings and Docker access"
timeout 30 "${compose[@]}" config --quiet
timeout 30 docker info --format '{{.ServerVersion}}'
echo "Pulling pinned images. If denied, check GHCR package permissions for the Docker Manager account."
timeout -k 15 600 "${compose[@]}" pull
echo "Checking the Git checkout in temporary container storage"
probe="rteq-preflight-$$-$RANDOM"
cleanup_probe() {
  timeout 20 docker rm -f "$probe" >/dev/null 2>&1 || true
}
trap cleanup_probe EXIT
result=$(timeout -k 10 180 "${compose[@]}" run --rm --no-deps -T --name "$probe" \
  -e RTEQ_PREFLIGHT_ONLY=1 -e "RTEQ_SOURCE_REF=$candidate" source)
grep -Fxq "RTEQ candidate $candidate" <<<"$result" || { echo "The source check did not confirm the requested SHA." >&2; exit 1; }
trap - EXIT
echo "Preflight passed for $candidate. No release started."
echo "Pin RTEQ_SOURCE_REF=$candidate in the approved release profile. Preserve deployment-specific overrides."
