#!/usr/bin/env bash
# به‌روزرسانی خودکار از گیت‌هاب. systemd هر ۳ دقیقه اجرایش می‌کند (motor-crm-update.timer).
#
# - اگر کد تازه‌ای روی شاخه آمده باشد: اول از دیتابیس بکاپ می‌گیرد، بعد install.sh همان نسخه تازه را اجرا می‌کند.
# - اگر برنامه بعد از به‌روزرسانی جواب نداد: به نسخه قبلی برمی‌گردد و آن نسخه خراب را دیگر امتحان نمی‌کند
#   تا نسخه بعدی روی گیت‌هاب بیاید.
# - گزارش: /srv/motor-crm/update.log
# خاموش کردن: sudo systemctl disable --now motor-crm-update.timer
set -uo pipefail
ROOT=/srv/motor-crm
APP=$ROOT/app
DATA=$ROOT/data
LOG=$ROOT/update.log
CONF=$DATA/install.conf
BAD=$DATA/bad-commit

[ -f "$CONF" ] || exit 0
# shellcheck disable=SC1090
. "$CONF"
exec 9>/run/motor-crm-update.lock
flock -n 9 || exit 0  # یک به‌روزرسانی دیگر در حال اجراست
cd /

g() { runuser -u crm -- env HOME="$ROOT" git -C "$APP" "$@"; }
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# اینترنت خارج یا گیت‌هاب در دسترس نیست (یا مخزن خصوصی است و کلید سرور ثبت نشده): روزی یک بار در گزارش.
# ادامه می‌دهیم، چون ممکن است کد تازه با فایل رسیده باشد (deploy/update-from-file.sh).
if ERR=$(timeout 90 runuser -u crm -- env HOME="$ROOT" git -C "$APP" fetch -q origin "$BRANCH" 2>&1); then
  rm -f "$DATA/.fetch-failed"
else
  STAMP=$DATA/.fetch-failed
  if [ ! -f "$STAMP" ] || [ -n "$(find "$STAMP" -mmin +1440 2>/dev/null)" ]; then
    log "گرفتن کد از گیت‌هاب نشد: ${ERR:0:200}"
    touch "$STAMP"
  fi
fi
OLD=$(g rev-parse HEAD)
NEW=$(g rev-parse "origin/$BRANCH")
[ "$OLD" = "$NEW" ] && exit 0
[ -f "$BAD" ] && [ "$(cat "$BAD")" = "$NEW" ] && exit 0

log "به‌روزرسانی ${OLD:0:7} → ${NEW:0:7}: $(g log -1 --format=%s "$NEW")"
mkdir -p "$ROOT/backups"
if [ -f "$DATA/db.sqlite3" ]; then
  sqlite3 "$DATA/db.sqlite3" ".backup '$ROOT/backups/pre-update-${OLD:0:7}.sqlite3'" \
    && chown crm:www-data "$ROOT/backups/pre-update-${OLD:0:7}.sqlite3"
  ls -1t "$ROOT"/backups/pre-update-*.sqlite3 2>/dev/null | tail -n +6 | xargs -r rm --
fi
for T in "$DATA"/tenants/*/db.sqlite3; do
  [ -f "$T" ] || continue
  S=$(basename "$(dirname "$T")")
  [ "$S" = demo ] && continue
  mkdir -p "$ROOT/backups/tenants/$S"
  sqlite3 "$T" ".backup '$ROOT/backups/tenants/$S/pre-update-${OLD:0:7}.sqlite3'" || true
  ls -1t "$ROOT/backups/tenants/$S"/pre-update-*.sqlite3 2>/dev/null | tail -n +6 | xargs -r rm --
done
if [ -f "$DATA/platform/db.sqlite3" ]; then
  mkdir -p "$ROOT/backups/platform"
  sqlite3 "$DATA/platform/db.sqlite3" ".backup '$ROOT/backups/platform/pre-update-${OLD:0:7}.sqlite3'" || true
  ls -1t "$ROOT/backups/platform"/pre-update-*.sqlite3 2>/dev/null | tail -n +6 | xargs -r rm --
fi
chown -R crm:www-data "$ROOT/backups" 2>/dev/null || true

TMP=$(mktemp)
g show "$NEW:deploy/install.sh" > "$TMP"
if bash "$TMP" 9>&- >> "$LOG" 2>&1; then
  log "موفق ✔"
  rm -f "$BAD"
else
  log "ناموفق ✘ برگشت به ${OLD:0:7}"
  echo "$NEW" > "$BAD"
  g show "$OLD:deploy/install.sh" > "$TMP"
  if PIN_COMMIT="$OLD" bash "$TMP" 9>&- >> "$LOG" 2>&1; then log "برگشت موفق"; else log "برگشت هم ناموفق بود؛ لاگ بالا را بررسی کنید"; fi
fi
rm -f "$TMP"
