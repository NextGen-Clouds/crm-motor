#!/usr/bin/env bash
# بکاپ روزانه دیتابیس؛ ۳۰ نسخه آخر نگه داشته می‌شود.
set -euo pipefail
DB=/srv/motor-crm/data/db.sqlite3
DEST=/srv/motor-crm/backups
mkdir -p "$DEST"
STAMP=$(date +%Y-%m-%d)
sqlite3 "$DB" ".backup '$DEST/db-$STAMP.sqlite3'"
gzip -f "$DEST/db-$STAMP.sqlite3"
ls -1t "$DEST"/db-*.sqlite3.gz | tail -n +31 | xargs -r rm --
