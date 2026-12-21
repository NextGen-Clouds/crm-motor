"""ابزارهای کم‌کردن کار دستی: نوبت آنلاین، اسکن و برچسب QR، پکیج آماده و «مثل دفعه قبل»،
یادداشت صوتی، موتورهای جامانده، گرانی یک‌جا، شمارش انبار و خلاصه شب."""
import datetime
import re
from decimal import Decimal, InvalidOperation

import jdatetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import activity, booking, job_actions, pricing, scan, services, sms
from .forms_settings import BookingSettingsForm
from .models import (
    Appointment, JobVoice, Motorcycle, Part, PriceChange, ServicePackage, ServicePackageItem, ServiceType, ShopSettings,
    StockMove, Visit,
)
from .permissions import can, job_access, owner_required, safe_next, section_required, visible_jobs
from .photos import ERROR_NOT_AUDIO
from .templatetags.crm_tags import jdate, qty
from .utils import to_en_digits, to_fa_digits as fa

# ---------------------------------------------------------------------------
# نوبت آنلاین (بدون ورود)


def _noindex(response):
    response["Referrer-Policy"] = "same-origin"
    return response


@never_cache
def book(request):
    """صفحه عمومی نوبت: روز ← ساعت ← نام و موبایل."""
    shop = ShopSettings.load()
    if not booking.is_open(request, shop):
        return _noindex(render(request, "crm/book.html", {"shop": shop, "closed": True}))
    form, problem = booking.BookingForm(request.POST or None), ""
    if request.method == "POST":
        if request.POST.get("website"):  # ربات: وانمود کن ثبت شد، چیزی نساز
            return redirect("crm:book")
        if form.is_valid():
            try:
                appt = booking.create_request(request, form, shop)
            except booking.BookingError as exc:
                problem = str(exc)
            else:
                return redirect("crm:book_status", token=appt.token)
        else:
            problem = next((str(e) for errs in form.errors.values() for e in errs), "")
    days = booking.open_days(shop)
    for d in days:
        d["iso"] = d["date"].isoformat()
        d["weekday"] = booking.WEEKDAYS[booking.weekday(d["date"])]
        d["is_today"] = d["date"] == timezone.localdate()
        jd = jdatetime.date.fromgregorian(date=d["date"])
        d["no"], d["month"] = jd.day, jdatetime.date.j_months_fa[jd.month - 1]
    return _noindex(render(request, "crm/book.html", {
        "shop": shop, "days": days, "any_free": any(d["free"] for d in days), "form": form, "problem": problem,
        "services": booking.service_names(), "chosen": form["slot"].value() or "",
    }))


def _online_appointment(token):
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        raise Http404
    return get_object_or_404(Appointment, token=token)


@never_cache
def book_status(request, token):
    """صفحه پیگیری خود مشتری (با کد تصادفی)."""
    appt = _online_appointment(token)
    today = timezone.localdate()
    return _noindex(render(request, "crm/book_status.html", {
        "shop": ShopSettings.load(), "appt": appt, "past": appt.date < today,
        "can_cancel": appt.date >= today and appt.status in (Appointment.STATUS_PENDING, Appointment.STATUS_BOOKED),
    }))


@require_POST
def book_cancel(request, token):
    appt = _online_appointment(token)
    changed = Appointment.objects.filter(
        pk=appt.pk, date__gte=timezone.localdate(),
        status__in=[Appointment.STATUS_PENDING, Appointment.STATUS_BOOKED]).update(status=Appointment.STATUS_CANCELLED)
    if changed:
        activity.record(request, activity.JOB, f"مشتری نوبت آنلاین خودش را لغو کرد: {appt.name}، {jdate(appt.date)}",
                        url=reverse("crm:appointments") + f"?d={appt.date.isoformat()}", user=None)
    return redirect("crm:book_status", token=token)


def _public_url(request, name, *args):
    return request.build_absolute_uri(reverse(name, args=args))


@owner_required
def settings_booking(request):
    shop = ShopSettings.load()
    form = BookingSettingsForm(request.POST or None, instance=shop)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "نوبت آنلاین ذخیره شد.")
        if form.changed_data:
            activity.record(request, activity.SETTINGS, "تنظیمات «نوبت آنلاین» عوض شد")
        return redirect("crm:settings_booking")
    from .views_extra import qr_svg

    link = _public_url(request, "crm:book")
    return render(request, "crm/settings/booking.html", {
        "form": form, "link": link, "qr": qr_svg(link, fit=True), "slots": len(booking.slot_times(shop)),
    })


@owner_required
def booking_poster(request):
    """پوستر A5 برای شیشه مغازه: «با گوشی نوبت بگیرید»."""
    from .views_extra import qr_svg

    link = _public_url(request, "crm:book")
    return render(request, "crm/booking_poster.html",
                  {"shop": ShopSettings.load(), "link": link, "qr": qr_svg(link, fit=True)})


# ---------------------------------------------------------------------------
# برچسب QR موتور و اسکن


@never_cache
def bike_tag(request, tag):
    """/b/<کد>/ : برای کارکنان پرونده موتور؛ برای غریبه فقط نام و تلفن تعمیرگاه."""
    if request.user.is_authenticated:
        found = scan.resolve(request.user, f"/b/{tag}/")
        if found["type"] != "none":
            return redirect(found["url"])
        messages.error(request, found["message"])
        return redirect("crm:dashboard")
    shop = ShopSettings.load()
    # درست یا غلط بودن کد به غریبه گفته نمی‌شود؛ صفحه در هر دو حالت یکی است
    return _noindex(render(request, "crm/bike_tag.html", {"shop": shop, "book": booking.is_open(request, shop)}))


@section_required("intake", "customers")
def bike_detail(request, pk):
    """پرونده یک موتور: صاحب، کار باز، سابقه، و دکمه پذیرش (مقصد اسکن برچسب)."""
    bike = get_object_or_404(Motorcycle.objects.select_related("customer"), pk=pk)
    jobs = list(visible_jobs(request.user, Visit.objects.filter(motorcycle=bike, opening=False))
                .select_related("technician").prefetch_related("lines").order_by("-date", "-id")[:30])
    return render(request, "crm/bike_detail.html", {
        "bike": bike, "customer": bike.customer, "jobs": jobs, "open_job": next((j for j in jobs if j.is_open), None),
        "last": services.last_job_info(bike),
    })


@section_required("intake", "customers")
def bike_label(request, pk):
    """برچسب کوچک برای چسباندن روی موتور (زیر زین یا کنار شاسی)."""
    from .views_extra import qr_svg

    bike = get_object_or_404(Motorcycle.objects.select_related("customer"), pk=pk)
    bike.ensure_tag()
    try:
        copies = min(max(int(request.GET.get("n", 1)), 1), 24)
    except ValueError:
        copies = 1
    return render(request, "crm/bike_label.html", {
        "bike": bike, "shop": ShopSettings.load(), "copies": range(copies), "n": copies,
        "qr": qr_svg(_public_url(request, "crm:bike_tag", bike.tag), fit=True),
    })


@login_required
def scan_page(request):
    """/scan/?c=<متن خوانده‌شده>: برو به همان موتور، کار یا قطعه."""
    code = request.GET.get("c", "")
    found = scan.resolve(request.user, code) if code else None
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse(found or {"type": "none", "message": scan.NOT_FOUND})
    if found and found["type"] != "none":
        return redirect(found["url"])
    new_part = (reverse("crm:part_new") + "?code=" + found["code"]
                if found and found.get("code") and can(request.user, "parts") and can(request.user, "prices") else "")
    return render(request, "crm/scan.html", {"found": found, "code": code, "new_part": new_part})


# ---------------------------------------------------------------------------
# پکیج آماده


def _package_rows(post):
    """ردیف‌های فرم: item = «s12» (خدمت) یا «p7» (قطعه) و item_qty"""
    services_map = {f"s{s.pk}": ("service_type", s) for s in ServiceType.objects.filter(is_active=True)}
    parts_map = {f"p{p.pk}": ("part", p) for p in Part.objects.filter(is_active=True)}
    known = {**services_map, **parts_map}
    rows, problem = [], ""
    for key, raw in zip(post.getlist("item")[:40], post.getlist("item_qty")[:40]):
        if key not in known:
            continue
        field, obj = known[key]
        try:
            count = Decimal(to_en_digits(raw or "1").replace("٫", ".").replace("/", ".").strip() or "1")
            if not count.is_finite() or not Decimal("0.01") <= count <= 9999:
                raise InvalidOperation
        except InvalidOperation:
            problem = f"تعداد «{obj.name}» درست نیست."
            count = Decimal(1)
        if any(r["obj"] == obj for r in rows):
            continue
        rows.append({"field": field, "obj": obj, "qty": count.quantize(Decimal("0.01")), "key": key})
    return rows, problem


@owner_required
def settings_packages(request):
    packages = [{"p": p, "info": services.package_info(p), "off": [i.name for i in p.items.all() if not i.usable]}
                for p in ServicePackage.objects.order_by("-is_active", "order", "name")
                .prefetch_related("items__service_type", "items__part")]
    return render(request, "crm/settings/packages.html", {"packages": packages})


@owner_required
def settings_package(request, pk=None):
    package = get_object_or_404(ServicePackage, pk=pk) if pk else None
    problem = ""
    name = package.name if package else ""
    active = package.is_active if package else True
    rows = [{"key": f"s{i.service_type_id}" if i.service_type_id else f"p{i.part_id}", "qty": i.qty, "obj": i}
            for i in package.items.select_related("service_type", "part")] if package else []
    if request.method == "POST":
        if request.POST.get("action") == "delete" and package:
            activity.record(request, activity.SETTINGS, f"پکیج «{package.name}» حذف شد")
            package.delete()
            messages.success(request, "پکیج حذف شد. کارهای قبلی دست نخوردند.")
            return redirect("crm:settings_packages")
        name = " ".join(request.POST.get("name", "").split())[:60]
        active = "is_active" in request.POST
        rows, problem = _package_rows(request.POST)
        if not name:
            problem = "نام پکیج را بنویسید."
        elif ServicePackage.objects.filter(name=name).exclude(pk=package.pk if package else None).exists():
            problem = "پکیجی با این نام هست؛ نام دیگری بنویسید."
        elif not rows:
            problem = "حداقل یک خدمت یا قطعه اضافه کنید."
        if not problem:
            with transaction.atomic():
                package = package or ServicePackage()
                package.name, package.is_active = name, active
                package.save()
                package.items.all().delete()
                for r in rows:
                    ServicePackageItem.objects.create(package=package, qty=r["qty"], **{r["field"]: r["obj"]})
            activity.record(request, activity.SETTINGS, f"پکیج «{name}» ذخیره شد ({len(rows)} ردیف)")
            messages.success(request, "پکیج ذخیره شد.")
            return redirect("crm:settings_packages")
    return render(request, "crm/settings/package.html", {
        "package": package, "name": name, "active": active, "problem": problem,
        "rows": [{"key": r["key"], "qty": qty(r["qty"])} for r in rows],
        "services": ServiceType.objects.filter(is_active=True),
        "parts": Part.objects.filter(is_active=True).order_by("category", "name"),
        "prices": {**{f"s{s.pk}": s.default_price for s in ServiceType.objects.filter(is_active=True)},
                   **{f"p{p.pk}": p.sell_price for p in Part.objects.filter(is_active=True)}},
    })


def _job_for_edit(request, pk):
    """(کار، پاسخ خطا) برای تغییر ردیف‌های یک کارت کار."""
    visit = get_object_or_404(Visit.objects.select_related("motorcycle"), pk=pk)
    if job_actions.locked(request.user, visit):
        messages.error(request, job_actions.LOCKED_TEXT)
        return visit, redirect("crm:job_detail", pk=pk)
    return visit, None


def _back_to(pk, anchor):
    return redirect(reverse("crm:job_detail", args=[pk]) + anchor)


@job_access
@require_POST
@transaction.atomic
def job_package(request, pk):
    visit, stop = _job_for_edit(request, pk)
    if stop:
        return stop
    package = ServicePackage.objects.filter(pk=request.POST.get("package") or 0, is_active=True).first() \
        if (request.POST.get("package") or "").isdigit() else None
    if package is None:
        messages.error(request, "این پکیج پیدا نشد.")
        return _back_to(pk, "#lines")
    lines, warnings = job_actions.add_package(request, visit, package)
    if lines:
        messages.success(request, f"پکیج «{package.name}» اضافه شد ({fa(len(lines))} ردیف).")
    for text in warnings:
        messages.warning(request, text)
    return _back_to(pk, "#lines")


@job_access
@require_POST
@transaction.atomic
def job_repeat(request, pk):
    visit, stop = _job_for_edit(request, pk)
    if stop:
        return stop
    source, lines, warnings = job_actions.repeat_last(request, visit)
    if source is None:
        messages.error(request, "برای این موتور کار تحویل‌شده قبلی پیدا نشد.")
    elif lines:
        messages.success(request, f"{fa(len(lines))} ردیف مثل کار #{fa(source.no)} با قیمت امروز اضافه شد.")
    for text in warnings:
        messages.warning(request, text)
    return _back_to(pk, "#lines")


# ---------------------------------------------------------------------------
# یادداشت صوتی


@job_access
@require_POST
def job_voice_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    if visit.voices.count() >= job_actions.MAX_VOICES:
        messages.error(request, "برای این کار ۲۰ یادداشت صوتی هست؛ قدیمی‌ها را حذف کنید.")
    elif job_actions.add_voice(request, visit, request.FILES.get("audio"), request.POST.get("seconds")) is None:
        messages.error(request, ERROR_NOT_AUDIO)
    else:
        messages.success(request, "یادداشت صوتی ذخیره شد.")
    return _back_to(pk, "#voices")


@job_access
@require_POST
def job_voice_delete(request, pk, voice_id):
    voice = get_object_or_404(JobVoice.objects.select_related("visit"), pk=voice_id, visit_id=pk)
    job_actions.delete_voice(request, voice)
    messages.success(request, "یادداشت صوتی حذف شد.")
    return _back_to(pk, "#voices")


# ---------------------------------------------------------------------------
# موتورهای جامانده


def left_behind_context(request, limit=50):
    """کارت «موتورهای جامانده»؛ برای کسی که همه کارها و مبلغ‌ها را می‌بیند (متن پیامکش مبلغ دارد)."""
    if not (can(request.user, "all_jobs") and can(request.user, "prices")):
        return {"left_behind": []}
    every, auto = services.left_behind(), sms.can_send("ready")
    rows = every[:limit]
    for r in rows:
        if r["sms_ok"] and not (auto and r["job"].customer.sms_consent):  # از گوشی خود تعمیرگاه
            r["text"] = services.job_message(r["job"], "ready", job_actions.public_link(request, r["job"]))
    return {"left_behind": rows, "left_total": len(every), "can_auto": auto}


@job_access
@section_required("prices")  # متن پیامک «آماده تحویل» مبلغ دارد
@require_POST
def job_pickup_sms(request, pk):
    """یک ضربه: پیامک «آماده تحویل» دوباره. اگر سرور نمی‌فرستد، برنامه پیامک گوشی باز می‌شود."""
    visit = get_object_or_404(Visit.objects.select_related("motorcycle__customer"), pk=pk)
    result = job_actions.pickup_sms(request, visit)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"sent": result["sent"], "error": result["error"]})
    if result["sent"]:
        messages.success(request, f"پیامک برای {visit.customer.full_name or 'مشتری'} رفت.")
    elif result["error"]:
        messages.error(request, result["error"])
    else:
        messages.info(request, "ثبت شد؛ پیامک را از گوشی بفرستید.")
    return redirect(safe_next(request, reverse("crm:dashboard")))


# ---------------------------------------------------------------------------
# گرانی یک‌جا


@owner_required
def prices_bulk(request):
    form, rows, token = pricing.PriceChangeForm(request.POST or None), None, ""
    if request.method == "POST" and request.POST.get("action") == "apply":
        chosen = {int(i) for i in request.POST.getlist("row") if i.isdigit()}
        try:
            change = pricing.apply(request.POST.get("token", ""), chosen, request.user)
        except signing.BadSignature:
            messages.error(request, "پیش‌نمایش کهنه شده بود؛ دوباره ببینید.")
        except pricing.StalePreview:
            messages.error(request, "یکی از قیمت‌ها بعد از پیش‌نمایش عوض شده بود؛ چیزی ثبت نشد. دوباره ببینید.")
        else:
            if change is None:
                messages.info(request, "قیمتی انتخاب نشده بود؛ چیزی عوض نشد.")
            else:
                activity.record(
                    request, activity.SETTINGS,
                    f"تغییر یک‌جای {change.get_target_display()}{' «' + change.label + '»' if change.label else ''}: "
                    f"{float(change.percent):+g}٪ روی {len(change.items)} مورد", url=reverse("crm:prices_bulk"))
                messages.success(request, f"قیمت {fa(len(change.items))} مورد عوض شد.")
        return redirect("crm:prices_bulk")
    if request.method == "POST" and form.is_valid():
        rows, token = pricing.preview(form)
    recent = list(PriceChange.objects.select_related("user")[:6])
    return render(request, "crm/prices_bulk.html", {
        "form": form, "rows": rows, "token": token, "recent": recent,
        "changed": sum(1 for r in rows if r["old"] != r["new"]) if rows else 0,
    })


@owner_required
@require_POST
def prices_undo(request, pk):
    change = get_object_or_404(PriceChange, pk=pk)
    result = pricing.undo(change)
    if result is None:
        messages.info(request, "این تغییر قبلاً برگردانده شده بود.")
    else:
        back, kept = result
        activity.record(request, activity.SETTINGS,
                        f"برگرداندن تغییر یک‌جای {change.get_target_display()} ({back} مورد)", url=reverse("crm:prices_bulk"))
        messages.success(request, f"{fa(back)} قیمت به قبل برگشت."
                         + (f" {fa(kept)} مورد بعد از آن دستی عوض شده بود و دست نخورد." if kept else ""))
    return redirect("crm:prices_bulk")


# ---------------------------------------------------------------------------
# شمارش انبار (انبارگردانی) با اسکن


@section_required("parts")
def stock_count(request):
    parts = services.parts_with_stock().filter(is_active=True).order_by("category", "name")
    if request.method == "POST":
        changed, bad = [], []
        with transaction.atomic():
            for part in parts:
                raw = to_en_digits(request.POST.get(f"c{part.pk}", "")).replace("٫", ".").replace("/", ".").strip()
                if not raw:
                    continue
                try:
                    counted = Decimal(raw)
                    if not counted.is_finite() or not 0 <= counted <= Decimal("99999999"):
                        raise InvalidOperation
                except InvalidOperation:
                    bad.append(part.name)
                    continue
                before = part.stock
                diff = counted.quantize(Decimal("0.01")) - before
                if not diff:
                    continue
                StockMove.objects.create(part=part, qty=diff, kind=StockMove.KIND_ADJUST, unit_cost=part.buy_price,
                                         note="شمارش انبار")
                changed.append(part)
                activity.record(
                    request, activity.STOCK,
                    f"اصلاح موجودی «{part.name}»: از {qty(before)} به {qty(counted)} {part.unit}",
                    url=reverse("crm:part_detail", args=[part.pk]), sensitive=diff < 0)
        if bad:
            messages.error(request, "عدد این قطعه‌ها درست نبود و ثبت نشد: " + "، ".join(bad[:10]))
        messages.success(request, f"شمارش ثبت شد؛ موجودی {fa(len(changed))} قطعه اصلاح شد." if changed
                         else "شمارش ثبت شد؛ همه موجودی‌ها درست بود.")
        return redirect("crm:stock_count")
    return render(request, "crm/stock_count.html", {"parts": parts})


# ---------------------------------------------------------------------------
# خلاصه شب


@owner_required
def evening(request):
    today = timezone.localdate()
    try:
        day = min(datetime.date.fromisoformat(request.GET.get("d", "")), today)
    except ValueError:
        day = today
    s = services.evening_summary(day)
    return render(request, "crm/evening.html", {
        "s": s, "day": day, "today": today, "text": services.evening_text(s),
        "prev": (day - datetime.timedelta(days=1)).isoformat(),
        "next": (day + datetime.timedelta(days=1)).isoformat() if day < today else "",
        **(left_behind_context(request) if day == today else {}),
    })
