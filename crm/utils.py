"""ابزارهای کمکی: اعداد فارسی، شماره موبایل، تاریخ شمسی."""
import datetime
import re

import jdatetime

_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TO_EN = str.maketrans(_FA + _AR, "0123456789" * 2)
_TO_FA = str.maketrans("0123456789", _FA)


def to_en_digits(value):
    """«۰۹۱۲» و «٠٩١٢» را به 0912 تبدیل می‌کند."""
    if value is None:
        return ""
    return str(value).translate(_TO_EN)


def to_fa_digits(value):
    if value is None:
        return ""
    return str(value).translate(_TO_FA)


def normalize_phone(value):
    """
    شماره موبایل ایران را به شکل استاندارد 09xxxxxxxxx برمی‌گرداند.
    اگر معتبر نباشد None برمی‌گرداند.
    """
    digits = re.sub(r"\D", "", to_en_digits(value))
    if digits.startswith("0098"):
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif digits.startswith("9") and len(digits) == 10:
        digits = "0" + digits
    if re.fullmatch(r"09\d{9}", digits):
        return digits
    return None


def parse_int(value):
    """«۱۲,۵۰۰» یا «12500» را به عدد صحیح تبدیل می‌کند؛ خالی → None."""
    digits = re.sub(r"[^\d]", "", to_en_digits(value))
    return int(digits) if digits else None


_THOUSANDS = re.compile(r"[,\u066c\u060c\s]")  # , ٬ ، و فاصله


def parse_int_strict(value):
    """فقط عدد صحیح و مثبت (با رقم فارسی و جداکننده هزارگان). منفی، اعشار یا حروف → None.

    برای فرم‌ها: «۱۲.۵» نباید بی‌صدا «۱۲۵» شود و «-۵۰۰» نباید «۵۰۰».
    """
    text = _THOUSANDS.sub("", to_en_digits(str(value if value is not None else "")))
    return int(text) if re.fullmatch(r"[0-9]+", text) else None


def to_jalali(date):
    if not date:
        return None
    if isinstance(date, datetime.datetime):
        date = date.date()
    return jdatetime.date.fromgregorian(date=date)


def jalali_str(date):
    j = to_jalali(date)
    return to_fa_digits(j.strftime("%Y/%m/%d")) if j else ""


def parse_jalali(value):
    """«۱۴۰۵/۰۹/۲۰» یا «1405-9-20» را به تاریخ میلادی تبدیل می‌کند؛ نامعتبر → None."""
    text = to_en_digits(value).strip()
    match = re.fullmatch(r"(\d{4})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})", text)
    if not match:
        return None
    try:
        return jdatetime.date(*map(int, match.groups())).togregorian()
    except ValueError:
        return None
