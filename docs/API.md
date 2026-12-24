# API نسخه ۱ (اپ اندروید)

همه روی آدرس خود تعمیرگاه: `https://<slug>.pistonlabs.ir/api/v1/` — کد: `crm/api/` (و کارهای مشترک با وب در `crm/job_actions.py`).

- ورود: `Authorization: Token pst_…`. کوکی نشست وب قبول نمی‌شود (پس CSRF ندارد). توکن فقط hash در `ApiToken` همان
  دیتابیس تعمیرگاه است؛ عوض شدن رمز کاربر همه توکن‌هایش را باطل می‌کند.
- خطا: `{"error": "<کد>", "message": "<متن فارسی برای نمایش>", ...}` با کد HTTP مناسب
  (401 ورود دوباره، 402 اشتراک تمام شده، 403 دسترسی/کارت بسته، 409 لغو نیازمند تصمیم، 429 قفل/محدودیت).
- تاریخ‌ها: `{"iso": "...", "fa": "۱۴۰۵/۰۹/۳۰"}`. مبلغ‌ها عدد صحیح تومان. فرم‌ها همان فرم‌های وب‌اند (ارقام فارسی قبول).

| روش | مسیر | کار |
|---|---|---|
| POST | `pistonlabs.ir/api/v1/find-shop/` | `{"q": آدرس یا موبایل}` → `{"shops": [{slug, host, name}]}` (۲۰ بار در ساعت) |
| GET | `pistonlabs.ir/api/v1/app/` | آخرین نسخه اپ: `version_code`, `version_name`, `url`, `notes`, `size`, `sha256`, `min_app`. اپ از ۱.۴ با هر ورود و هر بار باز شدن می‌پرسد |
| POST | `pistonlabs.ir/api/v1/crash/` | گزارش خرابی اپ `{version, android, device, shop, at, trace}` (بدون ورود، ۳۰ بار در ساعت) → پنل ← اپ |
| POST | `auth/login/` | `{username, password, device}` → `{token, user, shop, subscription, sms}` |
| POST | `auth/code/` | ورود با کد پیامکی: `{action: send|verify, phone, code}` |
| POST | `auth/demo/` | فقط demo.pistonlabs.ir: توکن کاربر نمونه بدون رمز |
| POST | `auth/logout/` | حذف همین توکن |
| POST | `auth/web/` | `{next}` → لینک یک‌بارمصرف (۶۰ ثانیه) برای باز کردن وب در WebView با نشست |
| GET | `me/`, `dashboard/`, `catalog/` | کاربر و تعمیرگاه؛ داشبورد (پول فقط برای مدیر)؛ داده فرم‌ها |
| GET/POST | `jobs/` | فهرست (`bucket=open|progress|ready|delivered|all`, `q`, `page`) / پذیرش تازه (فیلدهای JobIntakeForm) |
| POST | `quick/` | سرویس سریع (QuickVisitForm) |
| GET | `jobs/<id>/` | کارت کار کامل با `can` (edit, pay, status[], money, prices) |
| POST | `jobs/<id>/edit/` | ویرایش کارت (فیلدهای JobEditForm؛ فیلد نفرستاده = بدون تغییر) |
| POST | `jobs/<id>/status/` | `{status}`؛ لغو با قطعه/پرداخت: 409 و بعد `{status, parts: {line_id: used|return}, paid}` |
| POST/DELETE | `jobs/<id>/lines/`, `jobs/<id>/lines/<lid>/` | ردیف اجرت/قطعه (JobLineForm) |
| POST/DELETE | `jobs/<id>/payments/`, `…/<pid>/` | پرداخت (PaymentForm) |
| POST | `jobs/<id>/photos/` | multipart: `photos`, `stage=before|after` |
| GET | `photos/<id>/` | فایل عکس (با توکن) |
| POST | `jobs/<id>/sms/` | `{kind: ready|estimate}` از سرور؛ وگرنه متن برای ارسال از گوشی |
| GET | `customers/`, `customers/<id>/`, `lookup/?phone=`, `parts/?q=`, `search/?q=` | |
| GET/POST | `due/`, `due/<id>/sent/`, `due/send-all/` | یادآوری‌های سرویس |
| GET | `events/?since=<ISO>` | خبرهای تازه برای اعلان: `approvals` (مشتری برآورد را با لینک تأیید کرد)، `requests` (درخواست نوبت آنلاین) و `now` برای دفعه بعد |
| POST | `jobs/<id>/package/`, `jobs/<id>/repeat/` | `{package}` همه ردیف‌های یک پکیج / ردیف‌های آخرین کار همین موتور؛ هر دو با قیمت امروز → `{job, added, warning}` |
| POST | `jobs/<id>/voices/` | multipart: `audio` (m4a، webm یا ogg تا ۴ مگابایت) و `seconds` |
| GET/DELETE | `voices/<id>/` | فایل صدا (با توکن و Range) / حذف |
| POST | `jobs/<id>/pickup-sms/` | موتور جامانده: پیامک «آماده تحویل» دوباره (هر ۲ روز یک بار)؛ `{sent, error, text, phone}` |
| POST | `appointments/<id>/status/` | `{status: booked|cancelled}` برای درخواست نوبت آنلاین → `{sms: sent|failed|phone, text, phone}`؛ بار دوم 409 |
| GET | `scan/?c=<متن QR یا بارکد>` | `{type: bike|job|part|none, id, url, …}`؛ برای موتور: `bike`, `customer`, `last`, `open_job` |
| GET | `lookup/?plate=` | `{plates: [{bike, customer}]}`؛ بدون دسترسی «مشتری‌ها» فقط پلاک کامل |
| GET | `evening/` | خلاصه امروز برای اعلان ۹ شب (فقط مدیر): `text`, `quiet`, `web_url` و عددها |
| GET/POST | `money/` | فقط مدیر. GET: `?m=0\|-1…` ماه، `?acc=cash\|bank` ← `balances`, `today`, `rows`… / POST جابه‌جایی: `kind, amount, date, account, note` |
| DELETE | `money/moves/<id>/` | فقط مدیر. حذف یک جابه‌جایی |
| GET/POST | `money/close/` | فقط مدیر. پول نقدی که باید در کشو باشد / بستن صندوق: `counted, note` ← `difference` |
| GET/POST | `expenses/` | فقط مدیر. هزینه‌های ماه و دسته‌ها / ثبت (JSON یا فرم چندبخشی با `photo`) |
| DELETE/GET | `expenses/<id>/`, `expenses/<id>/photo/` | فقط مدیر. حذف هزینه / عکس رسید (با توکن) |
| GET | `debtors/` | فقط مدیر. بدهکاران با متن پیامک و کارهای تسویه‌نشده (`jobs`)؛ پرداخت با همان `jobs/<id>/payments/` |
| GET/DELETE | `devices/`, `devices/<id>/` | گوشی‌های واردشده (مدیر همه، شاگرد خودش) / خروج یک گوشی |

**ثبت تکراری پول:** همه `POST`های پول (`payments`, `money`, `money/close`, `expenses`) `submission_id` (UUID فرم) می‌گیرند؛ فرستادن
دوباره همان شناسه، ردیف قبلی را برمی‌گرداند و پول دو بار ثبت نمی‌شود.

**ثبت بدون اینترنت:** پذیرشی که اپ بدون اینترنت ساخته، با `offline_at` (ISO) و همان `submission_id` فرستاده می‌شود؛
در «چه کسی چه کرد» با «ثبت بدون اینترنت» علامت می‌خورد. بیعانه و سرویس سریع بدون اینترنت قبول نمی‌شود (400 `offline_money`).

**نقش‌ها و دسترسی (از اپ ۱.۲):** `me.user` شامل `role` (owner|reception|worker)، `role_label`، `technician`
(`{id, name}` یا null) و `perms` (`owner`, `intake`, `all_jobs`, `prices`, `customers`, `stats`, `parts`, `sales`,
`appointments`, `reminders`) است؛ مدیر تعمیرگاه این‌ها را در وب ← تنظیمات ← کاربران تیک می‌زند.
- بدون `all_jobs`: فهرست کارها، داشبورد و `events` فقط کارهای تعمیرکار خودش؛ کار دیگران 403 `not_yours`.
- بدون `prices`: `total`, `grand_total`, `paid`, `balance`, `estimate`, `discount`, مبلغ ردیف‌ها و قیمت خدمت/قطعه `null`،
  `payments` خالی، `public_link` خالی، `can.prices=false`؛ پرداخت و پیامک مبلغ‌دار 403 `no_access`؛ قیمت ردیف همان تعرفه.
- بدون `customers`: `customers/` 403 و موبایل مشتری در کارها خالی (مگر `intake`). بدون `stats`: `dashboard.stats=null`.
- `intake`: `POST jobs/`, `quick/`، `reminders`: `due/*`، `customers` یا `intake`: `lookup/`.
- پذیرش: فیلد `title` (`آقا` یا `خانم`) برای پیامک رسمی «آقای علی جعفری»؛ `customer_brief` و `lookup` هم `title` دارند.

## فیلدهای تازه نسخه ۱.۳

- `dashboard/`: `requests` (درخواست‌های نوبت آنلاین)، `left_behind` (`{job, days, sms_ok, balance}`).
- `catalog/`: `packages` (`{id, name, items, text, service_ids, price}`؛ `price` بدون «مبلغ‌ها» null).
- `jobs/<id>/`: `voices`، و `repeat` (`{no, date, text}`) وقتی کارت هنوز ردیفی ندارد.
- `lookup/?phone=`: هر موتور `last` دارد (آخرین کار تحویل‌شده).
- پذیرش و سرویس سریع: `packages` (لیست شناسه) و `repeat_last`. کاربری که «مبلغ‌ها» ندارد، `estimate`، `deposit`، `total_price` و `paid` را
  نمی‌تواند ثبت کند (سرور نادیده می‌گیرد و قیمت از تعرفه است).
