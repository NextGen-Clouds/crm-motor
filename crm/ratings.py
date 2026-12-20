"""
امتیاز صاحبان تعمیرگاه به پیستون (دیتابیس پلتفرم).

- داخل برنامه: دو هفته بعد از ساخت تعمیرگاه، روی داشبورد صاحب تعمیرگاه یک کارت «پیستون را چطور می‌بینید؟».
  «بعداً» یک هفته کوکی می‌گذارد. از صفحه «اشتراک» هم همیشه قابل تغییر است.
- روی سایت فقط واقعی: میانگین وقتی دست‌کم PUBLIC_MIN_VOTES رأی باشد؛ نظر متنی فقط اگر خود او اجازه داده و
  در پنل («نظرها») انتخاب شده باشد.
"""
import datetime

from django.db.models import Avg, Count
from django.utils import timezone

from . import tenancy

ASK_AFTER_DAYS = 14
PUBLIC_MIN_VOTES = 10
SNOOZE_COOKIE = "piston_rate_later"
SNOOZE_DAYS = 7


def current(slug):
    """(حساب, امتیاز) این تعمیرگاه؛ (None, None) برای تعمیرگاه اصلی، دمو یا وقتی پلتفرم نیست."""
    from .models import ShopAccount, ShopRating

    if not slug or slug in (tenancy.DEMO, tenancy.PLATFORM) or not tenancy.platform_ready():
        return None, None
    with tenancy.using(tenancy.PLATFORM):
        acc = ShopAccount.objects.filter(slug=slug).first()
        rating = ShopRating.objects.filter(account=acc).first() if acc else None
    return acc, rating


def should_ask(request):
    """کارت امتیاز روی داشبورد صاحب تعمیرگاه؟"""
    if request.COOKIES.get(SNOOZE_COOKIE):
        return False
    acc, rating = current(getattr(request, "tenant", None))
    if acc is None or rating is not None:
        return False
    return acc.created_at <= timezone.now() - datetime.timedelta(days=ASK_AFTER_DAYS)


def save(acc, score, comment, public_ok):
    from .models import ShopRating

    with tenancy.using(tenancy.PLATFORM):
        rating, created = ShopRating.objects.get_or_create(
            account=acc, defaults={"score": score, "comment": comment, "public_ok": public_ok})
        if not created:
            rating.score, rating.comment, rating.public_ok = score, comment, public_ok
            if not public_ok or not comment:
                rating.featured = False  # اجازه پس گرفته شد: از سایت هم برداشته می‌شود
            rating.save()
    return rating


def site_summary():
    """برای صفحه اصلی سایت (دیتابیس پلتفرم فعال است). فقط عددهای واقعی."""
    from .models import ShopAccount, ShopRating

    if tenancy.current() != tenancy.PLATFORM:
        return {}
    agg = ShopRating.objects.aggregate(n=Count("id"), avg=Avg("score"))
    votes = agg["n"] or 0
    featured = list(ShopRating.objects.filter(featured=True, public_ok=True).exclude(comment="")
                    .select_related("account").order_by("-score", "-updated_at")[:6])
    shops = ShopAccount.objects.count() + 1  # + تعمیرگاه اصلی
    return {
        "votes": votes,
        "avg": round(agg["avg"], 1) if votes >= PUBLIC_MIN_VOTES and agg["avg"] else None,
        "stars": int(agg["avg"] + 0.5) if agg["avg"] else 0,
        "featured": featured,
        "shops": shops // 10 * 10 if shops >= 20 else 0,
    }
