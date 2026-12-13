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
# عکس‌های کارت کار: هفته‌ای یک بار (جمعه‌ها) یک نسخه کامل، ۸ نسخه آخر نگه داشته می‌شود
MEDIA=/srv/motor-crm/data/media
if [ -d "$MEDIA" ] && [ "$(date +%u)" = "5" ]; then
  tar -czf "$DEST/media-$STAMP.tar.gz" -C "$(dirname "$MEDIA")" "$(basename "$MEDIA")"
  ls -1t "$DEST"/media-*.tar.gz | tail -n +9 | xargs -r rm --
fi
