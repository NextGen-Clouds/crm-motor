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
    `default_storage`); no module-level caches of model data; SMS goes through `crm/sms.py` only (per-shop credit, item 17).
    Commands: `create_tenant`, `tenants <cmd>` (runs for every shop), `reset_demo` (nightly cron). Server:
    `install.sh` with `DEMO=1` creates `demo.pistonlabs.ir` (user demo/demo, password and users locked);
    `deploy/add-shop.sh <slug> "<name>"` adds a shop and re-runs install for nginx + certificate (`--expand`).
    DNS: records `@`, `www` and `*`. Rehearsed here end to end (install, demo login, photo upload via nginx,
    add-shop, demo reset, per-shop backups and reminders); isolation tests in `TenancyTests`.
    Next steps (not built): app.pistonlabs.ir "which shop?" page, self-service signup + trial + payment
    (needs اینماد), per-shop SMS settings, moving shop creation into a small admin panel.

14. **Central login + Piston admin panel (Dec 2026).**
    - `pistonlabs.ir/login` asks for the shop address and redirects to `<slug>.pistonlabs.ir/login/`. A shop login sets
      cookie `piston_shop=<slug>` on `.pistonlabs.ir` (slug only, no credentials) so the next visit offers "continue".
    - Platform DB (`settings.PLATFORM_DB`, `data/platform/db.sqlite3`, key `tenancy.PLATFORM`) is activated for SITE_HOSTS
      by `TenantMiddleware`; panel accounts and panel sessions live only there. `tenancy.using()` now restores the previous
      database, so the panel can read shops (`using(slug)`, `using(None)` = main) and come back to the platform DB.
    - `pistonlabs.ir/panel` (`crm/views_panel.py`): shop list with stats, create shop (runs `create_tenant`), disable/enable
      (marker file `tenants/<slug>/disabled`; middleware returns a 403 page), new password for a shop user (logged in that
      shop's activity log too), site contacts (`crm/sitecfg.py`, JSON next to the platform DB, overrides `.env`).
    - Accounts: `manage.py platform_user [name]` / `deploy/panel-user.sh`. Panel closed (503) until the platform DB exists.
    - `WILDCARD_HOSTS=1` (set by install.sh when the Arvan wildcard cert is in use): ALLOWED_HOSTS `.pistonlabs.ir`,
      nginx `*.pistonlabs.ir`, so panel-created shops work immediately. Unknown subdomains → 404 page; `app.` → /login.
    - Instagram is `piston.labs` (install.sh rewrites the old `pistonlabs` value in `.env`).

15. **Finty comparison → intake upgrades + Finty import (Dec 2026).** The brother's current software is Finty
    (fix.finty.ir, generic device-repair SaaS, ~5 USD/month). A local session listed its menus and export columns.
    - Visit: `number` (unique, shown everywhere as `job.no`; continues from `ShopSettings.job_number_start`; existing
      jobs got number = pk in migration 0010; retry on a simultaneous duplicate), `promised_date`, `estimate`, `urgent`,
      `customer_note` (printed; `notes` stays internal), `items_received`, `status_log` (customer-page timeline,
      appended in `set_status`), `opening` (old debt: in balance/debtors, excluded from monthly revenue and dashboard,
      takes no number), `source` ("finty").
    - Intake checklist is `ShopSettings.intake_checks` (body split front/rear × left/right), all ticked by default;
      each job stores the list it was shown (`Visit.intake_checks_all`) so later edits don't change old receipts;
      jobs from before that use the old `INTAKE_CHECKLIST` (`Visit.checklist_rows`).
    - The importer is "انتقال از اکسل" in the UI (`crm/excel_import.py`); the competitor's name is not shown anywhere.
    - Intake: fault chips (`ShopSettings.intake_faults`), items (`intake_items`), deposit → Payment "بیعانه پذیرش",
      "ثبت و چاپ رسید". Board sorts urgent first, then by promised date; `is_late` excludes "ready".
    - `crm/xlsx.py`: stdlib xlsx reader/writer. `crm/excel_import.py` + `settings/import/`: detects the 4 Finty exports
      by header, preview = same import in a rolled-back transaction, parsed rows kept 1 h in cache keyed by host.
      Rial → toman (÷10). Status map: نوبت بررسی→received, … ; «عدم پذیرش/غیر قابل تعمیر/ایرادی مشاهده نشد» →
      ready (delivered if it has an exit date). Persian brand names map to the catalog (اس وای ام → SYM).
    - Not done yet (group 2/3 from the comparison): Excel export of lists, separate parts/labor commission, invoice
      add-ons and tax, customer statement link with "seen", online payment link, cheques, several bank accounts,
      partner prices, SMS 2FA. Ask the brother which matter.

16. **Self-signup, pricing and subscriptions (Dec 2026).** User decisions: instant signup, 7-day trial, 3-day grace
    then closed, renewals by card-to-card confirmed in the panel (no payment gateway yet; it needs اینماد).
    - Platform-DB models `Plan`, `ShopAccount`, `RenewalRequest` (migration 0012; tables exist in every DB, used only
      in the platform DB). `ShopAccount.paid_until` is mirrored to `tenants/<slug>/account.json` so `TenantMiddleware`
      reads a small file per request (`crm/subscription.py`). No file = no limit (main shop, demo, older shops).
    - States: ok / warn (≤5 days) / grace (≤3 days over) / expired → redirect to `/account/`; `/j/`, login, backup stay open.
    - `/register` (`crm/signup.py`): needs WILDCARD_HOSTS + platform DB + `signup_open`; per-IP 3/day, 2 shops per phone,
      honeypot; creates the tenant (`create_tenant --username <phone> --owner --phone`), the account and a one-time
      `/welcome/<token>/` login (cache, 10 min, bound to the slug).
    - Panel: plans CRUD, renewals approve/reject (extends from max(today, paid_until) by 30 days × months), per-shop
      subscription controls, billing settings (trial days, signup open, Piston card) in `site.json`.
    - Landing: public demo removed (demo shop still exists), compare/start sections removed, shared `site/base.html`.
    - SMS credit: see 17.

17. **Farapayamak SMS for every shop + SMS credit (Dec 2026).** The user bought a Farapayamak panel
    (panel.farapayamak.ir, same company/API as Melipayamak). One Piston account sends for all shops.
    - `crm/sms.py`: REST `https://rest.payamak-panel.com/api/SendSMS/<Method>`, JSON body with username/password.
      Pattern (service line, reaches numbers that blocked ads): `BaseServiceNumber {text: "v0;v1;…", to, bodyId}`;
      free text from a dedicated line: `SendSMS {to, from, text, isFlash}`; `GetCredit`. Success = `RetStatus == 1`
      and `Value` is a long number (recId); short/negative values are error codes (0 = wrong user/pass, 2 = no credit,
      35 = recipient blacklisted; others shown with Farapayamak's own text + code). The full error table was NOT
      verified (docs site unreachable from here); the panel's "پیامک آزمایشی" shows the real code.
    - Pattern texts live in `sms.PATTERNS` (intake, estimate, ready, reminder, debt, appointment, recommendation, otp).
      Farapayamak rejects a pattern that does not end with a verb ("متن با فعل مناسب بسته شود"), so every text ends
      with a verb and the shop signature sits inside "با {n} تماس بگیرید"; a test guards this.
      It also rejects a link inside a variable ("لینک سایت ذکر شود"): the fixed text says `{site}/j/{n}` and the
      variable is an 8-char code from `crm/shortlinks.py` (`ShortLink` in the platform DB: code → shop slug + job
      token, one code per job, migration 0014). `pistonlabs.ir/j/<code>` redirects to `<shop>/j/<token>/`; old
      `/j/<32 hex>/` links still go to the main shop. Intake SMS 3 → 2 parts, ready 4 → 3.
      The user registers each text in Farapayamak and pastes its code (bodyId) in `/panel/sms/`. The variable order
      must match `services.job_sms_args` / `services.reminder_sms_args`. ";" inside a value becomes «،», newlines a space.
    - Settings (`sitecfg.sms()` in `site.json`, never in git): enabled, username, password (write-only in the form;
      blank keeps the old one), sender line, bodies. Panel `/panel/sms/`: settings, test send (not charged to any
      shop), Farapayamak balance on demand, every shop's SMS credit.
    - Who sends what (`sms.mode()`): demo → never; panel on → Farapayamak; panel off → main shop keeps the old
      `SMS_BACKEND` (console/kavenegar), other shops send from the phone. Tenant shops are charged per SMS part
      (≤70 chars = 1, else ceil(n/67)) from `ShopAccount.sms_credit` with an atomic conditional UPDATE in the platform
      DB, refunded on failure; no credit → `can_send()` is false and the UI falls back to "send from phone".
      The main shop (kavir) is unlimited.
    - Auto SMS: intake (new `ShopSettings.auto_intake_sms`, migration 0013), ready (`auto_status_sms`), daily reminders.
      Estimate/debt/appointment/recommendation still go from the phone (patterns are ready for "send with panel" buttons).
    - Credit: `Plan.kind` = plan | sms (`sms_count`); `/account/` has an SMS card with packs; `RenewalRequest.kind=sms`
      approved in the panel adds `sms_count` to the shop's credit. Panel shop page can add/subtract credit by hand.
    - Open question for the user: does Farapayamak accept a link inside a pattern variable ({4} in intake/ready,
      {3} in estimate)? If not, the patterns need the address fixed in the text and only the token as a variable.

18. **Enamad + site polish + private repo (Dec 2026).**
    - Enamad trust seal (id 9296193) in `site/_enamad.html`, shown in the footer of every landing page (`#trust`),
      exact official snippet with `referrerpolicy="origin"`; hero has a "نماد اعتماد" tick linking to it.
    - Landing: new dark "پیامک خودکار" section (`#sms`, sample SMS bubbles, no real shop names), 4-column footer
      (brand + socials, links, start, trust seal) with Jalali year (`{% jyear %}`); dead CSS of the removed demo/start
      sections deleted. Panel menu was hidden on desktop (`.topbar` is hidden ≥1024px in the app) — fixed.
    - Private repo: the server used anonymous HTTPS. `deploy/github-key.sh` makes a read-only deploy key for user
      `crm` (`/srv/motor-crm/.ssh/piston_deploy`, GitHub host key pinned, port 22 or ssh.github.com:443), waits until
      the key is added on GitHub, then switches `origin` to SSH. `install.sh` uses SSH when that key exists;
      `autoupdate.sh` now logs fetch failures once a day instead of failing silently.
      Order matters: make the repo private only after the script says it worked.

19. **Server on Iran-only internet (Dec 2026).** The host switched the server to domestic-only access, so the
    3-minute GitHub fetch stopped working (the old `autoupdate.sh` exited on fetch failure; `install.sh` died on
    `git fetch` and `apt-get update` under `set -e`). Now: `autoupdate.sh` logs the failure once a day and still
    installs whatever `origin/<branch>` holds; `install.sh` tolerates a failed fetch (90 s timeout) and skips apt when
    the packages are installed. `deploy/update-from-file.sh <bundle>` fast-forwards `origin/<branch>` from a git bundle
    (older bundles rejected) and runs the new commit's `autoupdate.sh` (backups, install, rollback).
    First time on the server (old scripts): `git clone -b <branch> ~/piston.bundle /tmp/piston-new &&
    sudo bash /tmp/piston-new/deploy/update-from-file.sh ~/piston.bundle`. Rehearsed here with GitHub unreachable.
    Still needs international access: new pip packages, apt for new packages, and the Let's Encrypt renewal of the
    Arvan wildcard cert (expires around mid-March 2027).

20. **Fixes from an outside code review (Dec 2026).** Verified each claim in the code before fixing:
    - Estimate approval is for an amount: `Visit.approved_total` (migration 0015). If `total_price` rises above it,
      `approval_changed` → the customer page shows old/new amounts and asks again (any open status); the job page
      and board show "مبلغ عوض شد". A lower total needs no new approval. Old approvals (no amount) count as valid.
    - Money/int form fields are strict (`parse_int_strict`): negative, decimal or letters are rejected instead of
      silently becoming another number; the money input JS no longer strips "-"/"." (marks the field red).
      `parse_int` (lenient) is still used for search and the Excel importer.
    - `pending_reminders()` re-checks `sms_consent` at send time.
    - Cancelling a job returns its parts to stock (`JobLine.sync_stock`: qty 0 while cancelled); un-cancel deducts again.
    - Piston payment history on `/account/` is owner-only. Panel renewal approve/reject is a conditional UPDATE inside
      the transaction (a double click no longer extends twice / adds SMS twice).
    - `reminders` skips disabled shops and shops whose subscription has ended.
    - `ShopSettings.experiment_enabled` (control group gets no reminders) now defaults to False for new shops;
      migration 0016 then turned it off for every existing shop too (user decision, Dec 2026); history stays.
    - `autoupdate.sh` aborts the install if any pre-update backup fails; `update-from-file.sh` checks explicitly that
      the installed commit is an ancestor of the bundle's. Rehearsed: old bundle refused, backup failure stops, normal install.
    - Dashboard shows the real number of pending reminders; backup download works on Windows; removed the stray
      `file:memorydb...` file (broke Windows checkouts) and ignored `file:*`.
    - Not done on purpose: reminders for jobs still in "received" (shops often don't update status); review's other
      items (oil-change flow, plate search, offsite backup, SMS queue, media auth) are later batches.

21. **Codex "week 1" branch merged (Dec 2026).** The user ran an outside AI (Codex) on the repo; it pushed
    `codex/bugfix-week1` on top of item 20. Reviewed line by line, 159 tests green, installed from a bundle on the
    rehearsal server (photos, backups, offline update all checked). Merged fast-forward. Rollout notes: `docs/WEEK1.md`.
    - Cancel: per part "used / return to stock" (`StockMove.return_for`, migration 0017); reopening undoes the returns.
      Cancelling a paid job is owner-only (money stays as customer credit). Delivered/cancelled jobs are locked for
      workers (`_locked_job`); payments on delivered jobs still allowed.
    - Double submits: hidden `submission_id` (UUID, unique) on intake/quick visit and payments.
    - Media is no longer served by nginx: `/media/...` → `views_extra.private_image` (login + same shop; purchase and
      expense photos owner-only), customer page photos → `/j/<uuid>/photo/<pk>/` (`public_image`). Never add an
      nginx `/media` alias back.
    - Worker dashboard does not compute money data. Reminders only for delivered jobs (`VisitItemQuerySet.open`).
    - Backups: `deploy/snapshot.py` (stdlib; integrity check, all DBs + site.json/account.json/disabled, publishes only
      complete sets) for nightly (`backups/daily/`, 30) and pre-update (`backups/pre-update/`, 5); optional GPG export
      to a mounted volume via `/etc/piston/backup.json`. `deploy/test-safety.sh` tests the bundle guard and backup gate.
    - Tenant creation reserves the folder atomically (`.creating` marker; `tenancy.exists` ignores it).
    - Changed after review (owner's decision): Codex reset the approval and moved the job back to "awaiting approval" on
      ANY line change. Now only a higher total needs re-approval, the status never changes by itself, and the approve
      POST must carry the current `quote_digest` (a stale page cannot approve).

22. **Codex site redesign merged (Dec 2026).** Branch `codex/homepage-redesign` (5 commits on top of item 21), reviewed
    with screenshots on desktop and phone, 168 tests green, merged fast-forward.
    - Light design for home, pricing and register (`site/home.css`, `site/join.css`, `home.js`, `signup.js`), mobile
      menu, video dialog, sample job card over a workshop photo. Photos are from Pexels (free licence), sources in
      `docs/HOMEPAGE-PHOTO.md`; served locally as WebP. Copy is now formal Persian.
    - Prices: migrations 0018/0019 create, in the platform DB only and only when no active plan exists, monthly
      2,300,000 / 3-month 6,300,000 / yearly 21,600,000 toman (based on USD 8 at 288,900 toman, 27 Azar 1405).
      Prices edited in the panel are never touched. `subscription.plan_options` adds days and savings for pricing
      and `/account/`.

23. **Instagram rush: duplicate signups (Dec 2026).** Reels brought many signups, but new shop addresses often did not
    open for people (Instagram users in Iran are usually on a VPN, and the server has been on Iran-only internet), so
    they thought signup failed and signed up again → many empty duplicate shops.
    - Signup now ends on `pistonlabs.ir/register/done/` (the domain that already loaded): "your shop is ready", address,
      username (phone), one-time login link (TTL 30 min) and "if it does not open: turn off the VPN / open in Chrome;
      do not sign up again". One shop per phone (`SHOPS_PER_PHONE = 1`).
    - Central login accepts the owner's mobile number and finds the shop(s) (`_shops_for_phone`).
    - Panel: `/panel/empty-shops/` lists shops with no customers and no jobs, pre-ticks duplicates (same phone, keeps
      the newest); delete moves the folder to `data/deleted/<slug>-<time>/` (never erased) and removes the account.
      Shops with data or payments are refused. Panel pages now show Django messages.
    - Not solvable in code: reachability for VPN users. Options: the host opens international inbound on 443, or put
      the site behind ArvanCloud CDN (records proxied, including `*`).

24. **Shop login and panel support.** Shop login accepts Iranian phone formats, preserving exact usernames and
    passwords. The platform panel can filter by shop or phone, copy login details and reset a single active account
    by random or user-confirmed custom password. Signed targets and conditional writes reject duplicate or stale forms.
    No schema change. Welcome tickets bind to the account password in a new cache namespace and require an atomic first login. At rollout,
    old unused welcome links redirect to password login. The normal shop URL, existing passwords and lockout remain.

25. **Signup, renewals and cleanup review.** On a single server, Django file locks under the platform directory
    serialize signup by mobile/address/IP and coordinate renewals and cleanup by shop. Busy requests show a retry
    message. All pending requests remain visible even after ten newer decisions. The central login form posts the
    phone, and signup confirmation can copy the permanent login URL and username without copying a welcome ticket.
    Empty-shop cleanup now excludes inventory, financial activity, other users, business records, uploaded files,
    remaining SMS credit and renewal history. Duplicates are flagged by mobile only. Nothing is preselected.
    The existing archive mechanism is unchanged. No schema migration.

26. **Debt overview.** The shop-wide debtor list and totals are owner-only. Workers can still open customer
    records, check individual balances, and record payments on jobs.

27. **Accounting review.** Manual subscription changes conditionally update the previous paid-until date
    without saving a stale SMS credit. Supplier summaries aggregate payments separately from prefetched invoices.

28. **Jalali calendar picker + SMS wallet (Dec 2026).** The user asked for a calendar on every date field and a place
    inside the shop app for the SMS wallet.
    - `crm/static/crm/jdatepicker.js` (no library, no CDN): attaches to every `input.jdate` (all `JalaliDateField`s
      and hand-written date inputs). Popup under/over the field on desktop, bottom sheet over the nav on phones
      (< 640px). Future days are disabled unless the input has `data-future` (`JalaliDateField(allow_future=True)`
      adds it). Writes Persian digits like `۱۴۰۵/۰۹/۲۸`; typing by hand still works. The Jalali math is
      jalaali-js; checked against `jdatetime` for every day 1990-2035 (weekdays too). Loaded in both base templates.
    - `/wallet/` (`views_account.sms_wallet`, owner-only, menu «کیف پول پیامک» in the sidebar and «منو»): balance,
      this month's usage, buying SMS packs (same card-to-card request as before, now via the shared
      `submit_purchase`), last 5 purchases and the last 60 sends. `/account/` only links to it now.
    - New `SmsLog` (migration 0020), in each shop's own DB: `sms.send()` writes one row per send (also no-credit
      refusals); never for sends under the platform DB. A logging error never breaks a send.
    - Owner dashboard shows «اعتبار پیامک …» in «کارهای امروز» when panel SMS is on and credit <= 20 (`SMS_LOW`).

29. **Online payment gateway (Dec 2026).** The user is getting a bank gateway. Built for both Zarinpal (v4 JSON API,
    `payment.zarinpal.com` / `sandbox.zarinpal.com`, amounts sent in Rial with `currency: IRR`) and Zibal
    (`gateway.zibal.ir/v1/request|verify`, test merchant `zibal`); chosen in `/panel/payment/` («درگاه»), merchant
    stored in `site.json` (`sitecfg.gateway()`), never in git. Both are Iranian, so they work from the Iran-only server.
    - Flow: shop owner picks a plan/pack in `/account/` or `/wallet/` → «پرداخت آنلاین» (`formaction` to
      `/account/pay/`, `views_account.pay_start`, owner-only) → `OnlinePayment` row in the platform DB (amount from
      `Plan`) → gateway → back to `https://pistonlabs.ir/pay/back/<code>/` (`views_site.pay_back`, the site domain
      registered at the gateway) → `payments.finish()` verifies server-to-server and, once, creates an approved
      `RenewalRequest` («پرداخت آنلاین», decided_by «درگاه …») and applies it via `subscription.apply_renewal()` (shared
      with manual approval in the panel). Refreshing the page never applies twice (conditional update under
      `platform_lock`). Gateway timeouts leave the payment pending; «دوباره بررسی کن» retries.
    - Sandbox mode never adds anything to a shop and hides the button from shops; the panel's «پرداخت آزمایشی ۱٬۰۰۰
      تومان» button tests the whole round trip (account=None, never applied). Card-to-card stays as a fallback.
    - Gateways review the site: added `/terms/` (rules, refund, privacy; the refund wording is a draft the owner
      should confirm) and `/contact/` (about + contact + business address, new `address` field in `/panel/site/`),
      linked in the footer. `robots.txt` hides `/pay/`.
    - The model is `OnlinePayment` (migration 0021): `Payment` is the existing job-payment model.

30. **Landing upgrades inspired by another site (Dec 2026).** Ideas only, our own design and copy:
    - **One-click demo:** `demo.pistonlabs.ir/try/` (`views_account.demo_try`, only on the demo tenant) logs in the
      demo user without a password; `pistonlabs.ir/demo/` redirects there (for Instagram bio). Hero button «امتحان
      دمو، بدون ثبت‌نام», final card button, «ورود سریع به دمو» on the demo login page, and a «نسخه نمایشی» banner
      inside the demo with «ساخت تعمیرگاه خودم». Django admin (`/manage/`) is closed in the demo. This reverses
      «public demo removed» from item 16 at the owner's request; the central `/login/` still does not list the demo.
    - **Live preview:** the hero job card cycles its status (received → in progress → ready + «SMS sent» toast →
      delivered); the «پیستون روی گوشی شما» tabs auto-advance like stories with a progress bar, stop on first
      manual choice, mouse hover, or when out of view. Sections fade in on scroll. All off with reduced motion.
    - **Support:** floating support button on every site page (`site/_support.html`) + «جوابتان را پیدا نکردید؟»
      banner after the FAQ + «پشتیبانی پیستون» card on the app's «منو» page. New panel fields: Telegram id and
      support hours (`sitecfg.contact_links()` builds the links for all of them).
    - **Real ratings only** (`crm/ratings.py`, `ShopRating` in the platform DB, migration 0022): owners get a rating
      card on the dashboard 14 days after signup («بعداً» = 7-day cookie) and can edit it on `/account/`. The site
      shows the average only with ≥ 10 votes, and a comment only if the owner allowed it and the panel
      («نظرها», `/panel/ratings/`) picked it; withdrawing permission removes it. Hero pill «بیش از N تعمیرگاه …»
      shows only from 20 shops, rounded down to tens.
    - «بدون پیستون / با پیستون» comparison section after the features.
    - **Hero picture = the app itself** (owner's choice over the stock photo): a phone whose screen scrolls through
      three real demo-shop pages (`site/img/hero-dashboard|jobs|close.webp`, fixed `hero-topbar.webp`, 18 s loop,
      pure CSS `hvshot`), floating chips «دریافتی امروز» / «یادآوری سرویس» and the live job card. To refresh the
      screens, capture full-page shots of `demo.pistonlabs.ir` at 390 px wide and rebuild the webp files (600 px).
    - Not done on purpose: AI chat (foreign AI services and cost), forever-free tier (business decision), night
      mode for the app (planned next).

31. **Night mode for the shop app (Dec 2026).** `html.dark` is set by a tiny script at the top of `crm/base.html`
    (before the CSS, so no white flash): «خودکار» follows the phone/computer setting, «روز»/«شب» are a manual choice
    saved in `localStorage` (`piston-theme`, per device). Quick toggle (moon/sun) in the mobile top bar and desktop
    header; three-way picker on «منو». All colours go through the tokens in `:root`; the dark values live in one
    `@media screen { html.dark { ... } }` block at the end of `app.css` (print, receipt, customer page `/j/`, login
    and the Piston panel stay light). New light-grey tokens `--soft`, `--soft-2`, `--soft-3`, `--brand-200` replaced
    hard-coded greys; when adding UI, use tokens (never `#fff` for a surface) so night mode keeps working.
    - SMS credit badge at the top (mobile top bar + desktop header, owners only, links to `/wallet/`):
      `context_processors._sms_pill` (lazy, one platform query); green > 20, amber 1–20, rose 0; hidden for the
      main shop (unlimited), demo, and when the panel SMS is off.

32. **Login with an SMS code (Dec 2026).** The Farapayamak «کد تأیید» pattern is approved, so each shop's `/login/` now
    opens on «کد پیامکی» (`crm/otp.py`, view `views_account.login_code` at `/login/code/`); «رمز عبور» stays as a
    tab. Works only for accounts whose username is the mobile number (owners from signup), only when panel SMS is
    on with an `otp` pattern code. Same answer for unknown numbers; 5-digit code, 3 min, 5 tries; resend after
    60 s; 5 sends/hour per number, 10 per IP; wrong codes count in the same 15-minute login lock as wrong
    passwords. OTP SMS are free for shops (`sms.FREE_KINDS`: not charged, not in the wallet history).
    Zarinpal: a -9 now shows Zarinpal's own field message (panel, payment list, log); request has no `currency`.
    Zarinpal also refuses StartPay unless the browser's Referer is the registered domain («دسترسی از این دامنه مجاز
    نمی باشد»). Django's default Referrer-Policy (same-origin) sends none, and shop payments start on subdomains, so
    every payment now goes shop/panel → `https://pistonlabs.ir/pay/go/<code>/` (`views_site.pay_go`, header
    `Referrer-Policy: origin`, only the bare origin leaves the site) → bank. The rest of the site keeps same-origin.

33. **SMS wallet: any amount, online only (Dec 2026).** Fixed SMS packs are gone from the shop and `/pricing`. The
    panel sets «قیمت پیامک برای تعمیرگاه‌ها» on `/panel/sms/` (`sitecfg.sms_price()`: Farapayamak base rate in toman +
    markup %, default 50%, unit = ceil(base × 1.5)). Owners top up on `/wallet/` with chips or any amount
    (20,000 – 20,000,000 toman) → `views_account.wallet_topup` → `payments.start(topup=amount)`; the SMS count
    (amount ÷ unit, rounded down) is fixed on the `OnlinePayment` row when the payment starts, so later price
    changes never change a paid top-up. Card-to-card stays only for subscriptions; old pending SMS requests can
    still be approved in the panel. The base rate is not known here: the owner must enter it in the panel.

34. **Activation: first intake, guided tour, short intake form, panel funnel (Dec 2026).** ~90 signups but few job
    cards, so the first minutes were reworked:
    - The welcome link now lands on the dashboard (`/?tour=1`), not settings. While the shop has no `Visit`, the
      dashboard shows a «اولین موتور را پذیرش کنید» card (instead of the setup banner) linking to `/jobs/new/?tour=1`.
    - Guided tour: `crm/tour.py` builds the steps (dashboard and job intake; owner vs worker), passed as `tour` in the
      view context; `crm/base.html` adds it with `json_script` + `crm/static/crm/tour.js`. The script dims the page
      (huge box-shadow «hole»), highlights the first *visible* match of each step's selectors (`data-tour="…"` on the
      sidebar, bottom nav, search, intake cards), shows a card with قبلی/بعدی/رد شدن and «۲ از ۱۰», Esc and arrow
      keys, bottom-sheet on phones. Missing targets are skipped. It auto-starts only while the shop has no jobs and
      once per browser (localStorage `piston-tour:<page>-v1`); `?tour=1` replays it («راهنمای برنامه» in the sidebar
      and the «منو» page). Bump `tour.VERSION` to show a changed tour again.
    - Intake (`/jobs/new/`, not quick service): only customer, bike and complaint are open; services, technician,
      checklist, dates, estimate and deposit sit in a closed `<details class="more-fields">` (opened on their errors).
    - Panel `/panel/activation/` («فعال‌شدن»): funnel signup → entered (any `last_login`) → first customer → first
      job → 5 jobs → a job in the last 7 days, read from each shop's own DB; list of stuck/quiet/all shops with tel
      and WhatsApp (`wa.me/98…` with a ready message) links and duplicate-phone marks.

35. **SEO for pistonlabs.ir (Dec 2026).** `crm/seo.py`:
    - `SeoMiddleware` (before `TenantMiddleware`): `www.pistonlabs.ir` → 301 to `SITE_HOSTS[0]`; every host that
      is not the site (shops, demo, main shop) answers `/robots.txt` with `Disallow: /`; every non-site response and
      site paths in `PRIVATE_SITE_PATHS` (`/panel/`, `/pay/`, `/register/done/`, …) get `X-Robots-Tag: noindex`.
    - Site `robots.txt` lists the sitemap; `/sitemap.xml` is built from `seo.sitemap_entries()`.
    - Every site page gets canonical (`seo.absolute`, no www, no query), OG/Twitter tags with the 1200×630
      `static/site/img/og.jpg`, and JSON-LD via the `ld` context list: Organization, WebSite, SoftwareApplication
      (offers from real plans in IRR; `aggregateRating` only when the site itself shows the average), FAQPage
      (home, pricing), BreadcrumbList, Article.
    - Google/Bing verification codes are set in panel ← سایت ← «گوگل و بینگ» (`sitecfg.seo()`, stored in site.json;
      the whole `<meta>` tag can be pasted).
    - Guides: `crm/guides.py` (metadata) + `crm/templates/site/guides/<slug>.html` (text) at `/guide/` and
      `/guide/<slug>/`; linked from the nav («راهنما»), footer and a home section. The intake-form guide has a
      printable A4 form (print CSS prints only the form). New article = one `GUIDES` row + one template; bump
      `updated` when the text really changes.
    - FAQ answers no longer mention fixed SMS packs or card-to-card only.

36. **Follow-up SMS for signups with no work yet (Dec 2026).** `crm/followups.py`, run by
    `manage.py signup_followups` from `deploy/crontab` every 15 minutes, 9:00–20:00 Tehran (the code checks the hour too).
    - Step 1 (pattern `welcome1` «پیگیری ثبت‌نام: شروع کار»): 1 day after signup, login address `{site}/login`.
      Step 2 (`welcome2` «… کمک»): day 3, support phone from panel ← سایت (phone, else WhatsApp).
    - Only shops with no `Visit`; each step once (`ShopAccount.followups`, migration 0023); a failed send retries at
      most once a day; automatic only for signups of the last 10 days. Older ones: panel «فعال‌شدن» → per-row
      «پیامک شروع/کمک» or «برای همه بفرست» sets `followup_queued`, sent on the next run (still 9–20 only).
    - Sent from the shop's own DB context (a disabled shop sends nothing) as `sms.FREE_KINDS`: paid by Piston's
      Farapayamak account, not the shop's credit, and not in the shop's SMS log.
    - Nothing is sent until both pattern texts are approved in Farapayamak and their codes are entered in
      `/panel/sms/` (or a free-text sender line exists). The panel card shows what is missing and has an on/off switch.

37. **Start reward, customer import, invite a friend (Dec 2026).** Amounts in panel ← سایت ← «هدیه‌ها»
    (`sitecfg.rewards()`, defaults: 5 jobs → 7 days; referrer 30 days; friend +7 trial days; 0 = off).
    `crm/rewards.py`; migration 0024 (`ShopAccount.start_bonus_at`, `referred_by`, `referral_rewarded_at`).
    - Start reward: after each new job/quick service (`rewards.after_job`), once the shop has N visits, M days are
      added once (`add_days`: from max(today, paid_until); unlimited accounts get nothing; state file written on
      commit). Dashboard shows progress (inside the first-job card while there are no jobs).
    - Invite a friend: `/invite/` (owner) shows `pistonlabs.ir/r/<slug>/` with WhatsApp/Telegram/SMS share and the
      friends list. `/r/<slug>/` → `/register/?ref=<slug>` (30-day cookie `piston_ref`); the signup form has an
      optional «کد معرف» (slug, shop address or the link). Friend gets extra trial days at signup; the referrer
      gets days only when the friend's first *paid plan* is applied (`subscription.apply_renewal` →
      `rewards.reward_referrer`, once per friend). SMS purchases do not count. Panel shop page shows referrer/referrals.
    - Customer import: `/settings/import/customers/` (owner): any xlsx/CSV with a phone column; headers are matched
      by name (`customer_import.EXACT/CONTAINS`), headerless files by data; preview then confirm; same phone is never
      duplicated, bikes deduped by plate or brand+model; sample file at `…/sample.xlsx`. The Finty importer stays at
      `/settings/import/` («انتقال از برنامه قبلی»).

38. **Android app (Dec 2026).** Native Kotlin/Compose app in `android/` (package `ir.pistonlabs.app`, minSdk 24),
    talking to the shop's API v1 (`crm/api/`, see `docs/API.md`; token `Authorization: Token pst_…`).
    - Native screens: find shop (address or mobile via `pistonlabs.ir/api/v1/find-shop/`), login (password or SMS
      code), demo (`auth/demo/`, demo tenant only), dashboard (cached for instant start), jobs, job card (status
      steps, 409 `cancel_details` dialog for parts/payments, lines from services or stock, payments, photos with
      camera/gallery, ready/estimate SMS from the server or the phone), intake and quick intake (phone lookup,
      brand/model chips, faults, checklist, items, deposit, photos uploaded after save), customers, reminders
      (SMS from the phone → «sent?» → `due/<id>/sent/`, or send-all via panel), search, menu.
    - Everything else opens the web version inside the app (`WebScreen`): `auth/web/` gives a one-time link (60 s)
      that signs the WebView in; only the shop host stays inside, other links open outside. UA contains `PistonApp`.
    - Extras: Glance home-screen widget, launcher shortcuts (`piston://intake|quick|search|due`), 9:00 morning
      notification (WorkManager), fingerprint/screen-lock option, light/dark, Vazirmatn FD font, forced RTL.
      Backup is off (`allowBackup=false`) so the token never leaves the phone.
    - Build: `cd android && gradle assembleRelease` (Gradle 8.14, AGP 8.13, JDK 17+; `local.properties` → SDK).
      Signing reads `android/keystore.properties` + `piston-release.jks` (both git-ignored; the user keeps them —
      every update must be signed with the same key). Release APK ≈ 3.5 MB.
    - Tests: `gradle testDebugUnitTest` (Robolectric; JSON fixtures in `app/src/test/resources/api/` captured from
      the demo shop) and `gradle recordRoborazziDebug` (screenshots of every screen → `app/build/outputs/roborazzi/`).
      If an API response changes, refresh the fixtures, or `ModelsTest` will catch the mismatch.
    - Distribution: panel ← «اپ» (`/panel/app/`) uploads the APK (≤ 24 MB because nginx allows 25 MB; package and version are
      read from the file by `crm/apk.py`, never typed; versionCode must grow); stored next to `site.json` in `app/`, served at `pistonlabs.ir/app/piston.apk`;
      page `pistonlabs.ir/app/`. The app's menu shows «نسخه تازه» when `api/v1/app/` has a bigger version_code.
      The shop's web menu shows an «اپ اندروید» card once a file is published (hidden inside the app).

39. **Android app 1.1.0 (Dec 2026).**
    - Limited offline (agreed with the user for safety): GET pages are cached per account in app storage
      (`OfflineStore`, cleared on logout/401) and shown when there is no internet, only within 48 h of the last
      successful server contact and only if the subscription was valid then (`Session.offlineAllowed`).
      Only a plain intake can be queued offline (no deposit, no quick service, no payment/status/delete);
      `Outbox` sends it with the same `submission_id` + `offline_at` when the network returns (WorkManager).
      Server: `offline_at` marks the activity «ثبت بدون اینترنت», rejects money (`offline_money`), and maps a
      «new bike» to the customer's existing bike by plate or brand+model (`_match_offline_bike`).
    - Job edit in the app (`POST jobs/<id>/edit/`, partial; logic shared with the web in `job_actions.edit_job`).
      Discount/warranty only for the owner in the app.
    - Jobs list: swipe a card → next status (ready/delivered ask first).
    - Invoice image with QR of the public link: WhatsApp straight to the customer, share, or print (`PrintHelper`).
    - `events/?since=` checked every 15 min → notification when a customer approves an estimate (no Google services).
    - Phones: `devices/` in the app and «گوشی‌های واردشده به اپ» on web settings ← users; owner can sign a phone out.
    - Crash reports: saved on the phone, sent next start to `pistonlabs.ir/api/v1/crash/` (rate-limited, no login),
      shown grouped in panel ← اپ (stored in `app/crashes.jsonl`, last 300).

40. **Signup: contract + SMS code (Dec 2026).**
    - `pistonlabs.ir/agreement/` «قرارداد استفاده از پیستون» (`crm/agreement.py` VERSION/DATE; change VERSION when
      the text changes). The signup tick now says the user read and accepts it (link opens the page).
      `ShopAccount.terms_version`, `terms_accepted_at`, `phone_verified_at` (migration 0026); shown on the panel shop page.
    - Phone verification (panel ← سایت «تأیید موبایل با کد پیامکی», default on): a valid form is kept server-side for
      15 min (`signup.save_pending`, password only as a hash), a 5-digit code goes to the phone with the «کد تأیید»
      (otp) pattern straight from the platform (`sms.send_signup_code`; `sms.send` is console-only on the platform),
      and the shop is created only after the right code (5 tries, resend after 60 s, 3 codes/phone/hour, 10/IP/hour).
      «اصلاح فرم» goes back with the data (no password). Without the otp pattern in panel ← پیامک nobody can sign up;
      the panel site page warns about it. In DEBUG without a panel the code is only logged.

41. **Formal SMS, fixed texts, official invoice (Dec 2026).**
    - `Customer.title` آقا/خانم (chips at intake, default «آقا»; customer edit; app sends `title`). `Customer.formal_name`
      = «آقای علی جعفری» / «خانم …» / full name / «مشتری گرامی» is the name value in every SMS. The pattern texts
      themselves did not change, so no Farapayamak re-approval was needed.
    - Shops can no longer edit SMS texts (they are approved patterns): `settings/sms/` shows read-only samples
      and only the on/off switches and day counts. All messages come from `sms.render_pattern`.
    - Print at intake/job: «رسید» (the nice receipt) or «فاکتور رسمی» (`jobs/<id>/invoice/`, A4 «صورتحساب فروش کالا و
      خدمات»: buyer and seller codes, optional VAT on the invoice only, amount in words `utils.num_to_words`).
      Buyer details are saved on the customer, seller details on `ShopSettings` (owner only). Migration 0027.
42. **Roles and per-role access (Dec 2026).**
    - Three roles: مدیر (`is_staff`, everything), پذیرش, تعمیرکار/شاگرد (`StaffProfile.role` + linked `Technician`).
      A non-owner without a profile counts as پذیرش (same access the old «شاگرد» had), so nothing changed on deploy.
    - The owner ticks what each role sees in settings ← کاربران (`ShopSettings.role_access`, sections in
      `permissions.SECTIONS`: intake, all_jobs, prices, customers, stats, parts, sales, appointments, reminders).
      Defaults: پذیرش all on; تعمیرکار only parts. Money pages, purchase prices and settings stay owner-only.
    - Checks: `section_required(...)`, `job_access` (only own jobs without all_jobs), `can()`, `visible_jobs()`;
      templates use `acl.<key>`. Without «prices»: no amounts, payments, receipt/invoice, price inputs (tariff/stock
      price is used), discount/estimate. Without «customers»: no customer pages or phone numbers.
    - «سهم من» (`/my-share/`): a technician-user's delivered jobs this month, commission, payouts and balance only.
    - A new تعمیرکار user without a chosen technician gets one with the same name (`permissions.set_role`).
    - API: `me.user.role/perms/technician`; same limits (`api(need=...)`, `_mine`, money fields null). App 1.2.0 hides
      tabs/sections by `perms` and `job.can.prices`; old 1.1 apps still parse (nulls coerce to 0).

43. **UI, smoothness and accessibility pass (Dec 2026).** Every page was crawled in 3 roles, phone/desktop/dark, with axe.
    - Role leaks closed: desktop header buttons follow `acl`; a technician no longer sees «گردش قطعه» (it listed every
      job/sale number) or the part form (it has the sell price; `part_edit` needs parts **and** prices).
    - Pending reminders are re-rendered on every `prepare_reminders` (`services.refresh_pending_messages`), so old
      «سلام علی» texts become formal and customer/shop edits show up. Sent reminders never change.
    - Customers saved before titles existed have none: `customers/titles/` sets آقا/خانم in bulk (hint on the customer
      list and SMS settings). It only fills empty titles. Never guess the title from a name.
    - Phones: `table.stack` turns tables into cards (`td.full`, `td.act`, `td.hide-s`, `data-l` = label, `--sc` columns);
      `.form-grid.two.tight` keeps short fields side by side; `.row.wrap-s` drops buttons under the name; `.board-jump`
      jumps to a status; 40px touch targets; safe-area padding for iPhones.
    - Colors: text on tinted backgrounds uses `--ct` / `--*-t`; orange surfaces use `--grad` (readable white text).
    - `crm/ui.js`: progress bar, no double submit (`form.dataset.sent`, `.is-busy`), `aria-current`. Pages work without it.
      `@view-transition` fades between pages; speculation rules prefetch menu links. A GET page with a side effect must
      carry `data-no-prefetch` (the activity log marks rows as seen).
    - Radio/file inputs inside pill labels are visually hidden, not `display:none`, so the keyboard reaches them.
    - Printing hides `.demo-banner`, `.sub-banner` and messages (they were printed on customer invoices).
    - App 1.2.1: prefilled SMS/WhatsApp texts use `CustomerBrief.formal` («آقای علی جعفری»). GET `recos/<id>/` redirects to
      the follow-up list because the app's «جزئیات» button opens it.
    - `deploy/run_tests.py` (used by `verify.sh`) runs the same tests in up to 4 processes, each with its own file cache,
      and fails unless the number run equals the number discovered.
44. **Three packs that save typing (Dec 2026, migration 0029, app 1.3.0).** The user asked for all three.
    - **Online booking** (`crm/booking.py`, `views_tools.book*`, `/book/`): public page per shop, off by default
      (`ShopSettings.booking_*`, settings ← «نوبت آنلاین», link + QR + A5 poster). A request is an `Appointment` with status
      `pending` and a random `token` (the customer's own page `/book/r/<token>/`). The shop approves with one tap
      (`booking.decide`, atomic, one SMS). SMS goes only after approval, with the approved `appointment` pattern and the
      formal name; when the panel can't send, the owner sends it from the phone. Limits: per IP, per phone, total, honeypot.
      The page shows only free/full, never other people's data. Expired shops: `/book/` and `/b/` stay open but say "closed".
    - **Scanning**: `crm/scan.py` resolves a bike label (`/b/<tag>/`), a receipt QR (`/j/<token>/` or the short link) or a part
      barcode, inside the current shop only and with the user's access. Web scanner = `static/crm/scan.js`
      (BarcodeDetector, else `vendor/zxing-0.21.3.min.js`, loaded only when needed). `/parts/count/` = stock count.
    - **Bike label** (`Motorcycle.tag`, random, made at the first print): staff → bike page; strangers → only shop name and
      phone, and the page is the same for a wrong code.
    - **Packages** (`ServicePackage`, settings ← «پکیج‌های آماده»): services + parts, no stored price; today's tariff/stock price
      is used each time. **«مثل دفعه قبل»** (`services.last_job`, `repeat_last_lines`) copies the last delivered job of the bike.
      Both work on the job card, intake, quick service and API. Inactive items are skipped with a message.
    - **Plate lookup** (`services.bikes_by_plate`): digits only, any part of the plate; without the `customers` access only the
      full plate answers.
    - **Left-behind bikes**: `ready` for 3+ days → card on dashboard/board; one-tap `ready` SMS, at most every 2 days
      (`Visit.pickup_sms_at`, claimed atomically).
    - **Bulk prices** (`crm/pricing.py`, `/prices/`, owner): preview is signed; apply refuses if a price changed meanwhile;
      `PriceChange` keeps old/new so it can be undone (only prices not edited since).
    - **Voice notes** (`JobVoice`, `static/crm/voice.js`): webm/ogg/m4a by magic bytes, 4 MB, served by Django with Range
      (iPhone needs it) and `job_visible`; never on the customer page.
    - **Evening summary** (`services.evening_summary`, `/evening/`, API `evening/`): owner only; the app notifies at 21:00.
      It is not an SMS.
    - Intake without the `prices` access no longer shows or records any amount (`job_actions.intake_data`).
    - App 1.3.0: native scanner (CameraX + zxing core), voice recorder, plate search, packages, booking approval on the home
      screen, evening notification. The WebView grants camera/mic only to the shop's own https address.

45. **Home page and panel redesign (Dec 2026).** The user agreed to both after an opinion with proposals.
    - Home page (`site/index.html`, `site/home.css`): on a phone 14.5 screens became about 10.5. Videos and ratings swipe sideways
      (`.swipe`), steps and videos share one section (`#how`, `#learn` inside it), features are 12 small cards (8 + a button on
      phones), new sections `#app` and `#price` (active plans from the platform DB; hidden when there is no plan).
    - The SMS samples are built from `sms.PATTERNS` (`views_site._sms_samples`), so the site can never show an informal or outdated text.
    - The phone "start" bar appears as soon as the hero buttons leave the screen and stays; the support button waits for it.
    - Pictures: `tour-*.webp`, `hero-*.webp` are real pages of a freshly seeded demo shop at 360 px, `app-*.webp` come from the
      Android screenshot tests. Retake them when the UI changes. `seed_demo` now has titles, today's income and no negative stock.
    - Panel (`views_panel.NAV`): five groups (top menu on desktop, bottom bar on phones) with tabs per group. Every panel page must go
      through `_render` and set `nav`. Home = income of the Jalali month (approved `RenewalRequest`), «کارهای امروز» (`_todo`),
      a compact shop list with filters/sorting in the browser, and a log without logins. Disable/delete are folded at the end of the shop page.
    - `services.sms_signature` drops the hyphen in a phone number: «021-12345678» was displayed reversed inside Persian SMS text.
46. **Google Search Console file (Dec 2026).** `pistonlabs.ir/googleb578323c416a17cf.html` is served by `seo.google_file`
    (`seo.GOOGLE_FILES`). Do not remove it: Google re-reads it and the site would lose its verification.
47. **Change a shop's address and a user's username from the panel (Dec 2026).** Reason: the brother signed up a second shop
    (`testi`) and paid for it there; the user wants it at `kavirmotor`. The main shop (`kavir-javadieh`) needs no subscription and
    its data is separate; nothing was merged.
    - `crm/address.py`: closes the shop for about a second, waits until no SQLite connection is open (leaving WAL needs exclusive
      access), renames the database and media folders, updates `ShopAccount` and `ShortLink`, and rolls everything back on error.
      Rehearsed with gunicorn (2 workers) while three clients kept saving jobs: no confirmed save was lost.
    - Old addresses are in `site.json` (`sitecfg.moved`), so they are in the nightly backup. `tenancy.resolve` maps them; browsers
      are redirected (302), the app and forms are answered in place. An old address stays reserved. Backups made before a change
      keep the old folder name.
    - Username: `views_panel.shop_username`, one rule for all forms in `auth.clean_new_username`. SMS-code login only works while the
      username is a mobile number, and a code sent to the old number is refused after the change.
48. **Osta, the site helper (Dec 2026).** Written by Codex (branch `codex/osta-hybrid`), reviewed and reworked here at the user's request.
    A fixed-answer helper on the public site only (not in shops or the panel); it replaces the support button. No AI service, no
    cost, nothing stored or sent; every answer is computed in the visitor's browser. Details: `docs/osta.md`.
    - Reworked: understanding (word-start rules plus examples; the original matched «دمو» inside «کردم ولی»), a "did you mean" step
      instead of guessing, 13 more topics, formal tone, live prices on every page, one-tap human contacts, hidden over the phone hero.
    - Measured on 50 new questions at first sight: original 22 right, reworked 38 right plus 4 with the right suggestion. All
      questions are now permanent tests in `deploy/test_osta.cjs`, run by `verify.sh` when node is present.
    - The optional local model (`OSTA_LOCAL_MODEL`) stays off: it would need a model on the same small server. `OSTA_ENABLED=0`
      in `.env` brings the old support button back.

49. **Android app 1.4.0 (Dec 2026).** Asked for by the user.
    - Update inside the app (`util/Updater.kt`, `UpdateDialog`): at every login, every start and after 3 h in the background the app
      compares its versionCode with `pistonlabs.ir/api/v1/app/`. A newer one opens a dialog → download → check size, sha256, package
      and version → Android's installer. «بعداً» closes it until the next login/start; `MIN_APP_VERSION` in `crm/api/views.py` above the
      phone's version removes «بعداً». Versions before 1.4 only show a card in their menu.
    - Native owner screens (`MoneyScreens.kt`): cashbook + cash closing + money moves, expenses (with receipt photo), debtors (receive
      money per unpaid job). Shared rules in `crm/money_actions.py` (web and API). `submission_id` on Expense, CashMove, CashClosing
      (migration 0030) stops double entries when the connection drops. Money is never cached on the phone.
    - «اعلان‌ها نمی‌آید؟» (`Notify.kt`, `NotifyHealth.kt`): notification permission, battery exemption, brand steps (Xiaomi, Samsung,
      Huawei, Oppo, Vivo, Tecno), test notification, last background check. A closable card on home when something blocks it.
    - NOT tried on a real phone here: the installer step, battery dialog and brand setting pages.
50. **The app on the site (Dec 2026).** `sitecfg.app_offer(request)` (context `app_offer`) is None until an APK is published and inside the
    app itself. When published: chip in the home hero, «اپ اندروید» in the site menu, FAQ line, structured data; on Android browsers
    also a card on both login pages and a closable one on the shop dashboard. `/app/?get=1` starts the download and shows the
    install steps; computers get a QR code, iPhones the add-to-home-screen note.

51. **Off-server backup (Dec 2026).** Asked for by the user: nightly to a personal server and to Telegram. Guide: `docs/BACKUP.md`.
    - `deploy/offsite.py` (stdlib only, runs as root from `/usr/local/lib/piston/`, refreshed by `install.sh`), interactive setup
      `deploy/offsite-setup.sh`, cron `/etc/cron.d/piston-offsite` 3:40, 5:40, 8:40 after the 3:00 `snapshot.py` set.
    - Everything is encrypted before it leaves (openssl AES-256-CBC, PBKDF2; key in `/etc/piston/offsite.key`, the user keeps a copy).
      Databases go in full every night, media files once each (state per target in `/etc/piston/offsite-state.json`).
    - The personal server gets a separate `piston-backup` user whose key can only do SFTP and forward to `api.telegram.org:443`. When
      the Piston server cannot reach Telegram (filtered), messages go through that tunnel with end-to-end TLS.
    - The panel only reads `data/platform/offsite.json` (no secrets): `/panel/backup/` and an alert after a missed night. Secrets are
      typed on the server only, never in the panel or chat.
    - Rehearsed here with a real sshd and a local Telegram stand-in, including outage, resume and restore from both copies. NOT tried
      with the user's own server or the real Telegram.

52. **Server status page and capacity (Dec 2026).** Asked for by the user: watch the capacity before it becomes a problem.
    - `crm/monitor.py`, page `/panel/monitor/` (panel ← «پیگیری» ← «وضعیت سرور»), alerts in the panel's «کارهای امروز». `RequestMeter`
      middleware counts requests, time and errors in memory and writes them every 30 s; `manage.py monitor_sample` (cron 3:20) stores disk and
      per-shop sizes. Data: `metrics.sqlite3` next to the platform DB, safe to delete. Only view names and exception types are stored,
      never customer data or error texts. "Room for N more shops" is an estimate and appears after 7 days of samples.
    - **Threads.** gunicorn is now `--workers 2 --threads 8` (`WEB_THREADS` in the unit must match). Before, two slow SMS or bank calls froze
      every shop (7.6 s for an unrelated page in a load test with 100 shops on 2 cores; 0.05 s now; peak throughput about 10 % lower).
      Because threads share memory, no cache of model data may live at module level; Django's own ContentType cache is made per-thread in
      `tenancy.isolate_threads()` (test: `MonitorTests.test_threads_do_not_share_shop_data`).
    - **Weekly photo copies** are hard links now (`deploy/snapshot.py`, 4 kept). They used to be 8 full archives, so photos took about 9 times
      their size.
    - `offsite.py watch` (every 10 min, needs the Telegram part of item 51): message when the app stops answering, disk ≥ 90 % or RAM < 5 %
      free, and when it recovers. It cannot report a dead server; an outside check (e.g. from the user's personal server) is not built.
    - Load numbers were measured in the cloud container, not on the production server.

53. **Attack-style review (25 Dec 2026).** Asked for by the user ("check everything again"). Robots opened every address with 4 roles
    (owner, reception, technician, stranger), posted broken input to every form and endpoint, and tried cross-shop sessions and tokens.
    Found and fixed (tests: `HardeningTests`):
    - `/customers/<id>/edit/` only checked login, so a technician could read and change any customer's name and phone. Now needs the
      «مشتری‌ها» section.
    - A 200-byte crafted (or oddly formatted) xlsx could take all server memory. `crm/xlsx.py` now streams, stops at 256 columns, skips
      empty cells and leaves absurd numbers as text; file amounts go through `utils.parse_decimal`.
    - Login, SMS-code and booking counters were read-then-write, so parallel requests were not counted. All counters now use
      `crm/limits.py` (`bump`, `once`). An attempt is counted before the password is checked.
    - A technician could guess the owner's password without a lock by logging in as themselves in between. There is now a second counter
      per username per device (`auth.login_attempt`).
    - Django's file cache deletes a random third of its keys above 300 entries, including live SMS codes. `limits.FileCache` removes
      expired keys first; limit 20,000.
    - Uploads stop when less than 1 GB of disk is free, and the public demo keeps at most 40 MB of files (`photos.has_room`).
    - Three addresses crashed on absurd dates or 5,000-digit numbers.
    Clean: panel closed to strangers, no POST without CSRF, no cross-shop session or token, no known holes in the dependencies (pip-audit).
    Not covered: the production server itself (firewall, SSH, OS updates) and a review by an outside person.

## Open next steps
- Before every push: `bash deploy/verify.sh` (must end with «آماده push ✔»).
- Android: the user tries 1.4.0 on a real phone and publishes it in panel ← «اپ»; later Cafe Bazaar / Myket listings (the user's accounts).
- Confirm the install on 185.226.116.59 worked; if pip cannot reach PyPI from Iran, rerun with `PIP_INDEX_URL`.
- **HTTPS on pistonlabs.ir (Dec 2026).** DNS `@`, `www`, `*` point to 185.226.116.59 (ArvanCloud DNS, CDN proxy OFF).
  certbot (HTTP-01) failed for every host with `Timeout during connect`: Let's Encrypt, abroad, cannot open port 80
  on the server (server firewall, hosting firewall, or inbound international traffic blocked).
  Built `deploy/https-arvan.sh`: DNS-01 through the ArvanCloud DNS API with acme.sh (pinned v3.1.8, cloned to
  `/opt/acme.sh`, state in `/etc/piston/acme`, root only). One ECC cert for `pistonlabs.ir` + `*.pistonlabs.ir`,
  copied to `/etc/piston/ssl/{fullchain,key}.pem`, renewed by `/etc/cron.d/piston-acme`. The user pastes the Arvan
  API key at a hidden prompt; it is checked against `GET /cdn/4.0/domains/<domain>` first and never leaves the server.
  `install.sh` now uses that cert when it is valid and covers every host (writes its own 443 server + 80→443
  redirect, skips certbot); otherwise it falls back to certbot as before. New shops need no new certificate.
  Rehearsed here: install.sh with a test wildcard cert (HTTPS 200 on every host, redirects, `.env`, add-shop).
  NOT rehearsed here: the acme.sh/Arvan issuance itself (the sandbox can't reach Arvan or Let's Encrypt, and
  local stand-ins were not allowed). If it fails, read `/srv/motor-crm/data/acme.log`.
  Status: waiting for the user to create the Arvan API key and run the script.
- Merge `claude/v3-accounting-inventory-redesign` into `main` once the brother has tested it.
- Off-server backup: the user still has to run `offsite-setup.sh` once on the server (item 51).
- Show v3 to the brother. Ask what is still missing compared with Finty before he would switch.
- Set real labor prices (0 by default), service intervals, opening cash/bank balances and min stock levels with him.
- Candidates for the next phase:
  - fleet/courier company customers with monthly billing (an Iran-specific opportunity)
  - on-credit counter sales (today they must go through a job card)
  - cheques (چک) and multiple bank accounts, if the brother needs them
  - multi-shop / multi-tenant SaaS when a second shop signs up
- Deliberately out of scope: official double-entry accounting and tax reports, OEM labor guides, foreign integrations.
