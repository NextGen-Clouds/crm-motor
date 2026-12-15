#!/usr/bin/env bash
# مخزن خصوصی گیت‌هاب: یک «کلید فقط‌خواندنی» (Deploy key) برای سرور تا به‌روزرسانی خودکار ادامه پیدا کند.
#
#   sudo bash /srv/motor-crm/app/deploy/github-key.sh
#
# ۱) روی سرور یک کلید می‌سازد و «کلید عمومی» را نشان می‌دهد (کلید عمومی راز نیست؛ کلید خصوصی از سرور بیرون نمی‌رود).
# ۲) آن خط را در گیت‌هاب بگذارید: مخزن ← Settings ← Deploy keys ← Add deploy key (تیک Allow write access خاموش).
# ۳) اسکریپت منتظر می‌ماند، وصل شدن را امتحان می‌کند و آدرس مخزن روی سرور را به SSH عوض می‌کند.
# دوباره اجرا کردنش بی‌خطر است (کلید قبلی را نگه می‌دارد).
set -euo pipefail
ROOT=/srv/motor-crm
APP=$ROOT/app
OWNER_REPO="NextGen-Clouds/crm-motor"
SSH_URL="git@github.com:$OWNER_REPO.git"
SSH_DIR=$ROOT/.ssh
KEY=$SSH_DIR/piston_deploy
KNOWN=$SSH_DIR/known_hosts_github
# کلید رسمی سرور SSH گیت‌هاب؛ اثرانگشت SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU
# (docs.github.com ← GitHub's SSH key fingerprints). با این، اتصال به سرور جعلی قبول نمی‌شود.
GH_KEY="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"

say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
ok() { printf '  \033[32m✔\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }
as_crm() { runuser -u crm -- env HOME="$ROOT" "$@"; }

[ "$(id -u)" = 0 ] || fail "با sudo اجرا کنید."
[ -d "$APP/.git" ] || fail "برنامه در $APP نصب نیست."
if ! command -v ssh >/dev/null || ! command -v ssh-keygen >/dev/null; then
  apt-get install -y -q openssh-client >/dev/null || fail "نصب ssh نشد."
fi

say "۱/۴ کلید سرور"
install -d -o crm -g crm -m 700 "$SSH_DIR"
if [ -f "$KEY" ]; then
  ok "کلید از قبل هست"
else
  as_crm ssh-keygen -q -t ed25519 -N "" -C "piston-server-$(hostname -s)" -f "$KEY"
  ok "کلید تازه ساخته شد"
fi

say "۲/۴ راه رسیدن به گیت‌هاب"
port_open() { timeout 8 bash -c "exec 3<>/dev/tcp/$1/$2" 2>/dev/null; }
if port_open github.com 22; then
  GH_HOST=github.com; GH_PORT=22
elif port_open ssh.github.com 443; then
  GH_HOST=ssh.github.com; GH_PORT=443  # وقتی پورت ۲۲ بسته است
else
  fail "سرور به SSH گیت‌هاب وصل نمی‌شود (نه پورت ۲۲، نه ssh.github.com:443). به Claude بگویید تا راه توکن را بگذارد.
   تا آن موقع مخزن را خصوصی نکنید؛ وگرنه به‌روزرسانی خودکار می‌ایستد."
fi
printf 'github.com %s\n[ssh.github.com]:443 %s\n' "$GH_KEY" "$GH_KEY" > "$KNOWN"
cat > "$SSH_DIR/config" <<EOF
# ساخته deploy/github-key.sh — فقط برای گرفتن کد پیستون از گیت‌هاب
Host github.com
  HostName $GH_HOST
  Port $GH_PORT
  User git
  IdentityFile $KEY
  IdentitiesOnly yes
  UserKnownHostsFile $KNOWN
  StrictHostKeyChecking yes
  ConnectTimeout 15
EOF
chown crm:crm "$KNOWN" "$SSH_DIR/config"
chmod 644 "$KNOWN"
chmod 600 "$SSH_DIR/config"
ok "از $GH_HOST پورت $GH_PORT"

say "۳/۴ ثبت کلید در گیت‌هاب"
if as_crm git ls-remote "$SSH_URL" HEAD >/dev/null 2>&1; then
  ok "این کلید از قبل در گیت‌هاب ثبت است"
else
  printf '  این خط (کلید عمومی) را در گیت‌هاب بگذارید:\n'
  printf '  https://github.com/%s/settings/keys/new\n' "$OWNER_REPO"
  printf '  Title: piston-server  ·  Allow write access: خاموش\n\n'
  printf '\033[1;33m%s\033[0m\n\n' "$(cat "$KEY.pub")"
  printf '  (یا همین خط را برای Claude بفرستید تا خودش ثبت کند؛ کلید عمومی راز نیست.)\n'
  printf '  منتظر می‌مانم تا ثبت شود (حداکثر ۳۰ دقیقه؛ Ctrl+C برای توقف)...\n'
  for i in $(seq 1 180); do
    sleep 10
    if as_crm git ls-remote "$SSH_URL" HEAD >/dev/null 2>&1; then
      ok "گیت‌هاب کلید را قبول کرد"
      break
    fi
    [ "$i" = 180 ] && fail "کلید هنوز در گیت‌هاب ثبت نشده. بعد از ثبت، همین دستور را دوباره اجرا کنید."
  done
fi

say "۴/۴ آدرس مخزن روی سرور"
as_crm git -C "$APP" remote set-url origin "$SSH_URL"
as_crm git -C "$APP" fetch -q origin || fail "گرفتن کد با کلید نشد. خروجی بالا را برای Claude بفرستید."
ok "به‌روزرسانی خودکار از این به بعد با کلید انجام می‌شود"
printf '\n\033[1;32m  تمام. حالا می‌شود مخزن را در گیت‌هاب خصوصی کرد.\033[0m\n\n'
