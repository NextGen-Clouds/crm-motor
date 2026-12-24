#!/usr/bin/env bash
# پشتیبان شبانه بیرون از سرور: سرور شخصی و تلگرام. یک بار اجرا کنید و سؤال‌ها را جواب دهید:
#
#   sudo bash /srv/motor-crm/app/deploy/offsite-setup.sh
#
# برای عوض کردن سرور یا ربات هم همین را دوباره بزنید. راهنمای کامل و بازیابی: docs/BACKUP.md
# توکن ربات و کلیدها فقط روی همین سرور (/etc/piston، فقط root) می‌مانند.
set -euo pipefail
APP=/srv/motor-crm/app
LIB=/usr/local/lib/piston
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "با sudo اجرا کنید."
[ -f "$APP/deploy/offsite.py" ] || fail "اول پیستون را نصب یا به‌روز کنید."
for tool in ssh sftp ssh-keygen openssl; do
  command -v "$tool" >/dev/null || { apt-get install -y -qq openssh-client openssl >/dev/null || fail "نصب openssh-client نشد."; break; }
done
install -d -m 755 "$LIB"
[ -d /etc/piston ] || install -d -m 755 /etc/piston  # خود فایل‌ها 600 هستند
install -m 755 -o root -g root "$APP/deploy/offsite.py" "$LIB/offsite.py"
exec python3 -I "$LIB/offsite.py" setup
