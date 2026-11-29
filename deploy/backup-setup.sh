#!/usr/bin/env bash
# One-time set-up of the nightly backup. Run as your normal user (it uses sudo only to install the timer):
#   bash deploy/backup-setup.sh
# Before: in Nextcloud, Settings > Security > "Create new app password" (name it "expense-tracker-backup").
set -euo pipefail
umask 077
APP_DIR=$(cd "$(dirname "$0")/.." && pwd)
CONF=$HOME/.config/expense-tracker
ENV_FILE=$CONF/backup.env
PASSPHRASE_FILE=$CONF/backup.passphrase
DATA_DIR=${DATA_DIR:-$HOME/.local/share/expense-tracker}
mkdir -p "$CONF" && chmod 700 "$CONF"

read -rp "Nextcloud address (e.g. https://cloud.example:8444): " url
read -rp "Nextcloud username: " user
read -rsp "Nextcloud app password (hidden): " pass; echo
read -rp "Nextcloud folder for backups [Backups/expense-tracker]: " dir
dir=${dir:-Backups/expense-tracker}

{
  printf 'DB_PATH=%q\nLOCAL_DIR=%q\nPASSPHRASE_FILE=%q\nKEEP_LOCAL=14\n' "$DATA_DIR/tracker.db" "$DATA_DIR/backups" "$PASSPHRASE_FILE"
  printf 'NEXTCLOUD_URL=%q\nNEXTCLOUD_USER=%q\nNEXTCLOUD_APP_PASSWORD=%q\nNEXTCLOUD_DIR=%q\n' "${url%/}" "$user" "$pass" "$dir"
} > "$ENV_FILE"
chmod 600 "$ENV_FILE"

if [ ! -s "$PASSPHRASE_FILE" ]; then
  openssl rand -base64 32 > "$PASSPHRASE_FILE"
  chmod 600 "$PASSPHRASE_FILE"
  echo
  echo "================================================================================"
  echo " BACKUP PASSPHRASE (shown once). Save it in your password manager NOW."
  echo " Without it the backups can't be opened, e.g. if this server dies:"
  echo
  echo "   $(cat "$PASSPHRASE_FILE")"
  echo "================================================================================"
  read -rp "Press Enter once it is saved... "
fi

echo "Running a first backup..."
BACKUP_ENV=$ENV_FILE bash "$APP_DIR/deploy/backup.sh"

echo "Installing the nightly timer (sudo)..."
tmp=$(mktemp)
sed -e "s|@USER@|$USER|g" -e "s|@HOME@|$HOME|g" -e "s|@ENV_FILE@|$ENV_FILE|g" -e "s|@APP_DIR@|$APP_DIR|g" \
    -e "s|@DATA_DIR@|$DATA_DIR|g" "$APP_DIR/deploy/expense-tracker-backup.service.in" > "$tmp"
sudo install -m 644 "$tmp" /etc/systemd/system/expense-tracker-backup.service
sudo install -m 644 "$APP_DIR/deploy/expense-tracker-backup.timer" /etc/systemd/system/expense-tracker-backup.timer
rm -f "$tmp"
sudo systemctl daemon-reload
sudo systemctl enable --now expense-tracker-backup.timer
systemctl list-timers expense-tracker-backup.timer --no-pager | head -3
echo "Done. Check a run any time: journalctl -u expense-tracker-backup -n 20"
