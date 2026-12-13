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

## Stack
- Django 5.2, SQLite (WAL), jdatetime, whitenoise, gunicorn
- Server-rendered templates, RTL, Vazirmatn font, mobile-first
- App: `crm/`. Logic in `crm/services.py`, forms in `crm/forms.py`
- Tests: `python manage.py test crm` (39 tests, all passing at handoff)
- Demo data: `python manage.py seed_demo`
- Deployment: `deploy/` and `README.md`
- Not deployed yet. The user plans to buy a VPS and an .ir domain.

## Open next steps
- Show v2 to the brother. Ask what is still missing compared with Finty before he would switch.
- Set real labor prices (they are 0 by default) and service intervals with him.
- Candidates for the next phase:
  - photos on job cards
  - fleet/courier company customers with monthly billing
  - automatic status SMS
  - declined-work follow-up
  - booking calendar
- Deliberately out of scope: full accounting, OEM labor guides, foreign integrations.
