"""
ارسال پیامک.

پنل پیامک پیستون (فراپیامک): یک حساب فراپیامک که در پنل پیستون (pistonlabs.ir/panel/sms/) تنظیم می‌شود
و همه تعمیرگاه‌ها با آن پیامک می‌فرستند. رمزش فقط روی سرور است (SITE_CONFIG_FILE)، نه در گیت.

- هر تعمیرگاه «اعتبار پیامک» خودش را دارد (ShopAccount.sms_credit در دیتابیس پلتفرم) و هر پیامک
  به اندازه تعداد بخش‌هایش از آن کم می‌شود. اگر ارسال نشد، اعتبار برمی‌گردد.
  تعمیرگاه اصلی (کویر) محدودیت اعتبار ندارد. دمو هیچ‌وقت پیامک واقعی نمی‌فرستد.
- اگر برای آن نوع پیامک «کد الگو» تنظیم شده → ارسال با الگو از خط خدماتی (به شماره‌هایی که
  پیامک تبلیغاتی را بسته‌اند هم می‌رسد). متن الگوها پایین همین فایل است (PATTERNS) و ترتیب {0}، {1}، ...
  باید با الگوی ثبت‌شده در فراپیامک یکی باشد.
- وگرنه اگر شماره خط تنظیم شده → متن خود تعمیرگاه از آن خط.

اگر پنل پیستون خاموش باشد، تعمیرگاه اصلی همان تنظیم قدیمی SMS_BACKEND (console / kavenegar) را دارد.
"""
import json
import logging
import math
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.db.models import F

from . import sitecfg, tenancy

logger = logging.getLogger("crm.sms")

FARA_API = "https://rest.payamak-panel.com/api/SendSMS/"

# نوع پیامک → (نام، متن الگو). متغیرها همان ترتیبی است که services.*_sms_args می‌سازد.
# قانون‌های فراپیامک برای الگو:
#   - متن باید با فعل تمام شود (نه با متغیر، لینک یا امضا)؛ امضا وسط «با ... تماس بگیرید» می‌آید.
#   - شماره کارت یا حساب در الگو ممنوع است.
#   - لینک نباید داخل متغیر باشد؛ «لینک سایت» در متن ثابت است ({site}/j/) و متغیر فقط کد کوتاه است (crm/shortlinks.py).
# {site} موقع نشان دادن/شمردن با دامنه سایت عوض می‌شود (pattern_text).
PATTERNS = {
    "intake": ("پذیرش موتور",
               "سلام {0}\nموتور {1} در {2} با شماره کار {3} پذیرش شد.\nوضعیت تعمیر را در {site}/j/{4} ببینید."),
    "estimate": ("برآورد هزینه",
                 "سلام {0}\nبرآورد هزینه تعمیر {1}، {2} تومان است.\n"
                 "برای تأیید به {site}/j/{3} بروید یا با {4} تماس بگیرید."),
    "ready": ("آماده تحویل",
              "سلام {0}\n{1} شما آماده تحویل است و مبلغ قابل پرداخت {2} تومان است.\n"
              "فاکتور را در {site}/j/{3} ببینید و برای تحویل با {4} هماهنگ کنید."),
    "reminder": ("یادآوری سرویس",
                 "سلام {0}\nوقت {1} برای {2} رسیده است.\nکد شما {3} است؛ برای نوبت با {4} تماس بگیرید."),
    # فراپیامک: شماره کارت/حساب در الگو ممنوع است؛ راه پرداخت را خود تعمیرگاه تلفنی می‌گوید
    "debt": ("یادآوری بدهی",
             "سلام {0}\nمانده حساب شما در {1}، {2} تومان است.\nبرای تسویه با {3} تماس بگیرید."),
    "appointment": ("نوبت",
                    "سلام {0}\nنوبت شما در {1} روز {2} ساعت {3} است.\nبرای تغییر نوبت با {4} تماس بگیرید."),
    "recommendation": ("پیشنهاد تعمیر",
                       "سلام {0}\nدفعه قبل پیشنهاد کردیم «{1}» برای {2} انجام شود.\nبرای نوبت با {3} تماس بگیرید."),
    "otp": ("کد تأیید", "کد تأیید شما در پیستون {0} است."),
    # پیامک پیگیری خود پیستون به صاحب تعمیرگاهی که ثبت‌نام کرده ولی هنوز کاری ثبت نکرده (crm/followups.py)
    "welcome1": ("پیگیری ثبت‌نام: شروع کار",
                 "سلام {0}\nتعمیرگاه {1} در پیستون آماده است.\n"
                 "از {site}/login با شماره خودتان وارد شوید و اولین موتور را پذیرش کنید."),
    "welcome2": ("پیگیری ثبت‌نام: کمک",
                 "سلام {0}\nاگر برای شروع کار با پیستون سؤال یا مشکلی دارید، با پشتیبانی پیستون {1} تماس بگیرید."),
}
# پیامک‌هایی که از اعتبار تعمیرگاه کم نمی‌شوند و در سابقه کیف پول نمی‌آیند (هزینه با خود پیستون)
FREE_KINDS = {"otp", "welcome1", "welcome2"}
# الگوهایی که یک متغیرشان کد لینک کوتاه است (شماره همان متغیر)
LINK_VAR = {"intake": 4, "estimate": 3, "ready": 3}

# کدهای شناخته‌شده پاسخ فراپیامک؛ بقیه با همان متن خود فراپیامک نشان داده می‌شوند
FARA_ERRORS = {
    "0": "نام کاربری یا رمز پنل پیامک اشتباه است",
    "2": "اعتبار حساب فراپیامک کافی نیست",
    "35": "شماره گیرنده در فهرست سیاه مخابرات است",
}

NO_CREDIT = "اعتبار پیامک تعمیرگاه تمام شده است. از صفحه «اشتراک پیستون» اعتبار بخرید."


# ---------- شمردن بخش‌های پیامک ----------

def parts(text):
    """تعداد بخش‌های پیامک فارسی: تا ۷۰ نویسه یک پیامک، بیشتر از آن هر ۶۷ نویسه یک بخش."""
    n = len(text or "")
    return 1 if n <= 70 else math.ceil(n / 67)


def _arg(value):
    # «؛» جداکننده متغیرهاست؛ خط تازه هم در متغیر الگو مجاز نیست
    text = " ".join(str(value if value is not None else "").replace(";", "،").split())
    return text[:100] or "-"


def pattern_text(kind):
    """متن الگو همان‌طور که باید در فراپیامک ثبت شود (با دامنه سایت به جای {site})."""
    from .shortlinks import site_domain

    return PATTERNS[kind][1].replace("{site}", site_domain() or "pistonlabs.ir")


def var_count(kind):
    return len(set(re.findall(r"\{(\d+)\}", PATTERNS[kind][1])))


def render_pattern(kind, args):
    text = pattern_text(kind)
    for i, value in enumerate(args):
        text = text.replace("{%d}" % i, value)
    return text


# ---------- این تعمیرگاه با چه چیزی پیامک می‌فرستد؟ ----------

def _panel(cfg=None):
    cfg = cfg if cfg is not None else sitecfg.sms()
    if cfg["enabled"] and cfg["username"] and cfg["password"] and (cfg["sender"] or cfg["bodies"]):
        return cfg
    return None


def mode():
    """'panel' (فراپیامک پیستون)، 'kavenegar' (تنظیم قدیمی تعمیرگاه اصلی) یا 'console' (ارسال از گوشی)."""
    slug = tenancy.current()
    if slug in (tenancy.DEMO, tenancy.PLATFORM):
        return "console"
    if _panel():
        return "panel"
    if slug is None:
        return settings.SMS_BACKEND
    return "console"


def credit():
    """اعتبار پیامک این تعمیرگاه. None یعنی بی‌محدودیت (تعمیرگاه اصلی)."""
    slug = tenancy.current()
    if slug is None:
        return None
    if slug in (tenancy.DEMO, tenancy.PLATFORM) or not tenancy.platform_ready():
        return 0
    from .models import ShopAccount

    with tenancy.using(tenancy.PLATFORM):
        return ShopAccount.objects.filter(slug=slug).values_list("sms_credit", flat=True).first() or 0


def can_send(kind=None):
    """آیا پیامک (از این نوع) خودکار از سرور می‌رود؟ نه یعنی از گوشی خود تعمیرگاه فرستاده شود."""
    m = mode()
    if m == "console":
        return False
    if m != "panel":
        return True
    cfg = _panel()
    if kind and not (cfg["sender"] or cfg["bodies"].get(kind)):
        return False
    left = credit()
    return left is None or left > 0


def auto_send_enabled(kind="reminder"):
    return can_send(kind)


def status():
    """برای نشان دادن در تنظیمات تعمیرگاه."""
    m = mode()
    cfg = _panel() if m == "panel" else None
    return {
        "mode": m,
        "credit": credit() if m == "panel" else None,
        "unlimited": tenancy.current() is None,
        "pattern_labels": [f"«{PATTERNS[k][0]}»" for k in ("intake", "ready", "reminder")
                           if cfg and cfg["bodies"].get(k)],
        "free_text": bool(cfg and cfg["sender"]),
    }


# ---------- اعتبار هر تعمیرگاه (دیتابیس پلتفرم) ----------

def _charge(slug, count):
    from .models import ShopAccount

    with tenancy.using(tenancy.PLATFORM):
        return ShopAccount.objects.filter(slug=slug, sms_credit__gte=count).update(
            sms_credit=F("sms_credit") - count) == 1


def _refund(slug, count):
    from .models import ShopAccount

    with tenancy.using(tenancy.PLATFORM):
        ShopAccount.objects.filter(slug=slug).update(sms_credit=F("sms_credit") + count)


# ---------- ارسال ----------

def send(phone, text, kind=None, args=None):
    """
    (موفق؟, پیام خطا) برمی‌گرداند.
    text = متن خود تعمیرگاه (برای خط اختصاصی یا ارسال از گوشی)؛ args = متغیرهای الگوی همان نوع.
    """
    if tenancy.is_disabled(tenancy.current()):
        return False, "تعمیرگاه غیرفعال است."
    m = mode()
    if m == "console":
        logger.info("SMS (console) to %s:\n%s", phone, text)
        return True, ""
    if m == "kavenegar":
        return _send_kavenegar(phone, text)
    if m != "panel":
        return False, f"unknown SMS_BACKEND: {m}"
    cfg = _panel()
    body = cfg["bodies"].get(kind) if kind in PATTERNS and args is not None else None
    if body:
        values = [_arg(a) for a in args]
        shown = render_pattern(kind, values)
    elif cfg["sender"]:
        shown = text
    else:
        return False, "برای این نوع پیامک کد الگو تنظیم نشده است."
    cost = parts(shown)
    slug = tenancy.current()
    paid = slug is not None and kind not in FREE_KINDS  # کد ورود را پیستون می‌دهد، نه اعتبار تعمیرگاه
    if paid and not _charge(slug, cost):
        _log(phone, kind, cost, False, NO_CREDIT)
        return False, NO_CREDIT
    if body:
        ok, error = _fara_send(cfg, "BaseServiceNumber", {"text": ";".join(values), "to": phone, "bodyId": int(body)})
    else:
        ok, error = _fara_send(cfg, "SendSMS", {"to": phone, "from": cfg["sender"], "text": text, "isFlash": False})
    if not ok and paid:
        _refund(slug, cost)
    if not ok:
        logger.warning("SMS failed (%s): %s", kind or "text", error)
    if kind not in FREE_KINDS:
        _log(phone, kind, cost, ok, error)
    return ok, error


def otp_ready():
    """ورود با کد پیامکی ممکن است؟ فقط با پنل پیامک پیستون و الگوی «کد تأیید» (خط خدماتی)."""
    if mode() != "panel":
        return False
    cfg = _panel()
    return bool(cfg and cfg["bodies"].get("otp"))


def signup_code_ready():
    """کد تأیید ثبت‌نام از سایت اصلی ممکن است؟ (پنل فراپیامک با الگوی «کد تأیید»؛ یا محیط آزمایشی بدون پنل)"""
    cfg = _panel()
    if cfg is not None:
        return bool(cfg["bodies"].get("otp"))
    return settings.SMS_BACKEND == "console" and settings.DEBUG


def send_signup_code(phone, code):
    """کد تأیید ثبت‌نام، از سایت اصلی (پلتفرم) با الگوی «کد تأیید». هزینه با پیستون؛ در کیف پول هیچ تعمیرگاهی نیست."""
    cfg = _panel()
    if cfg is None:
        if settings.SMS_BACKEND == "console" and settings.DEBUG:
            logger.info("SMS (console) signup code to %s: %s", phone, code)
            return True, ""
        return False, "پنل پیامک تنظیم نیست."
    body = cfg["bodies"].get("otp")
    if not body:
        return False, "الگوی «کد تأیید» در پنل پیامک تنظیم نیست."
    ok, error = _fara_send(cfg, "BaseServiceNumber", {"text": _arg(code), "to": phone, "bodyId": int(body)})
    if not ok:
        logger.warning("signup code SMS failed: %s", error)
    return ok, error


def _log(phone, kind, cost, ok, error):
    """سابقه همین تعمیرگاه (دیتابیس خودش) برای «کیف پول پیامک». خطای ثبت سابقه، ارسال را خراب نمی‌کند."""
    from django.db import transaction

    from .models import SmsLog

    if tenancy.current() == tenancy.PLATFORM:  # پیامک آزمایشی/کد ورود پنل؛ کیف پول تعمیرگاهی ندارد
        return
    try:
        with transaction.atomic():  # savepoint: اگر داخل تراکنش دیگری صدا شد، خرابی این‌جا آن را خراب نکند
            SmsLog.objects.create(phone=str(phone)[:20], kind=kind or "", parts=cost, ok=ok, error=(error or "")[:200])
    except Exception:  # noqa: BLE001
        logger.exception("SMS log not saved")


def send_sms(phone, text):
    """سازگاری با کد قدیمی: متن آزاد."""
    return send(phone, text)


def send_test(phone, kind=None):
    """پیامک آزمایشی از پنل پیستون (از اعتبار هیچ تعمیرگاهی کم نمی‌شود)."""
    cfg = _panel()
    if cfg is None:
        return False, "پنل پیامک روشن نیست یا تنظیماتش کامل نیست."
    if kind and cfg["bodies"].get(kind):
        values = ["12345"] if kind == "otp" else ["پیستون"] * var_count(kind)
        if kind in LINK_VAR:
            values[LINK_VAR[kind]] = "test1234"
        return _fara_send(cfg, "BaseServiceNumber", {"text": ";".join(values), "to": phone, "bodyId": int(cfg["bodies"][kind])})
    if not cfg["sender"]:
        return False, "شماره خط تنظیم نشده؛ یک نوع الگو را برای آزمایش انتخاب کنید."
    return _fara_send(cfg, "SendSMS", {"to": phone, "from": cfg["sender"], "text": "پیامک آزمایشی پیستون", "isFlash": False})


# ---------- فراپیامک ----------

def _fara_post(cfg, method, payload):
    """(پاسخ, خطا). پاسخ فراپیامک: {"Value": ..., "RetStatus": ..., "StrRetStatus": ...}"""
    data = json.dumps({"username": cfg["username"], "password": cfg["password"], **payload}).encode()
    req = urllib.request.Request(FARA_API + method, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # داخل درخواست کاربر است؛ زیاد منتظر نماند
            body = json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return None, f"سرور پیامک خطا داد ({exc.code})"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, f"به سرور پیامک وصل نشد: {str(exc)[:150]}"
    except ValueError:
        return None, "پاسخ سرور پیامک قابل خواندن نبود"
    return (body if isinstance(body, dict) else {"Value": body}), ""


def _fara_error(body):
    value = str(body.get("Value", "")).strip()
    raw = str(body.get("StrRetStatus") or "").strip()
    text = FARA_ERRORS.get(value) or (raw if raw.lower() not in ("", "ok") else "ارسال نشد")
    return f"{text} (کد {value or body.get('RetStatus')})"[:250]


def _fara_send(cfg, method, payload):
    body, error = _fara_post(cfg, method, payload)
    if body is None:
        return False, error
    value = str(body.get("Value", "")).strip()
    # موفق: RetStatus=1 و Value شناسه پیامک (عدد بلند). عددهای کوتاه یا منفی کد خطا هستند.
    if str(body.get("RetStatus")) == "1" and value.isdigit() and len(value) >= 5:
        return True, ""
    return False, _fara_error(body)


def fara_credit(cfg=None):
    """اعتبار حساب فراپیامک (برای پنل پیستون). (عدد یا None, خطا)"""
    cfg = cfg or sitecfg.sms()
    if not (cfg["username"] and cfg["password"]):
        return None, ""
    body, error = _fara_post(cfg, "GetCredit", {})
    if body is None:
        return None, error
    if str(body.get("RetStatus")) != "1":
        return None, _fara_error(body)
    try:
        return float(body.get("Value")), ""
    except (TypeError, ValueError):
        return None, _fara_error(body)


# ---------- کاوه‌نگار (تنظیم قدیمی تعمیرگاه اصلی) ----------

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
