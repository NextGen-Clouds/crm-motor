"""
چند تعمیرگاه روی یک سرور و یک برنامه؛ هر تعمیرگاه دیتابیس و پوشه عکس جدا دارد.

- تعمیرگاه اصلی (اولین نصب): همان دیتابیس و عکس‌های همیشگی (data/db.sqlite3 و data/media).
- تعمیرگاه‌های دیگر: data/tenants/<slug>/db.sqlite3 و عکس‌ها در data/tenant-media/<slug>/
  با آدرس <slug>.<TENANT_DOMAIN>، مثلاً demo.pistonlabs.ir

- سایت معرفی و پنل مدیریت پیستون (pistonlabs.ir): دیتابیس جدای «پلتفرم» (PLATFORM_DB) با حساب‌های مدیر پیستون؛
  هیچ ربطی به کاربرهای تعمیرگاه‌ها ندارد.

در هر درخواست، اتصال «default» جنگو فقط در همان رشته (thread) موقتاً به دیتابیس آن تعمیرگاه عوض می‌شود.
پس همه کد برنامه (ORM، تراکنش‌ها، نشست ورود، گزارش کارها) بدون تغییر فقط اطلاعات همان تعمیرگاه را می‌بیند.
"""
import contextvars
import os
import re
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path

from django.conf import settings
from django.core.files import locks
from django.core.files.storage import FileSystemStorage
from django.db import connections
from django.db.utils import load_backend
from django.utils.crypto import salted_hmac

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$")
RESERVED = {"www", "app", "api", "admin", "mail", "smtp", "ftp", "static", "media", "ns1", "ns2", "blog", "help", "panel"}
DEMO = "demo"
# کلید داخلی دیتابیس پلتفرم؛ حرف @ در نام آدرس مجاز نیست، پس با هیچ تعمیرگاهی یکی نمی‌شود
PLATFORM = "@platform"
DISABLED_FILE = "disabled"

_current = contextvars.ContextVar("piston_tenant", default=None)
_local = threading.local()


def valid_slug(slug):
    return bool(slug) and bool(SLUG_RE.match(slug)) and slug not in RESERVED


def db_path(slug):
    if slug == PLATFORM:
        return Path(settings.PLATFORM_DB)
    return Path(settings.TENANTS_DIR) / slug / "db.sqlite3"


def media_root(slug):
    # پلتفرم عکسی ذخیره نمی‌کند؛ اگر روزی کرد، پوشه‌اش با هیچ تعمیرگاهی (و تعمیرگاه اصلی) یکی نیست
    return Path(settings.TENANT_MEDIA_ROOT) / ("_platform" if slug == PLATFORM else slug)


def platform_ready():
    return Path(settings.PLATFORM_DB).is_file()


@contextmanager
def platform_lock(*keys):
    """قفل کوتاه بین پردازه‌های همین سرور، بدون قفل کردن کل دیتابیس پلتفرم."""
    if current() != PLATFORM:
        raise RuntimeError("Platform database required")
    root = db_path(PLATFORM).parent / ".locks"
    root.mkdir(exist_ok=True)
    with ExitStack() as stack:
        for scope, value in keys:
            # تعداد نام‌ها محدود است و شماره و آی‌پی در نام فایل نمی‌آیند.
            # فایل را حذف نکنید؛ بستن آن قفل سیستم عامل را آزاد می‌کند.
            bucket = salted_hmac(f"platform.{scope}", value).hexdigest()[:4]
            handle = stack.enter_context((root / f"{scope}-{bucket}").open("a+b"))
            if not locks.lock(handle, locks.LOCK_EX | locks.LOCK_NB):
                yield False
                return
        yield True


def exists(slug):
    return valid_slug(slug) and db_path(slug).is_file() and not db_path(slug).with_name(".creating").exists()


def resolve(slug):
    """نام فعلی تعمیرگاه از روی نامی که کاربر دارد؛ آدرس قبلی یک تعمیرگاه هم قبول است. None اگر نیست."""
    if exists(slug):
        return slug
    if not valid_slug(slug):
        return None
    from . import sitecfg

    target = sitecfg.moved().get(slug)
    return target if target and exists(target) else None


def all_slugs():
    root = Path(settings.TENANTS_DIR)
    if not root.is_dir():
        return []
    return sorted(p.parent.name for p in root.glob("*/db.sqlite3") if exists(p.parent.name))


def current():
    """slug تعمیرگاه فعلی؛ None یعنی تعمیرگاه اصلی."""
    return _current.get()


def host_for(slug):
    return f"{slug}.{settings.TENANT_DOMAIN}" if settings.TENANT_DOMAIN else ""


def main_host():
    """آدرس تعمیرگاه اصلی (همان APP_URL)، مثلاً kavir-javadieh.pistonlabs.ir"""
    url = settings.APP_URL or ""
    return url.split("://", 1)[-1].split("/", 1)[0].split(":")[0].lower()


def main_slug():
    """اگر تعمیرگاه اصلی هم روی <نام>.<دامنه> است، همان نام؛ وگرنه None."""
    host, domain = main_host(), settings.TENANT_DOMAIN
    if domain and host.endswith("." + domain):
        return host[: -len(domain) - 1] or None
    return None


def is_disabled(slug):
    return bool(slug) and slug != PLATFORM and (db_path(slug).parent / DISABLED_FILE).is_file()


def disabled_reason(slug):
    try:
        return (db_path(slug).parent / DISABLED_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_disabled(slug, reason=None):
    """reason=None یعنی دوباره فعال. تعمیرگاه اصلی غیرفعال نمی‌شود."""
    if not exists(slug):
        raise ValueError(f"unknown tenant: {slug!r}")
    marker = db_path(slug).parent / DISABLED_FILE
    if reason is None:
        marker.unlink(missing_ok=True)
    else:
        marker.write_text(reason.strip() or "-", encoding="utf-8")


def slug_for_host(host):
    domain = settings.TENANT_DOMAIN
    if not domain:
        return None
    host = host.split(":")[0].lower()
    suffix = "." + domain
    if host.endswith(suffix):
        return resolve(host[: -len(suffix)])
    return None


def activate(slug):
    """از این به بعد (در همین رشته) دیتابیس و عکس‌های این تعمیرگاه استفاده می‌شود."""
    if slug is None:
        deactivate()
        return
    if slug != PLATFORM and not valid_slug(slug):
        raise ValueError(f"invalid tenant: {slug!r}")
    if slug != PLATFORM and not db_path(slug).is_file():
        slug = resolve(slug) or slug  # آدرس وسط همین درخواست عوض شده (crm/address.py)
    if getattr(_local, "original", None) is None:
        _local.original = connections["default"]
    cache = _local.__dict__.setdefault("conns", {})
    path = str(db_path(slug))
    wrapper = cache.get(path)  # کلید = مسیر فایل، نه فقط نام
    if wrapper is None:
        base = connections.settings["default"]
        conf = {**base, "NAME": path}
        wrapper = load_backend(conf["ENGINE"]).DatabaseWrapper(conf, "default")
        cache[path] = wrapper
    previous = connections["default"]
    if previous is not wrapper and previous is not _local.original and not previous.in_atomic_block:
        previous.close()
    connections["default"] = wrapper
    _current.set(slug)
    _clear_model_caches()


def deactivate():
    """برگشت به تعمیرگاه اصلی. اتصال تعمیرگاه بسته می‌شود تا فایل باز نماند."""
    original = getattr(_local, "original", None)
    if original is not None:
        conn = connections["default"]
        if conn is not original:
            if not conn.in_atomic_block:
                conn.close()
            connections["default"] = original
        _local.original = None
    _current.set(None)
    _clear_model_caches()


class _ThreadDict:
    """دیکشنری جدا برای هر رشته؛ جای کش سراسری جنگو برای ContentType (شناسه‌ها در هر دیتابیس فرق می‌کنند)."""

    def __init__(self):
        self._store = threading.local()

    def _data(self):
        return self._store.__dict__

    def __getitem__(self, key):
        return self._data()[key]

    def setdefault(self, key, default):
        return self._data().setdefault(key, default)

    def clear(self):
        self._data().clear()


def isolate_threads():
    """یک بار در شروع برنامه (crm/apps.py): چند درخواست هم‌زمان از چند تعمیرگاه در یک پردازه، حافظه مشترک نداشته باشند."""
    from django.contrib.contenttypes.models import ContentType

    ContentType.objects._cache = _ThreadDict()


def _clear_model_caches():
    # شناسه‌های ContentType در هر دیتابیس ممکن است فرق کند؛ کش جنگو نباید بین تعمیرگاه‌ها مشترک بماند
    from django.contrib.contenttypes.models import ContentType

    ContentType.objects.clear_cache()


@contextmanager
def using(slug):
    """موقتاً دیتابیس یک تعمیرگاه (None = اصلی)؛ بعدش همان دیتابیس قبلی (مثلاً پنل پلتفرم) برمی‌گردد."""
    previous = current()
    activate(slug)
    try:
        yield
    finally:
        activate(previous)


class TenantMiddleware:
    """از روی آدرس (مثلاً demo.pistonlabs.ir) تعمیرگاه را انتخاب می‌کند. باید قبل از نشست و ورود باشد."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host().split(":")[0].lower()
        request.tenant = None
        request.subscription = None
        if settings.SITE_HOSTS and host in settings.SITE_HOSTS:
            # سایت معرفی و پنل پیستون: دیتابیس پلتفرم (اگر هنوز ساخته نشده، پنل بسته است)
            slug = PLATFORM if platform_ready() else None
        else:
            slug = slug_for_host(host) if settings.TENANT_DOMAIN else None
            if slug is None and self._unknown_subdomain(host):
                return self._no_shop(request, host)
            if slug and host != host_for(slug) and self._is_browser_page(request):
                # آدرس قبلی: مرورگر به آدرس تازه می‌رود. اپ (که آدرس را ذخیره کرده) و فرم‌ها همین‌جا جواب می‌گیرند.
                from django.http import HttpResponseRedirect

                return HttpResponseRedirect(f"{request.scheme}://{host_for(slug)}{request.get_full_path()}")
            if slug and is_disabled(slug):
                return self._disabled(request, slug)
            request.tenant = slug
            if slug:
                from . import subscription

                request.subscription = subscription.state(slug)
                if (request.subscription and request.subscription["status"] == "expired"
                        and not subscription.is_open_path(request.path)):
                    # اشتراک تمام شده: فقط صفحه تمدید (اطلاعات سر جایش است)
                    from django.http import HttpResponseRedirect, JsonResponse

                    if request.path.startswith("/api/"):  # اپ: پیام روشن به‌جای redirect
                        return JsonResponse({"error": "subscription_expired",
                                             "message": "اشتراک پیستون تمام شده؛ از صفحه «اشتراک» تمدید کنید."},
                                            status=402, json_dumps_params={"ensure_ascii": False})
                    return HttpResponseRedirect("/account/")
        if slug is None:
            return self.get_response(request)
        activate(slug)
        try:
            return self.get_response(request)
        finally:
            deactivate()

    @staticmethod
    def _is_browser_page(request):
        return (request.method in ("GET", "HEAD") and not request.path.startswith("/api/")
                and "text/html" in request.headers.get("Accept", "")
                and "PistonApp" not in request.headers.get("User-Agent", ""))

    @staticmethod
    def _unknown_subdomain(host):
        domain = settings.TENANT_DOMAIN
        return bool(domain) and host.endswith("." + domain) and host != main_host()

    @staticmethod
    def _site_url(path="/"):
        if not settings.SITE_HOSTS:
            return ""
        scheme = "https" if settings.APP_URL.startswith("https") else "http"
        return f"{scheme}://{settings.SITE_HOSTS[0]}{path}"

    def _no_shop(self, request, host):
        from django.http import HttpResponseRedirect
        from django.shortcuts import render

        login = self._site_url("/login/")
        if host.split(".", 1)[0] == "app" and login:
            return HttpResponseRedirect(login)
        return render(request, "site/no_shop.html", {"host": host, "login_url": login}, status=404)

    def _disabled(self, request, slug):
        from django.shortcuts import render

        return render(request, "site/shop_disabled.html",
                      {"reason": disabled_reason(slug), "site_url": self._site_url()}, status=403)


class TenantFileSystemStorage(FileSystemStorage):
    """عکس‌های هر تعمیرگاه در پوشه خودش؛ تعمیرگاه اصلی همان MEDIA_ROOT همیشگی."""

    @property
    def base_location(self):
        slug = current()
        return str(media_root(slug)) if slug else str(settings.MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        slug = current()
        return f"{settings.MEDIA_URL}t/{slug}/" if slug else settings.MEDIA_URL
