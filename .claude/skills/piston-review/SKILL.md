---
name: piston-review
description: Django review checklist tailored to the Piston (crm-motor) code base. Use when reviewing or finishing a change to crm/ (models, views, forms, templates, migrations), alongside the general code-review skill, to catch the mistakes that matter most in this app - permission leaks of money data, unsafe migrations, missing atomic writes, N+1 queries in templates, and Persian input handling.
---

# Piston review checklist

Adapted from `django-reviewer` and `django-security` in Everything Claude Code
(MIT, © 2026 Affaan Mustafa). DRF, Celery, pytest and Postgres items were removed;
project-specific rules were added. Report findings as `[CRITICAL|HIGH|MEDIUM] file:line - issue - fix`.

## CRITICAL: access and money

- Money data (cash book, expenses, profit, supplier balances, buy prices, technician payouts) is
  **owner only**. Views use `@owner_required` (`crm/permissions.py`); templates hide it with
  `{% if user.is_staff %}`. Any new page or template block that shows money needs both, plus a test
  that logs in as a non-staff user (see `LaunchSafetyTests` in `crm/tests_v3.py`).
- The public customer page `/j/<token>/` needs no login: never show cost prices, other customers,
  or internal notes there.
- Every POST view: `@require_POST`, CSRF token in the form, and `safe_next()` for any `next=` redirect.
- File uploads: check magic bytes and size like `views_extra.job_photo_add`; never trust the extension.
- No `mark_safe` on user input; use `format_html`. `|safe` only for our own SVG (QR) output.

## CRITICAL: multi-shop isolation (`crm/tenancy.py`)

- Each shop has its own database and media folder, chosen per request from the host. Code must not read
  `settings.DATABASES[...]["NAME"]` or `settings.MEDIA_ROOT` to open files: use `connection.settings_dict["NAME"]`
  and `default_storage`. A backup or export built from settings would hand the main shop's data to another shop.
- No module-level or `lru_cache` caches of model data (they would leak between shops); Django's cache keys that
  depend on the shop must include the host.
- Anything that costs money or reaches the outside (SMS) must check `tenancy.current()`.
- New management commands that touch data should work under `tenancy.using(slug)` and via `manage.py tenants <cmd>`.
- The landing site and `/panel/` run on the separate platform DB (`tenancy.PLATFORM`). Panel views must be
  `@panel_required` (platform DB active + platform superuser); never authenticate panel users against a shop DB.
  Read shop data only inside `with tenancy.using(slug):` and evaluate querysets (`list(...)`) before leaving the block.

## CRITICAL: data integrity

- Multi-step writes (job lines + stock moves, purchase + supplier payment, sale + lines) run inside
  `transaction.atomic()`.
- Stock is derived from `StockMove` rows; never store a running stock number on `Part`.
- Money is an integer number of toman (`PositiveIntegerField` / `BigIntegerField`); never floats.
- Migrations: every model change has one; `RunPython(forward, reverse)` always has a reverse
  (`migrations.RunPython.noop` is fine for seed data); data migrations must not delete user data;
  deactivate (`is_active=False`) instead of deleting catalog rows.
- Deleting a record that money depends on (payment, sale, purchase) must keep the cash book consistent;
  prefer PROTECT foreign keys and soft deactivation.

## HIGH: correctness and performance

- N+1 in templates: lists that touch `job.motorcycle.customer`, `lines`, `payments` need
  `select_related` / `prefetch_related` in the view.
- Use `.exists()` and `.count()` instead of evaluating querysets for checks.
- `save(update_fields=[...])` when changing a few fields of an existing row.
- Business rules belong in `services.py` / `accounting.py`, not in templates.

## HIGH: Persian users

- Number inputs accept Persian/Arabic digits and separators: use `FlexibleIntegerField` /
  `FlexibleDecimalField` (`crm/forms.py`), money fields with `money=True`.
- Dates are Jalali in the UI (`JalaliDateField`, `|jdate`), Gregorian in the DB.
- Display: `|money` for toman, `|fa` for digits, `|bike` for a motorcycle (model codes stay Latin).
- All user-facing text is Persian, short and plain; RTL layout; icons via `{% icon %}`; colors from
  the CSS tokens in `crm/static/crm/app.css`. No external CDN assets (Iranian servers may not reach them).

## MEDIUM

- New behaviour has a test in `crm/tests_v3.py` (Django `TestCase`, `self.client`).
- No `print()` / `pdb` left over; logging via `logging.getLogger("crm...")`.

Finish with `bash deploy/verify.sh` (skill `piston-verify`) before pushing.
