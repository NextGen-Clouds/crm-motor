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
- Addresses: `app.pistonlabs.ir` = the app (single shop: Javid), `pistonlabs.ir` = landing page (`crm/views_site.py`).
- Cloud sessions cannot reach the server (SSH/IP blocked). Never claim the server was checked;
  the installed version is shown at the bottom of the app menu.
