"""
ارسال پیامک. با تنظیم SMS_BACKEND انتخاب می‌شود:
  console   → پیامک واقعی نمی‌فرستد (پیش‌فرض؛ برای تست و برای ارسال دستی از گوشی)
  kavenegar → ارسال واقعی با API کاوه‌نگار
افزودن سرویس دیگر (ملی‌پیامک، sms.ir، ...) یعنی نوشتن یک تابع شبیه _send_kavenegar.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger("crm.sms")


def _backend():
    # فعلاً فقط تعمیرگاه اصلی با پنل پیامک سرور پیامک واقعی می‌فرستد؛ تعمیرگاه‌های دیگر و دمو
    # پیامک را از گوشی خودشان می‌فرستند (تا هزینه پیامک کسی پای دیگری نوشته نشود).
    from .tenancy import current

    return "console" if current() else settings.SMS_BACKEND


def auto_send_enabled():
    return _backend() != "console"


def send_sms(phone, text):
    """(موفق؟, پیام خطا) برمی‌گرداند."""
    backend = _backend()
    if backend == "console":
        logger.info("SMS (console) to %s:\n%s", phone, text)
        return True, ""
    if backend == "kavenegar":
        return _send_kavenegar(phone, text)
    return False, f"unknown SMS_BACKEND: {backend}"


def _send_kavenegar(phone, text):
    key = settings.KAVENEGAR_API_KEY
    if not key:
        return False, "KAVENEGAR_API_KEY is not set"
    url = f"https://api.kavenegar.com/v1/{key}/sms/send.json"
    params = {"receptor": phone, "message": text}
    if settings.SMS_SENDER:
        params["sender"] = settings.SMS_SENDER
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=15) as resp:
            body = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode())
            return False, str(body.get("return", {}).get("message", exc))[:250]
        except (ValueError, AttributeError):
            return False, str(exc)[:250]
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return False, str(exc)[:250]
    status = body.get("return", {}).get("status")
    if status == 200:
        return True, ""
    return False, str(body.get("return", {}).get("message", "unknown error"))[:250]
