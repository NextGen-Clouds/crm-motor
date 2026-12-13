import datetime
from urllib.parse import quote

from django import template
from django.utils import timezone

from ..utils import jalali_str, to_fa_digits

register = template.Library()


@register.filter
def jdate(value):
    """تاریخ میلادی → «۱۴۰۵/۰۹/۲۰»"""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value).date()
    return jalali_str(value)


@register.filter
def fa(value):
    """ارقام انگلیسی → فارسی"""
    return to_fa_digits(value)


@register.filter
def money(value):
    """12500000 → «۱۲٬۵۰۰٬۰۰۰»"""
    if value in (None, ""):
        return ""
    return to_fa_digits(f"{int(value):,}".replace(",", "٬"))


@register.filter
def days_from_today(value):
    """فاصله تاریخ تا امروز به‌صورت متن: «۳ روز دیگر»، «امروز»، «۵ روز گذشته»"""
    if not value:
        return ""
    diff = (value - timezone.localdate()).days
    if diff == 0:
        return "امروز"
    if diff > 0:
        return f"{to_fa_digits(diff)} روز دیگر"
    return f"{to_fa_digits(-diff)} روز گذشته"


@register.filter
def is_overdue(value):
    return bool(value) and value < timezone.localdate()


@register.simple_tag
def sms_link(phone, body):
    """لینک باز کردن برنامه پیامک گوشی با متن آماده."""
    return f"sms:{phone}?body={quote(body)}"


STATUS_COLORS = {
    "received": "gray", "approval": "soon", "progress": "info", "parts": "overdue",
    "ready": "ok", "delivered": "gray", "cancelled": "gray",
}


@register.filter
def status_class(status):
    return STATUS_COLORS.get(status, "gray")


@register.filter
def qty(value):
    """1.00 → «۱»، 1.50 → «۱٫۵»"""
    if value in (None, ""):
        return ""
    text = f"{value:f}".rstrip("0").rstrip(".") if "." in f"{value:f}" else f"{value}"
    return to_fa_digits(text.replace(".", "٫"))


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None
