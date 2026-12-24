#!/usr/bin/env bash
# دروازه قبل از push: در این پروژه هر push روی شاخه سرور، چند دقیقه بعد خودکار روی سرور واقعی نصب می‌شود.
# پس قبل از هر push این را اجرا کنید:  bash deploy/verify.sh
# (اقتباس از django-verification در Everything Claude Code، MIT، برای پیستون ساده و اختصاصی شده)
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
FAIL=0
pass() { printf '  ✔ %s\n' "$*"; }
bad()  { printf '  ✘ %s\n' "$*"; FAIL=1; }
SECRET=$($PY -c 'import secrets; print(secrets.token_urlsafe(50))')
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "== ۱. بررسی جنگو و مایگریشن‌ها"
$PY manage.py check -v0 >/dev/null 2>"$TMP/check" && pass "manage.py check" || { bad "manage.py check"; cat "$TMP/check"; }
$PY manage.py makemigrations --check --dry-run >/dev/null 2>&1 && pass "همه تغییرات مدل مایگریشن دارند" || bad "مدل تغییر کرده ولی مایگریشن ساخته نشده (makemigrations)"
for f in $(grep -l "RunPython(" crm/migrations/0*.py); do
  grep -qE "RunPython\([^)]*,[^)]*\)" "$f" || bad "مایگریشن بدون مسیر برگشت: $f"
done

echo "== ۲. تست‌ها"
# همان همه تست‌ها، در چند دسته هم‌زمان (deploy/run_tests.py؛ تعداد اجراشده با تعداد کشف‌شده مقایسه می‌شود)
if $PY deploy/run_tests.py >"$TMP/tests" 2>&1; then pass "$(grep -E '^Ran ' "$TMP/tests" | tail -1)"
else bad "تست‌ها رد شدند"; grep -E "^(FAIL|ERROR):|Error" "$TMP/tests" | head -20; fi

if command -v node >/dev/null; then  # مغز «اوستا» جاوااسکریپت است؛ روی سرور node لازم نیست
  if node deploy/test_osta.cjs >"$TMP/osta" 2>&1; then pass "اوستا: $(tail -1 "$TMP/osta")"
  else bad "تست اوستا"; head -20 "$TMP/osta"; fi
fi

echo "== ۳. تنظیمات امنیتی محیط واقعی (check --deploy)"
OUT=$(DJANGO_DEBUG=0 DJANGO_SECRET_KEY="$SECRET" DJANGO_ALLOWED_HOSTS=example.ir DJANGO_HTTPS=1 \
      $PY manage.py check --deploy 2>&1)
echo "$OUT" | grep -q "no issues" && pass "حالت HTTPS بدون هشدار" || { bad "هشدار امنیتی در حالت HTTPS"; echo "$OUT" | grep -E "W[0-9]+|E[0-9]+"; }
# در حالت آزمایشی روی IP فقط این سه هشدار مورد انتظارند: W008 W012 W016
EXTRA=$(DJANGO_DEBUG=0 DJANGO_SECRET_KEY="$SECRET" DJANGO_ALLOWED_HOSTS=1.2.3.4 DJANGO_HTTPS=0 \
      $PY manage.py check --deploy 2>&1 | grep -oE "security\.W[0-9]+" | sort -u | grep -vE "W008|W012|W016|W004" || true)
[ -z "$EXTRA" ] && pass "حالت آزمایشی IP فقط هشدارهای شناخته‌شده را دارد" || bad "هشدار تازه در حالت IP: $EXTRA"

echo "== ۴. فایل‌های ظاهری در حالت واقعی (collectstatic)"
DJANGO_DEBUG=0 DJANGO_SECRET_KEY="$SECRET" STATIC_ROOT_OVERRIDE="$TMP/static" \
  $PY -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.conf import settings
settings.STATIC_ROOT = os.environ['STATIC_ROOT_OVERRIDE']
from django.core.management import call_command
call_command('collectstatic', interactive=False, verbosity=0)
" >"$TMP/static.log" 2>&1 && pass "collectstatic (با فشرده‌سازی و نام‌های نسخه‌دار)" || { bad "collectstatic"; tail -5 "$TMP/static.log"; }

echo "== ۵. اسکریپت‌های سرور"
for f in deploy/*.sh; do bash -n "$f" && pass "سینتکس $f" || bad "سینتکس $f"; done

echo "== ۶. چیزهای جامانده در تغییرات"
# تغییرات نسبت به آخرین commit، به‌اضافه فایل‌های تازه‌ای که هنوز در git نیستند
changes() {
  git diff HEAD -- '*.py' '*.html' '*.js' "$@" 2>/dev/null
  git ls-files --others --exclude-standard -- '*.py' '*.html' '*.js' "$@" 2>/dev/null | while read -r f; do sed 's/^/+/' "$f"; done
}
DIFF=$(changes)
# رمزهای ساختگی داخل تست‌ها (مثل pass-12345) رمز واقعی نیستند
CODE_DIFF=$(changes ':(exclude)*tests*.py')
echo "$DIFF" | grep -E "^\+.*(import pdb|breakpoint\(\)|DEBUG *= *True)" && bad "دیباگ جامانده" || pass "دیباگ جامانده نیست"
echo "$CODE_DIFF" | grep -iE "^\+.*(api_key|secret_key|password) *= *['\"][^'\"]{6,}" && bad "احتمال رمز/کلید در کد" || pass "رمز یا کلیدی در تغییرات نیست"
git status --porcelain | grep -E "\.env$|db\.sqlite3|\.pem$|id_ed25519" && bad "فایل حساس در شرف commit" || pass "فایل حساسی در کار نیست"

echo
if [ "$FAIL" = 0 ]; then echo "نتیجه: آماده push ✔"; else echo "نتیجه: push نکنید ✘ (موارد بالا را درست کنید)"; fi
exit "$FAIL"
