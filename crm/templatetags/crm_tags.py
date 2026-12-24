import datetime
from urllib.parse import quote

from django import template
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import format_html

from ..utils import jalali_str, to_fa_digits

register = template.Library()


@register.simple_tag(takes_context=True)
def osta_config(context):
    from ..osta import public_config

    return public_config(context)


@register.filter
def jdate(value):
    """تاریخ میلادی → «۱۴۰۵/۰۹/۲۰»"""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value).date()
    return jalali_str(value)


@register.simple_tag
def jyear():
    """سال شمسی امروز با رقم فارسی، مثلاً «۱۴۰۵»"""
    import jdatetime

    return to_fa_digits(jdatetime.date.fromgregorian(date=timezone.localdate()).year)


@register.filter
def fa(value):
    """ارقام انگلیسی → فارسی"""
    if isinstance(value, float):
        value = f"{value:g}".replace(".", "٫")
    return to_fa_digits(value)


@register.filter
def money(value):
    """12500000 → «۱۲٬۵۰۰٬۰۰۰»"""
    if value in (None, ""):
        return ""
    number = int(value)
    text = to_fa_digits(f"{abs(number):,}".replace(",", "٬"))
    # منفی: علامت منفی سمت چپ عدد، داخل یک بخش چپ‌به‌راست تا در متن فارسی جابه‌جا نشود
    return f"\u2066\u2212{text}\u2069" if number < 0 else text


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
    "received": "slate", "approval": "amber", "progress": "blue", "parts": "rose",
    "ready": "green", "delivered": "gray", "cancelled": "gray",
}

STATUS_ICONS = {
    "received": "file", "approval": "hourglass", "progress": "wrench", "parts": "box",
    "ready": "check-circle", "delivered": "check", "cancelled": "x",
}


@register.filter
def status_icon(status):
    return STATUS_ICONS.get(status, "file")


@register.simple_tag
def icon(name, cls=""):
    """آیکن از فایل icons.svg"""
    return format_html(
        '<svg class="i {}" aria-hidden="true"><use href="{}#{}"></use></svg>',
        cls, static("crm/icons.svg"), name,
    )


@register.filter
def mmss(seconds):
    """مدت صدا: ۷۵ ← «۱:۱۵»"""
    seconds = int(seconds or 0)
    return to_fa_digits(f"{seconds // 60}:{seconds % 60:02d}")


@register.filter
def initial(value):
    """حرف اول نام برای آواتار"""
    text = str(value or "").strip()
    return text[:1] if text else "؟"


@register.filter
def avatar(value):
    """رنگ ثابت برای هر نام/شماره (۱ تا ۸)"""
    text = str(value or "")
    return sum(map(ord, text)) % 8 + 1


@register.filter
def neg(value):
    try:
        return -value
    except TypeError:
        return value


@register.filter
def absval(value):
    try:
        return abs(value)
    except TypeError:
        return value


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


@register.filter
def jlong(value):
    """تاریخ → «شنبه ۲۲ آذر ۱۴۰۵»"""
    import jdatetime

    if not value:
        return ""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value).date()
    j = jdatetime.date.fromgregorian(date=value)
    return to_fa_digits(f"{j.j_weekdays_fa[j.weekday()]} {j.day} {j.j_months_fa[j.month - 1]} {j.year}")


@register.filter
def jday(value):
    """تاریخ → «۲۲ آذر»"""
    import jdatetime

    if not value:
        return ""
    j = jdatetime.date.fromgregorian(date=value)
    return to_fa_digits(f"{j.day} {j.j_months_fa[j.month - 1]}")


@register.filter
def jdm(value):
    """تاریخ → «۹/۲۲» برای محور نمودار"""
    import jdatetime

    if not value:
        return ""
    j = jdatetime.date.fromgregorian(date=value)
    return to_fa_digits(f"{j.month}/{j.day}")


@register.filter
def short_money(value):
    """۱۲۵۰۰۰۰۰ → «۱۲٫۵ م» برای نمایش جمع‌وجور"""
    try:
        v = int(value or 0)
    except (TypeError, ValueError):
        return ""
    if abs(v) >= 1_000_000_000:
        text = f"{v / 1_000_000_000:.1f}".rstrip("0").rstrip(".") + " میلیارد"
    elif abs(v) >= 1_000_000:
        text = f"{v / 1_000_000:.1f}".rstrip("0").rstrip(".") + " میلیون"
    elif abs(v) >= 1000:
        text = f"{v / 1000:.0f} هزار"
    else:
        text = str(v)
    return to_fa_digits(text.replace(".", "٫"))


@register.filter
def addclass(field, css):
    """{{ form.field|addclass:"switch" }}"""
    existing = field.field.widget.attrs.get("class", "")
    return field.as_widget(attrs={"class": f"{existing} {css}".strip()})


@register.filter
def card4(value):
    """شماره کارت ۱۶ رقمی → چهارتا چهارتا"""
    digits = "".join(c for c in str(value or "") if c.isdigit())
    return " ".join(digits[i:i + 4] for i in range(0, 16, 4)) if len(digits) == 16 else value


@register.filter
def named(field, label):
    """فیلد جدولی (برچسبش روی کامپیوتر پنهان است): نامش برای صفحه‌خوان می‌ماند؛ تیک‌ها کلید (switch) می‌شوند."""
    attrs = {"aria-label": label}
    if getattr(field.field.widget, "input_type", "") == "checkbox":
        attrs["class"] = f"{field.field.widget.attrs.get('class', '')} switch".strip()
    return field.as_widget(attrs=attrs)


@register.filter
def bike(motorcycle):
    """«Kavir S2 170 · ۱۲۳-۴۵۶۷۸»: کد مدل لاتین می‌ماند، پلاک فارسی می‌شود."""
    if not motorcycle:
        return ""
    title = motorcycle.title or "موتور"
    return f"{title} · {to_fa_digits(motorcycle.plate)}" if motorcycle.plate else title
