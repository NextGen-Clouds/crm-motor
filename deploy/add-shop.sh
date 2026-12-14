#!/usr/bin/env bash
# اضافه کردن یک تعمیرگاه تازه با دیتابیس جدا، روی آدرس <نام>.<دامنه>:
#   sudo bash /srv/motor-crm/app/deploy/add-shop.sh rezamotor "تعمیرگاه رضا موتور"
# پیش‌نیاز: سایت معرفی با دامنه نصب شده باشد (SITE_DOMAIN) و رکورد * در DNS به همین سرور اشاره کند.
set -euo pipefail
ROOT=/srv/motor-crm
APP=$ROOT/app
CONF=$ROOT/data/install.conf
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "با sudo اجرا کنید."
SLUG="${1:-}"; NAME="${2:-}"
[ -n "$SLUG" ] || fail 'نام آدرس را بدهید. مثال: sudo bash add-shop.sh rezamotor "تعمیرگاه رضا موتور"'
[[ "$SLUG" =~ ^[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?$ ]] || fail "نام آدرس فقط حروف کوچک انگلیسی، عدد و خط تیره (مثل rezamotor)."
# shellcheck disable=SC1090
. "$CONF"
[ -n "${CONF_SITE_DOMAIN:-}" ] || fail "اول نصب را با دامنه و SITE_DOMAIN انجام دهید (README، بخش دامنه)."
getent hosts "$SLUG.$CONF_SITE_DOMAIN" >/dev/null || fail "$SLUG.$CONF_SITE_DOMAIN به سرور نمی‌رسد. رکورد * را در DNS بسازید."
runuser -u crm -- env HOME="$ROOT" bash -c "cd '$APP' && set -a && . ./.env && set +a && .venv/bin/python manage.py create_tenant '$SLUG' --name \"\$0\"" "$NAME"
# آدرس تازه به nginx و گواهی HTTPS اضافه می‌شود
bash "$APP/deploy/install.sh" "$HOST" "$BRANCH" | tail -6
printf '\n\033[1;32m  تعمیرگاه تازه: https://%s.%s\033[0m\n' "$SLUG" "$CONF_SITE_DOMAIN"
