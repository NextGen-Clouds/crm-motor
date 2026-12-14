#!/usr/bin/env bash
# گواهی HTTPS برای سرورهایی که از خارج ایران در دسترس نیستند (خطای «Timeout during connect» در certbot).
# Let's Encrypt به‌جای وصل شدن به سرور، یک رکورد TXT در DNS ابر آروان را می‌بیند. یک گواهی برای دامنه و
# همه زیردامنه‌ها (*.pistonlabs.ir) گرفته می‌شود؛ تعمیرگاه تازه گواهی جدا نمی‌خواهد.
#
#   sudo bash /srv/motor-crm/app/deploy/https-arvan.sh
#
# پیش‌نیاز: DNS دامنه در ابر آروان باشد و یک کلید API از پنل آروان (پروفایل ← کلیدهای API).
# کلید را وقتی پرسید paste کنید (روی صفحه دیده نمی‌شود). کلید فقط روی همین سرور می‌ماند
# (/etc/piston/acme، فقط root) و برای تمدید خودکار گواهی (هر ۶۰ روز) لازم است.
# عوض کردن کلید (مثلاً اگر منقضی شد):  sudo NEW_KEY=1 bash /srv/motor-crm/app/deploy/https-arvan.sh
set -euo pipefail

ROOT=/srv/motor-crm
APP=$ROOT/app
DATA=$ROOT/data
CONF=$DATA/install.conf
ACME_DIR=/opt/acme.sh
ACME_VERSION=v3.1.8
ACME_HOME=/etc/piston/acme
SSL_DIR=/etc/piston/ssl
LOG=$DATA/acme.log
# فقط برای آزمایش با سرور ACME آزمایشی؛ در کار واقعی همیشه letsencrypt
ACME_SERVER="${ACME_SERVER:-letsencrypt}"

say()  { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m    ✔ %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail "این اسکریپت را با sudo اجرا کنید."
[ -f "$CONF" ] || fail "اول پیستون را با install.sh نصب کنید."
HOST="" CONF_SITE_DOMAIN=""
# shellcheck disable=SC1090
. "$CONF"
DOMAIN="${CONF_SITE_DOMAIN:-$HOST}"
[[ "$DOMAIN" =~ ^[0-9.]+$ ]] && fail "اول با دامنه نصب کنید؛ گواهی برای IP گرفته نمی‌شود."
acme() { "$ACME_DIR/acme.sh" --home "$ACME_HOME" "$@"; }

say "۱/۴ ابزار گرفتن گواهی (acme.sh)"
if [ "$(git -C "$ACME_DIR" describe --tags 2>/dev/null)" != "$ACME_VERSION" ]; then
  rm -rf "$ACME_DIR"
  git clone -q --depth 1 --branch "$ACME_VERSION" https://github.com/acmesh-official/acme.sh "$ACME_DIR" 2>/dev/null \
    || fail "acme.sh از گیت‌هاب دانلود نشد. اینترنت سرور را بررسی کنید و دوباره بزنید."
fi
umask 077
mkdir -p "$ACME_HOME" "$SSL_DIR"
chmod 700 "$ACME_HOME" "$SSL_DIR"
ok "آماده است ($ACME_VERSION)"

say "۲/۴ کلید API ابر آروان"
export Arvan_Token=""
if [ "${NEW_KEY:-0}" != 1 ] && grep -q "^SAVED_Arvan_Token=" "$ACME_HOME/account.conf" 2>/dev/null; then
  ok "کلید قبلی استفاده می‌شود (برای کلید تازه: NEW_KEY=1)"
else
  printf '    کلید API آروان را paste کنید و Enter بزنید (روی صفحه دیده نمی‌شود):\n    '
  IFS= read -rs Arvan_Token || true
  echo
  Arvan_Token="$(printf '%s' "$Arvan_Token" | tr -d '[:space:]')"
  Arvan_Token="${Arvan_Token#[Aa][Pp][Ii][Kk][Ee][Yy]}"
  [ -n "$Arvan_Token" ] || fail "کلیدی وارد نشد."
  Arvan_Token="Apikey $Arvan_Token"
  # اول مطمئن می‌شویم کلید درست است و دامنه در همین حساب آروان است (کلید در دستور دیده نمی‌شود)
  CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 \
    -H @<(printf 'Authorization: %s\nAccept: application/json\n' "$Arvan_Token") \
    "https://napi.arvancloud.ir/cdn/4.0/domains/$DOMAIN" || true)
  case "$CODE" in
    200) ok "کلید درست است و $DOMAIN در این حساب آروان هست" ;;
    401|403) fail "آروان این کلید را قبول نکرد. یک کلید تازه در پنل آروان بسازید (پروفایل ← کلیدهای API) و دوباره بزنید." ;;
    404) fail "دامنه $DOMAIN در حساب آروانِ این کلید نیست. کلید را از همان حسابی بسازید که DNS دامنه در آن است." ;;
    *) fail "به API آروان وصل نشد (کد $CODE). چند دقیقه بعد دوباره بزنید." ;;
  esac
fi

say "۳/۴ گرفتن گواهی برای $DOMAIN و *.$DOMAIN (۲ تا ۳ دقیقه)"
FORCE=(); [ "${NEW_KEY:-0}" = 1 ] && FORCE=(--force)
set +e
acme --issue --server "$ACME_SERVER" --dns dns_arvan --dnssleep 120 --keylength ec-256 \
  -d "$DOMAIN" -d "*.$DOMAIN" "${FORCE[@]}" >"$LOG" 2>&1
RC=$?
set -e
case "$RC" in
  0) ok "گواهی گرفته شد" ;;
  2) ok "گواهی معتبر از قبل هست؛ لازم به گرفتن دوباره نیست" ;;
  *)
    printf '\033[1;31m    ✘ گواهی گرفته نشد. دلیل (گزارش کامل: %s):\033[0m\n' "$LOG"
    grep -iE "error|invalid|unauthorized|timeout|detail|status" "$LOG" | grep -v "Arvan_Token" | tail -8 | sed 's/^/      /' || true
    exit 1 ;;
esac
acme --install-cert -d "$DOMAIN" --ecc \
  --fullchain-file "$SSL_DIR/fullchain.pem" --key-file "$SSL_DIR/key.pem" \
  --reloadcmd "nginx -t -q && systemctl reload nginx" >>"$LOG" 2>&1 \
  || fail "گواهی گرفته شد ولی کپی نشد. گزارش: $LOG"
# تمدید خودکار (acme.sh گواهی‌هایی را که کمتر از ۳۰ روز اعتبار دارند تمدید می‌کند)
printf '# تمدید گواهی HTTPS پیستون از راه DNS آروان\n41 2 * * * root %s/acme.sh --cron --home %s > %s/acme-renew.log 2>&1\n' \
  "$ACME_DIR" "$ACME_HOME" "$DATA" > /etc/cron.d/piston-acme
chmod 644 /etc/cron.d/piston-acme
ok "تمدید خودکار روشن است"

say "۴/۴ روشن کردن HTTPS روی پیستون"
umask 022
bash "$APP/deploy/install.sh" | tail -12
