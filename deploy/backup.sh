#!/usr/bin/env bash
# Nightly encrypted backup of the Expense Tracker database (run by expense-tracker-backup.timer, or by hand).
#   1. consistent snapshot while the app runs (SQLite online backup) + integrity check
#   2. zstd compression + gpg AES-256 encryption with a passphrase only the owner keeps
#   3. local copy (last KEEP_LOCAL days) and upload to Nextcloud over WebDAV:
#      tracker-<Weekday>.db.zst.gpg (rolling 7 days) and, on the 1st, tracker-<YYYY-MM>.db.zst.gpg (kept)
# Settings come from $BACKUP_ENV (default ~/.config/expense-tracker/backup.env), written by deploy/backup-setup.sh.
set -euo pipefail
umask 077
BACKUP_ENV=${BACKUP_ENV:-$HOME/.config/expense-tracker/backup.env}
# shellcheck disable=SC1090
source "$BACKUP_ENV"
: "${DB_PATH:?}" "${PASSPHRASE_FILE:?}" "${LOCAL_DIR:?}"
KEEP_LOCAL=${KEEP_LOCAL:-14}
NEXTCLOUD_DIR=${NEXTCLOUD_DIR:-Backups/expense-tracker}

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"  # throwaway keyring folder: works under the read-only-home sandbox, leaves no traces
mkdir -m 700 "$GNUPGHOME"
stamp=$(date +%F)
name="tracker-$stamp.db.zst.gpg"

sqlite3 "$DB_PATH" ".backup '$work/tracker.db'"
check=$(sqlite3 "$work/tracker.db" "PRAGMA integrity_check")
[ "$check" = "ok" ] || { echo "integrity check failed: $check" >&2; exit 1; }

zstd -q -19 -c "$work/tracker.db" | gpg --batch --yes --quiet --pinentry-mode loopback \
  --passphrase-file "$PASSPHRASE_FILE" --symmetric --cipher-algo AES256 -o "$work/$name"

mkdir -p "$LOCAL_DIR"
cp "$work/$name" "$LOCAL_DIR/$name"
find "$LOCAL_DIR" -name 'tracker-*.db.zst.gpg' -mtime +"$KEEP_LOCAL" -delete
echo "local: $LOCAL_DIR/$name ($(du -h "$work/$name" | cut -f1))"

if [ -n "${NEXTCLOUD_URL:-}" ]; then
  base="$NEXTCLOUD_URL/remote.php/dav/files/$NEXTCLOUD_USER"
  # credentials go to curl on stdin, never on the command line where other processes could see them
  dav() { curl -sS --fail-with-body --max-time 300 -K - "$@" <<<"user = \"$NEXTCLOUD_USER:$NEXTCLOUD_APP_PASSWORD\""; }
  path=""
  IFS=/ read -ra parts <<<"$NEXTCLOUD_DIR"
  for part in "${parts[@]}"; do  # create the folders; "already exists" (405) is fine
    path="$path/$part"
    code=$(curl -s -o /dev/null -w '%{http_code}' -K - -X MKCOL "$base$path" <<<"user = \"$NEXTCLOUD_USER:$NEXTCLOUD_APP_PASSWORD\"")
    [[ "$code" =~ ^(201|405)$ ]] || { echo "Nextcloud: can't create $path (HTTP $code)" >&2; exit 1; }
  done
  dav -T "$work/$name" -o /dev/null "$base/$NEXTCLOUD_DIR/tracker-$(date +%a).db.zst.gpg"
  [ "$(date +%d)" = "01" ] && dav -T "$work/$name" -o /dev/null "$base/$NEXTCLOUD_DIR/tracker-$(date +%Y-%m).db.zst.gpg"
  echo "nextcloud: $NEXTCLOUD_DIR/tracker-$(date +%a).db.zst.gpg"
fi
