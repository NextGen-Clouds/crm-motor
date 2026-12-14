"""
گزارش کارها: هر کار مهم (پول، تخفیف، حذف، انبار، تنظیمات، ورود) با نام کاربر ثبت می‌شود.

از داخل view ها صدا زده می‌شود تا متن هر ردیف برای صاحب مغازه خوانا باشد
(«حذف دریافت ۲۷۰٬۰۰۰ تومان از کار #۱۲»)، نه یک لاگ فنی.

کار «حساس» (important) کاری است که شاگرد انجام داده و به پول یا اعتماد مربوط است:
حذف پرداخت، تخفیف، قیمت کمتر از تعرفه، اصلاح موجودی، رایگان کردن کار و … .
همان کار اگر از خود مدیر باشد حساس حساب نمی‌شود.
"""
import logging

from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.dispatch import receiver

from .auth import client_ip
from .models import ActivityLog
from .templatetags.crm_tags import money

log = logging.getLogger("crm.activity")

JOB, MONEY, STOCK, SETTINGS, LOGIN = (
    ActivityLog.AREA_JOB, ActivityLog.AREA_MONEY, ActivityLog.AREA_STOCK,
    ActivityLog.AREA_SETTINGS, ActivityLog.AREA_LOGIN,
)


def toman(amount):
    return f"{money(amount)} تومان"


def record(request, area, text, *, amount=None, url="", visit=None, sensitive=False, user=None):
    """
    یک ردیف در گزارش کارها. هیچ‌وقت کار اصلی را خراب نمی‌کند: اگر ثبت گزارش خطا بدهد،
    فقط در لاگ سرور نوشته می‌شود.
    """
    if user is None and request is not None:
        user = getattr(request, "user", None)
    if user is not None and not user.is_authenticated:
        user = None
    try:
        with transaction.atomic():
            ActivityLog.objects.create(
                user=user,
                username=user.get_username() if user else "",
                area=area,
                text=text[:300],
                amount=amount,
                url=(url or "")[:200],
                visit=visit,
                important=bool(sensitive and not (user and user.is_staff)),
                ip=(client_ip(request) if request is not None else "")[:45],
            )
    except Exception:  # noqa: BLE001 - گزارش نباید کار اصلی را متوقف کند
        log.exception("ثبت گزارش کار نشد: %s", text)


def unseen_count():
    return ActivityLog.objects.filter(important=True, seen=False).count()


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    from . import tenancy

    record(request, LOGIN, "ورود به پنل پیستون" if tenancy.current() == tenancy.PLATFORM else "ورود به برنامه", user=user)
