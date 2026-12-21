"""عکس کار، رسید پذیرش با QR، کارهای پیشنهادی، نوبت‌دهی و جستجوی سراسری."""
import datetime

import jdatetime
import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.views.decorators.cache import never_cache
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from . import activity, services, tenancy
from .permissions import can, is_owner, job_access, job_visible, safe_next, section_required, visible_jobs
from .photos import ERROR_NOT_IMAGE, clear_photo, read_image, set_photo
from .forms import AppointmentForm, RecommendationForm
from .models import Appointment, Expense, JobPhoto, Part, PurchaseInvoice, Recommendation, ShopSettings, Visit
from .templatetags.crm_tags import jdate

# ---------------------------------------------------------------------------
# عکس


def _image_response(field):
    try:
        response = FileResponse(field.open("rb"))
    except FileNotFoundError as exc:
        raise Http404 from exc
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@never_cache
def private_image(request, name):
    if not request.user.is_authenticated:
        raise Http404
    slug = tenancy.current()
    if slug:
        prefix = f"t/{slug}/"
        if not name.startswith(prefix):
            raise Http404
        name = name[len(prefix):]
    folder = name.partition("/")[0]
    if folder == "jobs":
        photo = get_object_or_404(JobPhoto.objects.select_related("visit"), image=name)
        if not job_visible(request.user, photo.visit):  # تعمیرکار: فقط عکس کارهای خودش
            raise Http404
        return _image_response(photo.image)
    models = {"parts": Part} if can(request.user, "parts") else {}
    if is_owner(request.user):
        models.update(purchases=PurchaseInvoice, expenses=Expense)
    if folder not in models:
        raise Http404
    return _image_response(get_object_or_404(models[folder], photo=name).photo)


@never_cache
def public_image(request, token, pk):
    photo = get_object_or_404(JobPhoto, pk=pk, visit__token=token)
    return _image_response(photo.image)


@job_access
@require_POST
def job_photo_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    stage = request.POST.get("stage")
    if stage not in dict(JobPhoto.STAGE_CHOICES):
        stage = JobPhoto.STAGE_BEFORE
    saved = rejected = 0
    for upload in request.FILES.getlist("photos")[:10]:
        content, ext = read_image(upload)
        if content is None:
            rejected += 1
            continue
        photo = JobPhoto(visit=visit, stage=stage, caption=request.POST.get("caption", "")[:100])
        photo.image.save(f"photo.{ext}", content, save=True)
        saved += 1
    if saved:
        messages.success(request, f"{saved} عکس ذخیره شد.")
        activity.record(
            request, activity.JOB, f"{saved} عکس به کار #{pk} اضافه شد",
            url=reverse("crm:job_detail", args=[pk]), visit=visit,
        )
    if rejected:
        messages.error(request, f"{rejected} فایل عکس نبود یا خیلی بزرگ بود.")
    return redirect(reverse("crm:job_detail", args=[pk]) + "#photos")


@job_access
@require_POST
def job_photo_delete(request, pk, photo_id):
    photo = get_object_or_404(JobPhoto.objects.select_related("visit"), pk=photo_id, visit_id=pk)
    stage = photo.get_stage_display()
    photo.delete()
    activity.record(
        request, activity.JOB, f"یک عکس «{stage}» از کار #{pk} حذف شد",
        url=reverse("crm:job_detail", args=[pk]), visit=photo.visit, sensitive=True,
    )
    return redirect(reverse("crm:job_detail", args=[pk]) + "#photos")


# عکس فاکتور خرید، رسید هزینه و قطعه. فاکتور و هزینه فقط برای مدیر است.
PHOTO_TARGETS = {
    "purchase": (PurchaseInvoice, True, "عکس فاکتور خرید #{pk}", "crm:purchase_detail", activity.STOCK),
    "expense": (Expense, True, "عکس رسید هزینه #{pk}", "crm:expenses", activity.MONEY),
    "part": (Part, False, "عکس قطعه «{obj.name}»", "crm:part_detail", activity.STOCK),
}


@login_required
@require_POST
def record_photo(request, kind, pk):
    if kind not in PHOTO_TARGETS:
        raise Http404
    model, owner_only, label, url_name, area = PHOTO_TARGETS[kind]
    if (owner_only and not is_owner(request.user)) or (kind == "part" and not can(request.user, "parts")):
        messages.error(request, "این بخش برای شما باز نیست.")
        return redirect("crm:dashboard")
    obj = get_object_or_404(model, pk=pk)
    default = reverse(url_name, args=[pk]) if url_name != "crm:expenses" else reverse(url_name)
    title = label.format(pk=pk, obj=obj)
    if request.POST.get("action") == "delete":
        if obj.photo:
            clear_photo(obj)
            messages.success(request, "عکس حذف شد.")
            activity.record(request, area, f"{title} حذف شد", url=default, sensitive=True)
    elif set_photo(obj, request.FILES.get("photo")):
        messages.success(request, "عکس ذخیره شد.")
        activity.record(request, area, f"{title} ثبت شد", url=default)
    else:
        messages.error(request, ERROR_NOT_IMAGE)
    return redirect(safe_next(request, default))


# ---------------------------------------------------------------------------
# رسید پذیرش با QR


def qr_svg(text, scale=4):
    return mark_safe(segno.make(text, error="m").svg_inline(scale=scale, dark="#0f172a", border=2))


@job_access
@section_required("intake", "prices")
def job_receipt(request, pk):
    visit = get_object_or_404(Visit.objects.select_related("motorcycle__customer", "technician"), pk=pk)
    link = request.build_absolute_uri(reverse("crm:public_job", args=[visit.token.hex]))
    return render(request, "crm/receipt.html", {
        "job": visit, "shop": ShopSettings.load(), "qr": qr_svg(link), "link": link,
        "now": timezone.localtime(), "paid": visit.paid,
    })


@job_access
@section_required("prices")
def job_invoice(request, pk):
    """فاکتور رسمی (صورتحساب فروش کالا و خدمات): پر کردن مشخصات خریدار و فروشنده، مالیات اختیاری، چاپ A4."""
    from decimal import Decimal

    from .forms import OfficialInvoiceForm
    from .utils import num_to_words

    visit = get_object_or_404(Visit.objects.select_related("motorcycle__customer", "technician"), pk=pk)
    shop = ShopSettings.load()
    customer = visit.customer
    owner = is_owner(request.user)
    initial = {
        "buyer": visit.invoice_buyer, "national_code": customer.national_code, "economic_code": customer.economic_code,
        "address": customer.address, "postal_code": customer.postal_code,
        "vat": visit.invoice_vat is not None, "vat_percent": f"{float(visit.invoice_vat or shop.vat_percent):g}",  # ۱۰ نه ۱۰٫۰
        "s_legal_name": shop.legal_name, "s_economic_code": shop.economic_code, "s_national_id": shop.national_id,
        "s_registration_no": shop.registration_no, "s_postal_code": shop.postal_code, "s_address": shop.address,
    }
    form = OfficialInvoiceForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        for key in ("national_code", "economic_code", "address", "postal_code"):
            setattr(customer, key, d[key].strip() if isinstance(d[key], str) else d[key])
        customer.save(update_fields=["national_code", "economic_code", "address", "postal_code"])
        visit.invoice_buyer = d["buyer"].strip()
        visit.invoice_vat = d["vat_percent"] if d["vat"] else None
        visit.save(update_fields=["invoice_buyer", "invoice_vat"])
        if owner:  # مشخصات فروشنده مال کل تعمیرگاه است
            for key in ("legal_name", "economic_code", "national_id", "registration_no", "postal_code", "address"):
                setattr(shop, key, d["s_" + key].strip())
            shop.save()
        messages.success(request, "فاکتور رسمی آماده است؛ «چاپ» را بزنید.")
        return redirect("crm:job_invoice", pk=pk)

    lines = list(visit.lines.all())
    subtotal = sum(int(line.amount) for line in lines)
    after = int(visit.grand_total)
    discount = max(subtotal - after, 0)
    vat_pct = visit.invoice_vat
    vat = int((Decimal(after) * vat_pct / 100).quantize(Decimal(1))) if vat_pct else 0
    total = after + vat
    paid = int(visit.paid)
    return render(request, "crm/invoice_official.html", {
        "job": visit, "shop": shop, "customer": customer, "form": form, "owner": owner, "lines": lines,
        "buyer": visit.invoice_buyer or customer.formal_name, "subtotal": subtotal, "discount": discount,
        "after": after, "vat_pct": vat_pct, "vat": vat, "total": total, "paid": paid, "due": max(total - paid, 0),
        "total_words": num_to_words(total), "today": timezone.localdate(),
        "seller": shop.legal_name or shop.name,
    })


# ---------------------------------------------------------------------------
# کار پیشنهادی


@job_access
@require_POST
def reco_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    data = request.POST
    if not can(request.user, "prices"):
        data = request.POST.copy()
        data["reco-estimate"] = ""
    form = RecommendationForm(data, prefix="reco")
    if form.is_valid():
        reco = form.save(visit)
        messages.success(request, f"ثبت شد. {jdate(reco.follow_up)} در لیست پیگیری می‌آید.")
    else:
        messages.error(request, "ثبت نشد: شرح کار پیشنهادی را بنویسید.")
    return redirect(reverse("crm:job_detail", args=[pk]) + "#recos")


@section_required("reminders")
def reco_update(request, pk):
    if request.method != "POST":  # دکمه «جزئیات» اپ این آدرس را باز می‌کند؛ صفحه جدا ندارد
        return redirect(reverse("crm:due_list") + "#recos")
    reco = get_object_or_404(Recommendation, pk=pk)
    action = request.POST.get("action")
    if action == "contacted":
        reco.contacted_at = timezone.now()
        # یک ماه بعد دوباره در لیست بیاید
        reco.follow_up = timezone.localdate() + datetime.timedelta(days=30)
        reco.save(update_fields=["contacted_at", "follow_up"])
    elif action in (Recommendation.STATUS_DONE, Recommendation.STATUS_DISMISSED, Recommendation.STATUS_OPEN):
        reco.status = action
        reco.save(update_fields=["status"])
    elif action == "delete":
        reco.delete()
    if request.headers.get("x-requested-with") == "fetch":
        from django.http import JsonResponse

        return JsonResponse({"ok": True})
    return redirect(safe_next(request, reverse("crm:due_list")))


# ---------------------------------------------------------------------------
# نوبت‌دهی


def _parse_day(value, default):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


@section_required("appointments")
def appointments(request):
    today = timezone.localdate()
    day = _parse_day(request.GET.get("d"), today)
    form = AppointmentForm(initial={"date": jdate(day)})
    if request.method == "POST":
        form = AppointmentForm(request.POST)
        if form.is_valid():
            appt = form.save()
            messages.success(request, "نوبت ثبت شد.")
            return redirect(reverse("crm:appointments") + f"?d={appt.date.isoformat()}")
    week_start = min(day, today)
    days = [week_start + datetime.timedelta(days=i) for i in range(7)]
    if day not in days:
        days = [day + datetime.timedelta(days=i) for i in range(7)]
    counts = {}
    for a in Appointment.objects.filter(date__in=days, status=Appointment.STATUS_BOOKED):
        counts[a.date] = counts.get(a.date, 0) + 1
    shop = ShopSettings.load()
    rows = [
        {"appt": a, "sms": services.appointment_message(a, shop)}
        for a in Appointment.objects.filter(date=day).select_related("customer", "visit")
    ]
    strip = [
        {
            "date": d, "iso": d.isoformat(), "count": counts.get(d, 0),
            "weekday": jdatetime.date.fromgregorian(date=d).j_weekdays_fa[jdatetime.date.fromgregorian(date=d).weekday()],
            "short": "شیدسچپج"[jdatetime.date.fromgregorian(date=d).weekday()],
            "day": jdatetime.date.fromgregorian(date=d).day,
            "is_today": d == today, "selected": d == day,
        }
        for d in days
    ]
    return render(request, "crm/appointments.html", {
        "form": form, "rows": rows, "day": day, "strip": strip, "today": today,
        "prev": (days[0] - datetime.timedelta(days=7)).isoformat(),
        "next": (days[0] + datetime.timedelta(days=7)).isoformat(),
        "upcoming": Appointment.objects.filter(date__gt=day, status=Appointment.STATUS_BOOKED)[:10],
    })


@section_required("appointments")
@require_POST
def appointment_status(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    status = request.POST.get("status")
    if status in dict(Appointment.STATUS_CHOICES):
        appt.status = status
        appt.save(update_fields=["status"])
    return redirect(reverse("crm:appointments") + f"?d={appt.date.isoformat()}")


# ---------------------------------------------------------------------------
# جستجو


@login_required
def search(request):
    q = request.GET.get("q", "").strip()
    results = services.search_all(q) if q else {}
    if results:
        user = request.user
        if not is_owner(user):
            results["suppliers"] = []
        if not can(user, "customers"):
            results["customers"], results["bikes"] = [], []
        if not can(user, "parts"):
            results["parts"] = []
        if not can(user, "all_jobs"):
            allowed = set(visible_jobs(user, Visit.objects.filter(pk__in=[j.pk for j in results["jobs"]]))
                          .values_list("pk", flat=True))
            results["jobs"] = [j for j in results["jobs"] if j.pk in allowed]
    total = sum(len(v) for v in results.values())
    if total == 1:
        if results["customers"]:
            return redirect("crm:customer_detail", pk=results["customers"][0].pk)
        if results["jobs"]:
            return redirect("crm:job_detail", pk=results["jobs"][0].pk)
        if results["bikes"]:
            return redirect("crm:customer_detail", pk=results["bikes"][0].customer_id)
        if results["parts"]:
            return redirect("crm:part_detail", pk=results["parts"][0].pk)
        if results["suppliers"]:
            return redirect("crm:supplier_detail", pk=results["suppliers"][0].pk)
    return render(request, "crm/search.html", {"q": q, "r": results, "total": total})
