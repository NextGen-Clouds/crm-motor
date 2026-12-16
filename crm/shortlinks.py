"""
لینک کوتاه برای پیامک‌ها: pistonlabs.ir/j/<کد ۸ حرفی> → https://<تعمیرگاه>.pistonlabs.ir/j/<توکن کار>/

- فراپیامک در الگو «لینک سایت» را در متن ثابت می‌خواهد، نه داخل متغیر؛ پس متن الگو «pistonlabs.ir/j/{n}» است
  و متغیر فقط همین کد. پیامک هم کوتاه‌تر (ارزان‌تر) می‌شود.
- جدول در دیتابیس پلتفرم است و فقط «کد → (تعمیرگاه، توکن)» را نگه می‌دارد؛ هیچ اطلاعات مشتری در آن نیست.
  صفحه کار را خود تعمیرگاه با توکن ۱۲۸ بیتی‌اش نشان می‌دهد.
- هر کار یک کد ثابت دارد (دوباره ساخته نمی‌شود).
"""
import secrets

from django.conf import settings
from django.db import IntegrityError, transaction

from . import tenancy

# بدون حروف و عددهای شبیه به هم (l/1/I، o/0/O)؛ ۵۵^۸ ≈ ۸×۱۰^۱۳ حالت
ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LENGTH = 8


def site_domain():
    """دامنه سایت اصلی که لینک کوتاه رویش است، مثلاً pistonlabs.ir"""
    if settings.TENANT_DOMAIN:
        return settings.TENANT_DOMAIN
    return settings.SITE_HOSTS[0] if settings.SITE_HOSTS else ""


def available():
    return bool(site_domain()) and tenancy.platform_ready()


def code_for(token_hex):
    """کد کوتاه کارِ این تعمیرگاه (همان کد قبلی اگر ساخته شده). None اگر لینک کوتاه ممکن نیست."""
    current = tenancy.current()
    if current in (tenancy.PLATFORM, tenancy.DEMO) or not available():
        return None
    from .models import ShortLink

    slug = current or ""
    with tenancy.using(tenancy.PLATFORM):
        for _ in range(6):
            found = ShortLink.objects.filter(slug=slug, token=token_hex).values_list("code", flat=True).first()
            if found:
                return found
            code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
            try:
                with transaction.atomic():
                    ShortLink.objects.create(code=code, slug=slug, token=token_hex)
                return code
            except IntegrityError:
                continue  # کد تکراری، یا هم‌زمان برای همین کار ساخته شد؛ دوباره نگاه کن
    return None


def url_for(code, scheme="https"):
    return f"{scheme}://{site_domain()}/j/{code}"


def target(code):
    """(slug, token) برای یک کد؛ slug خالی = تعمیرگاه اصلی. فقط وقتی دیتابیس پلتفرم فعال است."""
    from .models import ShortLink

    if tenancy.current() != tenancy.PLATFORM:
        return None
    return ShortLink.objects.filter(code=code).values_list("slug", "token").first()
