#!/bin/bash
# Back up the registration database: a consistent copy of the SQLite file (safe
# while the service is running), kept for KEEP_DAYS days.
# Run as the eliddi user (the systemd timer does):
#
#   sudo -u eliddi /opt/eliddi-registration/deploy/backup.sh
#
# Settings can be overridden from the environment:
#   REGISTRATION_DATABASE  the database   (default /var/lib/eliddi/registration.sqlite3)
#   BACKUP_DIR             where to write (default /var/backups/eliddi-registration)
#   KEEP_DAYS              how long to keep backups (default 30)
set -euo pipefail
umask 077

DB="${REGISTRATION_DATABASE:-/var/lib/eliddi/registration.sqlite3}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/eliddi-registration}"
KEEP_DAYS="${KEEP_DAYS:-30}"

[ -f "$DB" ] || { echo "backup: database $DB not found" >&2; exit 1; }
[ -d "$BACKUP_DIR" ] || { echo "backup: folder $BACKUP_DIR does not exist (create it once, see production.md)" >&2; exit 1; }

dest="$BACKUP_DIR/$(date +%Y%m%d-%H%M%S)"
mkdir "$dest"
sqlite3 "$DB" ".backup '$dest/registration.sqlite3'"

# Check the copy before deleting any old backup
check=$(sqlite3 "$dest/registration.sqlite3" "PRAGMA integrity_check;")
if [ "$check" != "ok" ]; then
    echo "backup: integrity check of $dest failed: $check" >&2
    rm -rf "$dest"
    exit 1
fi

# Delete only folders this script made (named YYYYMMDD-HHMMSS) that are older than KEEP_DAYS
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '[0-9]*-[0-9]*' -mtime +"$KEEP_DAYS" -exec rm -rf {} +

echo "backup: wrote $dest"
