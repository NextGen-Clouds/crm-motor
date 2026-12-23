"""
ورود با کد پیامکی (OTP) به هر تعمیرگاه: موبایل → کد ۵ رقمی با الگوی «کد تأیید» فراپیامک → ورود.

- فقط حساب‌هایی که نام کاربری‌شان شماره موبایل است (صاحب تعمیرگاه از ثبت‌نام). بقیه با رمز.
- پاسخ برای شماره‌ای که حساب ندارد همان پاسخ همیشگی است (کسی نفهمد کدام شماره حساب دارد).
- محدودیت: هر کد ۳ دقیقه و ۵ بار امتحان؛ ارسال دوباره بعد از ۶۰ ثانیه؛ هر شماره ۵ و هر آی‌پی ۱۰ ارسال در ساعت.
  کد اشتباه هم مثل رمز اشتباه در شمارنده قفل ورود همین دستگاه حساب می‌شود.
- کد فقط به‌صورت hash در کش است (کش فایلی مشترک بین پردازه‌ها؛ کلید با آدرس تعمیرگاه).
- هزینه پیامک با پیستون است (sms.FREE_KINDS)، نه اعتبار تعمیرگاه.
"""
import secrets

from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils.crypto import constant_time_compare, salted_hmac

from . import sms
from .auth import client_ip
from .utils import normalize_phone, to_en_digits, to_fa_digits

CODE_TTL = 3 * 60
RESEND_WAIT = 60
MAX_TRIES = 5
PHONE_SENDS_PER_HOUR = 5
IP_SENDS_PER_HOUR = 10


def clean_phone(raw):
    phone = normalize_phone(to_en_digits(raw or "").strip())
    return phone if phone and len(phone) == 11 and phone.startswith("09") and phone.isdigit() else ""


def _key(request, kind, value):
    return f"otp:{kind}:{request.get_host()}:{value}"


def _hash(phone, code):
    return salted_hmac("piston.otp", f"{phone}:{code}").hexdigest()


def find_user(phone):
    """حساب فعالی که نام کاربری‌اش همین موبایل است (با رقم انگلیسی یا فارسی)."""
    return User.objects.filter(username__in=[phone, to_fa_digits(phone)], is_active=True).first()


def _bump(key, ttl):
    count = (cache.get(key) or 0) + 1
    cache.set(key, count, ttl)
    return count


def send_code(request, phone):
    """(فرستاده شد؟, پیام). برای شماره بدون حساب هم «فرستاده شد» می‌گوید ولی پیامکی نمی‌رود."""
    wait_key = _key(request, "wait", phone)
    if cache.get(wait_key):
        return False, "کد قبلی تازه فرستاده شده. یک دقیقه صبر کنید و دوباره بزنید."
    if _bump(_key(request, "phone", phone), 3600) > PHONE_SENDS_PER_HOUR or \
            _bump(_key(request, "ip", client_ip(request)), 3600) > IP_SENDS_PER_HOUR:
        return False, "تعداد درخواست کد زیاد شد. کمی بعد دوباره امتحان کنید یا با رمز وارد شوید."
    cache.set(wait_key, 1, RESEND_WAIT)
    user = find_user(phone)
    if user is None:
        return True, ""
    code = f"{secrets.randbelow(100000):05d}"
    ok, _error = sms.send(phone, sms.render_pattern("otp", [code]), "otp", [code])
    if not ok:
        cache.delete(wait_key)
        return False, "ارسال پیامک الان ممکن نشد. با رمز وارد شوید یا کمی بعد دوباره امتحان کنید."
    cache.set(_key(request, "code", phone), {"h": _hash(phone, code), "user": user.pk, "tries": 0}, CODE_TTL)
    return True, ""


def check_code(request, phone, code):
    """(کاربر یا None, پیام خطا)"""
    key = _key(request, "code", phone)
    data = cache.get(key)
    code = to_en_digits(code or "").strip()
    if not data:
        return None, "کد منقضی شده یا درست نیست. دوباره کد بگیرید."
    data["tries"] += 1
    if data["tries"] > MAX_TRIES:
        cache.delete(key)
        return None, "چند بار کد اشتباه زده شد. دوباره کد بگیرید."
    if not (len(code) == 5 and code.isdigit() and constant_time_compare(_hash(phone, code), data["h"])):
        cache.set(key, data, CODE_TTL)
        return None, "کد درست نیست."
    cache.delete(key)
    # اگر نام کاربری در همین چند دقیقه عوض شده، کدی که به موبایل قبلی رفته دیگر کسی را وارد نمی‌کند
    user = User.objects.filter(pk=data["user"], username__in=[phone, to_fa_digits(phone)], is_active=True).first()
    return user, "" if user else "این حساب غیرفعال است."


# ---------- تأیید موبایل در ثبت‌نام ----------

SIGNUP_CODE_TTL = 5 * 60
SIGNUP_PHONE_SENDS_PER_HOUR = 3


def send_signup_code(request, phone):
    """(فرستاده شد؟, پیام). کد ۵ رقمی برای تأیید موبایل قبل از ساخت تعمیرگاه؛ هزینه با پیستون."""
    wait_key = _key(request, "signup-wait", phone)
    if cache.get(wait_key):
        return False, "کد تازه فرستاده شده. یک دقیقه صبر کنید و دوباره بزنید."
    if _bump(_key(request, "signup-phone", phone), 3600) > SIGNUP_PHONE_SENDS_PER_HOUR or \
            _bump(_key(request, "signup-ip", client_ip(request)), 3600) > IP_SENDS_PER_HOUR:
        return False, "تعداد درخواست کد زیاد شد. یک ساعت دیگر دوباره امتحان کنید یا به پشتیبانی پیام بدهید."
    if not sms.signup_code_ready():
        return False, "ارسال کد تأیید الان ممکن نیست. کمی بعد دوباره امتحان کنید یا به پشتیبانی پیام بدهید."
    cache.set(wait_key, 1, RESEND_WAIT)
    code = f"{secrets.randbelow(100000):05d}"
    ok, _error = sms.send_signup_code(phone, code)
    if not ok:
        cache.delete(wait_key)
        return False, "پیامک کد تأیید نرفت. کمی بعد دوباره امتحان کنید یا به پشتیبانی پیام بدهید."
    cache.set(_key(request, "signup-code", phone), {"h": _hash(phone, code), "tries": 0}, SIGNUP_CODE_TTL)
    return True, ""


def check_signup_code(request, phone, code):
    """'' اگر کد درست است؛ وگرنه پیام خطا. هر کد ۵ بار امتحان."""
    key = _key(request, "signup-code", phone)
    data = cache.get(key)
    code = to_en_digits(code or "").strip()
    if not data:
        return "کد منقضی شده. «ارسال دوباره کد» را بزنید."
    data["tries"] += 1
    if data["tries"] > MAX_TRIES:
        cache.delete(key)
        return "چند بار کد اشتباه زده شد. «ارسال دوباره کد» را بزنید."
    if not (len(code) == 5 and code.isdigit() and constant_time_compare(_hash(phone, code), data["h"])):
        cache.set(key, data, SIGNUP_CODE_TTL)
        return "کد درست نیست؛ همان ۵ رقمی را که پیامک شد بنویسید."
    cache.delete(key)
    return ""
