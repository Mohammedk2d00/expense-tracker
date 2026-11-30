#!/usr/bin/env bash
# Ships the current code to the server and restarts it, rolling back if the new version doesn't come up.
# Run as your normal user from the repo (uses sudo for the copy and restart):   bash deploy/deploy.sh
#   1. runs the tests (skip with SKIP_TESTS=1)      2. builds the frontend for the configured BASE_PATH
#   3. copies the code to /opt/expense-tracker (previous version kept in /opt/expense-tracker.prev)
#   4. updates the venv when requirements.txt changed   5. snapshots the database (the new version may migrate it)
#   6. restarts and checks it answers; if not, restores the previous code AND the database snapshot
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
APP_DIR=/opt/expense-tracker
DB=/var/lib/expense-tracker/tracker.db
SNAPSHOT=/var/lib/expense-tracker/backups/pre-deploy.db
# shellcheck disable=SC1090
source <(sudo cat /etc/expense-tracker/service.env)   # BIND, PORT, BASE_PATH (written by install.sh)
cd "$REPO"

if [ "${SKIP_TESTS:-}" != 1 ]; then
  echo "== tests"; .venv/bin/python -m pytest -q
fi
echo "== frontend build (BASE_PATH='$BASE_PATH')"
(cd frontend && npm ci --silent && BASE_PATH=$BASE_PATH npm run build >/dev/null)

echo "== copy to $APP_DIR"
if [ -f "$APP_DIR/main.py" ]; then  # keep the running version for a rollback
  sudo rsync -a --delete --exclude .venv "$APP_DIR/" "$APP_DIR.prev/"
fi
sudo rsync -a --delete --chown=root:root --chmod=D755,F644 \
  --exclude .git --exclude .venv --exclude node_modules --exclude __pycache__ --exclude .pytest_cache \
  --exclude '*.db' --exclude '*.db-*' --exclude CLAUDE.local.md --exclude .github \
  "$REPO/" "$APP_DIR/"

if ! sudo cmp -s "$APP_DIR/requirements.txt" "$APP_DIR/.venv/requirements.installed" 2>/dev/null; then
  echo "== venv (requirements changed)"
  [ -x "$APP_DIR/.venv/bin/python" ] || sudo python3 -m venv "$APP_DIR/.venv"
  sudo "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
  sudo cp "$APP_DIR/requirements.txt" "$APP_DIR/.venv/requirements.installed"
fi

healthy() {  # the API answers "not signed in" (401) when the app is up
  for _ in $(seq 1 20); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "http://$BIND:$PORT/api/auth/me")" = 401 ] && return 0
    sleep 1
  done
  return 1
}
if sudo test -f "$DB"; then
  echo "== database snapshot ($SNAPSHOT)"
  sudo -u expense-tracker sqlite3 "$DB" ".backup '$SNAPSHOT'"   # consistent copy while the old version runs
fi
echo "== restart"
sudo systemctl restart expense-tracker
if healthy; then
  echo "== deployed $(git rev-parse --short HEAD) and healthy"
else
  echo "!! new version did not come up; rolling back" >&2
  sudo journalctl -u expense-tracker -n 20 --no-pager >&2 || true
  if [ -d "$APP_DIR.prev" ]; then
    sudo rsync -a --delete --exclude .venv "$APP_DIR.prev/" "$APP_DIR/"
    sudo systemctl stop expense-tracker
    if sudo test -f "$SNAPSHOT"; then  # the new version may have migrated the database; the old code needs the old one
      sudo -u expense-tracker sqlite3 "$DB" ".restore '$SNAPSHOT'" && echo "database restored from $SNAPSHOT" >&2
    fi
    sudo systemctl start expense-tracker
    healthy && echo "rolled back to the previous version" >&2
  fi
  exit 1
fi
