"""پیامک پیگیری برای تعمیرگاه‌هایی که ثبت‌نام کرده‌اند ولی هنوز هیچ کاری (پذیرش یا سرویس) ثبت نکرده‌اند.

- قدم ۱ («شروع کار»، الگوی welcome1): یک روز بعد از ثبت‌نام؛ آدرس ورود را یادآوری می‌کند.
- قدم ۲ («کمک»، الگوی welcome2): روز سوم؛ شماره پشتیبانی را می‌دهد (اگر در پنل ← سایت تنظیم شده باشد).
- خودکار فقط برای ثبت‌نام‌های AUTO_WINDOW روز اخیر؛ قدیمی‌ترها را پنل (فعال‌شدن) دستی به صف می‌فرستد.
- فقط ساعت ۹ تا ۲۰ به وقت ایران. هزینه با حساب فراپیامک پیستون است، نه اعتبار تعمیرگاه (sms.FREE_KINDS).
- تعمیرگاهی که کاری ثبت کرد، دیگر پیامکی نمی‌گیرد. هر قدم یک بار؛ اگر نرفت، حداکثر روزی یک بار دوباره.

اجرا: `python manage.py signup_followups` (cron هر ۱۵ دقیقه، deploy/crontab).
"""
import datetime
import logging

from django.contrib.auth.models import User
from django.utils import timezone

from . import sitecfg, sms, tenancy

log = logging.getLogger("crm.followups")

KINDS = {1: "welcome1", 2: "welcome2"}
FIRST_AFTER = datetime.timedelta(days=1)
SECOND_AFTER = datetime.timedelta(days=3)
RETRY_AFTER = datetime.timedelta(days=1)
GAP = datetime.timedelta(days=2)  # فاصله قدم ۱ تا قدم ۲
AUTO_WINDOW = datetime.timedelta(days=10)
SEND_HOURS = (9, 20)


def support_phone():
    c = sitecfg.contact()
    if c.get("phone"):
        return c["phone"]
    wa = c.get("whatsapp", "")
    return "0" + wa[2:] if len(wa) == 12 and wa.startswith("98") else wa


def ready(stage):
    """این قدم الان واقعاً فرستاده می‌شود؟ (پنل پیامک روشن، الگو یا خط آزاد، شماره پشتیبانی برای قدم ۲)"""
    cfg = sms._panel()
    if cfg is None or not (cfg["bodies"].get(KINDS[stage]) or cfg["sender"]):
        return False
    return stage != 2 or bool(support_phone())


def valid_phone(phone):
    return len(phone or "") == 11 and phone.startswith("09") and phone.isdigit()


def in_hours(now=None):
    hour = timezone.localtime(now or timezone.now()).hour
    return SEND_HOURS[0] <= hour < SEND_HOURS[1]


def shop_state(slug):
    """(کار دارد؟, وارد برنامه شده؟) از دیتابیس خود تعمیرگاه."""
    from .models import Visit

    with tenancy.using(slug):
        return Visit.objects.exists(), User.objects.filter(last_login__isnull=False).exists()


def next_stage(acc, now, enabled=True):
    """قدمی که این حساب الان باید بگیرد، یا None. (بدون نگاه به دیتابیس تعمیرگاه)"""
    if acc.followups >= 2 or not valid_phone(acc.phone):
        return None
    stage = acc.followups + 1
    if acc.followup_queued:
        return stage
    if not enabled or now - acc.created_at > AUTO_WINDOW:
        return None
    if acc.followup_at and now - acc.followup_at < (GAP if acc.followups else RETRY_AFTER):
        return None
    if now - acc.created_at < (FIRST_AFTER if stage == 1 else SECOND_AFTER):
        return None
    return stage


def args_for(acc, stage):
    name = " ".join((acc.owner_name or "").split()) or "همکار گرامی"
    return [name, acc.shop_name] if stage == 1 else [name, support_phone()]


def send(acc, stage):
    """(موفق؟, خطا). از دیتابیس همان تعمیرگاه فرستاده می‌شود تا تعمیرگاه غیرفعال چیزی نفرستد."""
    kind = KINDS[stage]
    args = args_for(acc, stage)
    with tenancy.using(acc.slug):
        return sms.send(acc.phone, sms.render_pattern(kind, [sms._arg(a) for a in args]), kind=kind, args=args)


def run(now=None, stdout=None):
    """یک دور: پیامک‌های سررسیده را می‌فرستد. خروجی: {"sent", "failed", "skipped"}."""
    from .models import ShopAccount

    now = now or timezone.now()
    out = {"sent": 0, "failed": 0, "skipped": 0}
    if not in_hours(now) or not tenancy.platform_ready():
        return out
    enabled = sitecfg.followup()["enabled"]
    with tenancy.using(tenancy.PLATFORM), tenancy.platform_lock(("followups", "run")) as acquired:
        if not acquired:  # دور قبلی هنوز تمام نشده
            return out
        for acc in ShopAccount.objects.filter(followups__lt=2).exclude(slug=tenancy.DEMO).order_by("created_at"):
            stage = next_stage(acc, now, enabled)
            if stage is None:
                continue
            if not ready(stage) or not tenancy.exists(acc.slug) or tenancy.is_disabled(acc.slug):
                out["skipped"] += 1
                continue
            try:
                has_jobs, _entered = shop_state(acc.slug)
            except Exception:  # noqa: BLE001  یک دیتابیس خراب، بقیه را متوقف نکند
                log.exception("followup: cannot read shop %s", acc.slug)
                out["skipped"] += 1
                continue
            if has_jobs:  # کار را شروع کرده؛ پیامکی لازم نیست
                if acc.followup_queued:
                    ShopAccount.objects.filter(pk=acc.pk).update(followup_queued=False)
                continue
            # زمان تلاش قبل از ارسال ثبت می‌شود تا اگر وسط کار قطع شد، پشت‌سرهم دوباره نفرستد
            ShopAccount.objects.filter(pk=acc.pk).update(followup_at=now)
            ok, error = send(acc, stage)
            if ok:
                ShopAccount.objects.filter(pk=acc.pk).update(followups=stage, followup_queued=False, followup_error="")
                out["sent"] += 1
            else:
                ShopAccount.objects.filter(pk=acc.pk).update(followup_queued=False, followup_error=(error or "")[:200])
                out["failed"] += 1
                log.warning("followup %s to %s failed: %s", stage, acc.slug, error)
            if stdout:
                stdout.write(f"{acc.slug}: step {stage} {'sent' if ok else 'failed: ' + (error or '')}")
    return out
