# Handoff: context for a new session

The user writes in Persian; reply in Persian.

## Goal
Build a SaaS shop-management product **specialized for motorcycle repair shops in Iran**,
starting with the user's brother's shop ("تعمیرگاه موتور جاوید"). Long-term aim: a scalable
tech company. Zero starting capital, very small team.

## History so far
1. Market analysis: auto/motorcycle repair chosen over beauty salons. Wedge = service
   reminders and customer retention. Validate with real shops before building more.
2. v1: customer, motorcycle and visit records; next-service date from km and daily riding;
   SMS reminders sent from the shop's own phone (`sms:` links) or through Kavenegar;
   a control-group experiment that measures whether reminders bring customers back.
3. The brother already uses **Finty** (finty.ir). It is generic repair-shop software aimed at
   mobile, laptop and appliance repair: intake receipt with QR, status SMS, invoices,
   inventory, technician commission, accounting. Plans ran about 200k toman a month or
   2M toman a year (seen roughly a year before Dec 2026). It does not track km or
   motorcycle-specific service intervals.
4. v2: features modeled on foreign workshop software (see `docs/analysis-fa.md`):
   - job cards with 7 statuses and an intake checklist
   - labor, part and other lines
   - parts inventory with stock moves
   - payments and debtors
   - technician commission
   - public customer page (`/j/<token>/`) with estimate approval and a printable invoice
   - monthly report by Jalali month

5. v3 (Dec 2026). The user asked for inventory, accounting, more features, a more graphical UI and a brand:
   - Brand chosen: **پیستون (Piston)**. Configurable with `BRAND_NAME` / `BRAND_TAGLINE` env vars.
     Domain and trademark availability were NOT checked; see `docs/brand-fa.md`.
   - New design: dark sidebar on desktop, bottom nav on mobile, SVG icon sprite (`crm/static/crm/icons.svg`,
     used with the `{% icon %}` tag), dashboard with CSS bar chart and donut, colored status pills, avatars.
     No external CSS/JS libraries (Iranian servers may not reach CDNs).
   - Simple accounting (`crm/accounting.py`). The cash book is computed from existing records
     (payments, counter sales, supplier payments, expenses, cash moves), not stored separately.
     Two accounts only: cash drawer and bank. Opening balances live in ShopSettings.
     Expenses with categories, technician payouts (commission earned minus paid), monthly P&L.
     This reverses the earlier "no accounting" decision, but it is deliberately not full double-entry accounting.
   - Inventory: suppliers, multi-line purchase invoices (cash or on credit) that create stock moves,
     supplier balances and payments, counter sales (always paid on the spot; on-credit sales need a job card),
     part category/brand/shelf, shopping list for low stock, barcode/code entry in purchase and sale forms.
   - Features: job photos (compressed in the browser, stored under MEDIA_ROOT, served by nginx),
     printable intake receipt with QR (`segno`), declined/recommended work follow-up,
     appointments with week strip, automatic "ready" SMS when an SMS panel is configured, global search.

## Stack
- Django 5.2, SQLite (WAL), jdatetime, whitenoise, gunicorn
- Server-rendered templates, RTL, Vazirmatn font, mobile-first
- App: `crm/`. Logic in `crm/services.py`, forms in `crm/forms.py`
- Tests: `python manage.py test crm` (86 tests: `crm/tests.py` + `crm/tests_v3.py`, all passing)
- QR codes: `segno` (pure Python). Photos: plain FileField, no Pillow.
- Demo data: `python manage.py seed_demo`
- Deployment: `deploy/` and `README.md`
- Deployed on the user's VPS (see items 6 and 7). No domain yet, so it runs in HTTP test mode.

6. Launch prep (Dec 2026): `deploy/install.sh` installs/updates everything with one command
   (IP → HTTP test mode via `DJANGO_HTTPS=0`; domain → certbot HTTPS). Rehearsed in an Ubuntu 24.04
   container up to the systemd step (no systemd there); gunicorn + nginx + HTTP login + photo upload verified by hand.
   Money pages, buy prices and supplier pages are owner-only (`is_staff`); login locks after 5 failures for 15 min.
   The user's VPS is 185.226.116.59 (no domain yet). Cloud sessions cannot SSH to it (port 22 blocked),
   so the user runs the install command on the server themselves.

7. Installed on the user's VPS (185.226.116.59, HTTP, branch `claude/v3-accounting-inventory-redesign`).
   Then: bike brand/model catalog (BikeBrand/BikeModel, seeded, learns new entries, chips in intake),
   and **automatic deployment**: `deploy/autoupdate.sh` runs every 3 min via `motor-crm-update.timer`,
   installs new commits on the branch, backs up the DB first, rolls back (PIN_COMMIT) and marks the commit bad
   if the install or health check fails. Rehearsed here including a deliberately broken commit.
   So: **pushing to the branch deploys to the server within ~3 minutes.** Run tests before every push.
   The installed version (short SHA) is shown at the bottom of the sidebar and the menu page.

8. In-app settings (`crm/views_settings.py`, `crm/forms_settings.py`, templates in `crm/templates/crm/settings/`)
   replaced the Django admin for daily configuration: shop, SMS templates (live preview, SMS part count),
   tariffs/technicians/expense categories/bike brands+models as editable row tables (modelformsets,
   blank last row ignored via BlankRowMixin), users and roles (owner = is_staff), password change, backup download.
   Owner dashboard shows a setup checklist until complete. Customer + bike editing in-app.
   Bike intake uses a smart search box with Persian aliases (کلیک → Click, انمکس → NMAX, پالس → Pulsar ...).
   The user said the visual design is fine; the main ask was professional settings and usability.

9. Took the useful parts of "Everything Claude Code" (affaan-m, MIT): its Django verification,
   review and security skills, adapted to this stack (no DRF/pytest/Postgres/Celery).
   - `deploy/verify.sh`: the pre-push gate (check, migrations, tests, `check --deploy` in HTTPS and IP mode,
     collectstatic with DEBUG=0, `bash -n` on scripts, leftover debug/secrets). It found that HSTS was missing;
     now `SECURE_HSTS_SECONDS` is 30 days when HTTPS is on (W005/W021 silenced on purpose).
   - Project skills `.claude/skills/piston-verify` and `.claude/skills/piston-review`, plus `CLAUDE.md` with the rules.

10. Staff and money control, warranty, more photos (migration `0009`):
   - **Cash closing** (`CashClosing`, `/money/close/`, owner only): counted vs expected cash; the difference is an
     entry of kind `closing` in `accounting.entries` (so the cash book matches the drawer) and `cash_diff` in P&L.
     Non-owners cannot delete payments dated on or before the last closing.
   - **Activity log** (`ActivityLog`, `crm/activity.py`, `/activity/`, owner only): explicit `activity.record(...)`
     calls in views with readable Persian text, plus logins via the `user_logged_in` signal and lockouts in
     `auth.py`. `important=True` only when a non-owner does something sensitive; the menu badge counts unseen ones.
     Recording never breaks the action (savepoint + log). Read-only in the admin.
   - **Warranty/comebacks**: `ShopSettings.warranty_days/km/note`, `Visit.warranty_days` (per job), `warranty_of`
     (comeback of) and `warranty_covered` (free: `grand_total` 0, `commission_labor` 0). `Visit.warranty_info`,
     `in_warranty`, `warranty_source`. Views `job_comeback`, `job_warranty`. `services.comeback_report` per technician.
   - **Photos** on `PurchaseInvoice`, `Expense`, `Part` (`crm/photos.py`, generic `record_photo` view; magic-byte check;
     browser shrink via `input[data-shrink]` in `base.html`). Workers no longer see buy price in the part form.

11. Company name **Piston Labs** (`BRAND_COMPANY`); the app itself stays «پیستون» (user's choice). New logo chosen by the
    user from several rounds: upright piston (3 rings, wrist pin, arched skirt) with an angled connecting rod, white on
    orange. The first designs looked like a paintbrush; keep the piston clearly mechanical. PNG home-screen icons added.
    See `docs/brand-fa.md` (note: a US "Saas Car / Piston Labs" exists in the same space).

12. Domain **pistonlabs.ir** (bought by the user). Layout chosen by the user: `pistonlabs.ir` (+www) = landing page
    (`crm/views_site.py`, `crm/templates/site/index.html`, `crm/static/site/`), `app.pistonlabs.ir` = the app.
    One Django project serves both: `crm.site.SiteHostMiddleware` switches `request.urlconf` to `crm/site_urls.py`
    for `SITE_HOSTS`; other paths there redirect to `APP_URL`. Contacts come from `.env` (`SITE_WHATSAPP` …).
    `install.sh` takes `SITE_DOMAIN=…`, checks DNS only on manual runs, stores the host list in `install.conf`
    (auto-updates reuse it), gets one certificate for all names, and adds a default nginx server that 301s old
    IP links to the app. Rehearsed here with fake DNS (certbot cannot reach Let's Encrypt from this sandbox).
    **The app is single-tenant**: app.pistonlabs.ir is Javid's shop only. A second shop needs its own instance
    (suggested: per-shop subdomain and separate data) before anyone else logs in.
    Instagram kit and animated highlight stories: `docs/brand/instagram/` (videos are not in git).

13. **Multi-shop (database per shop)**, agreed with the user as the growth path. The main shop is now
    «کویر موتور جوادیه» at `kavir-javadieh.pistonlabs.ir` (the original database, untouched). Other shops live at
    `<slug>.pistonlabs.ir` with `data/tenants/<slug>/db.sqlite3` and `data/tenant-media/<slug>/` (`crm/tenancy.py`).
    `TenantMiddleware` swaps the thread's `connections["default"]` to the shop's DB for the request (so ORM,
    `transaction.atomic`, sessions and the activity log need no changes) and `TenantFileSystemStorage` picks the
    shop's media folder. Rules: never read `settings.DATABASES`/`MEDIA_ROOT` directly (use `connection.settings_dict`,
    `default_storage`); no module-level caches of model data; only the main shop sends real SMS.
    Commands: `create_tenant`, `tenants <cmd>` (runs for every shop), `reset_demo` (nightly cron). Server:
    `install.sh` with `DEMO=1` creates `demo.pistonlabs.ir` (user demo/demo, password and users locked);
    `deploy/add-shop.sh <slug> "<name>"` adds a shop and re-runs install for nginx + certificate (`--expand`).
    DNS: records `@`, `www` and `*`. Rehearsed here end to end (install, demo login, photo upload via nginx,
    add-shop, demo reset, per-shop backups and reminders); isolation tests in `TenancyTests`.
    Next steps (not built): app.pistonlabs.ir "which shop?" page, self-service signup + trial + payment
    (needs اینماد), per-shop SMS settings, moving shop creation into a small admin panel.

## Open next steps
- Before every push: `bash deploy/verify.sh` (must end with «آماده push ✔»).
- Confirm the install on 185.226.116.59 worked; if pip cannot reach PyPI from Iran, rerun with `PIP_INDEX_URL`.
- **HTTPS is not working yet (Dec 2026).** Domain pistonlabs.ir is bought, DNS `@`, `www`, `*` all point to
  185.226.116.59 (ArvanCloud DNS, CDN proxy OFF), version a873c2f installed, the site works on plain HTTP.
  certbot (HTTP-01) fails for every host with `Timeout during connect (likely firewall problem)`:
  Let's Encrypt, abroad, cannot open port 80 on the server. Cause is one of: `ufw`/iptables on the server,
  the hosting provider's firewall / security group, or the provider blocking inbound traffic from outside Iran.
  Next, in this order:
  1. On the server: `sudo ufw status verbose`, `sudo iptables -S | head -50`, `sudo ss -ltnp | grep ':80 '`.
     Open 80/443 if closed. Ask the hosting provider whether inbound international traffic is blocked.
  2. If inbound from abroad is blocked: use the DNS-01 challenge through the ArvanCloud DNS API
     (`acme.sh --issue --dns dns_arvan -d pistonlabs.ir -d '*.pistonlabs.ir'`, Arvan API key kept only on the
     server). That gives one wildcard cert for every shop. `install.sh` must then point nginx at those cert
     files instead of running certbot, and renew via acme.sh's cron.
  3. Alternative: ArvanCloud CDN proxy with Arvan's own certificate. Then nginx must trust Arvan's IP ranges
     and take the client IP from its header, or the login throttle (`crm/auth.py`, keyed by client IP) treats
     every visitor as the same IP.
  Cloud sessions cannot SSH to the server; do this from a session running on the user's PC (it holds the key).
- Merge `claude/v3-accounting-inventory-redesign` into `main` once the brother has tested it.
- Copy backups off the server regularly (today they stay on the same disk).
- Show v3 to the brother. Ask what is still missing compared with Finty before he would switch.
- Set real labor prices (0 by default), service intervals, opening cash/bank balances and min stock levels with him.
- Candidates for the next phase:
  - fleet/courier company customers with monthly billing (an Iran-specific opportunity)
  - on-credit counter sales (today they must go through a job card)
  - cheques (چک) and multiple bank accounts, if the brother needs them
  - camera barcode scanning in the browser (BarcodeDetector) for parts
  - multi-shop / multi-tenant SaaS when a second shop signs up
- Deliberately out of scope: official double-entry accounting and tax reports, OEM labor guides, foreign integrations.
