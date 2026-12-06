#!/usr/bin/env bash
# Exercise the Hostinger profile's own command against the candidate image and this checkout.
set -euo pipefail
service=${1:?usage: test-hostinger-runtime.sh api|frontend IMAGE}
image=${2:?image required}
case "$service" in
  api|frontend) ;;
  *) echo "Unknown service: $service" >&2; exit 2 ;;
esac

profile="$(docker compose --env-file /dev/null -f docker-compose.hostinger.yml config --no-interpolate --format json)"
startup="$(jq -er --arg service "$service" '.services[$service].command | if length == 1 then .[0] else error("unexpected service command") end' <<<"$profile")"
account="$(jq -er --arg service "$service" '.services[$service].user' <<<"$profile")"
entrypoint="$(jq -ce --arg service "$service" '.services[$service].entrypoint' <<<"$profile")"
test "$entrypoint" = '["/bin/sh","-ec"]'
common=(--user "$account" --cap-drop ALL --security-opt no-new-privileges --entrypoint /bin/sh)
if [[ "$service" == api ]]; then
  test "$account" = 10001:10001
  # Install the full mounted graph with the real startup command, then inspect it before starting the API.
  server='exec python -m proxy_policy'
  [[ "$startup" == *"$server" ]] || { echo "Unexpected backend entrypoint" >&2; exit 1; }
  preflight="${startup%"$server"}"
  preflight+="exec python /check-runtime.py"
  docker run --rm "${common[@]}" \
    --mount "type=bind,src=$PWD/backend,dst=/src/backend,readonly" \
    --mount "type=bind,src=$PWD/deployment/check-hostinger-python.py,dst=/check-runtime.py,readonly" \
    --workdir /src/backend "$image" -ec "$preflight"
  exit 0
fi

test "$account" = 1000:1000
container="$(docker create "${common[@]}" \
  --mount "type=bind,src=$PWD/frontend,dst=/src/frontend,readonly" \
  -e NODE_ENV=production -e PORT=3000 -e PUBLIC_APP_URL=https://example.invalid \
  -e REACT_APP_BACKEND_URL=https://example.invalid "$image" -ec "$startup")"
trap 'docker rm -fv "$container" >/dev/null 2>&1 || true' EXIT
docker start "$container" >/dev/null
for _ in $(seq 1 180); do
  if [[ "$(docker inspect --format '{{.State.Running}}' "$container")" != true ]]; then break; fi
  if docker exec "$container" node -e '
      (async () => {
        if (process.getuid() !== 1000 || process.versions.node.split(".")[0] !== "26") throw Error("runtime identity");
        const response = await fetch("http://127.0.0.1:3000/login");
        if (!response.ok || !response.headers.has("content-security-policy") ||
            !response.headers.get("x-robots-tag")?.includes("noindex") ||
            !(await response.text()).includes("<html")) throw Error("frontend response");
      })().catch(() => process.exit(1))' >/dev/null 2>&1; then
    echo "Hostinger frozen Yarn install, frontend build and HTTP check passed"
    exit 0
  fi
  sleep 5
done
docker logs --tail 50 "$container" >&2
exit 1
