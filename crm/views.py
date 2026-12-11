import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services, sms
from .forms import QuickVisitForm
from .models import Customer, Motorcycle, Reminder, ShopSettings, Visit, VisitItem
from .utils import normalize_phone, to_en_digits


@login_required
def dashboard(request):
    services.prepare_reminders()
    today = timezone.localdate()
    return render(
        request,
        "crm/dashboard.html",
        {
            "stats": services.dashboard_stats(today),
            "pending": services.pending_groups()[:5],
            "recent_visits": Visit.objects.select_related("motorcycle__customer")
            .prefetch_related("items__service_type")[:8],
            "auto_send": sms.auto_send_enabled(),
        },
    )


@login_required
def visit_new(request):
    if request.method == "POST":
        form = QuickVisitForm(request.POST)
        if form.is_valid():
            visit = form.save()
            customer = visit.motorcycle.customer
            msg = "مراجعه ثبت شد."
            returned = visit.attributed_reminders.filter(status=Reminder.STATUS_SENT).exists()
            if returned:
                msg += " این مشتری با پیامک یادآوری برگشته است. ✔"
            messages.success(request, msg)
            return redirect("crm:customer_detail", pk=customer.pk)
    else:
        initial = {}
        phone = normalize_phone(request.GET.get("phone", ""))
        if phone:
            initial["phone"] = phone
        form = QuickVisitForm(initial=initial)
    bike_models = (
        Motorcycle.objects.exclude(model="").values_list("model", flat=True).distinct()[:50]
    )
    return render(request, "crm/visit_form.html", {"form": form, "bike_models": bike_models})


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
        .prefetch_related("items__service_type")
    )
    open_items = (
        VisitItem.objects.open()
        .filter(visit__motorcycle__customer=customer)
        .select_related("service_type", "visit__motorcycle")
        .order_by("next_due_date")
    )
    total_spent = sum(v.total_price or 0 for v in visits)
    return render(
        request,
        "crm/customer_detail.html",
        {
            "customer": customer,
            "bikes": bikes,
            "visits": visits,
            "open_items": open_items,
            "total_spent": total_spent,
            "today": timezone.localdate(),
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
    return redirect(request.POST.get("next") or "crm:due_list")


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


@login_required
def report(request):
    shop = ShopSettings.load()
    rows = services.experiment_report()
    test, control = rows
    lift = None
    if test["rate"] is not None and control["rate"] is not None:
        lift = test["rate"] - control["rate"]
    return render(
        request,
        "crm/report.html",
        {"rows": rows, "lift": lift, "shop": shop, "stats": services.dashboard_stats()},
    )
