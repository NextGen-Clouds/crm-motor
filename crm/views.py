import datetime
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import accounting, services, sms
from .permissions import is_owner, owner_required, safe_next
from .forms import (
    JobEditForm, JobIntakeForm, JobLineForm, PartForm, PaymentForm, QuickVisitForm,
    RecommendationForm, StockAdjustForm, StockInForm,
)
from .models import (
    INTAKE_CHECKLIST, Appointment, Customer, JobLine, JobPhoto, Motorcycle, Part, Payment, Recommendation,
    Reminder, ServiceType, ShopSettings, Visit, VisitItem,
)
from .utils import normalize_phone, to_en_digits


@login_required
def dashboard(request):
    services.prepare_reminders()
    today = timezone.localdate()
    start, end, jmonth = services.month_bounds(today)
    month = services.monthly_report(start, end)
    pnl = accounting.profit_and_loss(month)
    series = accounting.daily_income(14, today)
    peak = max((v for _, v in series), default=0) or 1
    chart = [
        {"date": d, "value": v, "pct": round(100 * v / peak), "is_today": d == today}
        for d, v in series
    ]
    statuses = services.status_counts()
    total_open = sum(s["count"] for s in statuses)
    colors = {"received": "#94a3b8", "approval": "#f59e0b", "progress": "#3b82f6", "parts": "#f43f5e", "ready": "#10b981"}
    segs, acc = [], 0
    for st in statuses:
        if st["count"]:
            share = 100 * st["count"] / total_open
            segs.append(f"{colors[st['code']]} {acc:.1f}% {acc + share:.1f}%")
            acc += share
        st["color"] = colors[st["code"]]
    return render(
        request,
        "crm/dashboard.html",
        {
            "stats": services.dashboard_stats(today),
            "pending": services.pending_groups()[:5],
            "open_jobs": Visit.objects.filter(status__in=Visit.OPEN_STATUSES)
            .select_related("motorcycle__customer", "technician").order_by("date", "id")[:8],
            "auto_send": sms.auto_send_enabled(),
            "month": month,
            "pnl": pnl,
            "month_label": f"{services.jdatetime_month_name(jmonth)}",
            "chart": chart,
            "chart_total": sum(v for _, v in series),
            "statuses": statuses,
            "donut": ", ".join(segs) or "#e5e9f2 0 100%",
            "open_total": total_open,
            "today_money": accounting.day_summary(today),
            "balances": accounting.balances(),
            "appointments": Appointment.objects.filter(date=today, status=Appointment.STATUS_BOOKED)[:6],
            "recos_due": services.recommendations_due(today, extra_days=0).count(),
            "low_count": len(services.low_stock_parts()),
            "top_services": services.top_services(start, end),
            "today": today,
            "setup": services.setup_checklist() if request.user.is_staff else None,
        },
    )


@login_required
def visit_new(request):
    if request.method == "POST":
        form = QuickVisitForm(request.POST)
        if form.is_valid():
            visit = form.save()
            customer = visit.motorcycle.customer
            msg = "سرویس ثبت شد."
            returned = visit.attributed_reminders.filter(status=Reminder.STATUS_SENT).exists()
            if returned:
                msg += " این مشتری با پیامک یادآوری برگشته است. ✔"
            messages.success(request, msg)
            return redirect("crm:customer_detail", pk=customer.pk)
    else:
        form = QuickVisitForm(initial=_phone_initial(request))
    return render(request, "crm/visit_form.html", _form_context(form, quick=True))


def _phone_initial(request):
    phone = normalize_phone(request.GET.get("phone", ""))
    return {"phone": phone} if phone else {}


def _form_context(form, quick):
    return {
        "form": form,
        "quick": quick,
        "catalog": services.bike_catalog(),
        "prices": {st.pk: st.default_price for st in ServiceType.objects.filter(is_active=True)},
    }


@login_required
def customer_lookup(request):
    """برای فرم ثبت سریع: با وارد کردن موبایل، اطلاعات مشتری قبلی پر می‌شود."""
    phone = normalize_phone(request.GET.get("phone", ""))
    if not phone:
        return JsonResponse({"found": False, "valid": False})
    customer = Customer.objects.filter(phone=phone).prefetch_related("motorcycles").first()
    if not customer:
        return JsonResponse({"found": False, "valid": True})
    return JsonResponse(
        {
            "found": True,
            "valid": True,
            "first_name": customer.first_name,
            "last_name": customer.last_name,
            "sms_consent": customer.sms_consent,
            "motorcycles": [
                {
                    "id": b.id,
                    "label": str(b),
                    "brand": b.brand,
                    "model": b.model,
                    "plate": b.plate,
                    "current_km": b.current_km,
                    "daily_km": b.daily_km,
                }
                for b in customer.motorcycles.all()
            ],
        }
    )


@login_required
def customer_list(request):
    q = to_en_digits(request.GET.get("q", "")).strip()
    customers = Customer.objects.annotate(last_visit=Max("motorcycles__visits__date"))
    if q:
        phone = normalize_phone(q)
        cond = (
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(phone__contains=q)
            | Q(motorcycles__plate__icontains=q)
            | Q(motorcycles__model__icontains=q)
        )
        if phone:
            cond |= Q(phone=phone)
        customers = customers.filter(cond).distinct()
    customers = customers.order_by("-last_visit", "-created_at")
    page = Paginator(customers, 30).get_page(request.GET.get("page"))
    if q and page.paginator.count == 1:
        return redirect("crm:customer_detail", pk=page.object_list[0].pk)
    return render(request, "crm/customer_list.html", {"page": page, "q": q})


@login_required
def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    bikes = customer.motorcycles.all()
    visits = (
        Visit.objects.filter(motorcycle__customer=customer)
        .select_related("motorcycle")
        .prefetch_related("lines")
    )
    open_items = (
        VisitItem.objects.open()
        .filter(visit__motorcycle__customer=customer)
        .select_related("service_type", "visit__motorcycle")
        .order_by("next_due_date")
    )
    total_spent = sum(v.total_price or 0 for v in visits if v.status == Visit.STATUS_DELIVERED)
    return render(
        request,
        "crm/customer_detail.html",
        {
            "customer": customer,
            "bikes": bikes,
            "visits": visits,
            "open_items": open_items,
            "total_spent": total_spent,
            "balance": customer.balance(),
            "today": timezone.localdate(),
            "recos": Recommendation.objects.filter(motorcycle__customer=customer)
            .exclude(status=Recommendation.STATUS_DISMISSED).select_related("motorcycle"),
            "sales": customer.sales.prefetch_related("lines")[:10],
            "appointments": customer.appointments.filter(
                date__gte=timezone.localdate(), status=Appointment.STATUS_BOOKED
            ),
        },
    )


@login_required
def due_list(request):
    services.prepare_reminders()
    today = timezone.localdate()
    shop = ShopSettings.load()
    items = list(services.due_items(today, extra_days=7))
    limit = today + datetime.timedelta(days=shop.lead_days)
    due_now = _cards([i for i in items if i.next_due_date <= limit])
    upcoming = _cards([i for i in items if i.next_due_date > limit])
    return render(
        request,
        "crm/due_list.html",
        {
            "due_now": due_now,
            "upcoming": upcoming,
            "today": today,
            "auto_send": sms.auto_send_enabled(),
            "pending_count": len(services.pending_groups()),
            "recos": [
                {"reco": r, "sms": services.recommendation_message(r, shop)}
                for r in services.recommendations_due(today)
            ],
        },
    )


def _cards(items):
    """سرویس‌های یک موتور که یک پیامک مشترک دارند، یک کارت می‌شوند."""
    cards = {}
    for item in items:
        reminder = getattr(item, "reminder", None)  # RelatedObjectDoesNotExist is an AttributeError
        bike = item.visit.motorcycle
        key = (bike.id, reminder.code) if reminder else (bike.id, None)
        card = cards.setdefault(
            key,
            {"customer": bike.customer, "motorcycle": bike, "items": [], "reminder": reminder,
             "due_date": item.next_due_date},
        )
        card["items"].append(item)
        card["due_date"] = min(card["due_date"], item.next_due_date)
    return sorted(cards.values(), key=lambda c: c["due_date"])


@login_required
@require_POST
def reminder_mark_sent(request, pk):
    """وقتی پیامک از گوشی خود مغازه فرستاده می‌شود."""
    reminder = get_object_or_404(Reminder, pk=pk)
    services.mark_group_sent(reminder, Reminder.CHANNEL_PHONE)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True})
    messages.success(request, "به‌عنوان «ارسال‌شده» ثبت شد.")
    return redirect(safe_next(request, reverse("crm:due_list")))


@login_required
@require_POST
def reminders_send_all(request):
    if not sms.auto_send_enabled():
        messages.error(request, "پنل پیامک تنظیم نشده است. از دکمه «پیامک از گوشی» استفاده کنید.")
        return redirect("crm:due_list")
    services.prepare_reminders()
    sent, failed = services.send_pending_via_panel()
    if failed:
        messages.warning(request, f"{sent} پیامک ارسال شد، {failed} پیامک خطا داشت.")
    else:
        messages.success(request, f"{sent} پیامک ارسال شد.")
    return redirect("crm:due_list")


@owner_required
def report(request):
    import jdatetime

    shop = ShopSettings.load()
    start, end, jmonth = services.month_bounds()
    offset = services.parse_offset(request.GET.get("m"))
    if offset:
        jmonth = services.shift_month(jmonth, offset)
        start = jmonth.togregorian()
        end = services.shift_month(jmonth, 1).togregorian() - datetime.timedelta(days=1)
    rows = services.experiment_report()
    test, control = rows
    lift = None
    if test["rate"] is not None and control["rate"] is not None:
        lift = test["rate"] - control["rate"]
    month = services.monthly_report(start, end)
    return render(
        request,
        "crm/report.html",
        {
            "rows": rows, "lift": lift, "shop": shop, "stats": services.dashboard_stats(),
            "month": month,
            "pnl": accounting.profit_and_loss(month),
            "payable": accounting.payables_total(),
            "purchases": accounting.purchases_in(start, end),
            "top_services": services.top_services(start, end, limit=8),
            "month_label": f"{jdatetime.date.j_months_fa[jmonth.month - 1]} {jmonth.year}",
            "prev_m": offset - 1, "next_m": offset + 1 if offset < 0 else None,
        },
    )


# ---------------------------------------------------------------------------
# کارت کار


def _job_qs():
    return Visit.objects.select_related("motorcycle__customer", "technician")


@login_required
def jobs_board(request):
    open_jobs = list(_job_qs().filter(status__in=Visit.OPEN_STATUSES).order_by("date", "id"))
    columns = []
    for code, label in Visit.STATUS_CHOICES:
        if code in Visit.OPEN_STATUSES:
            columns.append({"code": code, "label": label, "jobs": [j for j in open_jobs if j.status == code]})
    delivered = _job_qs().filter(status=Visit.STATUS_DELIVERED).prefetch_related("lines", "payments")[:15]
    return render(
        request, "crm/jobs_board.html",
        {"columns": columns, "delivered": delivered, "open_count": len(open_jobs)},
    )


@login_required
def job_new(request):
    appt = None
    appt_id = request.POST.get("appointment") or request.GET.get("appointment")
    if appt_id and str(appt_id).isdigit():
        appt = Appointment.objects.filter(pk=appt_id).first()
    if request.method == "POST":
        form = JobIntakeForm(request.POST)
        if form.is_valid():
            visit = form.save()
            if appt:
                appt.status, appt.visit, appt.customer = Appointment.STATUS_ARRIVED, visit, visit.customer
                appt.save(update_fields=["status", "visit", "customer"])
            messages.success(request, f"موتور پذیرش شد. شماره کار: {visit.pk}")
            return redirect("crm:job_detail", pk=visit.pk)
    else:
        initial = _phone_initial(request)
        if appt:
            initial.update({"phone": appt.phone, "complaint": appt.service})
            if appt.name and not appt.customer_id:
                first, _, last = appt.name.partition(" ")
                initial.update({"first_name": first, "last_name": last})
            if appt.bike:
                brand = services.split_brand(appt.bike)
                initial["bike_brand"], initial["bike_model"] = brand
        form = JobIntakeForm(initial=initial)
    ctx = _form_context(form, quick=False)
    ctx["appointment"] = appt
    return render(request, "crm/visit_form.html", ctx)


def _public_link(request, visit):
    return request.build_absolute_uri(reverse("crm:public_job", args=[visit.token.hex]))


@login_required
def job_detail(request, pk):
    visit = get_object_or_404(
        _job_qs().prefetch_related("lines__part", "payments", "items__service_type", "photos", "recommendations"), pk=pk
    )
    shop = ShopSettings.load()
    link = _public_link(request, visit)
    customer = visit.customer
    parts = services.parts_with_stock().filter(is_active=True)
    return render(
        request,
        "crm/job_detail.html",
        {
            "job": visit,
            "customer": customer,
            "line_form": JobLineForm(),
            "payment_form": PaymentForm(initial={"amount": max(visit.balance, 0) or ""}),
            "edit_form": JobEditForm(instance=visit),
            "statuses": Visit.STATUS_CHOICES,
            "public_link": link,
            "estimate_sms": services.job_message(visit, "estimate", link, shop),
            "ready_sms": services.job_message(visit, "ready", link, shop),
            "service_prices": {st.pk: st.default_price for st in ServiceType.objects.filter(is_active=True)},
            "part_prices": {p.pk: {"price": p.sell_price, "stock": float(p.stock)} for p in parts},
            "customer_balance": customer.balance(),
            "checklist_all": INTAKE_CHECKLIST,
            "photos": visit.photos.all(),
            "photo_stages": JobPhoto.STAGE_CHOICES,
            "recos": visit.recommendations.all(),
            "reco_form": RecommendationForm(prefix="reco"),
            "open_recos": Recommendation.objects.filter(
                motorcycle=visit.motorcycle, status=Recommendation.STATUS_OPEN
            ).exclude(visit=visit),
            "auto_send": sms.auto_send_enabled(),
        },
    )


@login_required
@require_POST
def job_status(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    status = request.POST.get("status")
    if status not in dict(Visit.STATUS_CHOICES):
        messages.error(request, "وضعیت نامعتبر است.")
    else:
        previous = visit.status
        visit.set_status(status)
        messages.success(request, f"وضعیت: {visit.get_status_display()}")
        if status == Visit.STATUS_READY and previous != status:
            _auto_ready_sms(request, visit)
    return redirect("crm:job_detail", pk=pk)


def _auto_ready_sms(request, visit):
    """اگر پنل پیامک تنظیم شده، پیامک «آماده تحویل» خودکار می‌رود."""
    shop = ShopSettings.load()
    customer = visit.customer
    if not (sms.auto_send_enabled() and shop.auto_status_sms and customer.sms_consent):
        return
    text = services.job_message(visit, "ready", _public_link(request, visit), shop)
    ok, error = sms.send_sms(customer.phone, text)
    if ok:
        messages.info(request, "پیامک «آماده تحویل» برای مشتری فرستاده شد.")
    else:
        messages.warning(request, f"پیامک خودکار نرفت: {error}")


@login_required
@require_POST
def job_update(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    form = JobEditForm(request.POST, instance=visit)
    if form.is_valid():
        form.save()
        visit.recalc()
        messages.success(request, "ذخیره شد.")
    else:
        messages.error(request, "اطلاعات کار ذخیره نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect("crm:job_detail", pk=pk)


@login_required
@require_POST
def job_line_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    form = JobLineForm(request.POST)
    if form.is_valid():
        line = form.save(visit)
        if line.part_id:
            stock = services.parts_with_stock().get(pk=line.part_id).stock
            if stock < 0:
                messages.warning(request, f"موجودی «{line.part.name}» در انبار منفی شد. خرید آن را در انبار ثبت کنید.")
    else:
        messages.error(request, "ردیف اضافه نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect(reverse("crm:job_detail", args=[pk]) + "#lines")


@login_required
@require_POST
def job_line_delete(request, pk, line_id):
    line = get_object_or_404(JobLine, pk=line_id, visit_id=pk)
    visit = line.visit
    line.delete()
    visit.recalc()
    return redirect(reverse("crm:job_detail", args=[pk]) + "#lines")


@login_required
@require_POST
def job_payment_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    form = PaymentForm(request.POST)
    if form.is_valid():
        payment = form.save(commit=False)
        payment.visit = visit
        payment.save()
        messages.success(request, "پرداخت ثبت شد.")
    else:
        messages.error(request, "پرداخت ثبت نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect(reverse("crm:job_detail", args=[pk]) + "#payments")


@login_required
@require_POST
def job_payment_delete(request, pk, payment_id):
    get_object_or_404(Payment, pk=payment_id, visit_id=pk).delete()
    return redirect(reverse("crm:job_detail", args=[pk]) + "#payments")


# ---------------------------------------------------------------------------
# صفحه عمومی مشتری (بدون ورود، با لینک اختصاصی)


def _visit_by_token(token):
    try:
        uid = uuid.UUID(hex=token)
    except ValueError:
        raise Http404
    return get_object_or_404(
        Visit.objects.select_related("motorcycle__customer").prefetch_related("lines", "payments"),
        token=uid,
    )


def public_job(request, token):
    visit = _visit_by_token(token)
    shop = ShopSettings.load()
    steps = [
        (Visit.STATUS_RECEIVED, "پذیرش"), (Visit.STATUS_IN_PROGRESS, "در حال تعمیر"),
        (Visit.STATUS_READY, "آماده تحویل"), (Visit.STATUS_DELIVERED, "تحویل شد"),
    ]
    order = {
        Visit.STATUS_RECEIVED: 0, Visit.STATUS_WAITING_APPROVAL: 0, Visit.STATUS_IN_PROGRESS: 1,
        Visit.STATUS_WAITING_PARTS: 1, Visit.STATUS_READY: 2, Visit.STATUS_DELIVERED: 3,
    }
    current = order.get(visit.status, -1)
    return render(
        request,
        "crm/public_job.html",
        {
            "job": visit, "shop": shop,
            "steps": [(label, i <= current) for i, (_, label) in enumerate(steps)],
            "can_approve": visit.status in (Visit.STATUS_WAITING_APPROVAL, Visit.STATUS_RECEIVED)
            and not visit.approved_at and visit.lines.exists(),
            "photos": visit.photos.all(),
            "recos": visit.recommendations.filter(status=Recommendation.STATUS_OPEN),
        },
    )


@require_POST
def public_job_approve(request, token):
    visit = _visit_by_token(token)
    if not visit.approved_at and visit.status in (Visit.STATUS_WAITING_APPROVAL, Visit.STATUS_RECEIVED):
        visit.approved_at = timezone.now()
        visit.save(update_fields=["approved_at"])
        visit.set_status(Visit.STATUS_IN_PROGRESS)
    return redirect("crm:public_job", token=token)


# ---------------------------------------------------------------------------
# انبار


@login_required
def parts_list(request):
    q = to_en_digits(request.GET.get("q", "")).strip()
    parts = services.parts_with_stock().order_by("-is_active", "category", "name")
    if q:
        from .views_money import search_parts_q

        parts = parts.filter(search_parts_q(q))
    category = request.GET.get("cat", "")
    if category:
        parts = parts.filter(category=category)
    low_only = request.GET.get("low") == "1"
    parts = list(parts)
    if low_only:
        low_ids = {p.pk for p in services.low_stock_parts()}
        parts = [p for p in parts if p.pk in low_ids]
    value = sum(max(p.stock, 0) * p.buy_price for p in parts if p.is_active)
    return render(
        request, "crm/parts_list.html",
        {"parts": parts, "q": q, "low_only": low_only, "stock_value": int(value),
         "low_count": len(services.low_stock_parts()), "category": category,
         "categories": [c for c in services.part_categories() if Part.objects.filter(category=c).exists()]},
    )


@login_required
def part_edit(request, pk=None):
    part = get_object_or_404(Part, pk=pk) if pk else None
    if request.method == "POST":
        form = PartForm(request.POST, instance=part)
        if form.is_valid():
            part = form.save()
            messages.success(request, "قطعه ذخیره شد.")
            return redirect("crm:part_detail", pk=part.pk)
    else:
        form = PartForm(instance=part)
    return render(request, "crm/part_form.html", {"form": form, "part": part, "categories": services.part_categories()})


@login_required
def part_detail(request, pk):
    part = get_object_or_404(services.parts_with_stock(), pk=pk)
    in_form = StockInForm(prefix="in")
    adjust_form = StockAdjustForm(prefix="adj")
    if request.method == "POST":
        if "in-qty" in request.POST:
            if not is_owner(request.user):
                messages.error(request, "ثبت خرید فقط برای مدیر است.")
                return redirect("crm:part_detail", pk=pk)
            in_form = StockInForm(request.POST, prefix="in")
            if in_form.is_valid():
                in_form.save(part)
                messages.success(request, "خرید ثبت شد.")
                return redirect("crm:part_detail", pk=pk)
        else:
            adjust_form = StockAdjustForm(request.POST, prefix="adj")
            if adjust_form.is_valid():
                adjust_form.save(part)
                messages.success(request, "موجودی اصلاح شد.")
                return redirect("crm:part_detail", pk=pk)
    return render(
        request, "crm/part_detail.html",
        {"part": part, "moves": part.moves.select_related("line__visit", "purchase_line__invoice", "sale_line")[:50],
         "in_form": in_form, "adjust_form": adjust_form},
    )


# ---------------------------------------------------------------------------
# بدهکاران و منو


@login_required
def debtors(request):
    shop = ShopSettings.load()
    rows = [
        {"customer": c, "balance": b, "sms": services.debt_message(c, b, shop)}
        for c, b in services.debtors()
    ]
    return render(request, "crm/debtors.html", {"rows": rows, "total": sum(r["balance"] for r in rows)})


@login_required
def more(request):
    return render(
        request, "crm/more.html",
        {
            "low_count": len(services.low_stock_parts()), "pending": len(services.pending_groups()),
            "recos_due": services.recommendations_due(extra_days=0).count(),
            "appts_today": Appointment.objects.filter(
                date=timezone.localdate(), status=Appointment.STATUS_BOOKED
            ).count(),
        },
    )
