"""یک دکمه «اسکن» برای همه چیز: برچسب QR موتور، QR رسید پذیرش، بارکد قطعه.

فقط در دیتابیس همین تعمیرگاه می‌گردد و دسترسی کاربر را رعایت می‌کند.
"""
import re
import uuid
from urllib.parse import urlsplit

from django.db.models import Q
from django.urls import reverse

from . import tenancy
from .models import Motorcycle, Part, Visit
from .permissions import can, job_visible, visible_jobs
from .utils import to_en_digits

NOT_FOUND = "با این کد چیزی پیدا نشد."


def _miss(text=NOT_FOUND, **extra):
    return {"type": "none", "message": text, **extra}


def job_for_bike(user, bike):
    """کاری از این موتور که این کاربر می‌بیند: اول کار باز، وگرنه آخرین کار."""
    jobs = visible_jobs(user, Visit.objects.filter(motorcycle=bike, opening=False))
    return (jobs.filter(status__in=Visit.OPEN_STATUSES).order_by("-date", "-id").first()
            or jobs.order_by("-date", "-id").first())


def _bike(user, bike):
    if can(user, "intake") or can(user, "customers"):
        return {"type": "bike", "id": bike.pk, "title": str(bike), "phone": bike.customer.phone, "url": reverse("crm:bike_detail", args=[bike.pk])}
    job = job_for_bike(user, bike)  # تعمیرکار: فقط اگر کاری از این موتور به خودش داده شده
    if job is None:
        return _miss("این موتور به شما داده نشده است.")
    return _job(user, job)


def _job(user, job):
    if not job_visible(user, job):
        return _miss("این کار به شما داده نشده است.")
    return {"type": "job", "id": job.pk, "title": f"کار #{job.no}", "url": reverse("crm:job_detail", args=[job.pk])}


def _job_token(token):
    """توکن کامل رسید، یا کد کوتاه پیامک (pistonlabs.ir/j/<کد>) اگر مال همین تعمیرگاه باشد."""
    from . import shortlinks

    if re.fullmatch(r"[0-9a-fA-F]{32}", token):
        return uuid.UUID(hex=token)
    if len(token) == shortlinks.LENGTH and shortlinks.available():
        here = tenancy.current() or ""
        with tenancy.using(tenancy.PLATFORM):
            found = shortlinks.target(token)
        if found and found[0] == here:
            return uuid.UUID(hex=found[1])
    return None


def part_by_code(code):
    code = to_en_digits(code).strip()
    if not code:
        return None
    # بارکد UPC دوازده‌رقمی را بعضی اسکنرها با یک صفر اول (EAN-13) می‌خوانند
    same = {code} | ({"0" + code} if re.fullmatch(r"\d{12}", code) else set()) \
        | ({code[1:]} if re.fullmatch(r"0\d{12}", code) else set())
    cond = Q()
    for c in same:
        cond |= Q(code__iexact=c)
    return Part.objects.filter(cond).order_by("-is_active", "pk").first()


def resolve(user, text):
    """{"type": "bike" | "job" | "part" | "none", "url", ...}"""
    text = (text or "").strip()[:300]
    path = urlsplit(text).path if re.match(r"https?://", text, re.I) else (text if text.startswith("/") else "")
    if path:
        match = re.fullmatch(r"/b/([0-9a-f]{12})/?", path)
        if match:
            bike = Motorcycle.objects.select_related("customer").filter(tag=match[1]).first()
            return _bike(user, bike) if bike else _miss("این برچسب مال این تعمیرگاه نیست.")
        match = re.fullmatch(r"/j/([0-9A-Za-z]{8,32})/?", path)
        token = _job_token(match[1]) if match else None
        job = Visit.objects.select_related("motorcycle__customer").filter(token=token).first() if token else None
        return _job(user, job) if job else _miss()
    if can(user, "parts") or can(user, "sales"):
        part = part_by_code(text)
        if part:
            out = {"type": "part", "id": part.pk, "title": part.name, "code": part.code}
            out["url"] = (reverse("crm:part_detail", args=[part.pk]) if can(user, "parts")
                          else reverse("crm:sale_new") + f"?part={part.pk}")
            return out
        return _miss("قطعه‌ای با این بارکد ثبت نشده.", code=to_en_digits(text)[:50])
    return _miss()
