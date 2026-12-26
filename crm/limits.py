"""شمارنده‌های ضد سوءاستفاده (رمز اشتباه، کد پیامکی، نوبت آنلاین) و کش فایلی برنامه.

وب‌سرور چند پردازه و چند رشته دارد. «بخوان، یکی اضافه کن، بنویس» بدون قفل، درخواست‌های هم‌زمان را نمی‌شمارد و با
فرستادن چند درخواست با هم می‌شد از سقف رد شد؛ برای همین هر شمارنده فقط با bump و once عوض می‌شود.
"""
import contextlib
import hashlib
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.cache.backends.filebased import FileBasedCache
from django.core.files import locks


class FileCache(FileBasedCache):
    """کش فایلی جنگو بالای MAX_ENTRIES یک‌سوم کلیدها را تصادفی پاک می‌کند، حتی کد ورود یا قفل رمزی که زنده است.
    این یکی اول فقط منقضی‌ها را جمع می‌کند."""

    SWEEP_AT = 1000

    def _cull(self):
        files = self._list_cache_files()
        if len(files) < self.SWEEP_AT or len(files) % 50:  # جارو کردن گران است؛ هر ۵۰ کلید یک بار
            return
        for name in files:
            with contextlib.suppress(OSError), open(name, "rb") as f:
                self._is_expired(f)  # منقضی بود، پاکش می‌کند
        super()._cull()


@contextlib.contextmanager
def _guard(key):
    """قفل کوتاه بین همه پردازه‌ها و رشته‌ها. ۲۵۶ فایل ثابت؛ خود کلید در نام فایل نمی‌آید."""
    folder = Path(settings.CACHES["default"]["LOCATION"]) / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / hashlib.sha256(key.encode()).hexdigest()[:2]).open("a+b") as handle:
        locks.lock(handle, locks.LOCK_EX)
        yield


def bump(key, ttl):
    """یکی به شمارنده اضافه می‌کند و عدد تازه را می‌دهد؛ مهلتش از همین لحظه ttl ثانیه است."""
    with _guard(key):
        count = (cache.get(key) or 0) + 1
        cache.set(key, count, ttl)
    return count


def once(key, ttl):
    """True فقط برای اولین نفر در این ttl ثانیه."""
    with _guard(key):
        if cache.get(key):
            return False
        cache.set(key, 1, ttl)
    return True
