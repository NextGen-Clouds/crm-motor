# پنل تعمیرگاه موتور (نسخه ۱)

پنل ساده برای ثبت مشتری، سابقه سرویس موتور و **یادآوری سرویس دوره‌ای**،
همراه با اندازه‌گیری اینکه پیامک یادآوری واقعاً مشتری برمی‌گرداند یا نه.

## امکانات

- **ثبت سریع مراجعه از گوشی:** با وارد کردن موبایل، مشتری قبلی و موتورهایش خودکار پیدا می‌شوند.
  اعداد فارسی و تاریخ شمسی پشتیبانی می‌شوند.
- **سابقه کامل هر مشتری:** موتورها، مراجعه‌ها، جمع خرید و سرویس‌های بعدی.
- **محاسبه خودکار سرویس بعدی:** از روی کیلومتر، فاصله زمانی هر خدمت و «روزی چقدر می‌راند».
  میانگین رانندگی روزانه از روی مراجعه‌های قبلی خودش یاد گرفته می‌شود.
- **صفحه یادآوری‌ها:**
  - دکمه «پیامک از گوشی» برنامه پیامک گوشی را با متن آماده باز می‌کند و هزینه پنل ندارد.
  - اگر پنل پیامک (کاوه‌نگار) تنظیم شود، ارسال خودکار است.
  - سرویس‌های هم‌زمانِ یک موتور در یک پیامک جمع می‌شوند.
- **آزمایش با گروه کنترل:** هر مشتری جدید تصادفی در یکی از دو گروه قرار می‌گیرد.
  نیمی پیامک می‌گیرند و نیمی نه. صفحه «گزارش» درصد برگشت این دو گروه را مقایسه می‌کند.
  این همان عددی است که با آن می‌شود به تعمیرگاه‌های دیگر ثابت کرد ابزار پول می‌سازد.
- **کد پیامک:** اگر مشتری کد داخل پیامک را بگوید، در فرم ثبت می‌شود و برگشت قطعی‌تر ثبت می‌شود.
- **پنل مدیریت (`/manage/`):** ویرایش همه اطلاعات، فاصله سرویس هر خدمت، متن پیامک و تنظیمات.

## قبل از استفاده واقعی، با تعمیرکار چک کنید

فاصله سرویس‌ها در «پنل مدیریت ← انواع خدمات» فقط **حدس اولیه** است،
مثلاً تعویض روغن هر ۱۵۰۰ کیلومتر یا ۶۰ روز، هر کدام زودتر برسد. این‌ها باید با تجربه خود تعمیرکار تنظیم شوند.

## اجرا روی کامپیوتر خودتان (برای امتحان)

```bash
python3 -m venv .venv
source .venv/bin/activate          # ویندوز: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo         # اختیاری: داده نمونه
python manage.py runserver
```

سپس `http://127.0.0.1:8000` را باز کنید.

اجرای تست‌ها: `python manage.py test crm`

## نصب روی سرور (Ubuntu 22.04 یا 24.04)

مسیرها در این راهنما `/srv/motor-crm/app` هستند. دامنه را به‌جای `example.ir` بگذارید.
قبل از شروع، رکورد A دامنه را در پنل دامنه به IP سرور وصل کنید.

```bash
# ۱. نصب پیش‌نیازها
sudo apt update
sudo apt install -y python3-venv nginx sqlite3 git certbot python3-certbot-nginx
sudo timedatectl set-timezone Asia/Tehran

# ۲. کاربر و پوشه‌ها
sudo adduser --system --group --home /srv/motor-crm crm
sudo mkdir -p /srv/motor-crm/data /srv/motor-crm/backups
# کد را به /srv/motor-crm/app بیاورید (git clone یا کپی فایل zip)
sudo chown -R crm:www-data /srv/motor-crm

# ۳. محیط پایتون
sudo -u crm bash -c 'cd /srv/motor-crm/app && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt'
```

**اگر `pip install` روی سرور ایرانی وصل نشد:** از mirror داخلی PyPI استفاده کنید
که معمولاً هاستینگ معرفی می‌کند. مثلاً:
`pip install -r requirements.txt -i <آدرس-mirror>`

```bash
# ۴. تنظیمات
sudo -u crm cp /srv/motor-crm/app/.env.example /srv/motor-crm/app/.env
sudo -u crm nano /srv/motor-crm/app/.env     # SECRET_KEY، دامنه و ... را پر کنید
sudo chmod 600 /srv/motor-crm/app/.env

# ۵. دیتابیس، فایل‌های استاتیک و کاربر مدیر
cd /srv/motor-crm/app
sudo -u crm bash -c 'set -a; . ./.env; set +a; .venv/bin/python manage.py migrate && .venv/bin/python manage.py collectstatic --noinput && .venv/bin/python manage.py createsuperuser'

# ۶. سرویس
sudo cp deploy/motor-crm.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now motor-crm

# ۷. nginx و HTTPS
sudo cp deploy/nginx.conf /etc/nginx/sites-available/motor-crm   # دامنه را داخلش عوض کنید
sudo ln -s /etc/nginx/sites-available/motor-crm /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d example.ir -d www.example.ir

# ۸. کارهای زمان‌بندی‌شده: یادآوری روزانه و بکاپ شبانه
sudo -u crm crontab deploy/crontab
```

**به‌روزرسانی بعدی:** کد جدید را بیاورید، سپس `migrate` و `collectstatic` را اجرا کنید
و بعد `sudo systemctl restart motor-crm`.

**بکاپ:** بکاپ‌ها در `/srv/motor-crm/backups` ذخیره می‌شوند.
هر چند وقت یک بار یک نسخه را بیرون از سرور هم نگه دارید. اگر سرور از بین برود، بکاپ روی همان سرور هم از بین می‌رود.

## حساب کاربری برای تعمیرکار

در `/manage/` بخش «کاربران»، یک کاربر بسازید:
- اگر قرار است تنظیمات و فاصله سرویس‌ها را هم عوض کند، تیک «وضعیت کارمندی» را بزنید.
- اگر فقط کار روزانه می‌کند، این تیک لازم نیست.

روی گوشی، از منوی مرورگر «افزودن به صفحه اصلی» را بزنید تا مثل اپلیکیشن باز شود.

## پیامک خودکار (اختیاری)

در `.env` این‌ها را تنظیم کنید و سرویس را ری‌استارت کنید:
- `SMS_BACKEND=kavenegar`
- `KAVENEGAR_API_KEY`
- `SMS_SENDER`

بعد از آن، cron روزانه پیامک‌ها را خودکار می‌فرستد. در صفحه یادآوری‌ها هم دکمه «ارسال همه» ظاهر می‌شود.

برای سرویس پیامک دیگری مثل ملی‌پیامک یا sms.ir، یک تابع ارسال در `crm/sms.py` اضافه می‌شود.

## حریم خصوصی

- فقط برای مشتریانی پیامک بفرستید که اجازه داده‌اند. تیک «اجازه پیامک» در فرم همین است.
- اطلاعات مشتری را با کسی به اشتراک نگذارید.
- رمز مدیر را قوی انتخاب کنید.

## ساختار کد

| فایل | کار |
|---|---|
| `crm/models.py` | مشتری، موتور، نوع خدمت، مراجعه، یادآوری، تنظیمات مغازه |
| `crm/forms.py` | فرم ثبت سریع مراجعه |
| `crm/services.py` | ساخت و ارسال یادآوری، تشخیص برگشت مشتری، گزارش آزمایش |
| `crm/sms.py` | ارسال پیامک (console / کاوه‌نگار) |
| `crm/views.py` | صفحه‌ها |
| `crm/tests.py` | تست‌ها |
