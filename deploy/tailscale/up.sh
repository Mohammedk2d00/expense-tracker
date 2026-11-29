#!/usr/bin/env bash
# Starts or updates the Tailscale sidecar.  bash deploy/tailscale/up.sh
# Settings in $TS_ENV (default ~/.config/expense-tracker/tailscale.env):
#   TS_HOSTNAME=expenses                 machine name -> https://expenses.<tailnet>.ts.net
#   UPSTREAM=http://<app host>:<port>    where the app listens (reachable from DOCKER_NETWORK)
#   DOCKER_NETWORK=<docker network>      network the sidecar joins to reach UPSTREAM
#   TS_IMAGE_TAG=v1.x.y                  pinned tailscale/tailscale image version
# First start: create a one-off auth key (Tailscale admin console > Settings > Keys; not reusable, not ephemeral),
# save it with  read -rsp "Auth key: " k && printf %s "$k" > ~/.config/expense-tracker/ts-secrets/authkey
# (the folder is created by this script), run this script, then delete the key file. In the admin console,
# disable key expiry for the new machine (otherwise it drops off after ~6 months).
set -euo pipefail
cd "$(dirname "$0")"
TS_ENV=${TS_ENV:-$HOME/.config/expense-tracker/tailscale.env}
# shellcheck disable=SC1090
source "$TS_ENV"
: "${TS_HOSTNAME:?}" "${UPSTREAM:?}" "${DOCKER_NETWORK:?}" "${TS_IMAGE_TAG:?}"
TS_STATE=${TS_STATE:-$HOME/.local/share/expense-tracker/tailscale}
TS_SECRETS=${TS_SECRETS:-$HOME/.config/expense-tracker/ts-secrets}
mkdir -p "$TS_STATE" "$TS_SECRETS" && chmod 700 "$TS_STATE" "$TS_SECRETS"
TS_AUTHKEY=""
[ -s "$TS_SECRETS/authkey" ] && TS_AUTHKEY="file:/secrets/authkey"
sed "s|@UPSTREAM@|$UPSTREAM|g" serve.json.in > "$TS_STATE/serve.json"
export TS_HOSTNAME DOCKER_NETWORK TS_IMAGE_TAG TS_STATE TS_SECRETS TS_AUTHKEY RUN_UID="$(id -u)" RUN_GID="$(id -g)"
docker compose -f compose.yml up -d
sleep 5
link=$(docker logs expense-tracker-ts 2>&1 | grep -o 'https://login.tailscale.com/[^ ]*' | tail -1 || true)
if ! docker exec expense-tracker-ts tailscale --socket=/tmp/tailscaled.sock status >/dev/null 2>&1; then
  echo "Not logged in yet. Save a one-time auth key (see the top of this script) and run it again.${link:+ (or open within 60 s: $link)}"
  docker compose -f compose.yml down  # don't keep restarting and creating login links
  exit 1
else
  docker exec expense-tracker-ts tailscale --socket=/tmp/tailscaled.sock funnel status
fi
