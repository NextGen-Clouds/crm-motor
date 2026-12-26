# Piston (crm-motor)

Motorcycle repair shop CRM for Iran (Django, server-rendered, RTL Persian UI).
Start by reading `docs/HANDOFF.md` (history, decisions, current state).

- **The user writes Persian. Reply in Persian, short and simple.**
- **A push deploys to production.** The server auto-installs the deploy branch
  (`claude/v3-accounting-inventory-redesign`) every 3 minutes. Run `bash deploy/verify.sh`
  before every push (skill `piston-verify`), and review changes with skill `piston-review`.
- Tests: `python manage.py test crm` (Django TestCase, not pytest). Add tests to `crm/tests_v3.py`.
- Money is integer toman; inputs accept Persian digits; dates are Jalali in the UI.
- Money pages are owner-only (`owner_required`, `user.is_staff`).
- Addresses: `pistonlabs.ir` = landing (`crm/views_site.py`); `/register` = self-signup (`crm/signup.py`), `/pricing` = plans;
  inside each shop `/account/` = subscription and renewal (`crm/views_account.py`, `crm/subscription.py`);
  `pistonlabs.ir/login` = central "which shop?" login;
  `pistonlabs.ir/panel` = Piston admin panel (`crm/views_panel.py`, accounts in the separate platform DB);
  `kavir-javadieh.pistonlabs.ir` = main shop (original DB); `<slug>.pistonlabs.ir` = other shops, one database each
  (`crm/tenancy.py`; the panel can change an address, `crm/address.py`, and the old one keeps working); `demo.pistonlabs.ir` = demo. Unknown subdomains get a 404 page, never the main shop.
- Multi-shop rule: never use `settings.DATABASES`/`MEDIA_ROOT` paths directly or cache model data at module level;
  one shop's data must never reach another (see `TenancyTests`).
- Public pages of a shop without login: `/j/<token>/` (job), `/book/` (online booking, `crm/booking.py`), `/b/<tag>/` (bike label).
  They never show other customers' data.
- Uploaded photos and voice notes are served by Django with permission checks (`views_extra.private_image` / `public_image`),
  never by an nginx `/media` alias. Backups go through `deploy/snapshot.py`; the encrypted off-server copy is `deploy/offsite.py` (`docs/BACKUP.md`).
- Public site helper "Osta": fixed answers in `crm/static/site/osta.js` (see `docs/osta.md`). When a feature, its name or a price rule
  changes, update the matching answer.
- Android app in `android/`; publishing is by the user in panel ← «اپ». Cash, expense and closing writes go through `crm/money_actions.py`
  (web and app share it). The signing key files are git-ignored and must never be committed.
- SMS: always through `crm/sms.py` (Farapayamak account set in `/panel/sms/`, each shop pays from its own
  `ShopAccount.sms_credit`; main shop unlimited, demo never sends). Credentials stay in `site.json` on the server, never in git.
- Online payment: always through `crm/payments.py` (Zarinpal or Zibal, set in `/panel/payment/`); the amount comes
  from the database, the gateway is verified server-to-server, and a payment is applied once (`OnlinePayment`).
- Server status and capacity: `crm/monitor.py`, `/panel/monitor/`. The web server runs threads, so module-level state is shared by shops:
  keep per-request data in thread-locals or context variables.
- Abuse counters (login, SMS codes, booking) only through `crm/limits.py`; never `cache.get` + `cache.set`. A view that shows customers,
  prices or stats needs `section_required(...)`, not just `login_required`.
- Cloud sessions cannot reach the server (SSH/IP blocked). Never claim the server was checked;
  the installed version is shown at the bottom of the app menu.
