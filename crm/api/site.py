"""API روی سایت اصلی (pistonlabs.ir): پیدا کردن تعمیرگاه برای صفحه ورود اپ."""
import re

from django.conf import settings
from django.core.cache import cache
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from .. import sitecfg, tenancy
from ..auth import client_ip
from ..utils import normalize_phone
from .base import ApiError, body, error, ok

LOOKUPS_PER_HOUR = 20


def _name(slug):
    from ..views_site import _shop_name

    return _shop_name(slug)


def _shop(slug):
    host = tenancy.main_host() if slug == tenancy.main_slug() else tenancy.host_for(slug)
    return {"slug": slug, "host": host, "name": _name(slug)}


@csrf_exempt
@never_cache
def find_shop(request):
    """{"q": آدرس تعمیرگاه یا موبایل صاحبش} → {"shops": [{slug, host, name}]}"""
    from ..models import ShopAccount

    if request.method != "POST":
        return error(405, "method", "فقط POST.")
    key = f"api-find:{client_ip(request)}"
    count = (cache.get(key) or 0) + 1
    cache.set(key, count, 3600)
    if count > LOOKUPS_PER_HOUR:
        return error(429, "too_many", "تعداد جستجو زیاد شد؛ کمی بعد دوباره امتحان کنید.")
    try:
        raw = str(body(request).get("q", "")).strip().lower().translate(sitecfg.PERSIAN_DIGITS)
    except ApiError as exc:
        return error(exc.status, exc.code, exc.message)
    phone = normalize_phone(raw)
    shops = []
    if phone:
        if tenancy.current() == tenancy.PLATFORM:
            for slug in ShopAccount.objects.filter(phone=phone).values_list("slug", flat=True):
                if tenancy.exists(slug) and not tenancy.is_disabled(slug):
                    shops.append(_shop(slug))
    else:
        s = re.sub(r"^[a-z]+://", "", raw).split("/", 1)[0].split(":", 1)[0]
        domain = settings.TENANT_DOMAIN
        if domain and s.endswith("." + domain):
            s = s[: -len(domain) - 1]
        if s and s != tenancy.main_slug():
            s = tenancy.resolve(s) or s  # آدرس قبلی تعمیرگاه
        if s and s == tenancy.main_slug():
            shops.append(_shop(s))
        elif s and s != tenancy.DEMO and tenancy.exists(s) and not tenancy.is_disabled(s):
            shops.append(_shop(s))
    if not shops:
        return error(404, "not_found", "تعمیرگاهی با این آدرس یا شماره پیدا نشد.")
    return ok({"shops": shops})


CRASHES_PER_HOUR = 30


@csrf_exempt
@never_cache
def crash_report(request):
    """گزارش خرابی اپ (بدون ورود). فقط نسخه، گوشی و ردّ خطا؛ در پنل ← اپ دیده می‌شود."""
    if request.method != "POST":
        return error(405, "method", "فقط POST.")
    key = f"api-crash:{client_ip(request)}"
    count = (cache.get(key) or 0) + 1
    cache.set(key, count, 3600)
    if count > CRASHES_PER_HOUR:
        return error(429, "too_many", "گزارش زیاد شد.")
    try:
        data = body(request)
    except ApiError as exc:
        return error(exc.status, exc.code, exc.message)
    trace = str(data.get("trace", "")).strip()
    if not trace:
        return error(400, "empty", "گزارش خالی است.")
    sitecfg.add_crash({
        "version": str(data.get("version", ""))[:20], "android": str(data.get("android", ""))[:10],
        "device": str(data.get("device", ""))[:60], "shop": str(data.get("shop", ""))[:80],
        "at": str(data.get("at", ""))[:40], "trace": trace[:6000],
    })
    return ok()
