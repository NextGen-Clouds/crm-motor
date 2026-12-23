"""هدیه‌های اشتراک: «جایزه شروع» و «معرفی به دوست». مقدارها از پنل ← سایت (sitecfg.rewards()).

- جایزه شروع: وقتی تعمیرگاه به start_jobs کار (پذیرش یا سرویس) رسید، start_days روز به اشتراکش اضافه
  می‌شود؛ فقط یک بار (ShopAccount.start_bonus_at).
- معرفی به دوست: لینک pistonlabs.ir/register/?ref=<آدرس تعمیرگاه>. دوست معرفی‌شده friend_days روز رایگان بیشتر
  می‌گیرد؛ معرف وقتی دوستش اولین بار اشتراک «پولی» خرید، referrer_days روز هدیه می‌گیرد (یک بار برای هر دوست).
  ثبت‌نام بدون خرید هدیه‌ای برای معرف ندارد، تا ثبت‌نام تکراری و ساختگی سودی نداشته باشد.

تعمیرگاه اصلی، دمو و حساب بدون تاریخ پایان (بی‌محدودیت) هدیه روزانه نمی‌گیرند.
"""
import datetime
import logging

from django.db import transaction
from django.utils import timezone

from . import sitecfg, subscription, tenancy

log = logging.getLogger("crm.rewards")


def add_days(account_id, days):
    """days روز به اشتراک اضافه می‌کند (از امروز یا از آخرین روز، هر کدام دیرتر). خروجی: تاریخ تازه یا None."""
    from .models import ShopAccount

    if days <= 0:
        return None
    today = timezone.localdate()
    with tenancy.using(tenancy.PLATFORM):
        for _attempt in range(5):  # تمدید هم‌زمان (درگاه/پنل) روی تاریخ کهنه ننشیند
            row = ShopAccount.objects.filter(pk=account_id).values_list("slug", "paid_until").first()
            if row is None or row[1] is None:
                return None
            slug, previous = row
            new = max(today, previous) + datetime.timedelta(days=days)
            if ShopAccount.objects.filter(pk=account_id, paid_until=previous).update(paid_until=new):
                break
        else:
            raise RuntimeError("subscription changed concurrently")
    if tenancy.exists(slug):
        # بعد از ثبت نهایی در دیتابیس پلتفرم (اگر داخل تراکنش است)
        transaction.on_commit(lambda: subscription.write_state(slug, new))
    return new


# ---------- جایزه شروع ----------

def _account(slug):
    from .models import ShopAccount

    if not slug or slug in (tenancy.DEMO, tenancy.PLATFORM) or not tenancy.platform_ready():
        return None
    with tenancy.using(tenancy.PLATFORM):
        return ShopAccount.objects.filter(slug=slug).first()


def start_progress(slug):
    """برای داشبورد: {"jobs", "days", "count"} تا وقتی هدیه شروع گرفته نشده؛ وگرنه None."""
    from .models import Visit

    cfg = sitecfg.rewards()
    if not (cfg["start_jobs"] and cfg["start_days"]):
        return None
    acc = _account(slug)
    if acc is None or acc.start_bonus_at or acc.paid_until is None:
        return None
    count = Visit.objects.count()
    return {"jobs": cfg["start_jobs"], "days": cfg["start_days"], "count": min(count, cfg["start_jobs"]),
            "left": max(0, cfg["start_jobs"] - count)}


def check_start(slug):
    """بعد از ثبت هر کار: اگر به تعداد رسید، هدیه را (یک بار) می‌دهد. خروجی: تعداد روز هدیه یا 0."""
    from .models import ShopAccount, Visit

    cfg = sitecfg.rewards()
    if not (cfg["start_jobs"] and cfg["start_days"]):
        return 0
    acc = _account(slug)
    if acc is None or acc.start_bonus_at or acc.paid_until is None:
        return 0
    if Visit.objects.count() < cfg["start_jobs"]:
        return 0
    with tenancy.using(tenancy.PLATFORM), transaction.atomic():
        if not ShopAccount.objects.filter(pk=acc.pk, start_bonus_at__isnull=True).update(start_bonus_at=timezone.now()):
            return 0  # درخواست هم‌زمان دیگری داد
        add_days(acc.pk, cfg["start_days"])
    return cfg["start_days"]


def after_job(request):
    """برای view ها بعد از ثبت کار تازه؛ خرابی این‌جا ثبت کار را خراب نمی‌کند."""
    from django.contrib import messages

    try:
        days = check_start(tenancy.current())
    except Exception:  # noqa: BLE001
        log.exception("start bonus failed")
        return
    if days:
        jobs = sitecfg.rewards()["start_jobs"]
        messages.success(request, f"🎁 {days} روز هدیه به اشتراک پیستون شما اضافه شد؛ برای ثبت {jobs} کار اول. ممنون!")


# ---------- معرفی به دوست ----------

REF_COOKIE = "piston_ref"
REF_COOKIE_DAYS = 30


def referrer_for(code, phone=""):
    """حساب معرف از روی کد (آدرس تعمیرگاه)، یا None. خود آدرس دمو و شماره خود ثبت‌نام‌کننده قبول نیست."""
    from .models import ShopAccount

    code = (code or "").strip().lower()
    if not code or code == tenancy.DEMO or not tenancy.valid_slug(code):
        return None
    acc = ShopAccount.objects.filter(slug=tenancy.resolve(code) or code).first()
    if acc is None or (phone and acc.phone == phone):
        return None
    return acc


def reward_referrer(account):
    """در apply_renewal بعد از اولین خرید اشتراک پولی این حساب: هدیه معرف (یک بار). خروجی: روز هدیه یا 0."""
    from .models import ShopAccount

    days = sitecfg.rewards()["referrer_days"]
    if not days or not account.referred_by_id or account.referral_rewarded_at:
        return 0
    if not ShopAccount.objects.filter(pk=account.pk, referral_rewarded_at__isnull=True).update(
            referral_rewarded_at=timezone.now()):
        return 0
    add_days(account.referred_by_id, days)
    return days


def referral_stats(slug):
    """برای صفحه «معرفی به دوست» صاحب تعمیرگاه."""
    from .models import ShopAccount

    acc = _account(slug)
    if acc is None:
        return None
    with tenancy.using(tenancy.PLATFORM):
        friends = list(ShopAccount.objects.filter(referred_by=acc).order_by("-created_at")
                       .values("shop_name", "created_at", "referral_rewarded_at"))
    return {"account": acc, "friends": friends, "joined": len(friends),
            "paid": sum(1 for f in friends if f["referral_rewarded_at"])}
