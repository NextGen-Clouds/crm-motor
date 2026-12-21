import datetime
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Max, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import accounting, activity, ratings, rewards, services, sitecfg, sms, tenancy, tour
from .permissions import is_owner, owner_required, safe_next
from .forms import (
    JobEditForm, JobIntakeForm, JobLineForm, PartForm, PaymentForm, QuickVisitForm,
    RecommendationForm, StockAdjustForm, StockInForm,
)
from .models import (
    Appointment, CashClosing, Customer, JobLine, JobPhoto, Motorcycle, Part,
    Payment, Recommendation, Reminder, ServiceType, ShopSettings, Visit, VisitItem,
)
from .photos import ERROR_NOT_IMAGE, set_photo
from .templatetags.crm_tags import jdate, qty
from .utils import normalize_phone, to_en_digits


SMS_LOW = 20  # زیر این مقدار، روی داشبورد صاحب تعمیرگاه یادآوری خرید پیامک دیده می‌شود


def _owner_dashboard(today):
    start, end, jmonth = services.month_bounds(today)
    month = services.monthly_report(start, end)
    pnl = accounting.profit_and_loss(month)
    series = accounting.daily_income(14, today)
    peak = max((v for _, v in series), default=0) or 1
    chart = [
        {"date": d, "value": v, "pct": round(100 * v / peak), "is_today": d == today}
        for d, v in series
    ]
    credit = sms.credit() if sms.mode() == "panel" else None
    return {
        "sms_low": credit if credit is not None and credit <= SMS_LOW else None,
        "month": month, "pnl": pnl, "month_label": services.jdatetime_month_name(jmonth),
        "chart": chart, "chart_total": sum(v for _, v in series),
        "today_money": accounting.day_summary(today), "balances": accounting.balances(),
        "top_services": services.top_services(start, end), "setup": services.setup_checklist(),
    }


@login_required
def dashboard(request):
    services.prepare_reminders()
    today = timezone.localdate()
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
            "pending": (pending := services.pending_groups())[:5],
            "pending_total": len(pending),
            "open_jobs": Visit.objects.filter(status__in=Visit.OPEN_STATUSES)
            .select_related("motorcycle__customer", "technician").order_by("date", "id")[:8],
            "auto_send": sms.auto_send_enabled(),
            "sms_low": None,  # فقط صاحب تعمیرگاه (پایین) مقدار می‌گیرد؛ نبودنش در قالب «نه None» حساب می‌شود
            "rating_ask": is_owner(request.user) and ratings.should_ask(request),
            **(_owner_dashboard(today) if is_owner(request.user) else {}),
            "statuses": statuses,
            "donut": ", ".join(segs) or "#e5e9f2 0 100%",
            "open_total": total_open,
            "appointments": Appointment.objects.filter(date=today, status=Appointment.STATUS_BOOKED)[:6],
            "recos_due": services.recommendations_due(today, extra_days=0).count(),
            "low_count": len(services.low_stock_parts()),
            "today": today,
            "first_job": (fresh := not Visit.objects.exists()),
            "start_bonus": rewards.start_progress(tenancy.current()) if is_owner(request.user) else None,
            "tour": tour.for_page(request, "dashboard", fresh),
        },
    )


@transaction.atomic
def _save_intake(form, appointment=None):
    key = form.cleaned_data.get("submission_id")
    if key:
        existing = Visit.objects.filter(submission_id=key).first()
        if existing:
            return existing, False
    visit = form.save()
    if appointment:
        appointment.status, appointment.visit, appointment.customer = Appointment.STATUS_ARRIVED, visit, visit.customer
        appointment.save(update_fields=["status", "visit", "customer"])
    return visit, True


@login_required
def visit_new(request):
    if request.method == "POST":
        form = QuickVisitForm(request.POST)
        if form.is_valid():
            visit, created = _save_intake(form)
            if not created:
                return redirect("crm:customer_detail", pk=visit.motorcycle.customer_id)
            customer = visit.motorcycle.customer
            activity.record(
                request, activity.JOB, f"سرویس سریع: کار #{visit.no} – {customer.full_name or customer.phone}",
                amount=visit.total_price, url=reverse("crm:job_detail", args=[visit.pk]), visit=visit,
            )
            msg = "سرویس ثبت شد."
            returned = visit.attributed_reminders.filter(status=Reminder.STATUS_SENT).exists()
            if returned:
                msg += " این مشتری با پیامک یادآوری برگشته است. ✔"
            messages.success(request, msg)
            rewards.after_job(request)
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
        "faults": [] if quick else ShopSettings.load().fault_list,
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
    reminder = get_object_or_404(services.pending_reminders(), pk=pk)
    services.mark_group_sent(reminder, Reminder.CHANNEL_PHONE)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True})
    messages.success(request, "به‌عنوان «ارسال‌شده» ثبت شد.")
    return redirect(safe_next(request, reverse("crm:due_list")))


@login_required
@require_POST
def reminders_send_all(request):
    if not sms.auto_send_enabled():
        messages.error(request, "ارسال خودکار پیامک فعال نیست (یا اعتبار پیامک تمام شده). از دکمه «پیامک از گوشی» استفاده کنید.")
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
    # فوری‌ها اول، بعد هر کدام موعدش نزدیک‌تر، بعد قدیمی‌ترها
    open_jobs = sorted(
        _job_qs().filter(status__in=Visit.OPEN_STATUSES),
        key=lambda j: (not j.urgent, j.promised_date or datetime.date.max, j.date, j.id),
    )
    columns = []
    for code, label in Visit.STATUS_CHOICES:
        if code in Visit.OPEN_STATUSES:
            columns.append({"code": code, "label": label, "jobs": [j for j in open_jobs if j.status == code]})
    delivered = _job_qs().filter(status=Visit.STATUS_DELIVERED, opening=False).prefetch_related("lines", "payments")[:15]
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
            visit, created = _save_intake(form, appt)
            if not created:
                return redirect("crm:job_detail", pk=visit.pk)
            customer = visit.customer
            url = reverse("crm:job_detail", args=[visit.pk])
            activity.record(
                request, activity.JOB, f"پذیرش موتور: کار #{visit.no} – {customer.full_name or customer.phone}",
                url=url, visit=visit,
            )
            deposit = form.deposit_payment
            if deposit:
                activity.record(
                    request, activity.MONEY,
                    f"بیعانه {deposit.get_method_display()} از {customer.full_name or customer.phone} برای کار #{visit.no}",
                    amount=deposit.amount, url=url, visit=visit,
                )
            messages.success(request, f"موتور پذیرش شد. شماره کار: {visit.no}" + ("؛ بیعانه ثبت شد." if deposit else ""))
            rewards.after_job(request)
            _auto_job_sms(request, visit, "intake")
            if request.POST.get("then") == "print":
                return redirect("crm:job_receipt", pk=visit.pk)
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
    ctx["tour"] = tour.for_page(request, "intake")
    return render(request, "crm/visit_form.html", ctx)


def _public_link(request, visit):
    return request.build_absolute_uri(reverse("crm:public_job", args=[visit.token.hex]))


@login_required
def job_detail(request, pk):
    visit = get_object_or_404(
        _job_qs().select_related("warranty_of").prefetch_related(
            "lines__part", "payments", "items__service_type", "photos", "recommendations", "comebacks",
        ), pk=pk,
    )
    shop = ShopSettings.load()
    owner = is_owner(request.user)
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
            "photos": visit.photos.all(),
            "photo_stages": JobPhoto.STAGE_CHOICES,
            "recos": visit.recommendations.all(),
            "reco_form": RecommendationForm(prefix="reco"),
            "open_recos": Recommendation.objects.filter(
                motorcycle=visit.motorcycle, status=Recommendation.STATUS_OPEN
            ).exclude(visit=visit),
            "auto_send": sms.can_send("ready"),
            "warranty": visit.warranty_info(shop),
            "in_warranty": visit.in_warranty(shop=shop),
            "warranty_source": visit.warranty_source(shop) if visit.is_open and not visit.warranty_of_id else None,
            "history": visit.activity.all()[:15] if owner else [],
        },
    )


@login_required
@require_POST
def job_status(request, pk):
    status = request.POST.get("status")
    back = redirect("crm:job_detail", pk=pk)
    with transaction.atomic():
        visit = get_object_or_404(Visit, pk=pk)
        previous = visit.status
        if status not in dict(Visit.STATUS_CHOICES):
            messages.error(request, "وضعیت نامعتبر است.")
            return back
        if previous == status:
            return back
        if previous in (Visit.STATUS_DELIVERED, Visit.STATUS_CANCELLED) and not is_owner(request.user):
            messages.error(request, "فقط مدیر می‌تواند کارت بسته را تغییر دهد.")
            return back
        consumed = []
        if status == Visit.STATUS_CANCELLED:
            parts = list(visit.lines.filter(kind="part", part__isnull=False).select_related("part"))
            if visit.paid and not is_owner(request.user):
                messages.error(request, "لغو کار دارای پرداخت فقط با مدیر است.")
                return back
            if parts or visit.paid:
                decisions = {line.pk: request.POST.get(f"part_{line.pk}") for line in parts}
                if (any(v not in ("used", "return") for v in decisions.values())
                        or request.POST.get("paid") != str(visit.paid)
                        or request.POST.get("quote") != visit.quote_digest()):
                    return render(request, "crm/job_cancel.html", {"job": visit, "parts": parts})
                consumed = [key for key, value in decisions.items() if value == "used"]
        visit.set_status(status, consumed=consumed)
        if status == Visit.STATUS_CANCELLED and len(parts) > len(consumed):
            messages.info(request, f"{len(parts) - len(consumed)} ردیف قطعه به انبار برگشت.")
        messages.success(request, f"وضعیت: {visit.get_status_display()}")
        activity.record(
            request, activity.JOB,
            f"وضعیت کار #{visit.no}: از «{dict(Visit.STATUS_CHOICES)[previous]}» به «{visit.get_status_display()}»",
            url=reverse("crm:job_detail", args=[pk]), visit=visit,
            sensitive=status == Visit.STATUS_CANCELLED or previous == Visit.STATUS_DELIVERED,
        )
    if status == Visit.STATUS_READY:
        _auto_job_sms(request, visit, "ready")
    return back


def _auto_job_sms(request, visit, kind):
    """اگر پنل پیامک تنظیم شده، پیامک «پذیرش» یا «آماده تحویل» خودکار می‌رود."""
    shop = ShopSettings.load()
    customer = visit.customer
    wanted = shop.auto_intake_sms if kind == "intake" else shop.auto_status_sms
    if not (wanted and customer.sms_consent and customer.phone and sms.can_send(kind)):
        return
    from . import shortlinks

    # لینک کوتاه pistonlabs.ir/j/<کد>: فراپیامک لینک داخل متغیر الگو را قبول نمی‌کند (crm/shortlinks.py)
    code = shortlinks.code_for(visit.token.hex)
    link = shortlinks.url_for(code, request.scheme) if code else _public_link(request, visit)
    text = services.job_message(visit, kind, link, shop)
    args = services.job_sms_args(visit, kind, code, shop) if code else None
    ok, error = sms.send(customer.phone, text, kind, args)
    label = sms.PATTERNS[kind][0]
    if ok:
        messages.info(request, f"پیامک «{label}» برای مشتری فرستاده شد.")
    else:
        messages.warning(request, f"پیامک «{label}» نرفت: {error}")


def _locked_job(request, visit, *, allow_payment=False):
    if visit.status == Visit.STATUS_CANCELLED or (
        visit.status == Visit.STATUS_DELIVERED and not allow_payment and not is_owner(request.user)
    ):
        messages.error(request, "ویرایش این کارت بسته است. با مدیر تعمیرگاه هماهنگ کنید.")
        return True
    return False


@login_required
@require_POST
@transaction.atomic
def job_update(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    if _locked_job(request, visit):
        return redirect("crm:job_detail", pk=pk)
    old_discount, old_warranty = visit.discount, visit.warranty_days
    form = JobEditForm(request.POST, instance=visit)
    if form.is_valid():
        form.save()
        visit.recalc()
        messages.success(request, "ذخیره شد.")
        url = reverse("crm:job_detail", args=[pk])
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
            activity.record(
                request, activity.JOB, f"ویرایش کار #{visit.no}: {'، '.join(others)}", url=url, visit=visit,
            )
    else:
        messages.error(request, "اطلاعات کار ذخیره نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect("crm:job_detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def job_line_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    if _locked_job(request, visit):
        return redirect("crm:job_detail", pk=pk)
    form = JobLineForm(request.POST)
    if form.is_valid():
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
            amount=int(line.amount), url=reverse("crm:job_detail", args=[pk]), visit=visit, sensitive=below,
        )
        if line.part_id:
            stock = services.parts_with_stock().get(pk=line.part_id).stock
            if stock < 0:
                messages.warning(request, f"موجودی «{line.part.name}» در انبار منفی شد. خرید آن را در انبار ثبت کنید.")
    else:
        messages.error(request, "ردیف اضافه نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect(reverse("crm:job_detail", args=[pk]) + "#lines")


@login_required
@require_POST
@transaction.atomic
def job_line_delete(request, pk, line_id):
    line = get_object_or_404(JobLine, pk=line_id, visit_id=pk)
    visit = line.visit
    if _locked_job(request, visit):
        return redirect("crm:job_detail", pk=pk)
    text, amount = f"ردیف «{line.description}» از کار #{visit.no} حذف شد", int(line.amount)
    line.delete()
    visit.recalc()
    activity.record(
        request, activity.JOB, text, amount=amount, url=reverse("crm:job_detail", args=[pk]), visit=visit,
        sensitive=not visit.is_open or visit.payments.exists(),
    )
    return redirect(reverse("crm:job_detail", args=[pk]) + "#lines")


@login_required
@require_POST
@transaction.atomic
def job_payment_add(request, pk):
    visit = get_object_or_404(Visit, pk=pk)
    if _locked_job(request, visit, allow_payment=True):
        return redirect("crm:job_detail", pk=pk)
    form = PaymentForm(request.POST)
    if form.is_valid():
        key = form.cleaned_data.get("submission_id")
        if key and Payment.objects.filter(submission_id=key).exists():
            return redirect("crm:job_detail", pk=visit.pk)
        payment = form.save(commit=False)
        payment.submission_id = key
        payment.visit = visit
        payment.save()
        messages.success(request, "پرداخت ثبت شد.")
        customer = visit.customer
        activity.record(
            request, activity.MONEY,
            f"دریافت {payment.get_method_display()} از {customer.full_name or customer.phone} برای کار #{visit.no}",
            amount=payment.amount, url=reverse("crm:job_detail", args=[pk]), visit=visit,
        )
    else:
        messages.error(request, "پرداخت ثبت نشد: " + "؛ ".join(e for errs in form.errors.values() for e in errs))
    return redirect(reverse("crm:job_detail", args=[pk]) + "#payments")


@login_required
@require_POST
@transaction.atomic
def job_payment_delete(request, pk, payment_id):
    payment = get_object_or_404(Payment.objects.select_related("visit"), pk=payment_id, visit_id=pk)
    visit = payment.visit
    if _locked_job(request, visit):
        return redirect("crm:job_detail", pk=pk)
    back = reverse("crm:job_detail", args=[pk]) + "#payments"
    closed_until = CashClosing.objects.aggregate(d=Max("date"))["d"]
    if closed_until and payment.date <= closed_until and not is_owner(request.user):
        messages.error(request, "صندوق آن روز بسته شده. فقط مدیر می‌تواند این پرداخت را حذف کند.")
        return redirect(back)
    payment.delete()
    messages.success(request, "پرداخت حذف شد.")
    activity.record(
        request, activity.MONEY,
        f"حذف دریافت {payment.get_method_display()} (تاریخ {jdate(payment.date)}) از کار #{payment.visit.no}",
        amount=payment.amount, url=reverse("crm:job_detail", args=[pk]), visit=payment.visit, sensitive=True,
    )
    return redirect(back)


# ---------------------------------------------------------------------------
# گارانتی و برگشتی


@login_required
@require_POST
def job_comeback(request, pk):
    """موتور برای ایراد همان تعمیر برگشته: کار جدید ساخته و به کار اصلی وصل می‌شود."""
    original = get_object_or_404(Visit.objects.select_related("warranty_of", "technician", "motorcycle"), pk=pk)
    root = original.warranty_of or original
    if root.status != Visit.STATUS_DELIVERED:
        messages.error(request, "برگشتی فقط برای کار تحویل‌شده ثبت می‌شود.")
        return redirect("crm:job_detail", pk=pk)
    km_text = to_en_digits(request.POST.get("km", "")).replace(",", "").replace("٬", "").strip()
    km = int(km_text) if km_text.isdigit() else None
    today = timezone.localdate()
    covered = root.in_warranty(today, km)
    tech = root.technician if root.technician and root.technician.is_active else None
    complaint = request.POST.get("complaint", "").strip()[:1000]
    with transaction.atomic():
        visit = Visit.objects.create(
            motorcycle=root.motorcycle, date=today, km=km, technician=tech,
            complaint=complaint or f"برگشتی کار #{root.no}", warranty_of=root, warranty_covered=covered,
        )
        if km and (not root.motorcycle.current_km or km > root.motorcycle.current_km):
            Motorcycle.objects.filter(pk=root.motorcycle_id).update(current_km=km)
    activity.record(
        request, activity.JOB,
        f"برگشتی کار #{root.no} پذیرش شد: کار #{visit.no}"
        + (" – رایگان (در گارانتی)" if covered else " – خارج از گارانتی، پولی"),
        url=reverse("crm:job_detail", args=[visit.pk]), visit=visit,
    )
    if covered:
        messages.success(request, f"برگشتی ثبت شد (کار #{visit.no}). در گارانتی است و برای مشتری رایگان حساب می‌شود.")
    else:
        messages.warning(request, f"برگشتی ثبت شد (کار #{visit.no}). گارانتی تمام شده؛ هزینه با مشتری است مگر رایگانش کنید.")
    return redirect("crm:job_detail", pk=visit.pk)


@login_required
@require_POST
@transaction.atomic
def job_warranty(request, pk):
    """وصل کردن کار به کار قبلی به‌عنوان برگشتی، جدا کردن، یا رایگان/پولی کردن آن."""
    visit = get_object_or_404(Visit, pk=pk)
    if _locked_job(request, visit):
        return redirect("crm:job_detail", pk=pk)
    action = request.POST.get("action")
    url = reverse("crm:job_detail", args=[pk])
    if action == "link":
        source = visit.warranty_source()
        if not source:
            messages.error(request, "کار قبلیِ در گارانتی برای این موتور پیدا نشد.")
            return redirect(url)
        visit.warranty_of, visit.warranty_covered = source, True
        text, sensitive = f"کار #{visit.no} برگشتی گارانتی کار #{source.no} شد (رایگان)", True
    elif action == "unlink" and visit.warranty_of_id:
        visit.warranty_of, visit.warranty_covered = None, False
        text, sensitive = f"کار #{visit.no} دیگر برگشتی حساب نمی‌شود", False
    elif action in ("cover", "charge") and visit.warranty_of_id:
        visit.warranty_covered = action == "cover"
        text = f"کار #{visit.no} رایگان (گارانتی) شد" if visit.warranty_covered else f"کار #{visit.no} پولی شد (بدون گارانتی)"
        sensitive = visit.warranty_covered
    else:
        messages.error(request, "درخواست نامعتبر است.")
        return redirect(url)
    with transaction.atomic():
        visit.save(update_fields=["warranty_of", "warranty_covered"])
        visit.recalc()
    activity.record(request, activity.JOB, text, amount=visit.warranty_waived or None, url=url, visit=visit,
                    sensitive=sensitive)
    messages.success(request, "ذخیره شد.")
    return redirect(url)


# ---------------------------------------------------------------------------
# صفحه عمومی مشتری (بدون ورود، با لینک اختصاصی)


def _visit_by_token(token):
    try:
        uid = uuid.UUID(hex=token)
    except ValueError:
        raise Http404
    return get_object_or_404(
        Visit.objects.select_related("motorcycle__customer", "warranty_of").prefetch_related("lines", "payments"),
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
            "can_approve": visit.can_approve,
            "photos": visit.photos.all(),
            "recos": visit.recommendations.filter(status=Recommendation.STATUS_OPEN),
            "warranty": visit.warranty_info(shop),
        },
    )


@require_POST
@transaction.atomic
def public_job_approve(request, token):
    visit = _visit_by_token(token)
    if visit.can_approve and request.POST.get("quote") == visit.quote_digest():
        again = visit.approval_changed
        before = visit.approved_total
        visit.approved_at, visit.approved_total = timezone.now(), visit.grand_total
        visit.approved_digest = visit.quote_digest(include_discount=False)
        visit.save(update_fields=["approved_at", "approved_total", "approved_digest"])
        if visit.status in (Visit.STATUS_WAITING_APPROVAL, Visit.STATUS_RECEIVED):
            visit.set_status(Visit.STATUS_IN_PROGRESS)
        text = (f"مشتری مبلغ تازه کار #{visit.no} را تأیید کرد (قبلاً {before:,} تومان)" if again
                else f"مشتری برآورد کار #{visit.no} را از لینک خودش تأیید کرد")
        activity.record(
            request, activity.JOB, text,
            amount=visit.grand_total, url=reverse("crm:job_detail", args=[visit.pk]), visit=visit,
        )
    elif visit.can_approve:
        return redirect(reverse("crm:public_job", args=[token]) + "?changed=1")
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
        old = {"sell_price": part.sell_price, "buy_price": part.buy_price} if part else {}
        form = PartForm(request.POST, request.FILES, instance=part, owner=is_owner(request.user))
        if form.is_valid():
            part = form.save()
            messages.success(request, "قطعه ذخیره شد.")
            url = reverse("crm:part_detail", args=[part.pk])
            if not old:
                activity.record(request, activity.STOCK, f"قطعه جدید «{part.name}»", url=url)
            else:
                changes = [
                    f"{form.fields[f].label} از {activity.toman(old[f])} به {activity.toman(getattr(part, f))}"
                    for f in ("sell_price", "buy_price") if f in form.fields and old[f] != getattr(part, f)
                ]
                others = [form.fields[f].label for f in form.changed_data if f not in old and f != "photo"]
                if changes or others:
                    activity.record(
                        request, activity.STOCK, f"ویرایش قطعه «{part.name}»: " + "، ".join(changes + others),
                        url=url, sensitive=part.sell_price < old["sell_price"],
                    )
            photo = request.FILES.get("photo")
            if photo and not set_photo(part, photo):
                messages.warning(request, "قطعه ذخیره شد ولی " + ERROR_NOT_IMAGE)
            return redirect("crm:part_detail", pk=part.pk)
    else:
        form = PartForm(instance=part, owner=is_owner(request.user))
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
                invoice = in_form.save(part)
                messages.success(request, "خرید ثبت شد.")
                activity.record(
                    request, activity.STOCK,
                    f"خرید {qty(in_form.cleaned_data['qty'])} {part.unit} «{part.name}» (فاکتور #{invoice.pk})",
                    amount=invoice.total, url=reverse("crm:purchase_detail", args=[invoice.pk]),
                )
                return redirect("crm:part_detail", pk=pk)
        else:
            adjust_form = StockAdjustForm(request.POST, prefix="adj")
            if adjust_form.is_valid():
                before = part.stock
                diff = adjust_form.save(part)
                messages.success(request, "موجودی اصلاح شد.")
                if diff:
                    activity.record(
                        request, activity.STOCK,
                        f"اصلاح موجودی «{part.name}»: از {qty(before)} به {qty(adjust_form.cleaned_data['counted'])} {part.unit}",
                        url=reverse("crm:part_detail", args=[pk]), sensitive=diff < 0,
                    )
                return redirect("crm:part_detail", pk=pk)
    return render(
        request, "crm/part_detail.html",
        {"part": part, "moves": part.moves.select_related("line__visit", "purchase_line__invoice", "sale_line")[:50],
         "in_form": in_form, "adjust_form": adjust_form},
    )


# ---------------------------------------------------------------------------
# بدهکاران و منو


@owner_required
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
            "support": sitecfg.contact_links(),
        },
    )
