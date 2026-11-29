#!/usr/bin/env bash
# Turns a backup file back into a database:  bash deploy/restore.sh tracker-Mon.db.zst.gpg restored.db
# Asks for the backup passphrase (or reads it from $PASSPHRASE_FILE if set). Never overwrites an existing file; stop the service and swap files yourself:
#   sudo systemctl stop expense-tracker && sudo install -o expense-tracker -g expense-tracker -m 600 restored.db \
#     /var/lib/expense-tracker/tracker.db && sudo systemctl start expense-tracker
set -euo pipefail
umask 077
src=${1:?usage: restore.sh <backup.db.zst.gpg> <output.db>}
out=${2:?usage: restore.sh <backup.db.zst.gpg> <output.db>}
[ ! -e "$out" ] || { echo "$out already exists; pick a new name" >&2; exit 1; }
if [ -n "${PASSPHRASE_FILE:-}" ]; then
  gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE" --decrypt "$src" | zstd -q -d -o "$out"
else
  gpg --quiet --decrypt "$src" | zstd -q -d -o "$out"
fi
check=$(sqlite3 "$out" "PRAGMA integrity_check")
[ "$check" = "ok" ] || { echo "restored file failed its integrity check: $check" >&2; exit 1; }
echo "restored to $out: $(sqlite3 "$out" "SELECT COUNT(*) FROM users") users, $(sqlite3 "$out" "SELECT COUNT(*) FROM expenses") expenses"
