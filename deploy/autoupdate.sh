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
OLD=$(g rev-parse HEAD) || exit 1
NEW=$(g rev-parse "origin/$BRANCH") || exit 1
if ! g merge-base --is-ancestor "$OLD" "$NEW"; then
  log "نسخهٔ قدیمی یا ناسازگار نصب نشد."
  exit 1
fi
[ "$OLD" = "$NEW" ] && exit 0
[ -f "$BAD" ] && [ "$(cat "$BAD")" = "$NEW" ] && exit 0

log "به‌روزرسانی ${OLD:0:7} → ${NEW:0:7}: $(g log -1 --format=%s "$NEW")"
# Run the new backup implementation even on the first upgrade from the old script.
args=()
[ -z "${CONF_SITE_DOMAIN:-}" ] || args+=(--platform)
if ! g show "$NEW:deploy/snapshot.py" | runuser -u crm -- python3 - pre-update "${args[@]}" >> "$LOG" 2>&1; then
  log "تهیه یا بررسی پشتیبان ناموفق بود. نصب متوقف شد."
  exit 1
fi

TMP=$(mktemp)
g show "$NEW:deploy/install.sh" > "$TMP" || { rm -f "$TMP"; exit 1; }
if PIN_COMMIT="$NEW" bash "$TMP" 9>&- >> "$LOG" 2>&1; then
  log "موفق ✔"
  rm -f "$BAD"
else
  log "ناموفق ✘ برگشت به ${OLD:0:7}"
  echo "$NEW" > "$BAD"
  g show "$OLD:deploy/install.sh" > "$TMP"
  if PIN_COMMIT="$OLD" bash "$TMP" 9>&- >> "$LOG" 2>&1; then log "برگشت موفق"; else log "برگشت هم ناموفق بود؛ لاگ بالا را بررسی کنید"; fi
fi
rm -f "$TMP"
