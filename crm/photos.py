"""
عکس‌ها: فقط JPG/PNG/WEBP واقعی (از روی چند بایت اول فایل، نه پسوند) و با حجم محدود.
عکس در خود گوشی کوچک می‌شود (base.html، ورودی‌های data-shrink) و بعد آپلود می‌شود.
"""
import os
import shutil
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile

from . import tenancy

ERROR_NOT_IMAGE = "عکس ذخیره نشد: فایل عکس نبود، خیلی بزرگ بود یا جای ذخیره پر شده است."
KEEP_FREE = 1024 ** 3  # این قدر از دیسک همیشه برای دیتابیس‌ها و پشتیبان شبانه می‌ماند
DEMO_MAX = 40 * 1024 ** 2  # دمو بدون ثبت‌نام برای همه باز است؛ کسی نتواند با آن دیسک سرور را پر کند


def has_room():
    """جا برای یک فایل تازه هست؟ اگر دیسک پر شود، دیگر هیچ تعمیرگاهی نمی‌تواند حتی یک کار ثبت کند."""
    with_parents = [p for p in (Path(settings.MEDIA_ROOT), *Path(settings.MEDIA_ROOT).parents) if p.exists()]
    if shutil.disk_usage(with_parents[0]).free < KEEP_FREE:
        return False
    if tenancy.current() != tenancy.DEMO:
        return True
    used = 0
    for base, _dirs, names in os.walk(tenancy.media_root(tenancy.DEMO)):
        used += sum(os.path.getsize(os.path.join(base, n)) for n in names)
    return used < DEMO_MAX


def image_ext(head):
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def read_image(upload):
    """(ContentFile, پسوند) یا (None, None) اگر عکس معتبر نباشد."""
    if not upload or upload.size > settings.PHOTO_MAX_BYTES or not has_room():
        return None, None
    head = upload.read(16)
    ext = image_ext(head)
    if not ext:
        return None, None
    upload.seek(0)
    return ContentFile(upload.read()), ext


AUDIO_TYPES = {"webm": "audio/webm", "ogg": "audio/ogg", "m4a": "audio/mp4"}
AUDIO_MAX_BYTES = 4 * 1024 * 1024  # حدود ۴ دقیقه صدا؛ یادداشت کوتاه است نه آرشیو
ERROR_NOT_AUDIO = "صدا ذخیره نشد: فایل صوتی نبود، خیلی طولانی بود یا جای ذخیره پر شده است."


def audio_ext(head):
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if head.startswith(b"OggS"):
        return "ogg"
    if head[4:8] == b"ftyp":
        return "m4a"
    return None


def read_audio(upload):
    """(ContentFile, پسوند) یا (None, None). مثل عکس: نوع از چند بایت اول فایل، نه پسوند یا ادعای مرورگر."""
    if not upload or not 100 < upload.size <= AUDIO_MAX_BYTES or not has_room():
        return None, None
    ext = audio_ext(upload.read(16))
    if not ext:
        return None, None
    upload.seek(0)
    return ContentFile(upload.read()), ext


def set_photo(instance, upload, field="photo"):
    """
    عکس یک رکورد را می‌گذارد یا عوض می‌کند (عکس قبلی از دیسک پاک می‌شود).
    خروجی: True اگر ذخیره شد، False اگر فایل عکس معتبر نبود.
    """
    content, ext = read_image(upload)
    if content is None:
        return False
    file_field = getattr(instance, field)
    old_name = file_field.name
    file_field.save(f"photo.{ext}", content, save=False)
    instance.save(update_fields=[field])
    if old_name and old_name != file_field.name:
        file_field.storage.delete(old_name)
    return True


def clear_photo(instance, field="photo"):
    file_field = getattr(instance, field)
    if file_field:
        file_field.delete(save=False)
        instance.save(update_fields=[field])
