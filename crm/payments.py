"""
پرداخت آنلاین پیستون (تمدید اشتراک و بسته پیامک) با درگاه زرین‌پال یا زیبال.

مسیر: صاحب تعمیرگاه در /account/ یا /wallet/ پلن را انتخاب می‌کند → POST /account/pay/ → یک Payment در دیتابیس
پلتفرم ساخته می‌شود و به درگاه می‌رود → درگاه به https://pistonlabs.ir/pay/back/<code>/ برمی‌گرداند → این‌جا از
خود درگاه (سرور به سرور) استعلام می‌شود و اگر پول واقعاً رسیده بود، تمدید/پیامک خودکار اضافه می‌شود.

قانون‌ها:
- مبلغ همیشه از ردیف Payment (و آن هم از Plan) است؛ پارامترهای برگشتی مرورگر فقط شناسه هستند.
- هر پرداخت فقط یک بار اعمال می‌شود (به‌روزرسانی شرطی pending→paid زیر قفل).
- حالت آزمایشی (sandbox) هیچ‌وقت چیزی به حساب تعمیرگاه اضافه نمی‌کند و برای تعمیرگاه‌ها دیده نمی‌شود؛ فقط
  دکمه «پرداخت آزمایشی» پنل از آن استفاده می‌کند.
- مرچنت در site.json روی سرور است، نه در گیت. سرور فقط به اینترنت ایران وصل است؛ هر دو درگاه ایرانی‌اند.
"""
import json
import logging
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.db import transaction
from django.utils import timezone

from . import sitecfg, subscription, tenancy

logger = logging.getLogger("crm.payments")

PROVIDERS = {"zarinpal": "زرین‌پال", "zibal": "زیبال"}
ZARINPAL = {False: "https://payment.zarinpal.com/pg/", True: "https://sandbox.zarinpal.com/pg/"}
ZIBAL = "https://gateway.zibal.ir/"
ZIBAL_TEST_MERCHANT = "zibal"  # مرچنت عمومی حالت آزمایشی زیبال
TEST_AMOUNT = 1000  # تومان؛ دکمه «پرداخت آزمایشی» پنل
TIMEOUT = 20

ZARINPAL_ERRORS = {
    -9: "اطلاعات فرستاده‌شده به درگاه درست نیست",
    -10: "مرچنت یا آی‌پی سرور در زرین‌پال درست نیست",
    -11: "مرچنت زرین‌پال فعال نیست",
    -12: "تلاش بیش از حد؛ کمی بعد دوباره امتحان کنید",
    -15: "درگاه زرین‌پال تعلیق شده است",
    -16: "سطح تأیید حساب زرین‌پال کافی نیست",
    -50: "مبلغ پرداخت با مبلغ سفارش یکی نیست",
    -51: "پرداخت ناموفق بود",
    -52: "خطای غیرمنتظره در درگاه",
    -53: "این پرداخت مال این مرچنت نیست",
    -54: "شناسه پرداخت نامعتبر است",
}
ZARINPAL_RETRY = {-12, -52}  # خطای گذرا: پرداخت در انتظار می‌ماند تا دوباره بررسی شود

ZIBAL_ERRORS = {
    102: "مرچنت زیبال پیدا نشد",
    103: "مرچنت زیبال غیرفعال است",
    104: "مرچنت زیبال نامعتبر است",
    105: "مبلغ کمتر از حد مجاز درگاه است",
    106: "آدرس برگشت نامعتبر است",
    113: "مبلغ بیشتر از سقف درگاه است",
    202: "سفارش پرداخت نشده یا ناموفق بوده است",
    203: "شناسه پرداخت نامعتبر است",
}


class PaymentError(Exception):
    """پیام فارسی برای نشان دادن به کاربر."""


def config():
    return sitecfg.gateway()


def merchant(cfg):
    if cfg["merchant"]:
        return cfg["merchant"]
    return ZIBAL_TEST_MERCHANT if cfg["provider"] == "zibal" and cfg["sandbox"] else ""


def ready(cfg=None):
    """دکمه «پرداخت آنلاین» برای تعمیرگاه‌ها؟ فقط درگاه واقعی و روشن (حالت آزمایشی فقط برای پنل)."""
    cfg = cfg or config()
    return bool(cfg["enabled"] and not cfg["sandbox"] and merchant(cfg))


def can_test(cfg=None):
    cfg = cfg or config()
    return bool(merchant(cfg))


def callback_base(request):
    """آدرس سایت پیستون؛ درگاه همیشه به همین دامنه (که در درگاه ثبت شده) برمی‌گردد."""
    from django.conf import settings

    if not settings.SITE_HOSTS:
        return ""
    return f"{request.scheme}://{settings.SITE_HOSTS[0]}"


def start(base_url, plan=None, account=None, username="", topup=0):
    """پرداخت تازه می‌سازد و آدرس درگاه را برمی‌گرداند.

    plan = تمدید اشتراک؛ topup = شارژ دلخواه کیف پول پیامک (تومان)؛ هیچ‌کدام = پرداخت آزمایشی پنل (۱۰۰۰ تومان).
    تعداد پیامکِ شارژ همین حالا با قیمت فعلی حساب و در ردیف پرداخت ثبت می‌شود (تغییر قیمت بعدی اثری ندارد).
    """
    from .models import OnlinePayment as Payment, Plan

    cfg = config()
    if not merchant(cfg) or not base_url:
        raise PaymentError("پرداخت آنلاین فعلاً فعال نیست.")
    if topup:
        if account is None or cfg["sandbox"] or not cfg["enabled"]:
            raise PaymentError("پرداخت آنلاین فعلاً فعال نیست.")
        unit = sitecfg.sms_price()["unit"]
        if not unit:
            raise PaymentError("قیمت پیامک هنوز تعیین نشده است. با پشتیبانی پیستون تماس بگیرید.")
        if not sitecfg.TOPUP_MIN <= topup <= sitecfg.TOPUP_MAX or topup // unit < 1:
            raise PaymentError("مبلغ شارژ مجاز نیست.")
        fields = {"kind": Plan.KIND_SMS, "plan_name": "شارژ کیف پول پیامک", "months": 0,
                  "sms_count": topup // unit, "amount": topup}
    elif plan is None:
        fields = {"kind": Plan.KIND_PLAN, "plan_name": "پرداخت آزمایشی", "amount": TEST_AMOUNT}
    else:
        if account is None or cfg["sandbox"] or not cfg["enabled"]:
            raise PaymentError("پرداخت آنلاین فعلاً فعال نیست.")
        fields = {"kind": plan.kind, "plan_name": plan.name, "months": plan.months if plan.kind == Plan.KIND_PLAN else 0,
                  "sms_count": plan.sms_count if plan.kind == Plan.KIND_SMS else 0, "amount": plan.price}
    if fields["amount"] <= 0:
        raise PaymentError("مبلغ این پلن صفر است.")
    with tenancy.using(tenancy.PLATFORM):
        pay = Payment.objects.create(account=account, provider=cfg["provider"], sandbox=cfg["sandbox"],
                                     code=secrets.token_urlsafe(18), requested_by=username[:150], **fields)
    shop = account.shop_name if account else "پنل"
    description = f"پیستون - {fields['plan_name']} - {shop}"[:250]
    phone = account.phone if account and re.fullmatch(r"09\d{9}", account.phone or "") else ""
    callback = f"{base_url}/pay/back/{pay.code}/"
    if cfg["provider"] == "zibal":
        token, url, error = _zibal_request(cfg, pay, callback, description, phone)
    else:
        token, url, error = _zarinpal_request(cfg, pay, callback, description, phone)
    with tenancy.using(tenancy.PLATFORM):
        if not token:
            Payment.objects.filter(pk=pay.pk).update(status=Payment.FAILED, error=error[:200])
            logger.warning("Payment request failed (%s): %s", cfg["provider"], error)
            raise PaymentError(f"درگاه پرداخت جواب نداد: {error}")
        Payment.objects.filter(pk=pay.pk).update(token=token[:64])
    # مستقیم به بانک نمی‌رویم: زرین‌پال فقط از دامنه ثبت‌شده (pistonlabs.ir) قبول می‌کند و آن را از Referer
    # می‌فهمد؛ صفحه کوتاه /pay/go/ روی همان دامنه، فقط «https://pistonlabs.ir/» را می‌فرستد (نه زیردامنه تعمیرگاه).
    return f"{base_url}/pay/go/{pay.code}/"


def gateway_url(pay):
    """آدرس صفحه پرداخت بانک برای پرداختی که از درگاه شناسه گرفته است."""
    if pay.provider == "zibal":
        return ZIBAL + "start/" + urllib.parse.quote(pay.token)
    return ZARINPAL[pay.sandbox] + "StartPay/" + urllib.parse.quote(pay.token)


def finish(code, params):
    """برگشت از درگاه: استعلام و اعمال (یک بار). Payment یا None. هر چند بار هم صدا شود امن است."""
    from .models import OnlinePayment as Payment, Plan

    with tenancy.using(tenancy.PLATFORM):
        pay = Payment.objects.select_related("account").filter(code=code).first()
        if pay is None or pay.status != Payment.PENDING or not pay.token:
            return pay
        with tenancy.platform_lock(("pay", pay.code)) as acquired:
            if not acquired:
                return pay  # درخواست دیگری همین الان در حال بررسی است؛ صفحه «در انتظار» نشان می‌دهد
            pay.refresh_from_db()
            if pay.status != Payment.PENDING:
                return pay
            token, paid = _returned(pay.provider, params)
            if token != pay.token:
                _fail(pay, "اطلاعات برگشتی درگاه با این پرداخت جور نیست.")
            elif not paid:
                _fail(pay, "پرداخت انجام نشد یا لغو شد.")
            else:
                cfg = config()
                verify = _zibal_verify if pay.provider == "zibal" else _zarinpal_verify
                ok, ref, card, error, final = verify(cfg, pay)
                if ok:
                    _complete(pay, ref, card)
                elif final:
                    _fail(pay, error)
                else:
                    Payment.objects.filter(pk=pay.pk, status=Payment.PENDING).update(error=error[:200])
                    logger.warning("Payment verify pending (%s): %s", pay.code, error)
        pay = Payment.objects.select_related("account").get(pk=pay.pk)
    if pay.status == Payment.PAID and pay.renewal_id and pay.kind == Plan.KIND_PLAN and pay.account:
        slug = pay.account.slug
        if tenancy.exists(slug):
            subscription.write_state(slug, pay.account.paid_until)
    return pay


def _fail(pay, error):
    from .models import OnlinePayment as Payment

    Payment.objects.filter(pk=pay.pk, status=Payment.PENDING).update(status=Payment.FAILED, error=error[:200])


def _complete(pay, ref, card):
    from .models import OnlinePayment as Payment, RenewalRequest

    now = timezone.now()
    with transaction.atomic():
        taken = Payment.objects.filter(pk=pay.pk, status=Payment.PENDING).update(
            status=Payment.PAID, ref_id=str(ref)[:40], card=str(card)[:30], paid_at=now, error="")
        if not taken or pay.sandbox or pay.account_id is None:
            return  # آزمایشی (sandbox یا دکمه آزمایش پنل): فقط ثبت می‌شود؛ چیزی به حساب کسی اضافه نمی‌شود
        req = RenewalRequest.objects.create(
            account_id=pay.account_id, kind=pay.kind, plan_name=pay.plan_name, months=pay.months,
            sms_count=pay.sms_count, amount=pay.amount, ref_code=str(ref or pay.token)[:40], payer=str(card)[:60],
            paid_on=timezone.localdate(), status=RenewalRequest.APPROVED, requested_by=pay.requested_by,
            decided_by=f"درگاه {PROVIDERS.get(pay.provider, pay.provider)}", decided_at=now, note="پرداخت آنلاین",
        )
        subscription.apply_renewal(req)
        Payment.objects.filter(pk=pay.pk).update(renewal=req)


def _returned(provider, params):
    """(شناسه برگشتی, درگاه گفت موفق؟) از پارامترهای آدرس برگشت."""
    if provider == "zibal":
        return str(params.get("trackId") or ""), str(params.get("success") or "") == "1"
    return str(params.get("Authority") or ""), str(params.get("Status") or "").upper() == "OK"


def _post(url, payload):
    """(پاسخ, خطا). خطای HTTP درگاه هم معمولاً بدنه JSON دارد."""
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "PistonLabs/1.0 (+https://pistonlabs.ir)"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:  # noqa: BLE001
            return None, f"خطای درگاه ({exc.code})"
        if not raw:
            return None, f"خطای درگاه ({exc.code})"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, f"به درگاه وصل نشد: {str(exc)[:120]}"
    try:
        body = json.loads(raw.decode() or "{}")
    except ValueError:
        return None, "پاسخ درگاه قابل خواندن نبود"
    return (body if isinstance(body, dict) else {}), ""


def _rial(pay):
    return int(pay.amount) * 10


# ---------- زرین‌پال (v4) ----------

def _zarinpal_code(body):
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    errors = body.get("errors") if isinstance(body.get("errors"), dict) else {}
    try:
        return data, int(data.get("code") if data.get("code") is not None else errors.get("code"))
    except (TypeError, ValueError):
        return data, None


def _zarinpal_detail(body):
    """توضیح خود زرین‌پال (مثلاً کدام فیلد ایراد دارد)؛ برای -9 تنها راه فهمیدن علت است."""
    errors = body.get("errors") if isinstance(body, dict) and isinstance(body.get("errors"), dict) else {}
    parts = []
    validations = errors.get("validations")
    items = validations if isinstance(validations, list) else [validations] if validations else []
    for item in items:
        if isinstance(item, dict):
            parts += [f"{k}: {v}" for k, v in item.items()]
        elif item:
            parts.append(str(item))
    if not parts and errors.get("message"):
        parts.append(str(errors["message"]))
    detail = "؛ ".join(parts)
    return re.sub(r"[0-9A-Za-z]{8}-[0-9A-Za-z-]{27}", "…", detail)[:160]  # مرچنت در گزارش نیاید


def _zarinpal_error(code, body=None):
    text = f"{ZARINPAL_ERRORS.get(code, 'خطای درگاه')} (کد {code})"
    detail = _zarinpal_detail(body) if body else ""
    return f"{text}: {detail}" if detail else text


def _zarinpal_request(cfg, pay, callback, description, phone):
    base = ZARINPAL[pay.sandbox]
    # همان شکل استاندارد مستندات زرین‌پال: مبلغ به ریال (واحد پیش‌فرض)، بدون فیلدهای اختیاری اضافه
    payload = {"merchant_id": merchant(cfg), "amount": _rial(pay), "callback_url": callback, "description": description}
    if phone:
        payload["metadata"] = {"mobile": phone}
    body, error = _post(base + "v4/payment/request.json", payload)
    if body is None:
        return "", "", error
    data, code = _zarinpal_code(body)
    authority = str(data.get("authority") or "")
    if code == 100 and authority:
        return authority, base + "StartPay/" + urllib.parse.quote(authority), ""
    return "", "", _zarinpal_error(code, body)


def _zarinpal_verify(cfg, pay):
    """(موفق, کد پیگیری, کارت, خطا, قطعی؟)"""
    base = ZARINPAL[pay.sandbox]  # همان جایی که درخواست رفت، حتی اگر تنظیم پنل بعداً عوض شده باشد
    body, error = _post(base + "v4/payment/verify.json",
                        {"merchant_id": merchant(cfg), "amount": _rial(pay), "authority": pay.token})
    if body is None:
        return False, "", "", error, False
    data, code = _zarinpal_code(body)
    if code in (100, 101):  # ۱۰۱ = قبلاً تأیید شده (مثلاً صفحه دوباره باز شد)
        return True, str(data.get("ref_id") or ""), str(data.get("card_pan") or ""), "", True
    return False, "", "", _zarinpal_error(code, body), code not in ZARINPAL_RETRY


# ---------- زیبال ----------

def _zibal_error(result):
    return f"{ZIBAL_ERRORS.get(result, 'خطای درگاه')} (کد {result})"


def _zibal_request(cfg, pay, callback, description, phone):
    payload = {"merchant": merchant(cfg), "amount": _rial(pay), "callbackUrl": callback,
               "description": description, "orderId": pay.code}
    if phone:
        payload["mobile"] = phone
    body, error = _post(ZIBAL + "v1/request", payload)
    if body is None:
        return "", "", error
    track = str(body.get("trackId") or "")
    if str(body.get("result")) == "100" and track:
        return track, ZIBAL + "start/" + urllib.parse.quote(track), ""
    return "", "", _zibal_error(body.get("result"))


def _zibal_verify(cfg, pay):
    track = int(pay.token) if pay.token.isdigit() else pay.token
    body, error = _post(ZIBAL + "v1/verify", {"merchant": merchant(cfg), "trackId": track})
    if body is None:
        return False, "", "", error, False
    result = str(body.get("result"))
    if result in ("100", "201"):  # ۲۰۱ = قبلاً تأیید شده
        amount = body.get("amount")
        if amount is not None and str(amount).isdigit() and int(amount) != _rial(pay):
            return False, "", "", "مبلغ پرداخت با مبلغ سفارش یکی نیست", True
        return True, str(body.get("refNumber") or ""), str(body.get("cardNumber") or ""), "", True
    try:
        code = int(result)
    except ValueError:
        return False, "", "", "پاسخ درگاه قابل خواندن نبود", False
    return False, "", "", _zibal_error(code), True
