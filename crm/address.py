"""
عوض کردن آدرس یک تعمیرگاه (مثلاً از testi.pistonlabs.ir به kavirmotor.pistonlabs.ir) از پنل پیستون.

آدرس = نام پوشه دیتابیس و عکس‌ها، ردیف ShopAccount و لینک‌های کوتاه پیامک. همه با هم عوض می‌شوند:
۱. تعمیرگاه چند ثانیه بسته می‌شود و صبر می‌کنیم هیچ درخواستی دیتابیسش را باز نداشته باشد
   (جابه‌جا کردن فایل SQLite وسط کار می‌تواند خرابش کند).
۲. ردیف‌های پلتفرم و پوشه‌ها جابه‌جا می‌شوند؛ اگر وسط کار خطا بدهد همه برمی‌گردند.
۳. آدرس قبلی ثبت می‌شود (sitecfg.moved) و همیشه به همین تعمیرگاه می‌رسد؛ کس دیگری نمی‌تواند بگیردش.
مشتری‌ها، کارها، عکس‌ها، اشتراک، پیامک و رمزها دست نمی‌خورند.
"""
import logging
import os
import sqlite3
import time
from contextlib import closing

from django.conf import settings
from django.db import transaction

from . import activity, signup, sitecfg, subscription, tenancy
from .models import ShopAccount, ShortLink

log = logging.getLogger("crm.address")
SETTLE_SECONDS = 1  # بعد از بستن، درخواست‌های نیمه‌کاره (معمولاً زیر نیم ثانیه) تمام شوند
DRAIN_SECONDS = 8
MOVING = "آدرس این تعمیرگاه در حال عوض شدن است. یک دقیقه دیگر دوباره باز کنید."
BUSY = "همین حالا کسی با این تعمیرگاه کار می‌کند. یک دقیقه دیگر دوباره بزنید. چیزی عوض نشد."


class AddressError(Exception):
    """پیام قابل نمایش؛ چیزی عوض نشده است."""


def previous_addresses(slug):
    return [old for old, new in sitecfg.moved().items() if new == slug]


def problem(old, new):
    if not settings.WILDCARD_HOSTS:
        return "گواهی همه زیرآدرس‌ها روی سرور نصب نیست؛ آدرس تازه باز نمی‌شود."
    if new == old:
        return "این همان آدرس فعلی است."
    if sitecfg.moved().get(new) == old:
        return ""  # برگشت به آدرس قبلی خودش
    text = signup.slug_problem(new)
    if not text and (tenancy.db_path(new).parent.exists() or tenancy.media_root(new).exists()):
        text = "این آدرس گرفته شده؛ یکی دیگر انتخاب کنید."
    return text


def _wait_until_quiet(path):
    """True وقتی هیچ اتصال دیگری باز نیست: SQLite فقط در این حالت اجازه بیرون آمدن از WAL را می‌دهد.

    بعدش همه‌چیز در یک فایل است (بدون ‎-wal‎ و ‎-shm‎) و جابه‌جایی امن است. اتصال بعدی دوباره WAL می‌شود.
    """
    deadline = time.monotonic() + DRAIN_SECONDS
    while True:
        try:
            with closing(sqlite3.connect(path, timeout=0.2, isolation_level=None)) as db:
                if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete":
                    return True
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) and "busy" not in str(exc):
                raise
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _move(old, new):
    """پوشه دیتابیس و پوشه عکس؛ یا هر دو یا هیچ‌کدام."""
    source, target = tenancy.db_path(old).parent, tenancy.db_path(new).parent
    os.rename(source, target)
    try:
        if tenancy.media_root(old).exists():
            os.rename(tenancy.media_root(old), tenancy.media_root(new))
    except OSError:
        os.rename(target, source)
        raise


def change(old, new):
    """آدرس را عوض می‌کند (داخل دیتابیس پلتفرم صدا زده شود). خطا: AddressError با پیام فارسی."""
    if old in (None, tenancy.DEMO, tenancy.main_slug()) or not tenancy.exists(old):
        raise AddressError("آدرس این تعمیرگاه عوض نمی‌شود.")
    with tenancy.platform_lock(("shop", old), ("shop", new)) as acquired:
        if not acquired:
            raise AddressError(BUSY)
        text = problem(old, new)
        if text:
            raise AddressError(text)
        was_disabled = tenancy.disabled_reason(old) if tenancy.is_disabled(old) else None
        if was_disabled == MOVING:  # تلاش قبلی وسط کار قطع شده بود
            was_disabled = None
        tenancy.set_disabled(old, MOVING)
        name, before = old, sitecfg.moved()
        try:
            time.sleep(SETTLE_SECONDS)
            if not _wait_until_quiet(tenancy.db_path(old)):
                raise AddressError(BUSY)
            # اول «آدرس قبلی» ثبت می‌شود (تا پوشه هست بی‌اثر است)؛ درخواستی که همین لحظه وسط کار است هم آدرس تازه را پیدا
            # می‌کند (tenancy.activate). آدرس‌های قبلی‌تر هم به تازه می‌رسند و خود آدرس تازه دیگر «قبلی» نیست.
            sitecfg.save_moved({**{a: (new if b == old else b) for a, b in before.items() if a != new}, old: new})
            with transaction.atomic():
                ShopAccount.objects.filter(slug=old).update(slug=new)
                ShortLink.objects.filter(slug=old).update(slug=new)
                _move(old, new)
                name = new
        except AddressError:
            raise
        except Exception as exc:
            log.exception("تغییر آدرس %s به %s نشد", old, new)
            if name == new:  # پوشه‌ها رفته بودند و ثبت نهایی پلتفرم خطا داد
                _move(new, old)
                name = old
                ShopAccount.objects.filter(slug=new).update(slug=old)
                ShortLink.objects.filter(slug=new).update(slug=old)
            if sitecfg.moved() != before:
                sitecfg.save_moved(before)
            raise AddressError("آدرس عوض نشد و همه‌چیز مثل قبل است. گزارش سرور را ببینید.") from exc
        finally:
            tenancy.set_disabled(name, was_disabled)
        acc = ShopAccount.objects.filter(slug=new).first()
        if acc:  # پرداختی که درست وسط جابه‌جایی تأیید شد، در تاریخ اشتراک بیاید
            subscription.write_state(new, acc.paid_until)
    with tenancy.using(new):
        activity.record(None, activity.SETTINGS,
                        f"پشتیبانی پیستون آدرس تعمیرگاه را از «{tenancy.host_for(old)}» به «{tenancy.host_for(new)}» تغییر داد")


def forget(slug):
    """تعمیرگاه حذف شد: آدرس‌های قبلی‌اش آزاد شوند و به تعمیرگاه بعدی با همین نام نرسند."""
    moved = sitecfg.moved()
    if slug in moved.values():
        sitecfg.save_moved({a: b for a, b in moved.items() if b != slug})
