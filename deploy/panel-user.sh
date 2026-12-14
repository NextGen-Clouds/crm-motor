#!/usr/bin/env bash
# حساب پنل مدیریت پیستون (pistonlabs.ir/panel)، یا رمز تازه اگر رمز فراموش شده:
#   sudo bash /srv/motor-crm/app/deploy/panel-user.sh            # حساب admin
#   sudo bash /srv/motor-crm/app/deploy/panel-user.sh mohammad   # حساب دیگر
# رمز تصادفی فقط همین یک بار نشان داده می‌شود. این حساب‌ها ربطی به کاربرهای تعمیرگاه‌ها ندارند.
set -euo pipefail
ROOT=/srv/motor-crm
APP=$ROOT/app
CONF=$ROOT/data/install.conf
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "با sudo اجرا کنید."
NAME="${1:-admin}"
[[ "$NAME" =~ ^[A-Za-z0-9._-]{2,40}$ ]] || fail "نام کاربری فقط حروف انگلیسی، عدد، نقطه، - و _ (۲ تا ۴۰ حرف)."
CONF_SITE_DOMAIN=""
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"
[ -n "$CONF_SITE_DOMAIN" ] || fail "اول نصب را با دامنه و SITE_DOMAIN انجام دهید (README، بخش دامنه)."
install -d -o crm -g crm -m 750 "$ROOT/data/platform"
runuser -u crm -- env HOME="$ROOT" bash -c \
  "cd '$APP' && set -a && . ./.env && set +a && .venv/bin/python manage.py platform_user \"\$0\"" "$NAME"
SCHEME=http
grep -q '^DJANGO_HTTPS=1' "$APP/.env" && SCHEME=https
printf '\n\033[1;32m  آدرس پنل: %s://%s/panel/\033[0m\n' "$SCHEME" "$CONF_SITE_DOMAIN"
