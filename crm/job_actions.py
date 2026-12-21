"""کارهای مشترک روی کارت کار، برای صفحه‌های وب و API اپ اندروید.

هر تابع خود کار را انجام می‌دهد و در «چه کسی چه کرد» ثبت می‌کند؛ پیام نمایش به کاربر با صدا زننده است
(وب: messages، اپ: JSON). این‌طوری رفتار وب و اپ یکی می‌ماند.
"""
import datetime

from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone

from . import activity, services, sms
from .models import CashClosing, Payment, Reminder, ShopSettings, Visit
from .permissions import can, is_owner


def _url(visit):
    return reverse("crm:job_detail", args=[visit.pk])


def public_link(request, visit):
    return request.build_absolute_uri(reverse("crm:public_job", args=[visit.token.hex]))


def job_sms(request, visit, kind):
    """پیامک خودکار «پذیرش» یا «آماده تحویل» اگر روشن و ممکن است. None یعنی فرستاده نشد/لازم نبود."""
    shop = ShopSettings.load()
    customer = visit.customer
    wanted = shop.auto_intake_sms if kind == "intake" else shop.auto_status_sms
    if not (wanted and customer.sms_consent and customer.phone and sms.can_send(kind)):
        return None
    return send_job_sms(request, visit, kind, shop)


def send_job_sms(request, visit, kind, shop=None):
    """فرستادن پیامک یک کار از سرور. خروجی: {"label", "ok", "error"}"""
    from . import shortlinks

    shop = shop or ShopSettings.load()
    customer = visit.customer
    # لینک کوتاه pistonlabs.ir/j/<کد>: فراپیامک لینک داخل متغیر الگو را قبول نمی‌کند (crm/shortlinks.py)
    code = shortlinks.code_for(visit.token.hex)
    link = shortlinks.url_for(code, request.scheme) if code else public_link(request, visit)
    text = services.job_message(visit, kind, link, shop)
    args = services.job_sms_args(visit, kind, code, shop) if code else None
    ok, error = sms.send(customer.phone, text, kind, args)
    return {"label": sms.PATTERNS[kind][0], "ok": ok, "error": error}


MONEY_FIELDS = ("estimate", "deposit", "total_price", "paid")


def intake_data(user, data):
    """داده فرم پذیرش. کاربری که «مبلغ‌ها و دریافت پول» برایش باز نیست، مبلغ و پرداختی ثبت نمی‌کند (قیمت از تعرفه)."""
    if can(user, "prices"):
        return data
    data = data.copy()
    for key in MONEY_FIELDS:
        data.pop(key, None)
    return data


def record_intake(request, visit, deposit=None, offline_note=""):
    customer = visit.customer
    url = _url(visit)
    activity.record(
        request, activity.JOB,
        f"پذیرش موتور: کار #{visit.no} – {customer.full_name or customer.phone}{offline_note}",
        url=url, visit=visit,
    )
    if deposit:
        activity.record(
            request, activity.MONEY,
            f"بیعانه {deposit.get_method_display()} از {customer.full_name or customer.phone} برای کار #{visit.no}",
            amount=deposit.amount, url=url, visit=visit,
        )


def edit_job(request, visit, form):
    """form = JobEditForm معتبر روی همین کار. ذخیره + ثبت در «چه کسی چه کرد» (وب و اپ)."""
    from .models import ShopSettings

    # مقدار قبل از ویرایش: ModelForm موقع اعتبارسنجی مقدار تازه را روی visit گذاشته است
    old_discount, old_warranty = form.initial.get("discount") or 0, form.initial.get("warranty_days")
    form.save()
    visit.recalc()
    url = _url(visit)
    if visit.discount != old_discount:
        activity.record(
            request, activity.MONEY,
            f"تخفیف کار #{visit.no}: از {activity.toman(old_discount)} به {activity.toman(visit.discount)}",
            amount=visit.discount, url=url, visit=visit, sensitive=visit.discount > old_discount,
        )
    if visit.warranty_days != old_warranty:
        days = "پیش‌فرض مغازه" if visit.warranty_days is None else f"{visit.warranty_days} روز"
        activity.record(
            request, activity.JOB, f"گارانتی کار #{visit.no}: {days}", url=url, visit=visit,
            sensitive=(visit.warranty_days or 0) > ShopSettings.load().warranty_days,
        )
    others = [form.fields[f].label for f in form.changed_data if f not in ("discount", "warranty_days")]
    if others:
        activity.record(request, activity.JOB, f"ویرایش کار #{visit.no}: {'، '.join(others)}", url=url, visit=visit)


def record_quick(request, visit):
    """ثبت سریع سرویس؛ خروجی: آیا این مشتری با پیامک یادآوری برگشته است."""
    customer = visit.motorcycle.customer
    activity.record(
        request, activity.JOB, f"سرویس سریع: کار #{visit.no} – {customer.full_name or customer.phone}",
        amount=visit.total_price, url=_url(visit), visit=visit,
    )
    return visit.attributed_reminders.filter(status=Reminder.STATUS_SENT).exists()


def change_status(request, visit, status, consumed=()):
    """وضعیت تازه (بدون بررسی دسترسی؛ صدا زننده بررسی می‌کند). خروجی: وضعیت قبلی."""
    previous = visit.status
    visit.set_status(status, consumed=list(consumed))
    activity.record(
        request, activity.JOB,
        f"وضعیت کار #{visit.no}: از «{dict(Visit.STATUS_CHOICES)[previous]}» به «{visit.get_status_display()}»",
        url=_url(visit), visit=visit,
        sensitive=status == Visit.STATUS_CANCELLED or previous == Visit.STATUS_DELIVERED,
    )
    return previous


def status_problem(user, visit, status):
    """متن خطا اگر این کاربر نمی‌تواند وضعیت را عوض کند؛ وگرنه ''."""
    if status not in dict(Visit.STATUS_CHOICES):
        return "وضعیت نامعتبر است."
    if visit.status in (Visit.STATUS_DELIVERED, Visit.STATUS_CANCELLED) and not is_owner(user):
        return "فقط مدیر می‌تواند کارت بسته را تغییر دهد."
    if status == Visit.STATUS_CANCELLED and visit.paid and not is_owner(user):
        return "لغو کار دارای پرداخت فقط با مدیر است."
    return ""


def locked(user, visit, allow_payment=False):
    """کارت قفل است؟ (لغو شده، یا تحویل‌شده و کاربر مدیر نیست)"""
    return visit.status == Visit.STATUS_CANCELLED or (
        visit.status == Visit.STATUS_DELIVERED and not allow_payment and not is_owner(user)
    )


LOCKED_TEXT = "ویرایش این کارت بسته است. با مدیر تعمیرگاه هماهنگ کنید."


def add_line(request, visit, form):
    """form = JobLineForm معتبر. خروجی: (ردیف, هشدار یا '')"""
    line = form.save(visit)
    reference = (
        line.part.sell_price if line.part_id
        else line.service_type.default_price if line.service_type_id else 0
    )
    below = bool(reference and line.unit_price < reference)
    activity.record(
        request, activity.JOB,
        f"ردیف «{line.description}» به کار #{visit.no} اضافه شد"
        + (f" (کمتر از قیمت {activity.toman(reference)})" if below else ""),
        amount=int(line.amount), url=_url(visit), visit=visit, sensitive=below,
    )
    warning = ""
    if line.part_id:
        stock = services.parts_with_stock().get(pk=line.part_id).stock
        if stock < 0:
            warning = f"موجودی «{line.part.name}» در انبار منفی شد. خرید آن را در انبار ثبت کنید."
    return line, warning


def _record_group(request, visit, what, lines):
    total = sum(int(line.amount) for line in lines)
    activity.record(request, activity.JOB, f"{what} به کار #{visit.no} اضافه شد ({len(lines)} ردیف)",
                    amount=total, url=_url(visit), visit=visit)


def _skipped_text(skipped):
    return [f"«{'، '.join(skipped)}» دیگر فعال نیست و اضافه نشد."] if skipped else []


def add_package(request, visit, package):
    """همه ردیف‌های یک پکیج، یک‌جا و با قیمت امروز. خروجی: (ردیف‌ها، هشدارها)"""
    lines, skipped = services.add_package_lines(visit, package)
    visit.recalc()
    if lines:
        _record_group(request, visit, f"پکیج «{package.name}»", lines)
    return lines, _skipped_text(skipped) + services.stock_warnings(lines)


def repeat_last(request, visit):
    """«مثل دفعه قبل»: ردیف‌های آخرین کار همین موتور با قیمت امروز. خروجی: (کار قبلی یا None، ردیف‌ها، هشدارها)"""
    source = services.last_job(visit.motorcycle, exclude=visit)
    if source is None:
        return None, [], []
    lines, skipped = services.repeat_last_lines(visit, source)
    visit.recalc()
    if lines:
        _record_group(request, visit, f"کارهای دفعه قبل (کار #{source.no})", lines)
    return source, lines, _skipped_text(skipped) + services.stock_warnings(lines)


def pickup_sms(request, visit):
    """یادآوری به مشتریِ موتور جامانده؛ همان پیامک تأییدشده «آماده تحویل».

    خروجی: {"sent", "error", "text", "phone"}؛ sent=False و error خالی یعنی از گوشی فرستاده شود.
    """
    link = public_link(request, visit)
    text = services.job_message(visit, "ready", link)
    out = {"sent": False, "error": "", "text": text, "phone": visit.customer.phone}
    if visit.status != Visit.STATUS_READY:
        return {**out, "error": "این کار دیگر «آماده تحویل» نیست."}
    # رزرو اتمی: دو ضربه پشت سر هم (یا دو نفر هم‌زمان) دو پیامک نمی‌فرستد
    now = timezone.now()
    gap = now - datetime.timedelta(days=services.PICKUP_SMS_GAP)
    previous = visit.pickup_sms_at
    claimed = Visit.objects.filter(pk=visit.pk).filter(
        Q(pickup_sms_at__isnull=True) | Q(pickup_sms_at__lte=gap)).update(pickup_sms_at=now)
    if not claimed:
        return {**out, "error": "همین یکی دو روز پیش برای این مشتری پیامک رفته است."}
    if sms.can_send("ready") and visit.customer.sms_consent:
        result = send_job_sms(request, visit, "ready")
        if not result["ok"]:
            Visit.objects.filter(pk=visit.pk).update(pickup_sms_at=previous)
            return {**out, "error": result["error"] or "پیامک نرفت."}
        out["sent"] = True
    activity.record(request, activity.JOB, f"یادآوری تحویل موتور به مشتری کار #{visit.no}", url=_url(visit), visit=visit)
    return out


def add_voice(request, visit, upload, seconds):
    """یادداشت صوتی. خروجی: JobVoice یا None اگر فایل صدا نبود/بزرگ بود."""
    from .models import JobVoice
    from .photos import read_audio

    content, ext = read_audio(upload)
    if content is None:
        return None
    try:
        seconds = min(max(int(float(seconds)), 1), 600)
    except (TypeError, ValueError, OverflowError):
        seconds = 0
    voice = JobVoice(visit=visit, seconds=seconds, user=request.user,
                     username=(request.user.get_full_name() or request.user.get_username())[:150])
    voice.audio.save(f"voice.{ext}", content, save=True)
    activity.record(request, activity.JOB, f"یادداشت صوتی روی کار #{visit.no}", url=_url(visit), visit=visit)
    return voice


def delete_voice(request, voice):
    visit = voice.visit
    voice.delete()
    activity.record(request, activity.JOB, f"یک یادداشت صوتی از کار #{visit.no} حذف شد", url=_url(visit), visit=visit,
                    sensitive=True)


MAX_VOICES = 20


def delete_line(request, line):
    visit = line.visit
    text, amount = f"ردیف «{line.description}» از کار #{visit.no} حذف شد", int(line.amount)
    line.delete()
    visit.recalc()
    activity.record(
        request, activity.JOB, text, amount=amount, url=_url(visit), visit=visit,
        sensitive=not visit.is_open or visit.payments.exists(),
    )


def add_payment(request, visit, form):
    """form = PaymentForm معتبر. خروجی: پرداخت، یا None اگر همین فرم قبلاً ثبت شده بود."""
    key = form.cleaned_data.get("submission_id")
    if key and Payment.objects.filter(submission_id=key).exists():
        return None
    payment = form.save(commit=False)
    payment.submission_id = key
    payment.visit = visit
    payment.save()
    customer = visit.customer
    activity.record(
        request, activity.MONEY,
        f"دریافت {payment.get_method_display()} از {customer.full_name or customer.phone} برای کار #{visit.no}",
        amount=payment.amount, url=_url(visit), visit=visit,
    )
    return payment


def payment_delete_problem(user, payment):
    closed_until = CashClosing.objects.aggregate(d=Max("date"))["d"]
    if closed_until and payment.date <= closed_until and not is_owner(user):
        return "صندوق آن روز بسته شده. فقط مدیر می‌تواند این پرداخت را حذف کند."
    return ""


def delete_payment(request, payment):
    from .templatetags.crm_tags import jdate

    payment.delete()
    activity.record(
        request, activity.MONEY,
        f"حذف دریافت {payment.get_method_display()} (تاریخ {jdate(payment.date)}) از کار #{payment.visit.no}",
        amount=payment.amount, url=_url(payment.visit), visit=payment.visit, sensitive=True,
    )
