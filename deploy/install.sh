#!/usr/bin/env bash
# One-time (and repeatable) server set-up for the Expense Tracker. Run with sudo, then ship the code with deploy.sh:
#
#   sudo BIND=127.0.0.1 PORT=8110 BASE_PATH= bash deploy/install.sh
#   bash deploy/deploy.sh
#
# Creates:  system user "expense-tracker" (no login shell, no sudo)
#           /opt/expense-tracker      read-only copy of the code + its venv (filled by deploy.sh)
#           /var/lib/expense-tracker  the database and local backups (only the service user can read it)
#           /etc/expense-tracker      service.env (BIND/PORT/BASE_PATH) and, for backups, backup.env + backup.passphrase
# Settings (environment):
#   BIND        where the app listens, reachable by your proxy/sidecar only (default 127.0.0.1)
#   PORT        default 8110
#   BASE_PATH   "" = root of its own host (default), or e.g. /expenses under a path
#   ALLOW_FROM  optional subnet for a ufw rule so a proxy network may reach PORT (e.g. 172.18.0.0/16)
#   IMPORT_DB   optional existing tracker.db to copy in (only if there is no database yet)
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)
SVC=expense-tracker
APP_DIR=/opt/expense-tracker
DATA_DIR=/var/lib/expense-tracker
CONF_DIR=/etc/expense-tracker
BIND=${BIND:-127.0.0.1}
PORT=${PORT:-8110}
BASE_PATH=${BASE_PATH-}
[[ "$PORT" =~ ^[0-9]+$ ]] || { echo "PORT must be a number" >&2; exit 1; }

id "$SVC" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --no-create-home --shell /usr/sbin/nologin "$SVC"
install -d -m 755 -o root -g root "$APP_DIR"
install -d -m 700 -o "$SVC" -g "$SVC" "$DATA_DIR" "$DATA_DIR/backups"
install -d -m 750 -o root -g "$SVC" "$CONF_DIR"
printf 'BIND=%q\nPORT=%q\nBASE_PATH=%q\n' "$BIND" "$PORT" "$BASE_PATH" > "$CONF_DIR/service.env"
chown root:"$SVC" "$CONF_DIR/service.env" && chmod 640 "$CONF_DIR/service.env"

if [ -n "${IMPORT_DB:-}" ] && [ ! -e "$DATA_DIR/tracker.db" ]; then
  sqlite3 "$IMPORT_DB" ".backup '$DATA_DIR/tracker.db'"   # consistent copy, even with WAL
  chown "$SVC:$SVC" "$DATA_DIR/tracker.db" && chmod 600 "$DATA_DIR/tracker.db"
  echo "imported $IMPORT_DB"
fi

render() {  # render <template> <target>
  sed -e "s|@USER@|$SVC|g" -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@DATA_DIR@|$DATA_DIR|g" -e "s|@CONF_DIR@|$CONF_DIR|g" \
      -e "s|@BIND@|$BIND|g" -e "s|@PORT@|$PORT|g" -e "s|@BASE_PATH@|$BASE_PATH|g" "$1" > "$2"
  chmod 644 "$2"
}
render "$REPO/deploy/expense-tracker.service.in" /etc/systemd/system/expense-tracker.service
if [ -f "$CONF_DIR/backup.env" ]; then
  render "$REPO/deploy/expense-tracker-backup.service.in" /etc/systemd/system/expense-tracker-backup.service
  install -m 644 "$REPO/deploy/expense-tracker-backup.timer" /etc/systemd/system/expense-tracker-backup.timer
fi
[ -n "${ALLOW_FROM:-}" ] && ufw allow from "$ALLOW_FROM" to "$BIND" port "$PORT" proto tcp comment 'expense tracker via proxy'
systemctl daemon-reload
systemctl enable expense-tracker
[ -f "$CONF_DIR/backup.env" ] && systemctl enable --now expense-tracker-backup.timer
echo "Set up. Now ship the code: bash deploy/deploy.sh"
