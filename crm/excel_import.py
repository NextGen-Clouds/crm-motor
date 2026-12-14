"""
انتقال اطلاعات از برنامه قبلی تعمیرگاه به پیستون، از روی خروجی‌های اکسل آن برنامه.

چهار فایل شناخته می‌شود (ترتیب و اسم فایل مهم نیست؛ از روی ستون‌ها تشخیص داده می‌شود):
- طرف حساب‌ها (مشتری‌ها و فروشنده‌ها)
- پذیرش‌ها (کارها؛ موتورها هم از روی همین‌ها ساخته می‌شوند)
- کالاها (قطعه‌ها با موجودی و قیمت)
- صورت وضعیت (بدهی قبلی هر مشتری)

نکته‌ها: مبلغ‌ها پیش‌فرض ریال است و به تومان تبدیل می‌شود (قابل انتخاب). «undefined» و «-» یعنی خالی.
بدهی قبلی یک کارت کار «بدهی قبلی» (opening) می‌شود که در مانده مشتری و لیست بدهکاران هست،
ولی فروش و سود این ماه حساب نمی‌شود. دوباره زدن همان فایل‌ها چیزی را دو بار وارد نمی‌کند.
"""
import datetime
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import (
    BikeBrand, Customer, JobLine, Motorcycle, Part, StockMove, Supplier, Technician, Visit,
)
from .utils import normalize_phone, parse_int, parse_jalali, to_en_digits
from .xlsx import read_rows

EMPTY = {"", "undefined", "null", "none", "-", "—", "nan"}

CUSTOMERS, JOBS, PARTS, DEBTS = "customers", "jobs", "parts", "debts"
KIND_LABELS = {CUSTOMERS: "طرف حساب‌ها (مشتری‌ها)", JOBS: "پذیرش‌ها", PARTS: "کالاها", DEBTS: "صورت وضعیت (بدهی‌ها)"}
ORDER = [CUSTOMERS, PARTS, JOBS, DEBTS]


def norm(text):
    """برای مقایسه: حروف عربی → فارسی، بدون فاصله و نیم‌فاصله."""
    text = to_en_digits(text or "").replace("ي", "ی").replace("ك", "ک").replace("ة", "ه")
    return re.sub(r"[\s‌‏‎]+", "", text).lower()


def detect(headers):
    keys = {norm(h) for h in headers}
    if {norm("ش پذیرش"), norm("وضعیت پذیرش")} <= keys:
        return JOBS
    if {norm("عنوان کالا"), norm("موجودی کل")} <= keys:
        return PARTS
    if {norm("نام طرف حساب"), norm("مانده حساب")} <= keys:
        return DEBTS
    if {norm("نام طرف حساب"), norm("شماره همراه")} <= keys:
        return CUSTOMERS
    return None


def parse_file(fileobj):
    """(نوع فایل، ردیف‌ها به شکل dict با کلید نرمال‌شده)"""
    rows = read_rows(fileobj)
    if not rows:
        return None, []
    header = [norm(h) for h in rows[0]]
    kind = detect(rows[0])
    data = []
    for row in rows[1:]:
        item = {header[i]: (row[i] if i < len(row) else "") for i in range(len(header)) if header[i]}
        if any(v.strip() for v in item.values()):
            data.append(item)
    return kind, data


def val(row, key):
    value = (row.get(norm(key)) or "").strip()
    return "" if value.lower() in EMPTY else value


def to_toman(text, divisor=10):
    """مبلغ فایل → تومان. divisor=10 یعنی فایل ریالی است، 1 یعنی تومانی."""
    text = to_en_digits(text).replace(",", "").replace("٬", "").strip()
    if not text:
        return 0
    try:
        return int(Decimal(text) / divisor)
    except (InvalidOperation, ValueError):
        return 0


def number(text):
    try:
        return Decimal(to_en_digits(text).replace(",", "").strip() or "0")
    except InvalidOperation:
        return Decimal(0)


def split_name(full):
    parts = full.split()
    if len(parts) <= 1:
        return full[:50], ""
    return " ".join(parts[:-1])[:50], parts[-1][:50]


def at_time(day, clock):
    if not day:
        return None
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", to_en_digits(clock or "").strip())
    hour, minute = (int(match.group(1)), int(match.group(2))) if match else (12, 0)
    try:
        moment = datetime.datetime.combine(day, datetime.time(min(hour, 23), min(minute, 59)))
    except ValueError:
        moment = datetime.datetime.combine(day, datetime.time(12, 0))
    return timezone.make_aware(moment)


# وضعیت‌های برنامه قبلی → پیستون
_DEVICE = {
    "در حال عیب یابی": Visit.STATUS_IN_PROGRESS, "در حال تعمیر": Visit.STATUS_IN_PROGRESS,
    "در حال نصب برنامه": Visit.STATUS_IN_PROGRESS, "منتظر قطعه": Visit.STATUS_WAITING_PARTS,
    "ارسال به شرکت گارانتی": Visit.STATUS_WAITING_PARTS, "منتظر هماهنگی": Visit.STATUS_WAITING_APPROVAL,
    "آماده تحویل": Visit.STATUS_READY, "آماده ی تحویل": Visit.STATUS_READY, "تعمیر شد": Visit.STATUS_READY,
    "تحویل شده": Visit.STATUS_DELIVERED,
}
_ACCEPT = {
    "نوبت بررسی": Visit.STATUS_RECEIVED, "در حال تعمیر": Visit.STATUS_IN_PROGRESS,
    "آماده تحویل": Visit.STATUS_READY, "تحویل شده": Visit.STATUS_DELIVERED,
}
# تعمیر نشد؛ موتور یا تحویل داده شده یا منتظر است صاحبش بیاید ببرد
_NOT_REPAIRED = {norm(s) for s in ("عدم پذیرش تعمیر", "غیر قابل تعمیر", "ایرادی مشاهده نشد")}
DEVICE_MAP = {norm(k): v for k, v in _DEVICE.items()}
ACCEPT_MAP = {norm(k): v for k, v in _ACCEPT.items()}


def map_status(accept, device, left):
    a, d = norm(accept), norm(device)
    if Visit.STATUS_DELIVERED in (ACCEPT_MAP.get(a), DEVICE_MAP.get(d)):
        return Visit.STATUS_DELIVERED
    if d in _NOT_REPAIRED:
        return Visit.STATUS_DELIVERED if left else Visit.STATUS_READY
    if left:
        return Visit.STATUS_DELIVERED
    return DEVICE_MAP.get(d) or ACCEPT_MAP.get(a) or Visit.STATUS_RECEIVED


class Importer:
    def __init__(self, divisor=10):
        self.divisor = divisor
        self.counts = Counter()
        self.warnings = []
        self.brands = {}
        for brand in BikeBrand.objects.all():
            for name in (brand.name, brand.name_fa):
                if name:
                    self.brands.setdefault(norm(name), brand.name)
        self.today = timezone.localdate()

    def warn(self, text):
        if len(self.warnings) < 200:
            self.warnings.append(text)
        self.counts["warnings"] += 1

    # ---------- کمکی‌ها ----------

    def customer(self, phone, name, create=True):
        customer = Customer.objects.filter(phone=phone).first()
        if customer:
            if name and not customer.full_name:
                customer.first_name, customer.last_name = split_name(name)
                customer.save(update_fields=["first_name", "last_name"])
            return customer
        if not create:
            return None
        first, last = split_name(name)
        self.counts["customers_new"] += 1
        return Customer.objects.create(phone=phone, first_name=first, last_name=last)

    def brand(self, text):
        return self.brands.get(norm(text), text)[:40] if text else ""

    # ---------- هر فایل ----------

    def customers(self, rows):
        for row in rows:
            name = val(row, "نام طرف حساب")
            groups = val(row, "گروههای کاربری")
            mobile = val(row, "شماره همراه")
            phone = normalize_phone(mobile)
            notes = "؛ ".join(
                f"{label}: {val(row, key)}" for key, label in (
                    ("نام شرکت / فروشگاه", "فروشگاه"), ("شماره ثابت", "تلفن ثابت"), ("آدرس", "آدرس"),
                    ("کد ملی / شناسه", "کد ملی"),
                ) if val(row, key)
            )
            if any(w in norm(groups) for w in (norm("تامین"), norm("تأمین"), norm("فروشنده"))):
                if not name:
                    continue
                if Supplier.objects.filter(name=name[:100]).exists():
                    self.counts["suppliers_existing"] += 1
                    continue
                Supplier.objects.create(
                    name=name[:100], phone=(mobile or val(row, "شماره ثابت"))[:30],
                    address=val(row, "آدرس")[:200], notes="انتقال از اکسل",
                )
                self.counts["suppliers_new"] += 1
                continue
            if norm(groups) == norm("پرسنل"):
                continue
            if not phone:
                if name:
                    self.warn(f"«{name}» شماره موبایل درست ندارد؛ وارد نشد.")
                continue
            existed = Customer.objects.filter(phone=phone).exists()
            customer = self.customer(phone, name)
            if existed:
                self.counts["customers_existing"] += 1
            if notes and notes not in customer.notes:
                customer.notes = (customer.notes + "\n" + notes).strip() if customer.notes else notes
                customer.save(update_fields=["notes"])

    def parts(self, rows):
        for row in rows:
            name = val(row, "عنوان کالا")[:100]
            if not name:
                continue
            if Part.objects.filter(name__iexact=name).exists():
                self.counts["parts_existing"] += 1
                continue
            group, sub = val(row, "گروه"), val(row, "زیرگروه")
            category = group if not sub or norm(sub) == norm("اصلی") else f"{group} / {sub}"
            buy = to_toman(val(row, "آخرین قیمت خرید") or val(row, "قیمت خرید اول دوره"), self.divisor)
            sell = to_toman(val(row, "قیمت فروش") or val(row, "آخرین قیمت فروش"), self.divisor)
            part = Part.objects.create(
                name=name, code=val(row, "کد کالا")[:50], category=category[:40],
                unit=(val(row, "واحد اندازه گیری") or "عدد")[:15], buy_price=buy, sell_price=sell,
            )
            self.counts["parts_new"] += 1
            stock = number(val(row, "موجودی کل"))
            if stock > 0:
                StockMove.objects.create(part=part, qty=stock, kind=StockMove.KIND_ADJUST, unit_cost=buy,
                                         note="موجودی انتقالی از اکسل")
            elif stock < 0:
                self.warn(f"موجودی «{name}» در فایل منفی بود ({stock:g})؛ صفر وارد شد.")

    def jobs(self, rows):
        techs = {}
        for row in rows:
            no = parse_int(val(row, "ش پذیرش"))
            name, phone = val(row, "نام و نام خانوادگی"), normalize_phone(val(row, "شماره همراه"))
            if no and Visit.objects.filter(number=no, source="finty").exists():
                self.counts["jobs_existing"] += 1
                continue
            if not phone:
                self.warn(f"پذیرش {no or '؟'} ({name or 'بی‌نام'}) شماره موبایل درست ندارد؛ وارد نشد.")
                continue
            customer = self.customer(phone, name)
            brand = self.brand(val(row, "برند"))
            model, plate = val(row, "مدل")[:60], val(row, "سریال")[:30]
            device = val(row, "دستگاه")
            if not brand and not model and device and norm(device) != norm("موتور سیکلت"):
                model = device[:60]
            bike = Motorcycle.objects.filter(customer=customer, brand__iexact=brand, model__iexact=model, plate=plate).first()
            if bike is None:
                bike = Motorcycle.objects.create(customer=customer, brand=brand, model=model, plate=plate)
                self.counts["bikes_new"] += 1
            day = parse_jalali(val(row, "تاریخ ورود")) or self.today
            left_day = parse_jalali(val(row, "تاریخ خروج"))
            accept, device_status = val(row, "وضعیت پذیرش"), val(row, "وضعیت دستگاه")
            status = map_status(accept, device_status, bool(left_day))
            delivered_at = None
            if status == Visit.STATUS_DELIVERED:
                delivered_at = at_time(left_day or day, val(row, "ساعت خروج") if left_day else "")
            notes = [val(row, "توضیحات تعمیرکار")]
            if val(row, "شماره قفسه"):
                notes.append(f"قفسه: {val(row, 'شماره قفسه')}")
            if norm(device_status) in _NOT_REPAIRED:
                notes.append(f"وضعیت در برنامه قبلی: {device_status}")
            tech = None
            tech_name = val(row, "نمایش در پنل")[:60]
            if tech_name:
                tech = techs.get(tech_name) or Technician.objects.filter(name=tech_name).first()
                if tech is None:
                    tech = Technician.objects.create(name=tech_name)
                    self.counts["technicians_new"] += 1
                techs[tech_name] = tech
            if no and Visit.objects.filter(number=no).exists():
                # این شماره در پیستون مال کار دیگری است؛ شماره تازه می‌گیرد
                notes.append(f"شماره پذیرش قبلی: {no}")
                self.warn(f"شماره پذیرش {no} در پیستون از قبل هست؛ با شماره تازه وارد شد.")
                no = None
            started = at_time(day, val(row, "ساعت ورود"))
            log = [{"s": Visit.STATUS_RECEIVED, "at": started.isoformat()}]
            if status != Visit.STATUS_RECEIVED:
                log.append({"s": status, "at": (delivered_at or started).isoformat()})
            Visit.objects.create(
                motorcycle=bike, number=no, date=day, status=status, delivered_at=delivered_at, technician=tech,
                notes="\n".join(n for n in notes if n), customer_note=val(row, "توضیحات برای مشتری"),
                promised_date=parse_jalali(val(row, "موعد تقریبی تحویل")), status_log=log, source="finty",
            )
            self.counts["jobs_new"] += 1

    def debts(self, rows):
        now = timezone.now()
        for row in rows:
            name, mobile = val(row, "نام طرف حساب"), val(row, "شماره همراه")
            if not name and not mobile or norm(name) in (norm("جمع"), norm("جمع کل")):
                continue  # ردیف جمع آخر جدول
            balance = to_toman(val(row, "مانده حساب"), self.divisor)
            if balance == 0:
                continue
            if balance < 0:
                self.warn(f"«{name}» بستانکار است ({-balance:,} تومان؛ شما به او بدهکارید). دستی ثبت کنید.")
                continue
            phone = normalize_phone(mobile)
            if not phone:
                self.warn(f"بدهی «{name}» ({balance:,} تومان) وارد نشد: شماره موبایل ندارد.")
                continue
            customer = self.customer(phone, name)
            if Visit.objects.filter(motorcycle__customer=customer, opening=True).exists():
                self.counts["debts_existing"] += 1
                continue
            bike = customer.motorcycles.order_by("id").first()
            if bike is None:
                bike = Motorcycle.objects.create(customer=customer)
            visit = Visit.objects.create(
                motorcycle=bike, date=self.today, status=Visit.STATUS_DELIVERED, delivered_at=now, opening=True,
                warranty_days=0, notes="بدهی قبلی، انتقال از اکسل", source="finty",
            )
            JobLine.objects.create(visit=visit, kind=JobLine.KIND_OTHER, description="بدهی قبلی",
                                   qty=1, unit_price=balance)
            visit.recalc()
            self.counts["debts_new"] += 1
            self.counts["debt_total"] += balance

    def run(self, datasets):
        for kind in ORDER:
            for rows in datasets.get(kind, []):
                getattr(self, kind)(rows)
        return {"counts": dict(self.counts), "warnings": self.warnings}


def run_import(datasets, dry_run=False, divisor=10):
    """datasets: {kind: [rows, ...]}. dry_run: همه چیز امتحان و بعد برگردانده می‌شود (برای پیش‌نمایش)."""
    with transaction.atomic():
        result = Importer(divisor).run(datasets)
        if dry_run:
            transaction.set_rollback(True)
    return result
