"""منطق اصلی: ساخت یادآوری‌ها، ارسال، و نسبت دادن برگشت مشتری به یادآوری."""
import datetime

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from . import sms
from .models import Customer, Reminder, ShopSettings, Visit, VisitItem


class _SafeDict(dict):
    def __missing__(self, key):
        return ""


def join_fa(names):
    """["الف", "ب", "ج"] → «الف، ب و ج»"""
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return "، ".join(names[:-1]) + " و " + names[-1]


def render_message(customer, motorcycle, service_names, code, shop=None):
    shop = shop or ShopSettings.load()
    return shop.reminder_template.format_map(
        _SafeDict(
            name=customer.first_name or customer.full_name or "",
            service=join_fa(service_names),
            bike=motorcycle.model or "موتور شما",
            code=code,
            shop=shop.name,
            phone=shop.phone,
        )
    ).strip()


def group_key(reminder):
    """یادآوری‌های هم‌زمانِ یک موتور یک پیامک مشترک دارند (کد یکسان)."""
    return (reminder.motorcycle_id, reminder.code)


def due_items(today=None, extra_days=0):
    """سرویس‌های باز که تا (امروز + روزهای یادآوری + extra_days) سررسید می‌شوند."""
    today = today or timezone.localdate()
    shop = ShopSettings.load()
    limit = today + datetime.timedelta(days=shop.lead_days + extra_days)
    return (
        VisitItem.objects.open()
        .filter(next_due_date__lte=limit)
        .select_related("visit__motorcycle__customer", "service_type", "reminder")
        .order_by("next_due_date")
    )


@transaction.atomic
def prepare_reminders(today=None):
    """
    برای هر سرویس سررسیده‌ای که هنوز یادآوری ندارد، یک ردیف یادآوری می‌سازد.
    سرویس‌های هم‌زمانِ یک موتور در یک پیامک با یک کد جمع می‌شوند.
    گروه پیامک‌گیر → pending (منتظر ارسال)، گروه کنترل → holdout (پیامک نمی‌رود).
    تکرار این تابع بی‌خطر است. تعداد ردیف‌های ساخته‌شده را برمی‌گرداند.
    """
    shop = ShopSettings.load()
    items = due_items(today).filter(
        reminder__isnull=True, visit__motorcycle__customer__sms_consent=True
    )
    by_bike = {}
    for item in items:
        by_bike.setdefault(item.visit.motorcycle_id, []).append(item)
    created = 0
    for bike_items in by_bike.values():
        motorcycle = bike_items[0].visit.motorcycle
        customer = motorcycle.customer
        group = customer.ab_group if shop.experiment_enabled else Customer.GROUP_TEST
        code = Reminder.new_code()
        names = list(dict.fromkeys(i.service_type.name for i in bike_items))
        message = render_message(customer, motorcycle, names, code, shop)
        status = (
            Reminder.STATUS_HOLDOUT if group == Customer.GROUP_CONTROL else Reminder.STATUS_PENDING
        )
        for item in bike_items:
            Reminder.objects.create(
                visit_item=item, customer=customer, motorcycle=motorcycle,
                ab_group=group, code=code, status=status, message=message,
            )
            created += 1
    return created


def pending_reminders():
    """یادآوری‌های منتظر ارسال که سرویسشان هنوز انجام نشده."""
    open_ids = VisitItem.objects.open().values("id")
    return (
        Reminder.objects.filter(status__in=[Reminder.STATUS_PENDING, Reminder.STATUS_FAILED])
        .filter(visit_item_id__in=open_ids)
        .select_related("customer", "motorcycle", "visit_item__service_type")
    )


def mark_group_sent(reminder, channel):
    """همه یادآوری‌های همان پیامک را «ارسال‌شده» می‌کند."""
    for r in Reminder.objects.filter(
        motorcycle_id=reminder.motorcycle_id, code=reminder.code,
        status__in=[Reminder.STATUS_PENDING, Reminder.STATUS_FAILED],
    ):
        r.mark_sent(channel)


def pending_groups():
    """یادآوری‌های منتظر، یکی برای هر پیامک."""
    seen = {}
    for r in pending_reminders():
        seen.setdefault(group_key(r), r)
    return list(seen.values())


def send_pending_via_panel():
    """ارسال خودکار با پنل پیامک. (ارسال‌شده, خطا) برمی‌گرداند."""
    if not sms.auto_send_enabled():
        return 0, 0
    sent = failed = 0
    for reminder in pending_groups():
        ok, error = sms.send_sms(reminder.customer.phone, reminder.message)
        if ok:
            mark_group_sent(reminder, Reminder.CHANNEL_PANEL)
            sent += 1
        else:
            Reminder.objects.filter(
                motorcycle_id=reminder.motorcycle_id, code=reminder.code,
                status=Reminder.STATUS_PENDING,
            ).update(status=Reminder.STATUS_FAILED, error=error)
            failed += 1
    return sent, failed


def attribute_return(visit, code=""):
    """
    وقتی مراجعه جدید ثبت می‌شود: اگر برای این موتور یادآوری (ارسال‌شده یا کنترل)
    در پنجره برگشت وجود دارد، این مراجعه را «برگشت» آن حساب می‌کند.
    """
    shop = ShopSettings.load()
    customer = visit.motorcycle.customer
    match = Q(motorcycle=visit.motorcycle)
    if code:
        match |= Q(customer=customer, code=code)
    candidates = Reminder.objects.filter(
        match,
        returned_visit__isnull=True,
        status__in=[Reminder.STATUS_SENT, Reminder.STATUS_HOLDOUT],
    )
    matched = []
    for reminder in candidates:
        start = reminder.reference_date
        end = start + datetime.timedelta(days=shop.return_window_days)
        if start <= visit.date <= end:
            reminder.returned_visit = visit
            reminder.returned_with_code = bool(code) and reminder.code == code
            reminder.save(update_fields=["returned_visit", "returned_with_code"])
            matched.append(reminder)
    return matched


def experiment_report(today=None):
    """
    مقایسه برگشت گروه پیامک‌گیر با گروه کنترل (هر پیامک یک بار شمرده می‌شود).
    «کامل» = یادآوری‌هایی که پنجره برگشتشان تمام شده؛ مقایسه منصفانه فقط روی این‌هاست.
    """
    today = today or timezone.localdate()
    shop = ShopSettings.load()
    window = datetime.timedelta(days=shop.return_window_days)
    rows = []
    for group, status, label in [
        (Customer.GROUP_TEST, Reminder.STATUS_SENT, "پیامک گرفتند"),
        (Customer.GROUP_CONTROL, Reminder.STATUS_HOLDOUT, "گروه کنترل (پیامک نگرفتند)"),
    ]:
        groups = {}
        for r in Reminder.objects.filter(ab_group=group, status=status).select_related("returned_visit"):
            g = groups.setdefault(group_key(r), {"ref": r.reference_date, "visits": {}, "code": False})
            if r.returned_visit_id:
                g["visits"][r.returned_visit_id] = r.returned_visit.total_price or 0
            g["code"] = g["code"] or r.returned_with_code
        matured = [g for g in groups.values() if g["ref"] + window < today]
        matured_returned = [g for g in matured if g["visits"]]
        returned_visits = {}
        for g in groups.values():
            returned_visits.update(g["visits"])
        rows.append(
            {
                "group": group,
                "label": label,
                "total": len(groups),
                "returned": sum(1 for g in groups.values() if g["visits"]),
                "with_code": sum(1 for g in groups.values() if g["code"]),
                "matured": len(matured),
                "matured_returned": len(matured_returned),
                "rate": (
                    round(100 * len(matured_returned) / len(matured)) if matured else None
                ),
                "revenue": sum(returned_visits.values()),
            }
        )
    return rows


def dashboard_stats(today=None):
    today = today or timezone.localdate()
    month_start = today - datetime.timedelta(days=30)
    visits_30 = Visit.objects.filter(date__gte=month_start)
    return {
        "today_visits": Visit.objects.filter(date=today).count(),
        "month_visits": visits_30.count(),
        "month_revenue": visits_30.aggregate(s=Sum("total_price"))["s"] or 0,
        "customers": Customer.objects.count(),
        "returned_30": Visit.objects.filter(
            date__gte=month_start, attributed_reminders__status=Reminder.STATUS_SENT
        ).distinct().count(),
        "pending": len(pending_groups()),
    }
