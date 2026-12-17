#!/usr/bin/env bash
# نصب نسخه تازه از یک فایل، وقتی سرور به گیت‌هاب دسترسی ندارد (مثلاً اینترنت فقط داخلی است).
#
# ۱) فایل piston.bundle را بگیرید: از Claude، یا روی کامپیوتر خودتان (که به گیت‌هاب وصل است):
#      git clone -b claude/v3-accounting-inventory-redesign https://github.com/NextGen-Clouds/crm-motor.git piston
#      cd piston && git bundle create piston.bundle claude/v3-accounting-inventory-redesign
#    (دفعه‌های بعد: cd piston && git pull && همان git bundle create ...)
# ۲) فایل را به سرور بفرستید (از اینترنت داخلی):   scp piston.bundle <کاربر>@<IP سرور>:
# ۳) روی سرور:   sudo bash /srv/motor-crm/app/deploy/update-from-file.sh ~/piston.bundle
#
# همان کار به‌روزرسانی خودکار را می‌کند: بکاپ دیتابیس‌ها، نصب، و اگر برنامه بالا نیامد برگشت به نسخه قبل.
# نسخه قدیمی‌تر از نسخه نصب‌شده قبول نمی‌شود.
set -euo pipefail
ROOT=/srv/motor-crm
APP=$ROOT/app
CONF=$ROOT/data/install.conf
LOG=$ROOT/update.log
ok() { printf '  \033[32m✔\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
g() { runuser -u crm -- env HOME="$ROOT" git -C "$APP" "$@"; }

[ "$(id -u)" = 0 ] || fail "با sudo اجرا کنید."
FILE="${1:-}"
[ -n "$FILE" ] && [ -f "$FILE" ] || fail "فایل را بدهید، مثلاً: sudo bash $0 ~/piston.bundle"
[ -d "$APP/.git" ] && [ -f "$CONF" ] || fail "برنامه هنوز روی این سرور نصب نشده (install.sh)."
BRANCH=""
# shellcheck disable=SC1090
. "$CONF"
[ -n "$BRANCH" ] || fail "شاخه در $CONF نیست."

# کاربر crm باید بتواند فایل را بخواند (فایل در پوشه خانه شما برای او بسته است)
COPY=$(mktemp -p "$ROOT" .update-XXXXXX.bundle)
trap 'rm -f "$COPY"' EXIT
cp "$FILE" "$COPY"
chown crm "$COPY"
chmod 600 "$COPY"

g bundle verify "$COPY" >/dev/null 2>&1 || fail "فایل خراب است یا کامل نرسیده. دوباره بفرستید."
REF=$(g bundle list-heads "$COPY" | awk -v b="$BRANCH" '$2 == "refs/heads/" b || $2 == "refs/remotes/origin/" b { print $2; exit }')
[ -n "$REF" ] || fail "شاخه $BRANCH در این فایل نیست."
# اول در یک جای موقت، بعد مقایسه صریح: نسخه نصب‌شده باید جزو تاریخچه نسخه تازه باشد (قدیمی‌تر یا شاخه دیگر قبول نمی‌شود)
g fetch -q "$COPY" "+$REF:refs/piston/incoming" || fail "خواندن فایل نشد."
NEW=$(g rev-parse refs/piston/incoming)
OLD=$(g rev-parse HEAD)
g update-ref -d refs/piston/incoming
g merge-base --is-ancestor "$OLD" "$NEW" \
  || fail "این فایل از نسخه‌ای که روی سرور نصب است قدیمی‌تر است (یا از شاخه دیگری است)؛ فایل تازه بگیرید."
g update-ref "refs/remotes/origin/$BRANCH" "$NEW"
ok "کد تازه رسید: $(g log -1 --format='%h %s' "$NEW")"
if [ "$OLD" = "$NEW" ]; then
  ok "همین نسخه از قبل نصب است."
  exit 0
fi

# همان به‌روزرسانی خودکارِ نسخه تازه (بکاپ، نصب، برگشت اگر خراب شد)
printf '  نصب... (گزارش کامل: %s)\n' "$LOG"
AU=$(mktemp)
g show "$NEW:deploy/autoupdate.sh" > "$AU"
for i in $(seq 1 30); do
  bash "$AU" || break  # خطا (مثلاً بکاپ نشد): دوباره امتحان کردن فایده ندارد
  [ "$(g rev-parse HEAD)" != "$OLD" ] && break
  grep -qx "$NEW" "$ROOT/data/bad-commit" 2>/dev/null && break
  # به‌روزرسانی خودکار قبلی هم‌زمان در حال اجراست (و شاید منتظر گیت‌هاب)؛ کمی بعد دوباره
  [ "$i" = 1 ] && printf '  یک به‌روزرسانی دیگر در حال اجراست؛ منتظر می‌مانم (تا ۵ دقیقه)...\n'
  sleep 10
done
rm -f "$AU"
if [ "$(g rev-parse HEAD)" = "$NEW" ]; then
  printf '\n\033[1;32m  نصب شد: %s\033[0m\n\n' "$(g log -1 --format='%h %s')"
else
  tail -n 25 "$LOG" >&2 || true
  fail "نصب نشد و برنامه روی نسخه قبلی ماند. ۲۵ خط آخر گزارش بالاست؛ برای Claude بفرستید."
fi
