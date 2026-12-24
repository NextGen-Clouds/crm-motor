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

# مخزن خصوصی: اگر کلید سرور ساخته شده (deploy/github-key.sh)، با SSH و همان کلید
if [ -z "${REPO:-}" ] && [ -f /srv/motor-crm/.ssh/piston_deploy ]; then REPO=git@github.com:NextGen-Clouds/crm-motor.git; fi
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
HOST="" BRANCH="" CONF_AUTO_UPDATE="" CONF_HOSTS="" CONF_SITE_HOSTS="" CONF_SITE_DOMAIN="" CONF_DEMO=""
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"
# اجرای دستی (با آرگومان): DNS دوباره بررسی می‌شود. اجرای خودکار (به‌روزرسانی): همان آدرس‌های ذخیره‌شده.
MANUAL=0; [ -n "${1:-}" ] && MANUAL=1
HOST="${1:-$HOST}"
# سایت معرفی (مثلاً pistonlabs.ir) کنار خود برنامه: sudo SITE_DOMAIN=pistonlabs.ir bash install.sh app.pistonlabs.ir
SITE_DOMAIN="${SITE_DOMAIN:-$CONF_SITE_DOMAIN}"
# نسخه دمو روی demo.<SITE_DOMAIN> با داده نمونه (هر شب از نو ساخته می‌شود): DEMO=1
DEMO="${DEMO:-$CONF_DEMO}"
BRANCH="${2:-${BRANCH:-main}}"
AUTO_UPDATE="${AUTO_UPDATE:-${CONF_AUTO_UPDATE:-1}}"
[ -n "$HOST" ] || fail "IP یا دامنه سرور را بدهید. مثال: sudo bash install.sh 185.226.116.59"

if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then IS_IP=1; else IS_IP=0; fi
if [ "$IS_IP" = 0 ] && [ "$MANUAL" = 1 ] && ! getent hosts "$HOST" >/dev/null; then
  fail "دامنه $HOST هنوز به این سرور نمی‌رسد. در پنل DNS دامنه، رکورد A آن را به IP همین سرور بدهید و بعد از چند دقیقه (گاهی چند ساعت) دوباره بزنید."
fi
if [ "$IS_IP" = 1 ] && [ -n "$SITE_DOMAIN" ]; then
  printf '\033[1;31m    سایت معرفی فقط با دامنه کار می‌کند؛ فعلاً نادیده گرفته شد.\033[0m\n'
  SITE_DOMAIN=""
fi

. /etc/os-release
case "${ID:-}" in
  ubuntu|debian) ;;
  *) fail "این اسکریپت برای اوبونتو یا دبیان است (سیستم این سرور: ${PRETTY_NAME:-نامشخص})." ;;
esac

say "۱/۸ نصب پیش‌نیازها"
export DEBIAN_FRONTEND=noninteractive
PKGS=(python3 python3-venv python3-pip nginx sqlite3 git curl ca-certificates cron)
if dpkg -s "${PKGS[@]}" >/dev/null 2>&1; then
  ok "پیش‌نیازها از قبل نصب‌اند"  # بدون اینترنت خارج (اینترنت داخلی) هم به‌روزرسانی کار کند
else
  apt-get update -qq
  apt-get install -y -qq "${PKGS[@]}" >/dev/null
fi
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
mkdir -p "$DATA/media" "$DATA/tenant-media" "$ROOT/backups"
chown crm:www-data "$ROOT" "$DATA" "$DATA/media" "$DATA/tenant-media" "$ROOT/backups"
# دیتابیس تعمیرگاه‌های دیگر؛ nginx نباید به این پوشه دسترسی داشته باشد
install -d -o crm -g crm -m 750 "$DATA/tenants"
# دیتابیس پلتفرم: حساب‌های پنل مدیریت پیستون و تنظیمات سایت معرفی
install -d -o crm -g crm -m 750 "$DATA/platform"
chmod 750 "$ROOT"
ok "کاربر crm و پوشه $ROOT"

say "۳/۸ دریافت کد (شاخه $BRANCH)"
if [ -d "$APP/.git" ]; then
  # بدون دسترسی به گیت‌هاب (مثلاً اینترنت فقط داخلی): همان کدی که روی سرور رسیده نصب می‌شود
  # (deploy/update-from-file.sh کد تازه را از فایل به origin/<شاخه> می‌آورد).
  timeout 90 runuser -u crm -- env HOME="$ROOT" git -C "$APP" fetch -q origin "$BRANCH" \
    || printf '  \033[33m!\033[0m گیت‌هاب در دسترس نیست؛ همان نسخه‌ای که روی سرور هست نصب می‌شود\n'
  as_crm git -C "$APP" checkout -q -B "$BRANCH" "${PIN_COMMIT:-origin/$BRANCH}"
else
  as_crm git clone -q -b "$BRANCH" "$REPO" "$APP" \
    || fail "دریافت کد از گیت‌هاب نشد. اینترنت سرور به github.com را بررسی کنید (مخزن خصوصی: deploy/github-key.sh)."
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
if [ "$MANUAL" = 1 ] || [ -z "$CONF_HOSTS" ]; then
  HOSTS="$HOST"
  if [ "$IS_IP" = 0 ] && getent hosts "www.$HOST" >/dev/null; then HOSTS="$HOST,www.$HOST"; fi
  SITE_HOSTS=""
  if [ -n "$SITE_DOMAIN" ]; then
    for h in "$SITE_DOMAIN" "www.$SITE_DOMAIN"; do
      if getent hosts "$h" >/dev/null; then SITE_HOSTS="${SITE_HOSTS:+$SITE_HOSTS,}$h"
      else printf '\033[1;31m    %s هنوز به سرور نمی‌رسد (رکورد A)؛ فعلاً بدون آن.\033[0m\n' "$h"; fi
    done
  fi
  [ -n "$SITE_HOSTS" ] && HOSTS="$HOSTS,$SITE_HOSTS"
else
  HOSTS="$CONF_HOSTS"
  SITE_HOSTS="$CONF_SITE_HOSTS"
fi
set_env DJANGO_ALLOWED_HOSTS "$HOSTS"
set_env SITE_HOSTS "$SITE_HOSTS"
set_env TENANT_DOMAIN "$SITE_DOMAIN"
set_env APP_URL "http://$HOST"
# آیدی اینستاگرام پیستون piston.labs است؛ نمونه قدیمی README (pistonlabs) درست می‌شود
sed -i 's/^SITE_INSTAGRAM=@\?pistonlabs$/SITE_INSTAGRAM=piston.labs/' "$ENVF"
# راه‌های تماس سایت معرفی؛ فقط اگر در دستور داده شده باشند عوض می‌شوند (از پنل پیستون هم عوض می‌شوند)
for v in SITE_WHATSAPP SITE_INSTAGRAM SITE_PHONE SITE_EMAIL; do
  if [ -n "${!v+x}" ]; then set_env "$v" "${!v}"; fi
done
if [ "$IS_IP" = 1 ]; then
  set_env DJANGO_HTTPS 0
  set_env DJANGO_CSRF_TRUSTED_ORIGINS "http://$HOST"
fi
chown crm:crm "$ENVF"
chmod 600 "$ENVF"
save_conf() {
  printf 'HOST=%q\nBRANCH=%q\nCONF_AUTO_UPDATE=%q\nCONF_HOSTS=%q\nCONF_SITE_HOSTS=%q\nCONF_SITE_DOMAIN=%q\nCONF_DEMO=%q\n' \
    "$HOST" "$BRANCH" "$AUTO_UPDATE" "$HOSTS" "$SITE_HOSTS" "$SITE_DOMAIN" "$DEMO" > "$CONF"
}
save_conf
ok "آدرس: $HOST"

run_manage() { as_crm bash -c "cd '$APP' && set -a && . ./.env && set +a && .venv/bin/python manage.py $*"; }

say "۶/۸ دیتابیس و فایل‌های ظاهری"
# Also guard manual installs and the first update launched by the legacy timer.
if [ -s "$DATA/db.sqlite3" ] && [ -z "${PIN_COMMIT:-}" ]; then
  snapshot_args=()
  [ -z "$SITE_DOMAIN" ] || [ ! -f "$DATA/platform/db.sqlite3" ] || snapshot_args+=(--platform)
  as_crm python3 "$APP/deploy/snapshot.py" pre-update "${snapshot_args[@]}" || fail "پشتیبان سالم تهیه نشد."
fi
run_manage migrate --noinput -v0
if [ "$DEMO" = 1 ] && [ -n "$SITE_DOMAIN" ] && [ ! -f "$DATA/tenants/demo/db.sqlite3" ]; then
  run_manage create_tenant demo --demo >/dev/null && ok "نسخه دمو ساخته شد (demo.$SITE_DOMAIN، کاربر demo، رمز demo)"
fi
run_manage tenants migrate --noinput -v0 >/dev/null
[ -n "$SITE_DOMAIN" ] && run_manage platform migrate --noinput -v0
# آدرس تعمیرگاه‌های دیگر (rezamotor.pistonlabs.ir و ...)؛ در اجرای دستی DNS هر کدام بررسی می‌شود
if [ -n "$SITE_DOMAIN" ] && [ "$MANUAL" = 1 ]; then
  for T in "$DATA"/tenants/*/db.sqlite3; do
    [ -f "$T" ] || continue
    TH="$(basename "$(dirname "$T")").$SITE_DOMAIN"
    case ",$HOSTS," in *",$TH,"*) continue ;; esac
    if getent hosts "$TH" >/dev/null; then HOSTS="$HOSTS,$TH"
    else printf '\033[1;31m    %s هنوز به سرور نمی‌رسد (رکورد * در DNS)؛ فعلاً بدون آن.\033[0m\n' "$TH"; fi
  done
  set_env DJANGO_ALLOWED_HOSTS "$HOSTS"
  save_conf
fi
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
# گواهی یکجا برای دامنه و همه زیردامنه‌ها که deploy/https-arvan.sh از راه DNS آروان گرفته است.
# اگر هست، معتبر است و همه آدرس‌ها را پوشش می‌دهد، certbot لازم نیست.
WILD=/etc/piston/ssl
USE_WILD=0
if [ "$IS_IP" = 0 ] && [ -s "$WILD/fullchain.pem" ] && [ -s "$WILD/key.pem" ] \
   && openssl x509 -in "$WILD/fullchain.pem" -noout -checkend 0 >/dev/null 2>&1; then
  USE_WILD=1
  for h in ${HOSTS//,/ }; do
    openssl x509 -in "$WILD/fullchain.pem" -noout -checkhost "$h" 2>/dev/null | grep -q "does match" || USE_WILD=0
  done
fi
# با گواهی همه زیرآدرس‌ها، nginx هر <نام>.<دامنه> را قبول می‌کند؛ تعمیرگاهی که از پنل ساخته شود فوراً کار می‌کند
NAMES="${HOSTS//,/ }"
if [ "$USE_WILD" = 1 ] && [ -n "$SITE_DOMAIN" ]; then
  NAMES="$NAMES *.$SITE_DOMAIN"
  set_env WILDCARD_HOSTS 1
else
  set_env WILDCARD_HOSTS 0
fi
if [ "$USE_WILD" = 1 ]; then
  {
    printf 'server {\n    listen 80;\n    server_name %s;\n    return 301 https://$host$request_uri;\n}\n\n' "$NAMES"
    sed -e "s|^\(\s*server_name\).*|\1 $NAMES;|" \
        -e "s|^\(\s*\)listen 80;|\1listen 443 ssl;\n\1ssl_certificate $WILD/fullchain.pem;\n\1ssl_certificate_key $WILD/key.pem;\n\1ssl_protocols TLSv1.2 TLSv1.3;|" \
        "$APP/deploy/nginx.conf"
  } > /etc/nginx/sites-available/motor-crm
else
  sed "s|^\(\s*server_name\).*|\1 ${HOSTS//,/ };|" "$APP/deploy/nginx.conf" > /etc/nginx/sites-available/motor-crm
fi
ln -sf /etc/nginx/sites-available/motor-crm /etc/nginx/sites-enabled/motor-crm
[ -L /etc/nginx/sites-enabled/default ] && rm -f /etc/nginx/sites-enabled/default
nginx -t -q || fail "تنظیمات nginx خطا دارد."
systemctl reload nginx

SCHEME=http
https_on() {
  SCHEME=https
  set_env DJANGO_HTTPS 1
  set_env APP_URL "https://$HOST"
  set_env DJANGO_CSRF_TRUSTED_ORIGINS "$(echo "$HOSTS" | sed 's|[^,]*|https://&|g')"
}
if [ "$IS_IP" = 0 ]; then
  if [ "$USE_WILD" = 1 ]; then
    https_on
    ok "HTTPS با گواهی DNS آروان (اعتبار تا $(openssl x509 -in "$WILD/fullchain.pem" -noout -enddate | cut -d= -f2))"
  else
    apt-get install -y -qq certbot python3-certbot-nginx >/dev/null
    CERTBOT=certbot
    if [ -x /opt/certbot/bin/certbot ] && /opt/certbot/bin/certbot --version >/dev/null 2>&1; then
      CERTBOT=/opt/certbot/bin/certbot
    elif ! certbot --version >/dev/null 2>&1; then
      # certbot سیستم با کتابخانه‌های پایتونِ نصب‌شده با pip ناسازگار است (مثلاً خطای GEN_EMAIL)؛ یک نسخه جدا می‌گذاریم
      if python3 -m venv /opt/certbot && /opt/certbot/bin/pip install -q certbot certbot-nginx >/dev/null 2>&1 \
         && /opt/certbot/bin/certbot --version >/dev/null 2>&1; then
        CERTBOT=/opt/certbot/bin/certbot
        ok "certbot سیستم خراب بود؛ نسخه جدا در /opt/certbot نصب شد"
      else
        printf '\033[1;31m    ✘ certbot کار نمی‌کند و نسخه جدا هم نصب نشد.\033[0m\n'
      fi
    fi
    if [ "$CERTBOT" != certbot ]; then
      # تمدید خودکار گواهی برای همین نسخه جدا (تایمر سیستم از certbot خراب استفاده می‌کند)
      printf '# تمدید گواهی HTTPS پیستون\n17 3,15 * * * root %s renew -q\n' "$CERTBOT" > /etc/cron.d/piston-certbot
    fi
    CERT_ARGS=""
    for h in ${HOSTS//,/ }; do CERT_ARGS="$CERT_ARGS -d $h"; done
    # shellcheck disable=SC2086
    CERT_LOG="$DATA/certbot.log"
    if $CERTBOT --nginx -n --agree-tos --register-unsafely-without-email --redirect --reinstall --expand $CERT_ARGS >"$CERT_LOG" 2>&1; then
      https_on
      ok "گواهی HTTPS گرفته شد"
    else
      set_env DJANGO_HTTPS 0
      set_env DJANGO_CSRF_TRUSTED_ORIGINS "http://$HOST"
      printf '\033[1;31m    ✘ گواهی HTTPS گرفته نشد. فعلاً بدون HTTPS بالا آمد. دلیل (از certbot):\033[0m\n'
      grep -iE "domain:|type:|detail:|error|too many" "$CERT_LOG" | head -8 | sed 's/^/      /' || true
      printf '      IP این سرور: %s\n' "$(hostname -I 2>/dev/null | awk '{print $1}')"
      for h in ${HOSTS//,/ }; do printf '      %s ← %s\n' "$h" "$(getent hosts "$h" | awk '{print $1}' | head -1)"; done
      printf '      اگر IP آدرس‌ها با IP سرور فرق دارد، پروکسی/CDN (مثل ابر آروان) را خاموش کنید و چند دقیقه بعد دوباره بزنید.\n'
      if grep -qi "timeout during connect" "$CERT_LOG"; then
        printf '      اگر IP‌ها درست است، سرور از خارج ایران در دسترس نیست. گواهی را از راه DNS آروان بگیرید:\n'
        printf '        sudo bash %s/deploy/https-arvan.sh\n' "$APP"
      fi
    fi
  fi
  systemctl restart motor-crm
  # آدرس‌های قدیمی (مثل IP سرور در پیامک‌هایی که قبلاً رفته) به آدرس اصلی برنامه می‌روند
  cat > /etc/nginx/sites-available/motor-crm-default <<NGX
server {
    listen 80 default_server;
    server_name _;
    return 301 $SCHEME://$HOST\$request_uri;
}
NGX
  ln -sf /etc/nginx/sites-available/motor-crm-default /etc/nginx/sites-enabled/motor-crm-default
else
  rm -f /etc/nginx/sites-enabled/motor-crm-default /etc/nginx/sites-available/motor-crm-default
fi
nginx -t -q || fail "تنظیمات nginx خطا دارد."
systemctl reload nginx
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

# پشتیبان بیرون از سرور (اگر با deploy/offsite-setup.sh روشن شده): نسخه تازه برنامه‌اش و زمان‌بندی
OFFSITE=/usr/local/lib/piston/offsite.py
if [ -f "$OFFSITE" ] && [ -f "$APP/deploy/offsite.py" ]; then
  install -m 755 -o root -g root "$APP/deploy/offsite.py" "$OFFSITE"
  python3 -I "$OFFSITE" cron && ok "پشتیبان بیرون از سرور"
fi

# بررسی نهایی
sleep 2
CODE=$(curl -s --noproxy "*" -o /dev/null -w '%{http_code}' -H "Host: $HOST" http://127.0.0.1/login/ || true)
if [ "$SCHEME" = https ]; then CODE=$(curl -sk --noproxy "*" -o /dev/null -w '%{http_code}' --resolve "$HOST:443:127.0.0.1" "https://$HOST/login/" || true); fi
[ "$CODE" = 200 ] || { journalctl -u motor-crm -n 30 --no-pager || true; fail "برنامه جواب نداد (کد $CODE). خطاهای بالا را بفرستید."; }
SITE_URL=""
if [ -n "$SITE_HOSTS" ]; then
  SH=${SITE_HOSTS%%,*}
  if [ "$SCHEME" = https ]; then SCODE=$(curl -sk --noproxy "*" -o /dev/null -w '%{http_code}' --resolve "$SH:443:127.0.0.1" "https://$SH/" || true)
  else SCODE=$(curl -s --noproxy "*" -o /dev/null -w '%{http_code}' -H "Host: $SH" http://127.0.0.1/ || true); fi
  if [ "$SCODE" = 200 ]; then SITE_URL="$SCHEME://$SH"; ok "سایت معرفی: $SITE_URL"
  else printf '\033[1;31m    ✘ سایت معرفی جواب نداد (کد %s).\033[0m\n' "$SCODE"; fi
fi

printf '\n\033[1;32m════════════════════════════════════════════\033[0m\n'
printf '\033[1;32m  پیستون آماده است: %s://%s\033[0m\n' "$SCHEME" "$HOST"
[ -n "$SITE_URL" ] && printf '\033[1;32m  سایت معرفی:      %s\033[0m\n' "$SITE_URL"
if [ -n "$ADMIN_PASS" ]; then
  printf '  نام کاربری: admin\n  رمز عبور:  %s\n' "$ADMIN_PASS"
  printf '  این رمز را یادداشت کنید؛ دوباره نشان داده نمی‌شود.\n'
fi
if [ "$SCHEME" = http ] && [ "$IS_IP" = 1 ]; then
  printf '  توجه: بدون HTTPS است؛ فقط برای آزمایش. بعد از گرفتن دامنه، اسکریپت را با دامنه اجرا کنید.\n'
elif [ "$SCHEME" = http ]; then
  printf '  توجه: گواهی HTTPS گرفته نشد. وقتی DNS دامنه‌ها کامل رسید، همین دستور را دوباره بزنید.\n'
fi
printf '  نسخه نصب‌شده: %s\n' "$(as_crm git -C "$APP" rev-parse --short HEAD)"
if [ "$AUTO_UPDATE" = 1 ]; then printf '  به‌روزرسانی خودکار روشن است. گزارش: %s/update.log\n' "$ROOT"
else printf '  به‌روزرسانی دستی:  sudo bash %s/deploy/install.sh\n' "$APP"; fi
printf '\033[1;32m════════════════════════════════════════════\033[0m\n'
