#!/usr/bin/env bash
# Installs (or updates) the Expense Tracker as a systemd service that starts at boot and restarts on crashes.
#
#   sudo BIND=127.0.0.1 PORT=8110 BASE_PATH=/expenses bash deploy/install.sh
#
# BIND        address to listen on: where your reverse proxy can reach it (default 127.0.0.1; e.g. a Docker bridge IP)
# PORT        port to listen on (default 8110)
# BASE_PATH   URL path the proxy serves the app under (default /expenses; empty = root of its own host).
#             Build the frontend with the same value.
# DATA_DIR    where the database lives (default ~/.local/share/expense-tracker of the user running sudo)
# ALLOW_FROM  optional subnet for a ufw rule so the proxy may reach PORT (e.g. 172.18.0.0/16)
#
# Create the first (admin) account before or after:  DB_PATH=$DATA_DIR/tracker.db .venv/bin/python manage.py create-user
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo bash deploy/install.sh" >&2; exit 1; }
RUN_USER=${SUDO_USER:?Run it with sudo from your normal account, not as root directly}
APP_DIR=$(cd "$(dirname "$0")/.." && pwd)
RUN_HOME=$(getent passwd "$RUN_USER" | cut -d: -f6)
DATA_DIR=${DATA_DIR:-$RUN_HOME/.local/share/expense-tracker}
BIND=${BIND:-127.0.0.1}
PORT=${PORT:-8110}
BASE_PATH=${BASE_PATH-/expenses}  # set BASE_PATH= (empty) to serve at the root of its own host

[[ "$PORT" =~ ^[0-9]+$ ]] || { echo "PORT must be a number" >&2; exit 1; }
[ -x "$APP_DIR/.venv/bin/uvicorn" ] || { echo "Set up the venv first: python -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2; exit 1; }
[ -f "$APP_DIR/frontend/dist/index.html" ] || { echo "Build the frontend first: cd frontend && BASE_PATH=$BASE_PATH npm run build" >&2; exit 1; }

install -d -m 700 -o "$RUN_USER" -g "$RUN_USER" "$DATA_DIR"
sed -e "s|@USER@|$RUN_USER|g" -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@DATA_DIR@|$DATA_DIR|g" \
    -e "s|@BIND@|$BIND|g" -e "s|@PORT@|$PORT|g" -e "s|@BASE_PATH@|$BASE_PATH|g" \
    "$APP_DIR/deploy/expense-tracker.service.in" > /etc/systemd/system/expense-tracker.service
chmod 644 /etc/systemd/system/expense-tracker.service
if [ -n "${ALLOW_FROM:-}" ]; then
  ufw allow from "$ALLOW_FROM" to "$BIND" port "$PORT" proto tcp comment 'expense tracker via reverse proxy'
fi
systemctl daemon-reload
systemctl enable expense-tracker
systemctl restart expense-tracker
sleep 2
systemctl --no-pager --lines=5 status expense-tracker
