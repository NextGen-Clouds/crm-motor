"""
تنظیمات سایت معرفی پیستون (pistonlabs.ir) که از پنل مدیریت عوض می‌شوند؛ فعلاً راه‌های تماس.

مقدار پیش‌فرض از settings.SITE_CONTACT (فایل .env سرور) می‌آید. هر چه در پنل ذخیره شود در یک فایل JSON
کنار دیتابیس پلتفرم (SITE_CONFIG_FILE) می‌ماند و بر پیش‌فرض مقدم است. فایل هر بار خوانده می‌شود
(کوچک است) تا چند پردازش gunicorn همیشه مقدار تازه را ببینند.
"""
import json
import os
import re
import tempfile
from pathlib import Path

from django.conf import settings

CONTACT_KEYS = ("instagram", "whatsapp", "phone", "email")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _load():
    try:
        data = json.loads(Path(settings.SITE_CONFIG_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def contact():
    """راه‌های تماس فعلی (مقادیر خام، مثل piston.labs یا 989121234567)."""
    saved = _load().get("contact") or {}
    base = settings.SITE_CONTACT
    return {k: str(saved[k]) if k in saved else str(base.get(k, "") or "") for k in CONTACT_KEYS}


def clean_contact(data):
    """ورودی فرم پنل را مرتب می‌کند. خروجی: (مقادیر، خطاها)."""
    out, errors = {}, {}
    ig = (data.get("instagram") or "").strip()
    ig = re.sub(r"^(https?://)?(www\.)?instagram\.com/", "", ig).strip("/").lstrip("@")
    if ig and not re.fullmatch(r"[A-Za-z0-9._]{1,30}", ig):
        errors["instagram"] = "آیدی اینستاگرام فقط حروف انگلیسی، عدد، نقطه و _ دارد."
    out["instagram"] = ig
    wa = (data.get("whatsapp") or "").translate(PERSIAN_DIGITS)
    wa = re.sub(r"[\s\-+()]", "", wa)
    if wa.startswith("00"):
        wa = wa[2:]
    if wa.startswith("09"):
        wa = "98" + wa[1:]
    if wa and not re.fullmatch(r"98\d{10}", wa):
        errors["whatsapp"] = "شماره واتساپ را مثل ۰۹۱۲۱۲۳۴۵۶۷ بنویسید."
    out["whatsapp"] = wa
    phone = re.sub(r"[\s\-]", "", (data.get("phone") or "").translate(PERSIAN_DIGITS))
    if phone and not re.fullmatch(r"\+?\d{6,15}", phone):
        errors["phone"] = "شماره تلفن درست نیست."
    out["phone"] = phone
    email = (data.get("email") or "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors["email"] = "ایمیل درست نیست."
    out["email"] = email
    return out, errors


def save_contact(values):
    data = _load()
    data["contact"] = {k: values.get(k, "") for k in CONTACT_KEYS}
    path = Path(settings.SITE_CONFIG_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    # نوشتن در فایل موقت و جابه‌جایی؛ پردازش دیگری هیچ‌وقت فایل نیمه‌نوشته نمی‌بیند
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".site-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
