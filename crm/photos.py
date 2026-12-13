"""
عکس‌ها: فقط JPG/PNG/WEBP واقعی (از روی چند بایت اول فایل، نه پسوند) و با حجم محدود.
عکس در خود گوشی کوچک می‌شود (base.html، ورودی‌های data-shrink) و بعد آپلود می‌شود.
"""
from django.conf import settings
from django.core.files.base import ContentFile

ERROR_NOT_IMAGE = "فایل انتخاب‌شده عکس نبود یا خیلی بزرگ بود."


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
    if not upload or upload.size > settings.PHOTO_MAX_BYTES:
        return None, None
    head = upload.read(16)
    ext = image_ext(head)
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
