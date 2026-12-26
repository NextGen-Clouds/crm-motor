"""ابزارهای کمکی: اعداد فارسی، شماره موبایل، تاریخ شمسی."""
import datetime
import re
from decimal import Decimal, InvalidOperation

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
    digits = re.sub(r"[^0-9]", "", to_en_digits(value))
    return int(digits) if digits and len(digits) <= 18 else None


def parse_decimal(value):
    """متن فایل یا فرم → Decimal؛ نامعتبر یا بیرون از اندازه‌های واقعی (مثل 1e900000000) → None."""
    try:
        number = Decimal(to_en_digits(value).replace(",", "").replace("٬", "").strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() and abs(number.adjusted()) <= 15 else None


def parse_int_strict(value):
    raw = to_en_digits(value).strip()
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:[,٬، ][0-9]{3})+)", raw):
        return None
    digits = re.sub(r"[,٬، ]", "", raw)
    return int(digits) if len(digits) <= 18 else None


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


def parse_day(value, default):
    """روز میلادی از آدرس صفحه (?d=2026-01-31)؛ نامعتبر یا خیلی دور → default."""
    try:
        day = datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return default
    return day if abs((day - default).days) < 3660 else default  # سال ۱ یا ۹۹۹۹ تقویم را می‌شکند


_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
_TEENS = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "یکصد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
_SCALES = ["", "هزار", "میلیون", "میلیارد", "هزار میلیارد"]


def _three(n):
    parts = []
    h, rest = divmod(n, 100)
    if h:
        parts.append(_HUNDREDS[h])
    if 10 <= rest < 20:
        parts.append(_TEENS[rest - 10])
    else:
        t, o = divmod(rest, 10)
        if t:
            parts.append(_TENS[t])
        if o:
            parts.append(_ONES[o])
    return " و ".join(parts)


def num_to_words(value):
    """۱۷۵۰۰۰۰ → «یک میلیون و هفتصد و پنجاه هزار» (برای مبلغ به حروف در فاکتور رسمی)."""
    n = int(value or 0)
    if n == 0:
        return "صفر"
    words, scale = [], 0
    negative = n < 0
    n = abs(n)
    while n and scale < len(_SCALES):
        n, chunk = divmod(n, 1000)
        if chunk:
            words.insert(0, (_three(chunk) + (" " + _SCALES[scale] if _SCALES[scale] else "")).strip())
        scale += 1
    text = " و ".join(words)
    return ("منفی " if negative else "") + text
