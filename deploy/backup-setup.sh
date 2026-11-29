#!/usr/bin/env bash
# One-time set-up of the nightly encrypted backup (after deploy/install.sh). Run as your normal user:
#   bash deploy/backup-setup.sh
# Before: in Nextcloud, Settings > Security > "Create new app password" (name it "expense-tracker-backup").
# Writes /etc/expense-tracker/backup.env and backup.passphrase (readable by root and the service user only),
# runs a first backup as the service user, and installs the 03:30 timer.
set -euo pipefail
umask 077
REPO=$(cd "$(dirname "$0")/.." && pwd)
CONF_DIR=/etc/expense-tracker
DATA_DIR=/var/lib/expense-tracker

read -rp "Nextcloud address (e.g. https://cloud.example:8444): " url
read -rp "Nextcloud username: " user
read -rsp "Nextcloud app password (hidden): " pass; echo
read -rp "Nextcloud folder for backups [Backups/expense-tracker]: " dir
dir=${dir:-Backups/expense-tracker}

{
  printf 'DB_PATH=%q\nLOCAL_DIR=%q\nPASSPHRASE_FILE=%q\nKEEP_LOCAL=14\n' "$DATA_DIR/tracker.db" "$DATA_DIR/backups" "$CONF_DIR/backup.passphrase"
  printf 'NEXTCLOUD_URL=%q\nNEXTCLOUD_USER=%q\nNEXTCLOUD_APP_PASSWORD=%q\nNEXTCLOUD_DIR=%q\n' "${url%/}" "$user" "$pass" "$dir"
} | sudo install -m 640 -o root -g expense-tracker /dev/stdin "$CONF_DIR/backup.env"

if ! sudo test -s "$CONF_DIR/backup.passphrase"; then
  phrase=$(openssl rand -base64 32)
  printf '%s\n' "$phrase" | sudo install -m 640 -o root -g expense-tracker /dev/stdin "$CONF_DIR/backup.passphrase"
  echo
  echo "================================================================================"
  echo " BACKUP PASSPHRASE (shown once). Save it in your password manager NOW."
  echo " Without it the backups can't be opened, e.g. if this server dies:"
  echo
  echo "   $phrase"
  echo "================================================================================"
  read -rp "Press Enter once it is saved... "
fi

# shellcheck disable=SC1090
source <(sudo cat "$CONF_DIR/service.env")
sudo BIND="$BIND" PORT="$PORT" BASE_PATH="$BASE_PATH" bash "$REPO/deploy/install.sh" >/dev/null  # adds the backup timer
echo "Running a first backup..."
sudo systemctl start expense-tracker-backup.service
sudo journalctl -u expense-tracker-backup -n 3 --no-pager -o cat
systemctl list-timers expense-tracker-backup.timer --no-pager | head -2
