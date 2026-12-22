"""منطق اصلی: ساخت یادآوری‌ها، ارسال، و نسبت دادن برگشت مشتری به یادآوری."""
import datetime
import re

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from . import sms
from .models import Customer, Reminder, ShopSettings, Visit, VisitItem




def join_fa(names):
    """["الف", "ب", "ج"] → «الف، ب و ج»"""
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return "، ".join(names[:-1]) + " و " + names[-1]


def render_message(customer, motorcycle, service_names, code, shop=None):
    """متن یادآوری سرویس؛ همان متن ثابت و تأییدشده الگو (برای ارسال از گوشی هم)."""
    shop = shop or ShopSettings.load()
    return sms.render_pattern("reminder", [customer.formal_name, join_fa(service_names), motorcycle.title or "موتور شما",
                                           str(code), sms_signature(shop)])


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
    refresh_pending_messages(shop)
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
        .filter(visit_item_id__in=open_ids, customer__sms_consent=True)
        .select_related("customer", "motorcycle", "visit_item__service_type")
    )


def untitled_customers():
    """مشتری‌های اسم‌دار بدون «آقا/خانم» (ثبت‌شده پیش از اضافه شدن عنوان)."""
    return Customer.objects.filter(title="").exclude(first_name="", last_name="")


def refresh_pending_messages(shop=None):
    """متن یادآوری‌های فرستاده‌نشده همیشه تازه بماند: لحن رسمی، نام و عنوان ویرایش‌شده مشتری، تلفن مغازه."""
    shop = shop or ShopSettings.load()
    groups = {}
    for r in pending_reminders():
        groups.setdefault(group_key(r), []).append(r)
    for rows in groups.values():
        names = list(dict.fromkeys(r.visit_item.service_type.name for r in rows))
        text = render_message(rows[0].customer, rows[0].motorcycle, names, rows[0].code, shop)
        stale = [r.pk for r in rows if r.message != text]
        if stale:
            Reminder.objects.filter(pk__in=stale).update(message=text)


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


def reminder_sms_args(reminder, shop=None):
    """متغیرهای الگوی «یادآوری سرویس»: نام، سرویس‌ها، موتور، کد، امضا."""
    shop = shop or ShopSettings.load()
    names = list(dict.fromkeys(
        pending_reminders().filter(motorcycle_id=reminder.motorcycle_id, code=reminder.code)
        .values_list("visit_item__service_type__name", flat=True)
    )) or [reminder.visit_item.service_type.name]
    return [_first_name(reminder.customer), join_fa(names), reminder.motorcycle.title or "موتور شما",
            reminder.code, sms_signature(shop)]


def send_pending_via_panel():
    """ارسال خودکار با پنل پیامک. (ارسال‌شده, خطا) برمی‌گرداند."""
    if not sms.auto_send_enabled("reminder"):
        return 0, 0
    shop = ShopSettings.load()
    sent = failed = 0
    for candidate in pending_groups():
        reminder = pending_reminders().filter(pk=candidate.pk).first()
        if not reminder:
            continue
        ok, error = sms.send(reminder.customer.phone, reminder.message, "reminder", reminder_sms_args(reminder, shop))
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
    # بدهی قبلی (مثلاً انتقال از اکسل) فروش این ماه نیست
    visits_30 = Visit.objects.filter(date__gte=month_start, status=Visit.STATUS_DELIVERED, opening=False)
    return {
        "today_visits": Visit.objects.filter(date=today, opening=False).exclude(status=Visit.STATUS_CANCELLED).count(),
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


def _first_name(customer):
    """نام در پیامک: رسمی و کامل، مثل «آقای علی جعفری» (نه فقط اسم کوچک)."""
    return customer.formal_name


def sms_signature(shop):
    """امضای آخر پیامک‌های الگو: نام و تلفن تعمیرگاه.

    خط تیره و فاصله وسط شماره برداشته می‌شود؛ «۰۲۱-۱۲۳۴۵۶۷۸» در متن فارسی پیامک برعکس دیده می‌شد (۱۲۳۴۵۶۷۸-۰۲۱).
    """
    phone = re.sub(r"(?<=\d)[\s\-–]+(?=\d)", "", shop.phone or "")
    return " ".join(x for x in (shop.name, phone) if x) or "-"


def job_sms_args(visit, kind, code, shop=None):
    """متغیرهای الگوی پیامک کار (به همان ترتیب sms.PATTERNS). code = کد لینک کوتاه (crm/shortlinks.py)."""
    from .utils import to_fa_digits

    shop = shop or ShopSettings.load()
    name, bike = _first_name(visit.customer), visit.motorcycle.title or "موتور"
    if kind == "intake":
        return [name, bike, shop.name or "تعمیرگاه", to_fa_digits(str(visit.no)), code]
    if kind == "estimate":
        return [name, bike, _money(visit.grand_total), code, sms_signature(shop)]
    return [name, bike, _money(max(visit.balance, 0)), code, sms_signature(shop)]


def job_message(visit, kind, link=None, shop=None):
    """متن پیامک کار (intake | estimate | ready) برای ارسال از گوشی؛ همان متن ثابت و تأییدشده الگو.
    لینک کوتاه pistonlabs.ir/j/<کد>؛ اگر لینک کوتاه ممکن نبود، لینک کامل [link]."""
    from . import shortlinks

    shop = shop or ShopSettings.load()
    code = shortlinks.code_for(visit.token.hex)
    if code:
        return sms.render_pattern(kind, job_sms_args(visit, kind, code, shop))
    marker = "\x00"
    text = sms.render_pattern(kind, job_sms_args(visit, kind, marker, shop))
    domain = shortlinks.site_domain() or "pistonlabs.ir"
    return text.replace(f"{domain}/j/{marker}", link or "").replace(marker, "")


def debt_message(customer, balance, shop=None):
    shop = shop or ShopSettings.load()
    return sms.render_pattern("debt", [customer.formal_name, shop.name or "تعمیرگاه", _money(balance),
                                       sms_signature(shop)])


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
        Visit.objects.filter(status=Visit.STATUS_DELIVERED, date__gte=start, date__lte=end, opening=False)
        .select_related("technician")
        .prefetch_related("lines")
    )
    labor = parts = other = parts_cost = discount = warranty = 0
    cycle_days = []
    per_tech = {}
    for v in visits:
        labor += v.labor_total
        parts += v.parts_total
        other += v._sum(JobLine.KIND_OTHER)
        discount += v.discount
        warranty += v.warranty_waived
        parts_cost += int(sum(l.qty * l.unit_cost for l in v.lines.all() if l.kind == JobLine.KIND_PART))
        if v.delivered_at:
            cycle_days.append((timezone.localdate(v.delivered_at) - v.date).days)
        if v.technician_id:
            t = per_tech.setdefault(v.technician_id, {"tech": v.technician, "jobs": 0, "labor": 0})
            t["jobs"] += 1
            t["labor"] += v.commission_labor
    for t in per_tech.values():
        t["commission"] = int(t["labor"] * t["tech"].commission_percent / 100)
    received = Payment.objects.filter(date__gte=start, date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
    return {
        "start": start,
        "end": end,
        "jobs": len(visits),
        "labor": labor,
        "parts": parts,
        "other": other,
        "discount": discount,
        "warranty": warranty,
        "revenue": labor + parts + other - discount - warranty,
        "comebacks": comeback_report(start, end, len(visits)),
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


def comeback_report(start, end, delivered_jobs):
    """
    برگشتی‌های گارانتی که در این دوره پذیرش شدند، به تفکیک تعمیرکارِ کار اصلی
    (کسی که کار اول را انجام داد). درصد برگشتی معیار کیفیت کار است.
    """
    comebacks = list(
        Visit.objects.filter(warranty_of__isnull=False, date__gte=start, date__lte=end)
        .exclude(status=Visit.STATUS_CANCELLED)
        .select_related("warranty_of__technician")
        .prefetch_related("lines")
    )
    per_tech = {}
    for c in comebacks:
        tech = c.warranty_of.technician
        row = per_tech.setdefault(tech.pk if tech else 0, {"tech": tech, "count": 0})
        row["count"] += 1
    cost = sum(
        int(sum(l.qty * l.unit_cost for l in c.lines.all())) for c in comebacks if c.warranty_covered
    )
    return {
        "count": len(comebacks),
        "rate": round(100 * len(comebacks) / delivered_jobs) if delivered_jobs else None,
        "cost": cost,
        "per_tech": sorted(per_tech.values(), key=lambda r: -r["count"]),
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


# ---------------------------------------------------------------------------
# فهرست خرید، کار پیشنهادی، نوبت، جستجو، داشبورد

PART_CATEGORIES = [
    "روغن و روانکار", "ترمز", "زنجیر و دنده", "برق و باتری", "موتور و سیلندر", "کلاچ و گیربکس",
    "سوخت‌رسانی و کاربراتور", "فیلتر", "لاستیک و تیوپ", "بدنه و قاب", "چراغ و راهنما", "سایر",
]


def part_categories():
    from .models import Part

    used = Part.objects.exclude(category="").values_list("category", flat=True).distinct()
    return list(dict.fromkeys([*PART_CATEGORIES, *used]))


def shopping_list():
    """قطعه‌های رو به اتمام با تعداد پیشنهادی برای خرید (تا دو برابر حداقل موجودی)."""
    from decimal import Decimal

    rows = []
    for p in low_stock_parts():
        stock = p.stock_sum or Decimal(0)
        target = p.min_stock * 2
        suggest = max(target - stock, Decimal(1))
        rows.append({"part": p, "stock": stock, "suggest": suggest.quantize(Decimal(1))})
    rows.sort(key=lambda r: (r["part"].category, r["part"].name))
    return rows


def shopping_list_text(rows, shop=None):
    from .templatetags.crm_tags import qty

    shop = shop or ShopSettings.load()
    lines = [f"لیست خرید {shop.name}:"]
    for r in rows:
        p = r["part"]
        extra = f" ({p.fits})" if p.fits else ""
        lines.append(f"- {p.name}{extra}: {qty(r['suggest'])} {p.unit}")
    return "\n".join(lines)


def recommendations_due(today=None, extra_days=7):
    from .models import Recommendation

    today = today or timezone.localdate()
    return (
        Recommendation.objects.filter(
            status=Recommendation.STATUS_OPEN, follow_up__lte=today + datetime.timedelta(days=extra_days)
        )
        .select_related("motorcycle__customer", "visit")
        .order_by("follow_up")
    )


def recommendation_message(reco, shop=None):
    shop = shop or ShopSettings.load()
    return sms.render_pattern("recommendation", [reco.motorcycle.customer.formal_name, reco.description,
                                                 reco.motorcycle.title or "موتور شما", sms_signature(shop)])


def appointment_sms_args(appt, shop=None):
    """متغیرهای الگوی «نوبت»: نام رسمی، تعمیرگاه، تاریخ، ساعت، امضا."""
    from .utils import jalali_str, to_fa_digits

    shop = shop or ShopSettings.load()
    return [appt.formal_name, shop.name or "تعمیرگاه", jalali_str(appt.date),
            to_fa_digits(appt.time.strftime("%H:%M")) if appt.time else "-", sms_signature(shop)]


def appointment_message(appt, shop=None):
    return sms.render_pattern("appointment", appointment_sms_args(appt, shop))


# ---------------------------------------------------------------------------
# پذیرش سریع: پکیج آماده، «مثل دفعه قبل»، پیدا کردن موتور با پلاک


def active_packages():
    from .models import ServicePackage

    return [p for p in ServicePackage.objects.filter(is_active=True)
            .prefetch_related("items__service_type", "items__part") if any(i.usable for i in p.items.all())]


def package_info(package, prices=True):
    """برای دکمه پکیج: نام ردیف‌ها و جمع امروز (بدون «مبلغ‌ها»: None)."""
    items = [i for i in package.items.all() if i.usable]
    return {"id": package.pk, "name": package.name,
            "items": [{"name": i.name, "qty": float(i.qty), "kind": "labor" if i.service_type_id else "part"}
                      for i in items],
            "text": "، ".join(i.name for i in items),
            # خدمتی که هم جدا تیک خورده و هم در پکیج است، در جمع یک بار حساب می‌شود
            "service_ids": [i.service_type_id for i in items if i.service_type_id],
            "price": sum(i.amount for i in items) if prices else None}


def _existing_keys(visit):
    return {(line.service_type_id, line.part_id) for line in visit.lines.all()
            if line.service_type_id or line.part_id}


def add_package_lines(visit, package, skip_existing=False):
    """ردیف‌های پکیج با قیمت امروز روی کار. خروجی: (ردیف‌های تازه، نام‌های رد شده)"""
    from .models import JobLine

    have = _existing_keys(visit) if skip_existing else set()
    added, skipped = [], []
    for item in package.items.select_related("service_type", "part"):
        if not item.usable:
            skipped.append(item.name)
            continue
        if (item.service_type_id, item.part_id) in have:
            continue
        added.append(JobLine.objects.create(
            visit=visit, kind=JobLine.KIND_LABOR if item.service_type_id else JobLine.KIND_PART,
            service_type=item.service_type, part=item.part, description=item.name[:150], qty=item.qty,
            unit_price=item.unit_price, unit_cost=item.part.buy_price if item.part_id else 0,
        ))
    return added, skipped


def last_job(bike, exclude=None):
    """آخرین کار تحویل‌شده همین موتور که ردیف دارد (نه بدهی قبلی و نه کار گارانتی)."""
    from .models import JobLine

    qs = Visit.objects.filter(
        motorcycle=bike, status=Visit.STATUS_DELIVERED, opening=False, warranty_covered=False,
        pk__in=JobLine.objects.filter(visit__motorcycle=bike).values("visit_id"),
    )
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.prefetch_related("lines__service_type", "lines__part").order_by("-date", "-id").first()


def last_job_info(bike, exclude=None):
    source = last_job(bike, exclude)
    if source is None:
        return None
    return {"id": source.pk, "no": source.no, "date": source.date,
            "text": "، ".join(dict.fromkeys(line.description for line in source.lines.all()))}


def repeat_last_lines(visit, source, skip_existing=False):
    """ردیف‌های کار قبلی با قیمت امروز. خروجی: (ردیف‌های تازه، نام‌های رد شده)

    خدمت یا قطعه‌ای که دیگر فعال نیست اضافه نمی‌شود؛ ردیف دستی (بدون تعرفه و انبار) همان قیمت قبلی را دارد.
    """
    from .models import JobLine

    have = _existing_keys(visit) if skip_existing else set()
    added, skipped = [], []
    for line in source.lines.all():
        ref = line.service_type or line.part
        if ref is not None and not ref.is_active:
            skipped.append(line.description)
            continue
        if ref is not None and (line.service_type_id, line.part_id) in have:
            continue
        price = line.unit_price
        if line.part_id:
            price = line.part.sell_price or price
        elif line.service_type_id:
            price = line.service_type.default_price or price
        added.append(JobLine.objects.create(
            visit=visit, kind=line.kind, service_type=line.service_type, part=line.part,
            description=line.description, qty=line.qty, unit_price=price,
            unit_cost=line.part.buy_price if line.part_id else 0,
        ))
    return added, skipped


def stock_warnings(lines):
    """هشدار برای قطعه‌هایی که با این ردیف‌ها موجودی‌شان منفی شد."""
    ids = {line.part_id for line in lines if line.part_id}
    return [f"موجودی «{p.name}» در انبار منفی شد. خرید آن را در انبار ثبت کنید."
            for p in parts_with_stock().filter(pk__in=ids) if p.stock < 0]


def plate_key(text):
    """«۱۳۵ - ۵۰۵۷۳» و «135-50573» یکی‌اند: فقط حرف و رقم، بدون فاصله و خط."""
    import re

    from .utils import to_en_digits

    return re.sub(r"[\W_]+", "", to_en_digits(text)).lower()


def bikes_by_plate(text, limit=6, exact=False):
    """موتورهایی که پلاکشان این است یا شامل این است (حداقل ۳ حرف/رقم)."""
    from .models import Motorcycle

    key = plate_key(text)
    if len(key) < 3:
        return []
    exact_ids, partial = [], []
    for pk, plate in Motorcycle.objects.exclude(plate="").order_by("-pk").values_list("pk", "plate"):
        k = plate_key(plate)
        if k == key:
            exact_ids.append(pk)
        elif not exact and key in k:
            partial.append(pk)
    ids = (exact_ids + partial)[:limit]
    found = Motorcycle.objects.select_related("customer").in_bulk(ids)
    return [found[pk] for pk in ids if pk in found]


# ---------------------------------------------------------------------------
# موتورهای جامانده و خلاصه شب

LEFT_BEHIND_DAYS = 3   # چند روز «آماده تحویل» مانده و نیامده‌اند ببرند
PICKUP_SMS_GAP = 2     # بعد از پیامک، تا چند روز دوباره پیشنهاد پیامک نمی‌شود


def left_behind(today=None):
    """کارهای آماده‌ای که ۳ روز یا بیشتر است مشتری نبرده؛ قدیمی‌ترین اول."""
    today = today or timezone.localdate()
    rows = []
    for v in (Visit.objects.filter(status=Visit.STATUS_READY)
              .select_related("motorcycle__customer", "technician").prefetch_related("lines", "payments")):
        days = (today - v.ready_since).days
        if days >= LEFT_BEHIND_DAYS:
            rows.append({"job": v, "days": days, "sms_ok": pickup_sms_ok(v)})
    rows.sort(key=lambda r: -r["days"])
    return rows


def pickup_sms_ok(visit, now=None):
    """پیامک «آماده تحویل» دوباره؟ نه اگر همین یکی دو روز پیش فرستاده‌ایم (مشتری آزار نبیند)."""
    last = visit.pickup_sms_at
    return last is None or (now or timezone.now()) - last >= datetime.timedelta(days=PICKUP_SMS_GAP)


def evening_summary(day=None):
    """خلاصه یک روز برای صاحب تعمیرگاه: چند موتور، چقدر دریافت، چه کسی بدهکار ماند، صندوق بسته شد یا نه."""
    from . import accounting
    from .models import Appointment, CashClosing

    day = day or timezone.localdate()
    received = accounting.daily_income(1, day)[-1][1]
    delivered = list(
        Visit.objects.filter(status=Visit.STATUS_DELIVERED, opening=False, delivered_at__date=day)
        .select_related("motorcycle__customer").prefetch_related("lines", "payments"))
    unpaid = [{"job": v, "balance": v.balance} for v in delivered if v.balance > 0]
    unpaid.sort(key=lambda r: -r["balance"])
    all_debt = debtors()
    return {
        "day": day,
        "intakes": Visit.objects.filter(date=day, opening=False).exclude(status=Visit.STATUS_CANCELLED).count(),
        "delivered": len(delivered), "received": received, "money": accounting.day_summary(day),
        "unpaid": unpaid, "unpaid_total": sum(r["balance"] for r in unpaid),
        "debtors": len(all_debt), "debt_total": sum(b for _, b in all_debt),
        "cash_closed": CashClosing.objects.filter(date=day).exists(),
        "inside": Visit.objects.filter(status__in=Visit.OPEN_STATUSES).count(),
        "left_behind": len(left_behind(day)),
        "tomorrow": Appointment.objects.filter(
            date=day + datetime.timedelta(days=1), status=Appointment.STATUS_BOOKED).count(),
        "requests": Appointment.objects.filter(status=Appointment.STATUS_PENDING, date__gte=day).count(),
    }


def evening_text(s):
    """متن کوتاه اعلان ساعت ۹ شب."""
    from .utils import to_fa_digits

    bits = [f"{s['intakes']} موتور آمد" if s["intakes"] else "امروز پذیرشی نبود",
            f"{_money(s['received'])} تومان دریافت شد"]
    if s["unpaid"]:
        bits.append(f"{len(s['unpaid'])} نفر امروز بدهکار ماندند ({_money(s['unpaid_total'])} تومان)")
    bits.append("صندوق بسته شد" if s["cash_closed"] else "صندوق هنوز بسته نشده")
    return to_fa_digits(" · ".join(bits))


def status_counts():
    from django.db.models import Count

    counts = dict(
        Visit.objects.filter(status__in=Visit.OPEN_STATUSES)
        .values_list("status").annotate(n=Count("id"))
    )
    return [
        {"code": code, "label": label, "count": counts.get(code, 0)}
        for code, label in Visit.STATUS_CHOICES if code in Visit.OPEN_STATUSES
    ]


def top_services(start, end, limit=5):
    from django.db.models import Count

    from .models import JobLine

    rows = (
        JobLine.objects.filter(
            kind=JobLine.KIND_LABOR, visit__status=Visit.STATUS_DELIVERED,
            visit__date__gte=start, visit__date__lte=end,
        )
        .values("description").annotate(n=Count("id")).order_by("-n")[:limit]
    )
    return [{"name": r["description"], "count": r["n"]} for r in rows]


def search_all(q, limit=8):
    """جستجوی سراسری: مشتری، پلاک، شماره کار، قطعه، فروشنده."""
    from .models import Motorcycle, Part, Supplier
    from .utils import normalize_phone, parse_int, to_en_digits

    q = to_en_digits(q).strip()
    if not q:
        return {}
    phone = normalize_phone(q)
    customer_q = Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(phone__contains=q)
    if " " in q:
        first, _, last = q.partition(" ")
        customer_q |= Q(first_name__icontains=first, last_name__icontains=last.strip())
    if phone:
        customer_q |= Q(phone=phone)
    number = parse_int(q.lstrip("#"))
    jobs = []
    if number and q.lstrip("#").isdigit() and len(q.lstrip("#")) <= 6:
        jobs = list(Visit.objects.filter(number=number).select_related("motorcycle__customer"))
    return {
        "customers": list(Customer.objects.filter(customer_q).distinct()[:limit]),
        "bikes": list(
            Motorcycle.objects.filter(Q(plate__icontains=q) | Q(model__icontains=q) | Q(brand__icontains=q))
            .select_related("customer")[:limit]
        ),
        "jobs": jobs,
        "parts": list(
            parts_with_stock().filter(Q(name__icontains=q) | Q(code__iexact=q) | Q(fits__icontains=q))[:limit]
        ),
        "suppliers": list(Supplier.objects.filter(Q(name__icontains=q) | Q(phone__contains=q))[:limit]),
    }


def jdatetime_month_name(jdate):
    import jdatetime

    return f"{jdatetime.date.j_months_fa[jdate.month - 1]} {jdate.year}"


def bike_catalog():
    """
    برای پذیرش: برندها با مدل‌هایشان، پرکاربردترین‌ها اول.
    [{"name": "Honda", "fa": "هوندا", "models": ["ADV 150", ...]}, ...]
    """
    from django.db.models import Count

    from .models import BikeBrand, Motorcycle

    brand_use = dict(
        Motorcycle.objects.exclude(brand="").values_list("brand").annotate(n=Count("id")).values_list("brand", "n")
    )
    model_use = {
        (b.lower(), m.lower()): n
        for b, m, n in Motorcycle.objects.exclude(brand="").values_list("brand", "model").annotate(n=Count("id"))
        .values_list("brand", "model", "n")
    }
    rows = []
    for brand in BikeBrand.objects.filter(is_active=True).prefetch_related("models"):
        models = [m for m in brand.models.all() if m.is_active]
        models.sort(key=lambda m: (-model_use.get((brand.name.lower(), m.name.lower()), 0), m.order, m.name))
        rows.append({
            "name": brand.name, "fa": brand.name_fa, "iranian": brand.is_iranian, "models": [m.name for m in models],
            "use": sum(n for b, n in brand_use.items() if b.lower() == brand.name.lower()), "order": brand.order,
        })
    rows.sort(key=lambda r: (-r["use"], r["order"], r["name"]))
    return rows


def split_brand(text):
    """«Honda ADV 150» → ("Honda", "ADV 150") اگر برند در کاتالوگ باشد."""
    from .models import BikeBrand

    text = (text or "").strip()
    for brand in BikeBrand.objects.values_list("name", flat=True):
        if text.lower().startswith(brand.lower() + " "):
            return brand, text[len(brand):].strip()
    return "", text


def setup_checklist():
    """کارهای راه‌اندازی اولیه برای مدیر؛ تا همه انجام نشده، روی داشبورد نشان داده می‌شود."""
    from django.contrib.auth.models import User

    from .models import Part, ServiceType, Technician

    shop = ShopSettings.load()
    active = ServiceType.objects.filter(is_active=True)
    priced = active.exclude(default_price=0).count()
    items = [
        {"label": "تلفن و آدرس مغازه", "done": bool(shop.phone and shop.address), "url": "crm:settings_shop",
         "hint": "روی رسید، فاکتور و پیامک‌ها می‌آید"},
        {"label": "قیمت اجرت خدمات", "done": active.exists() and priced >= active.count() * 0.7,
         "url": "crm:settings_services", "hint": f"{priced} از {active.count()} خدمت قیمت دارد"},
        {"label": "شماره کارت برای کارت‌به‌کارت", "done": bool(shop.card_number), "url": "crm:settings_shop",
         "hint": "مشتری در لینک خودش می‌بیند"},
        {"label": "موجودی اول صندوق و بانک", "done": bool(shop.opening_cash or shop.opening_bank),
         "url": "crm:settings_shop", "hint": "تا مانده صندوق درست حساب شود"},
        {"label": "تعمیرکارها", "done": Technician.objects.exists(), "url": "crm:settings_technicians",
         "hint": "برای پورسانت و تقسیم کار"},
        {"label": "حساب کاربری برای شاگرد", "done": User.objects.filter(is_staff=False, is_active=True).exists(),
         "url": "crm:settings_users", "hint": "بدون دیدن حساب‌ها کار روزانه را ثبت کند"},
        {"label": "قطعه‌های پرمصرف در انبار", "done": Part.objects.count() >= 5, "url": "crm:part_new",
         "hint": "روغن، لنت، شمع، زنجیر، فیلتر"},
    ]
    done = sum(1 for i in items if i["done"])
    return {"items": items, "done": done, "total": len(items), "pct": round(100 * done / len(items)),
            "complete": done == len(items)}
