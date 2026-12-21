"""
اشتراک تعمیرگاه‌ها.

منبع اصلی، جدول ShopAccount در دیتابیس پلتفرم است. برای این‌که هر درخواستِ هر تعمیرگاه مجبور نباشد
دیتابیس پلتفرم را باز کند، «اشتراک تا کی» در یک فایل کوچک کنار دیتابیس همان تعمیرگاه هم نوشته می‌شود
(tenants/<slug>/account.json) و میان‌افزار فقط همان را می‌خواند.

- تعمیرگاه بدون این فایل (تعمیرگاه اصلی، دمو، تعمیرگاه‌های قدیمی) محدودیت اشتراک ندارد.
- چند روز مانده به پایان: هشدار. بعد از پایان GRACE_DAYS روز مهلت، بعد فقط صفحه تمدید باز است.
- اطلاعات هیچ‌وقت پاک نمی‌شود؛ لینک مشتری‌ها (/j/...) هم همیشه کار می‌کند.
"""
import datetime
import json
import os
import tempfile

from django.utils import timezone

from . import tenancy

DAYS_PER_MONTH = 30
GRACE_DAYS = 3
WARN_DAYS = 5
STATE_FILE = "account.json"
# بعد از پایان مهلت هم این آدرس‌ها باز می‌مانند
# (بکاپ هم باز است: اطلاعات مال خود تعمیرگاه است، حتی وقتی اشتراک تمام شده)
OPEN_WHEN_EXPIRED = ("/account/", "/login/", "/logout/", "/welcome/", "/j/", "/book/", "/b/",
                     "/static/", "/media/", "/settings/backup/",
                     "/api/v1/auth/", "/api/v1/me/", "/api/v1/app/")


def _path(slug):
    return tenancy.db_path(slug).parent / STATE_FILE


def write_state(slug, until):
    """اشتراک تعمیرگاه تا روز until (خود آن روز هم حساب است). until=None یعنی بدون محدودیت."""
    path = _path(slug)
    if until is None:
        path.unlink(missing_ok=True)
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".account-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"paid_until": until.isoformat()}, f)
    os.replace(tmp, path)


def read_until(slug):
    try:
        data = json.loads(_path(slug).read_text(encoding="utf-8"))
        return datetime.date.fromisoformat(data["paid_until"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def state(slug, today=None):
    """None یعنی محدودیت اشتراک ندارد؛ وگرنه {until, days_left, status, grace_until}"""
    if not slug or slug in (tenancy.PLATFORM, tenancy.DEMO):
        return None
    until = read_until(slug)
    if until is None:
        return None
    today = today or timezone.localdate()
    days_left = (until - today).days
    if days_left >= WARN_DAYS:
        status = "ok"
    elif days_left >= 0:
        status = "warn"
    elif days_left >= -GRACE_DAYS:
        status = "grace"
    else:
        status = "expired"
    return {"until": until, "days_left": days_left, "status": status,
            "grace_until": until + datetime.timedelta(days=GRACE_DAYS), "days_over": -days_left}


def is_open_path(path):
    return path == "/favicon.ico" or path.startswith(OPEN_WHEN_EXPIRED)


def plan_options(offers):
    """Compare the active offers fetched from the platform, without reading a shop database."""
    from .models import Plan

    plans = [p for p in offers if p.kind == Plan.KIND_PLAN and p.is_active]
    monthly = min((p.price for p in plans if p.months == 1), default=0)
    for plan in plans:
        plan.days = DAYS_PER_MONTH * plan.months
        plan.savings = max(0, monthly * plan.months - plan.price)
        plan.approximate = bool(plan.months and plan.price % plan.months)
    return plans


def apply_renewal(req):
    """آنچه یک درخواست تأییدشده خریده را به حساب اضافه می‌کند (داخل transaction.atomic روی دیتابیس پلتفرم).

    هم تأیید دستی پنل و هم درگاه آنلاین از همین استفاده می‌کنند. حساب تازه را برمی‌گرداند.
    """
    from django.db.models import F

    from .models import Plan, ShopAccount

    if req.kind == Plan.KIND_SMS:
        ShopAccount.objects.filter(pk=req.account_id).update(sms_credit=F("sms_credit") + req.sms_count)
    else:
        for _attempt in range(5):  # تغییر هم‌زمان (پنل/درگاه) روی تاریخ قدیمی ننشیند
            previous = ShopAccount.objects.filter(pk=req.account_id).values_list("paid_until", flat=True).first()
            if ShopAccount.objects.filter(pk=req.account_id, paid_until=previous).update(
                    paid_until=extended(previous, req.months)):
                break
        else:
            raise RuntimeError("subscription changed concurrently")
        if req.amount and req.amount > 0:
            # معرفی به دوست: اولین خرید پولی این حساب، به معرفش هدیه می‌دهد (یک بار)
            from . import rewards

            rewards.reward_referrer(ShopAccount.objects.get(pk=req.account_id))
    return ShopAccount.objects.get(pk=req.account_id)


def extended(current, months, today=None):
    """اشتراک تازه بعد از تمدید: از امروز، یا اگر هنوز وقت دارد از آخرین روزش. هر ماه ۳۰ روز."""
    today = today or timezone.localdate()
    base = max(today, current) if current else today
    return base + datetime.timedelta(days=DAYS_PER_MONTH * months)
