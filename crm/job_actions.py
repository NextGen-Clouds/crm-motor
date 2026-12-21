"""کارهای مشترک روی کارت کار، برای صفحه‌های وب و API اپ اندروید.

هر تابع خود کار را انجام می‌دهد و در «چه کسی چه کرد» ثبت می‌کند؛ پیام نمایش به کاربر با صدا زننده است
(وب: messages، اپ: JSON). این‌طوری رفتار وب و اپ یکی می‌ماند.
"""
from django.db.models import Max
from django.urls import reverse

from . import activity, services, sms
from .models import CashClosing, Payment, Reminder, ShopSettings, Visit
from .permissions import is_owner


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
