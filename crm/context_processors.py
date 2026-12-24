from django.conf import settings
from django.utils.functional import SimpleLazyObject

from . import sitecfg
from .models import ShopSettings
from .permissions import Acl, can
from .version import app_version

# هر صفحه زیر کدام بخش منو است (برای پررنگ شدن منو)
NAV = {
    "dashboard": "home",
    "jobs_board": "jobs", "job_detail": "jobs", "job_new": "jobs", "visit_new": "jobs", "job_receipt": "jobs",
    "appointments": "appts", "bike_detail": "customers", "stock_count": "parts", "scan": "scan",
    "settings_packages": "settings", "settings_package": "settings", "settings_package_new": "settings",
    "settings_booking": "settings", "prices_bulk": "prices", "evening": "evening",
    "customer_list": "customers", "customer_titles": "customers", "customer_detail": "customers",
    "due_list": "due",
    "parts_list": "parts", "part_detail": "parts", "part_new": "parts", "part_edit": "parts",
    "shopping": "shopping",
    "sales": "sales", "sale_new": "sales", "sale_detail": "sales",
    "suppliers": "suppliers", "supplier_detail": "suppliers", "purchase_new": "suppliers", "purchase_detail": "suppliers",
    "money": "money", "expenses": "expenses", "technicians": "techs", "debtors": "debtors", "my_share": "share",
    "report": "report", "more": "more", "search": "search", "customer_edit": "customers",
    "settings": "settings", "settings_shop": "settings", "settings_sms": "settings", "settings_services": "settings",
    "settings_technicians": "settings", "settings_expense_categories": "settings", "settings_bikes": "settings",
    "settings_bike_brand": "settings", "settings_users": "settings", "settings_password": "settings",
    "settings_backup": "settings", "settings_import": "settings",
    "cash_close": "money", "activity": "activity",
    "sms_wallet": "wallet", "account": "account", "invite": "invite",
}


def _badges():
    from . import booking, services

    return {
        "pending": len(services.pending_groups()),
        "low": len(services.low_stock_parts()),
        "recos": services.recommendations_due(extra_days=0).count(),
        "requests": booking.pending_requests().count(),
    }


def _menu_badge(user, badges):
    """عدد روی دکمه «منو»ی گوشی: فقط بخش‌هایی که این کاربر می‌بیند."""
    return sum(badges[key] for key, section in (("low", "parts"), ("pending", "reminders"), ("requests", "appointments"))
               if can(user, section))


def _activity_badge():
    from .activity import unseen_count

    return unseen_count()


SMS_LOW = 20  # مثل داشبورد: زیر این، نشانه کهربایی


def _sms_pill():
    """اعتبار پیامک برای نشانه بالای صفحه (فقط صاحب تعمیرگاه). None = نشان نده (اصلی/دمو/ارسال از گوشی)."""
    from . import sms

    if sms.mode() != "panel":
        return None
    credit = sms.credit()
    if credit is None:  # تعمیرگاه اصلی: بی‌محدودیت
        return None
    return {"credit": credit, "tone": "green" if credit > SMS_LOW else ("amber" if credit else "rose")}


def shop(request):
    ctx = {
        "brand": {
            "name": settings.BRAND_NAME,
            "name_en": settings.BRAND_NAME_EN,
            "tagline": settings.BRAND_TAGLINE,
            "company": settings.BRAND_COMPANY,
        },
        "app_offer": SimpleLazyObject(lambda: sitecfg.app_offer(request)),
    }
    if getattr(request, "urlconf", None) == "crm.site_urls":
        from . import seo

        # آدرس اصلی همین صفحه (بدون www و پارامترها) و کدهای تأیید Search Console
        ctx["canonical"] = seo.absolute(request, request.path)
        ctx["verify"] = sitecfg.seo()
        from .guides import GUIDES

        ctx["footer_guides"] = GUIDES
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return ctx
    match = getattr(request, "resolver_match", None)
    ctx.update({
        "subscription": getattr(request, "subscription", None),
        "shop": ShopSettings.load(),
        "nav": NAV.get(match.url_name if match else "", ""),
        "badges": (badges := SimpleLazyObject(_badges)),
        "menu_badge": SimpleLazyObject(lambda: _menu_badge(request.user, badges)),
        "activity_new": SimpleLazyObject(_activity_badge) if request.user.is_staff else 0,
        "sms_pill": SimpleLazyObject(_sms_pill) if request.user.is_staff else None,
        "app_version": app_version(),
        "demo_site": _demo_site(request),
        "acl": Acl(request.user),
    })
    return ctx


def _demo_site(request):
    """در دمو: آدرس سایت برای دکمه «ساخت تعمیرگاه خودم» در بنر «نسخه نمایشی». جای دیگر خالی."""
    from . import tenancy

    if tenancy.current() != tenancy.DEMO or not settings.SITE_HOSTS:
        return ""
    return f"{request.scheme}://{settings.SITE_HOSTS[0]}"
