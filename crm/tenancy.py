"""
چند تعمیرگاه روی یک سرور و یک برنامه؛ هر تعمیرگاه دیتابیس و پوشه عکس جدا دارد.

- تعمیرگاه اصلی (اولین نصب): همان دیتابیس و عکس‌های همیشگی (data/db.sqlite3 و data/media).
- تعمیرگاه‌های دیگر: data/tenants/<slug>/db.sqlite3 و عکس‌ها در data/tenant-media/<slug>/
  با آدرس <slug>.<TENANT_DOMAIN>، مثلاً demo.pistonlabs.ir

در هر درخواست، اتصال «default» جنگو فقط در همان رشته (thread) موقتاً به دیتابیس آن تعمیرگاه عوض می‌شود.
پس همه کد برنامه (ORM، تراکنش‌ها، نشست ورود، گزارش کارها) بدون تغییر فقط اطلاعات همان تعمیرگاه را می‌بیند.
"""
import contextvars
import os
import re
import threading
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import connections
from django.db.utils import load_backend

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$")
RESERVED = {"www", "app", "api", "admin", "mail", "smtp", "ftp", "static", "media", "ns1", "ns2", "blog", "help", "panel"}
DEMO = "demo"

_current = contextvars.ContextVar("piston_tenant", default=None)
_local = threading.local()


def valid_slug(slug):
    return bool(slug) and bool(SLUG_RE.match(slug)) and slug not in RESERVED


def db_path(slug):
    return Path(settings.TENANTS_DIR) / slug / "db.sqlite3"


def media_root(slug):
    return Path(settings.TENANT_MEDIA_ROOT) / slug


def exists(slug):
    return valid_slug(slug) and db_path(slug).is_file()


def all_slugs():
    root = Path(settings.TENANTS_DIR)
    if not root.is_dir():
        return []
    return sorted(p.parent.name for p in root.glob("*/db.sqlite3") if valid_slug(p.parent.name))


def current():
    """slug تعمیرگاه فعلی؛ None یعنی تعمیرگاه اصلی."""
    return _current.get()


def host_for(slug):
    return f"{slug}.{settings.TENANT_DOMAIN}" if settings.TENANT_DOMAIN else ""


def slug_for_host(host):
    domain = settings.TENANT_DOMAIN
    if not domain:
        return None
    host = host.split(":")[0].lower()
    suffix = "." + domain
    if host.endswith(suffix):
        slug = host[: -len(suffix)]
        if exists(slug):
            return slug
    return None


def activate(slug):
    """از این به بعد (در همین رشته) دیتابیس و عکس‌های این تعمیرگاه استفاده می‌شود."""
    if slug is None:
        deactivate()
        return
    if not valid_slug(slug):
        raise ValueError(f"invalid tenant: {slug!r}")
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


def _clear_model_caches():
    # شناسه‌های ContentType در هر دیتابیس ممکن است فرق کند؛ کش جنگو نباید بین تعمیرگاه‌ها مشترک بماند
    from django.contrib.contenttypes.models import ContentType

    ContentType.objects.clear_cache()


@contextmanager
def using(slug):
    activate(slug)
    try:
        yield
    finally:
        deactivate()


class TenantMiddleware:
    """از روی آدرس (مثلاً demo.pistonlabs.ir) تعمیرگاه را انتخاب می‌کند. باید قبل از نشست و ورود باشد."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        slug = slug_for_host(request.get_host()) if settings.TENANT_DOMAIN else None
        request.tenant = slug
        if slug is None:
            return self.get_response(request)
        activate(slug)
        try:
            return self.get_response(request)
        finally:
            deactivate()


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
