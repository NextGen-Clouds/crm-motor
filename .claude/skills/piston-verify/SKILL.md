---
name: piston-verify
description: Pre-push gate for the Piston (crm-motor) repo. Use before EVERY git push to the deploy branch, because a push is installed on the production server automatically within about 3 minutes. Also use after model or migration changes, settings changes, or when the user asks whether it is safe to deploy. Runs deploy/verify.sh and reports the result in Persian.
---

# Piston pre-push gate

Adapted from `django-verification` and `verification-loop` in Everything Claude Code
(MIT, © 2026 Affaan Mustafa), cut down to this project's stack: Django TestCase (not pytest),
SQLite, server-rendered templates, no DRF, no Celery, no npm build.

## Why this matters here

The server runs `deploy/autoupdate.sh` every 3 minutes. It installs whatever is on the deploy branch
(see `/srv/motor-crm/data/install.conf` on the server; today `claude/v3-accounting-inventory-redesign`).
A broken push is rolled back automatically, but migrations that already ran stay applied. So check first.

## Steps

1. Run `bash deploy/verify.sh` from the repo root (it uses `.venv` if present).
2. Every section must be ✔. The script exits non-zero on any ✘.
3. If something fails, fix it and run the script again. Do not push while it fails.
4. Only then commit and push.

What the script covers:
- `manage.py check`, missing migrations, `RunPython` without a reverse function
- the full test suite (`python manage.py test crm`)
- `check --deploy` in HTTPS mode (must be clean) and in IP test mode (only W008, W012, W016 allowed:
  cookies and redirect without HTTPS, which is the accepted temporary state). W005 and W021 are
  silenced on purpose in settings (HSTS subdomains / preload are almost irreversible).
- `collectstatic` with `DEBUG=0` (WhiteNoise manifest: a missing static file breaks every page in production)
- `bash -n` on every `deploy/*.sh`
- leftover `pdb`, `breakpoint()`, `DEBUG = True`, hard-coded secrets, and sensitive files about to be committed

## Report to the user (Persian, short)

```
بازبینی قبل از ارسال: ✔ آماده / ✘ آماده نیست
- تست‌ها: ۷۱ از ۷۱
- تنظیمات امنیتی: بدون هشدار
- ...
روی سرور: بررسی نشد (از این محیط دسترسی نیست). نسخه را پایین منو ببینید: <short sha>
```

Never claim the server was verified from a cloud session: cloud sessions cannot reach the server
(SSH and the IP are blocked). The user confirms by the version shown at the bottom of the menu,
or a session running on their own computer can SSH in and read `/srv/motor-crm/update.log`.
