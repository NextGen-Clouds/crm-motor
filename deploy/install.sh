#!/usr/bin/env bash
# نصب یا به‌روزرسانی پیستون روی سرور اوبونتو (۲۲.۰۴ یا جدیدتر) با یک دستور.
#
#   sudo bash install.sh <IP یا دامنه> [شاخه گیت]
#
# مثال‌ها:
#   sudo bash install.sh 185.226.116.59            # آزمایشی روی IP (بدون HTTPS)
#   sudo bash install.sh piston.ir                 # با دامنه؛ گواهی HTTPS خودکار گرفته می‌شود
#   sudo bash /srv/motor-crm/app/deploy/install.sh # به‌روزرسانی با همان تنظیمات قبلی
#
# اگر pip به اینترنت خارج وصل نشد، آدرس mirror داخلی را بدهید:
#   sudo PIP_INDEX_URL=https://<mirror>/simple bash install.sh ...
#
# اجرای دوباره بی‌خطر است: دیتابیس، عکس‌ها، .env و رمز مدیر دست نمی‌خورند.
#
# به‌روزرسانی خودکار: بعد از نصب، سرور هر ۳ دقیقه گیت‌هاب را چک می‌کند و نسخه تازه را نصب می‌کند
# (deploy/autoupdate.sh). برای نصب بدون آن: sudo AUTO_UPDATE=0 bash install.sh ...
set -euo pipefail

REPO="${REPO:-https://github.com/NextGen-Clouds/crm-motor.git}"
ROOT=/srv/motor-crm
APP=$ROOT/app
DATA=$ROOT/data
CONF=$DATA/install.conf

say()  { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m    ✔ %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
as_crm() { runuser -u crm -- env HOME="$ROOT" "$@"; }

[ "$(id -u)" = 0 ] || fail "این اسکریپت را با sudo اجرا کنید."
cd /

# تنظیمات اجرای قبلی (برای به‌روزرسانی بدون آرگومان)
HOST="" BRANCH="" CONF_AUTO_UPDATE=""
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"
HOST="${1:-$HOST}"
BRANCH="${2:-${BRANCH:-main}}"
AUTO_UPDATE="${AUTO_UPDATE:-${CONF_AUTO_UPDATE:-1}}"
[ -n "$HOST" ] || fail "IP یا دامنه سرور را بدهید. مثال: sudo bash install.sh 185.226.116.59"

if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then IS_IP=1; else IS_IP=0; fi

. /etc/os-release
case "${ID:-}" in
  ubuntu|debian) ;;
  *) fail "این اسکریپت برای اوبونتو یا دبیان است (سیستم این سرور: ${PRETTY_NAME:-نامشخص})." ;;
esac

say "۱/۸ نصب پیش‌نیازها"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip nginx sqlite3 git curl ca-certificates cron >/dev/null
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || fail "پایتون ۳.۱۰ یا جدیدتر لازم است. سیستم‌عامل سرور را اوبونتو ۲۲.۰۴ یا ۲۴.۰۴ بگذارید."
timedatectl set-timezone Asia/Tehran 2>/dev/null || true
if ss -ltnp 2>/dev/null | grep -E ':80\s' | grep -vq nginx; then
  ss -ltnp | grep -E ':80\s' || true
  fail "پورت ۸۰ دست برنامه دیگری است (معمولاً apache). اول آن را متوقف کنید: sudo systemctl disable --now apache2"
fi
ok "$PRETTY_NAME، $(python3 --version)"

say "۲/۸ کاربر و پوشه‌ها"
id crm >/dev/null 2>&1 || adduser --system --group --home "$ROOT" crm >/dev/null
mkdir -p "$DATA/media" "$ROOT/backups"
chown crm:www-data "$ROOT" "$DATA" "$DATA/media" "$ROOT/backups"
chmod 750 "$ROOT"
ok "کاربر crm و پوشه $ROOT"

say "۳/۸ دریافت کد (شاخه $BRANCH)"
if [ -d "$APP/.git" ]; then
  as_crm git -C "$APP" fetch -q origin "$BRANCH"
  as_crm git -C "$APP" checkout -q -B "$BRANCH" "${PIN_COMMIT:-origin/$BRANCH}"
else
  as_crm git clone -q -b "$BRANCH" "$REPO" "$APP" \
    || fail "دریافت کد از گیت‌هاب نشد. اینترنت سرور به github.com را بررسی کنید."
fi
ok "نسخه $(as_crm git -C "$APP" log -1 --format='%h %s')"

say "۴/۸ کتابخانه‌های پایتون"
[ -x "$APP/.venv/bin/python" ] || as_crm python3 -m venv "$APP/.venv"
PIP_ARGS=(-q --disable-pip-version-check)
[ -n "${PIP_INDEX_URL:-}" ] && PIP_ARGS+=(-i "$PIP_INDEX_URL")
as_crm "$APP/.venv/bin/pip" install "${PIP_ARGS[@]}" -r "$APP/requirements.txt" \
  || fail "نصب کتابخانه‌ها نشد. اگر سرور به pypi.org وصل نمی‌شود، با mirror داخلی اجرا کنید:
   sudo PIP_INDEX_URL=https://<آدرس-mirror>/simple bash $0 $HOST $BRANCH
   (آدرس mirror را از شرکت هاستینگ بپرسید.)"
ok "نصب شد"

say "۵/۸ تنظیمات (.env)"
ENVF="$APP/.env"
set_env() {  # set_env KEY VALUE : مقدار را عوض می‌کند یا اضافه می‌کند
  if grep -q "^$1=" "$ENVF"; then sed -i "s|^$1=.*|$1=$2|" "$ENVF"; else echo "$1=$2" >> "$ENVF"; fi
}
if [ ! -f "$ENVF" ]; then
  SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')
  cat > "$ENVF" <<EOF
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=$SECRET
SQLITE_PATH=$DATA/db.sqlite3
MEDIA_ROOT=$DATA/media
SMS_BACKEND=console
KAVENEGAR_API_KEY=
SMS_SENDER=
EOF
  ok "فایل .env با کلید تصادفی ساخته شد"
fi
HOSTS="$HOST"
if [ "$IS_IP" = 0 ] && getent hosts "www.$HOST" >/dev/null; then HOSTS="$HOST,www.$HOST"; fi
set_env DJANGO_ALLOWED_HOSTS "$HOSTS"
if [ "$IS_IP" = 1 ]; then
  set_env DJANGO_HTTPS 0
  set_env DJANGO_CSRF_TRUSTED_ORIGINS "http://$HOST"
fi
chown crm:crm "$ENVF"
chmod 600 "$ENVF"
printf 'HOST=%q\nBRANCH=%q\nCONF_AUTO_UPDATE=%q\n' "$HOST" "$BRANCH" "$AUTO_UPDATE" > "$CONF"
ok "آدرس: $HOST"

run_manage() { as_crm bash -c "cd '$APP' && set -a && . ./.env && set +a && .venv/bin/python manage.py $*"; }

say "۶/۸ دیتابیس و فایل‌های ظاهری"
run_manage migrate --noinput -v0
run_manage collectstatic --noinput -v0
ADMIN_PASS=""
if ! run_manage shell -v0 -c "'import sys; from django.contrib.auth.models import User; sys.exit(0 if User.objects.filter(is_superuser=True).exists() else 1)'"; then
  ADMIN_PASS=$(python3 -c 'import secrets; print(secrets.token_urlsafe(9))')
  as_crm bash -c "cd '$APP' && set -a && . ./.env && set +a && DJANGO_SUPERUSER_PASSWORD='$ADMIN_PASS' .venv/bin/python manage.py createsuperuser --noinput --username admin --email ''" >/dev/null
  ok "کاربر مدیر «admin» ساخته شد"
fi
ok "دیتابیس آماده است"

say "۷/۸ سرویس و nginx"
cp "$APP/deploy/motor-crm.service" /etc/systemd/system/motor-crm.service
systemctl daemon-reload
systemctl enable -q motor-crm
systemctl restart motor-crm
sed "s|^\(\s*server_name\).*|\1 ${HOSTS//,/ };|" "$APP/deploy/nginx.conf" > /etc/nginx/sites-available/motor-crm
ln -sf /etc/nginx/sites-available/motor-crm /etc/nginx/sites-enabled/motor-crm
[ -L /etc/nginx/sites-enabled/default ] && rm -f /etc/nginx/sites-enabled/default
nginx -t -q || fail "تنظیمات nginx خطا دارد."
systemctl reload nginx

SCHEME=http
if [ "$IS_IP" = 0 ]; then
  apt-get install -y -qq certbot python3-certbot-nginx >/dev/null
  if certbot --nginx -n --agree-tos --register-unsafely-without-email --redirect --reinstall -d "$HOST" $([ "$HOSTS" != "$HOST" ] && echo "-d www.$HOST") >/dev/null 2>&1; then
    SCHEME=https
    set_env DJANGO_HTTPS 1
    set_env DJANGO_CSRF_TRUSTED_ORIGINS "$(echo "$HOSTS" | sed 's|[^,]*|https://&|g')"
    ok "گواهی HTTPS گرفته شد"
  else
    set_env DJANGO_HTTPS 0
    set_env DJANGO_CSRF_TRUSTED_ORIGINS "http://$HOST"
    printf '\033[1;31m    ✘ گواهی HTTPS گرفته نشد. رکورد A دامنه باید به IP همین سرور اشاره کند. فعلاً بدون HTTPS بالا آمد.\033[0m\n'
  fi
  systemctl restart motor-crm
fi
ok "سرویس motor-crm روشن است"

say "۸/۸ کارهای زمان‌بندی‌شده (یادآوری روزانه، بکاپ شبانه، به‌روزرسانی خودکار)"
crontab -u crm "$APP/deploy/crontab"
ok "ثبت شد"
if [ "$AUTO_UPDATE" = 1 ]; then
  cp "$APP/deploy/motor-crm-update.service" "$APP/deploy/motor-crm-update.timer" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable -q --now motor-crm-update.timer
  ok "به‌روزرسانی خودکار از گیت‌هاب روشن است (هر ۳ دقیقه، شاخه $BRANCH)"
else
  systemctl disable -q --now motor-crm-update.timer 2>/dev/null || true
fi

# بررسی نهایی
sleep 2
CODE=$(curl -s -o /dev/null -w '%{http_code}' -H "Host: $HOST" http://127.0.0.1/login/ || true)
if [ "$SCHEME" = https ]; then CODE=$(curl -sk -o /dev/null -w '%{http_code}' --resolve "$HOST:443:127.0.0.1" "https://$HOST/login/" || true); fi
[ "$CODE" = 200 ] || { journalctl -u motor-crm -n 30 --no-pager || true; fail "برنامه جواب نداد (کد $CODE). خطاهای بالا را بفرستید."; }

printf '\n\033[1;32m════════════════════════════════════════════\033[0m\n'
printf '\033[1;32m  پیستون آماده است: %s://%s\033[0m\n' "$SCHEME" "$HOST"
if [ -n "$ADMIN_PASS" ]; then
  printf '  نام کاربری: admin\n  رمز عبور:  %s\n' "$ADMIN_PASS"
  printf '  این رمز را یادداشت کنید؛ دوباره نشان داده نمی‌شود.\n'
fi
[ "$SCHEME" = http ] && printf '  توجه: بدون HTTPS است؛ فقط برای آزمایش. بعد از گرفتن دامنه، اسکریپت را با دامنه اجرا کنید.\n'
printf '  نسخه نصب‌شده: %s\n' "$(as_crm git -C "$APP" rev-parse --short HEAD)"
if [ "$AUTO_UPDATE" = 1 ]; then printf '  به‌روزرسانی خودکار روشن است. گزارش: %s/update.log\n' "$ROOT"
else printf '  به‌روزرسانی دستی:  sudo bash %s/deploy/install.sh\n' "$APP"; fi
printf '\033[1;32m════════════════════════════════════════════\033[0m\n'
