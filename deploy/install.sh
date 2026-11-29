#!/usr/bin/env bash
# Installs the Expense Tracker as a service that starts at boot.  Run once:  sudo bash deploy/install.sh
# (Create the account first:  DB_PATH=~/.local/share/expense-tracker/tracker.db .venv/bin/python manage.py create-user)
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo bash deploy/install.sh" >&2; exit 1; }

install -m 644 expense-tracker.service /etc/systemd/system/expense-tracker.service
# Let only the Docker network (the Caddy proxy) reach the app's port, like the dashboard API on 8095.
ufw allow from 172.18.0.0/16 to 172.18.0.1 port 8110 proto tcp comment 'expense tracker via Caddy'
systemctl daemon-reload
systemctl enable --now expense-tracker
sleep 2
systemctl --no-pager --lines=5 status expense-tracker
