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
    visits_30 = Visit.objects.filter(date__gte=month_start, status=Visit.STATUS_DELIVERED)
    return {
        "today_visits": Visit.objects.filter(date=today).exclude(status=Visit.STATUS_CANCELLED).count(),
        "open_jobs": Visit.objects.filter(status__in=Visit.OPEN_STATUSES).count(),
        "ready_jobs": Visit.objects.filter(status=Visit.STATUS_READY).count(),
        "month_visits": visits_30.count(),
        "month_revenue": visits_30.aggregate(s=Sum("total_price"))["s"] or 0,
        "customers": Customer.objects.count(),
        "returned_30": Visit.objects.filter(
            date__gte=month_start, attributed_reminders__status=Reminder.STATUS_SENT
        ).distinct().count(),
        "pending": len(pending_groups()),
    }


# ---------------------------------------------------------------------------
# کارت کار، پیامک‌های وضعیت، بدهکاران و گزارش ماهانه


def _money(value):
    from .templatetags.crm_tags import money

    return money(value or 0)


def card_text(shop):
    if not shop.card_number:
        return ""
    owner = f" به نام {shop.card_owner}" if shop.card_owner else ""
    return f"کارت: {shop.card_number}{owner}"


def job_message(visit, kind, link, shop=None):
    """kind: estimate | ready"""
    shop = shop or ShopSettings.load()
    customer = visit.customer
    template = shop.estimate_template if kind == "estimate" else shop.ready_template
    return template.format_map(
        _SafeDict(
            name=customer.first_name or customer.full_name or "",
            bike=visit.motorcycle.model or "موتور",
            total=_money(visit.grand_total),
            balance=_money(max(visit.balance, 0)),
            link=link,
            shop=shop.name,
            phone=shop.phone,
            card=card_text(shop),
        )
    ).strip()


def debt_message(customer, balance, shop=None):
    shop = shop or ShopSettings.load()
    return shop.debt_template.format_map(
        _SafeDict(
            name=customer.first_name or customer.full_name or "",
            balance=_money(balance),
            card=card_text(shop),
            shop=shop.name,
            phone=shop.phone,
        )
    ).strip()


def debtors():
    """مشتریانی که مانده بدهی دارند، از بیشترین بدهی."""
    from django.db.models import OuterRef, Subquery, Value
    from django.db.models.functions import Coalesce

    from .models import Payment

    billed = (
        Visit.objects.filter(motorcycle__customer=OuterRef("pk"), status=Visit.STATUS_DELIVERED)
        .values("motorcycle__customer").annotate(s=Sum("total_price")).values("s")
    )
    paid = (
        Payment.objects.filter(visit__motorcycle__customer=OuterRef("pk"))
        .values("visit__motorcycle__customer").annotate(s=Sum("amount")).values("s")
    )
    qs = Customer.objects.annotate(
        billed=Coalesce(Subquery(billed), Value(0)),
        paid_sum=Coalesce(Subquery(paid), Value(0)),
    )
    rows = []
    for c in qs:
        bal = c.billed - c.paid_sum
        if bal > 0:
            rows.append((c, bal))
    rows.sort(key=lambda r: -r[1])
    return rows


def month_bounds(today=None):
    """ابتدا و انتهای ماه شمسی جاری به میلادی."""
    import jdatetime

    today = today or timezone.localdate()
    j = jdatetime.date.fromgregorian(date=today)
    start = jdatetime.date(j.year, j.month, 1)
    if j.month == 12:
        nxt = jdatetime.date(j.year + 1, 1, 1)
    else:
        nxt = jdatetime.date(j.year, j.month + 1, 1)
    return start.togregorian(), nxt.togregorian() - datetime.timedelta(days=1), j


def shift_month(jdate, delta):
    import jdatetime

    month = jdate.month - 1 + delta
    year = jdate.year + month // 12
    return jdatetime.date(year, month % 12 + 1, 1)


def monthly_report(start, end):
    """گزارش کارهای تحویل‌شده بین start و end (بر اساس تاریخ پذیرش)."""
    from .models import JobLine, Payment, Technician

    visits = list(
        Visit.objects.filter(status=Visit.STATUS_DELIVERED, date__gte=start, date__lte=end)
        .select_related("technician")
        .prefetch_related("lines")
    )
    labor = parts = other = parts_cost = discount = 0
    cycle_days = []
    per_tech = {}
    for v in visits:
        v_labor = v.labor_total
        labor += v_labor
        parts += v.parts_total
        other += v._sum(JobLine.KIND_OTHER)
        discount += v.discount
        parts_cost += int(sum(l.qty * l.unit_cost for l in v.lines.all() if l.kind == JobLine.KIND_PART))
        if v.delivered_at:
            cycle_days.append((timezone.localdate(v.delivered_at) - v.date).days)
        if v.technician_id:
            t = per_tech.setdefault(v.technician_id, {"tech": v.technician, "jobs": 0, "labor": 0})
            t["jobs"] += 1
            t["labor"] += v_labor
    for t in per_tech.values():
        t["commission"] = int(t["labor"] * t["tech"].commission_percent / 100)
    received = Payment.objects.filter(date__gte=start, date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
    return {
        "jobs": len(visits),
        "labor": labor,
        "parts": parts,
        "other": other,
        "discount": discount,
        "revenue": labor + parts + other - discount,
        "parts_cost": parts_cost,
        "parts_profit": parts - parts_cost,
        "received": received,
        "avg_days": round(sum(cycle_days) / len(cycle_days), 1) if cycle_days else None,
        "technicians": sorted(per_tech.values(), key=lambda t: -t["labor"]),
        "open_jobs": Visit.objects.filter(status__in=Visit.OPEN_STATUSES).count(),
        "receivable": sum(b for _, b in debtors()),
        "low_stock": len(low_stock_parts()),
        "technicians_exist": Technician.objects.exists(),
    }


def parts_with_stock():
    from .models import Part

    return Part.objects.annotate(stock_sum=Sum("moves__qty"))


def low_stock_parts():
    return [
        p for p in parts_with_stock().filter(is_active=True)
        if p.min_stock and (p.stock_sum or 0) <= p.min_stock
    ]


def parse_offset(value):
    """پارامتر m در گزارش: صفر = ماه جاری، -۱ = ماه قبل."""
    try:
        return min(0, max(-60, int(value)))
    except (TypeError, ValueError):
        return 0
