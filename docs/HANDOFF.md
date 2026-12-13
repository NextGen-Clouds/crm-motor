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
- Tests: `python manage.py test crm` (58 tests: `crm/tests.py` + `crm/tests_v3.py`, all passing)
- QR codes: `segno` (pure Python). Photos: plain FileField, no Pillow.
- Demo data: `python manage.py seed_demo`
- Deployment: `deploy/` and `README.md`
- Not deployed yet. The user plans to buy a VPS and an .ir domain.

## Open next steps
- The user is buying a VPS and an .ir domain; next session will likely be deployment (README has the steps;
  note the new `data/media` folder, `MEDIA_ROOT` in `.env`, and the nginx `/media/` block).
- Show v3 to the brother. Ask what is still missing compared with Finty before he would switch.
- Set real labor prices (0 by default), service intervals, opening cash/bank balances and min stock levels with him.
- Candidates for the next phase:
  - fleet/courier company customers with monthly billing (an Iran-specific opportunity)
  - on-credit counter sales (today they must go through a job card)
  - cheques (چک) and multiple bank accounts, if the brother needs them
  - camera barcode scanning in the browser (BarcodeDetector) for parts
  - multi-shop / multi-tenant SaaS when a second shop signs up
- Deliberately out of scope: official double-entry accounting and tax reports, OEM labor guides, foreign integrations.
