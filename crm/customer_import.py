"""وارد کردن مشتری‌های قبلی از هر فایل اکسل یا CSV ساده (نه فقط خروجی برنامه خاصی).

ستون‌ها از روی عنوانشان شناخته می‌شوند («نام»، «موبایل»، «موتور»، «پلاک»، …). اگر فایل عنوان نداشت،
ستونی که بیشترش شماره موبایل است «موبایل» و اولین ستون متنی «نام» حساب می‌شود.
مشتری با موبایل تکراری دوباره ساخته نمی‌شود؛ فقط نام خالی‌اش پر و موتور تازه‌اش اضافه می‌شود.
"""
import csv
import io
import re

from django.db import transaction

from .excel_import import norm
from .models import BikeBrand, Customer, Motorcycle
from .utils import normalize_phone, parse_int, to_en_digits
from .xlsx import XlsxError, read_rows

MAX_ROWS = 5000
FIELD_LABELS = {
    "name": "نام کامل", "first": "نام", "last": "نام خانوادگی", "phone": "موبایل",
    "bike": "موتور", "plate": "پلاک", "km": "کیلومتر", "notes": "یادداشت",
}
# عنوان دقیق (بعد از نرمال شدن) → فیلد
EXACT = {
    "first": ["نام", "اسم", "firstname", "first name", "first"],
    "last": ["نام خانوادگی", "فامیل", "فامیلی", "نام فامیل", "lastname", "last name", "surname", "family"],
    "name": ["نام و نام خانوادگی", "نام مشتری", "نام کامل", "مشتری", "نام طرف حساب", "اسم مشتری",
             "name", "full name", "fullname", "customer", "customer name"],
}
# بخشی از عنوان → فیلد (به همین ترتیب بررسی می‌شود؛ «شماره پلاک» باید پلاک شود نه موبایل)
CONTAINS = [
    ("plate", ["پلاک", "plate"]),
    ("km", ["کیلومتر", "کارکرد", "km", "kilometer", "mileage"]),
    ("phone", ["موبایل", "همراه", "تلفن", "شماره", "تماس", "mobile", "phone", "tel", "cell"]),
    ("bike", ["موتور", "مدل", "وسیله", "brand", "bike", "model", "motor"]),
    ("notes", ["توضیح", "یادداشت", "آدرس", "note", "address", "comment"]),
    ("name", ["مشتری", "name"]),
]


class ImportProblem(ValueError):
    pass


def read_table(fileobj, filename=""):
    """ردیف‌های فایل (اکسل xlsx یا CSV)، هر ردیف فهرستی از متن."""
    if (filename or "").lower().endswith(".csv"):
        raw = fileobj.read()
        for encoding in ("utf-8-sig", "cp1256"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ImportProblem("فایل CSV خوانده نشد؛ با «ذخیره به‌صورت CSV UTF-8» دوباره ذخیره کنید.")
        sample = text[:2000]
        delimiter = ";" if sample.count(";") > sample.count(",") else ("\t" if sample.count("\t") > sample.count(",") else ",")
        rows = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)]
    else:
        try:
            rows = read_rows(fileobj)
        except XlsxError as exc:
            raise ImportProblem(f"{exc} اگر فایل قدیمی xls است، در اکسل «ذخیره به‌صورت xlsx» کنید.") from exc
    rows = [[(c or "").strip() for c in r] for r in rows if any((c or "").strip() for c in r)]
    if len(rows) > MAX_ROWS + 1:
        raise ImportProblem(f"فایل بیشتر از {MAX_ROWS} ردیف دارد؛ آن را چند تکه کنید.")
    return rows


def _field_for(header):
    h = norm(header)
    if not h:
        return None
    for field, names in EXACT.items():
        if h in {norm(n) for n in names}:
            return field
    for field, parts in CONTAINS:
        if any(norm(p) in h for p in parts):
            return field
    return None


def _looks_like_phone(value):
    return normalize_phone(value) is not None


def detect_columns(rows):
    """(نگاشت فیلد → شماره ستون, ردیف اول عنوان است؟)"""
    if not rows:
        return {}, False
    first = rows[0]
    mapping = {}
    for i, header in enumerate(first):
        field = _field_for(header)
        if field and field not in mapping:
            mapping[field] = i
    if "phone" in mapping and not any(_looks_like_phone(c) for c in first):
        return mapping, True
    # بدون عنوان: از روی داده‌ها
    width = max(len(r) for r in rows[:50])
    sample = rows[:200]

    def share(col, test):
        values = [r[col] for r in sample if col < len(r) and r[col]]
        return sum(1 for v in values if test(v)) / len(values) if values else 0

    phone_col = max(range(width), key=lambda c: share(c, _looks_like_phone))
    if share(phone_col, _looks_like_phone) < 0.5:
        return {}, False
    mapping = {"phone": phone_col}
    for c in range(width):
        if c != phone_col and share(c, lambda v: not re.fullmatch(r"[\d\s\-+/.,٬]+", to_en_digits(v))) >= 0.6:
            mapping["name"] = c
            break
    return mapping, False


def _brands():
    out = []
    for name, name_fa in BikeBrand.objects.values_list("name", "name_fa"):
        for label in (name, name_fa):
            if label:
                out.append((label, name))
    return sorted(out, key=lambda x: -len(x[0]))


def split_bike(text, brands):
    """«هوندا ۱۲۵» → ("Honda", "۱۲۵") اگر برند در کاتالوگ باشد؛ وگرنه ("", متن)."""
    text = " ".join((text or "").split())
    low = text.lower()
    for label, brand in brands:
        if low == label.lower():
            return brand[:40], ""
        if low.startswith(label.lower() + " "):
            return brand[:40], text[len(label):].strip()[:60]
    return "", text[:60]


def parse(rows):
    """ردیف‌ها → (رکوردها, مشکل‌ها, نگاشت). رکوردهای یک موبایل در فایل یکی می‌شوند."""
    mapping, has_header = detect_columns(rows)
    if "phone" not in mapping:
        raise ImportProblem("ستون شماره موبایل پیدا نشد. ستونی با عنوان «موبایل» بگذارید (نمونه فایل را ببینید).")
    body = rows[1:] if has_header else rows
    if len(body) > MAX_ROWS:
        raise ImportProblem(f"فایل بیشتر از {MAX_ROWS} ردیف دارد؛ آن را چند تکه کنید.")

    def cell(row, field):
        i = mapping.get(field)
        return row[i].strip() if i is not None and i < len(row) else ""

    records, problems = {}, []
    for n, row in enumerate(body, start=2 if has_header else 1):
        phone = normalize_phone(cell(row, "phone"))
        name = cell(row, "name") or " ".join(p for p in (cell(row, "first"), cell(row, "last")) if p)
        if not phone:
            if any(row):
                problems.append(f"ردیف {n}: «{cell(row, 'phone') or '—'}» شماره موبایل درست نیست.")
            continue
        rec = records.setdefault(phone, {"phone": phone, "name": "", "notes": "", "bikes": []})
        if name and not rec["name"]:
            rec["name"] = name[:100]
        note = cell(row, "notes")
        if note and note not in rec["notes"]:
            rec["notes"] = (rec["notes"] + "؛ " + note if rec["notes"] else note)[:500]
        bike, plate = cell(row, "bike"), cell(row, "plate")
        if bike or plate:
            km = parse_int(cell(row, "km"))
            rec["bikes"].append({"text": bike[:100], "plate": to_en_digits(plate)[:30],
                                 "km": km if km is not None and km < 2_000_000 else None})
    return list(records.values()), problems, mapping


def summary(records):
    """پیش‌نمایش بدون نوشتن در دیتابیس."""
    phones = [r["phone"] for r in records]
    existing = set(Customer.objects.filter(phone__in=phones).values_list("phone", flat=True))
    return {"new": sum(1 for p in phones if p not in existing), "existing": len(existing),
            "bikes": sum(len(r["bikes"]) for r in records)}


def _split_name(full):
    parts = (full or "").split()
    if len(parts) <= 1:
        return (full or "")[:50], ""
    return " ".join(parts[:-1])[:50], parts[-1][:50]


@transaction.atomic
def run(records):
    """وارد کردن. دوباره زدن همان فایل چیزی را دو بار نمی‌سازد."""
    brands = _brands()
    counts = {"new": 0, "existing": 0, "bikes": 0}
    for rec in records:
        customer = Customer.objects.filter(phone=rec["phone"]).first()
        if customer is None:
            first, last = _split_name(rec["name"])
            customer = Customer.objects.create(phone=rec["phone"], first_name=first, last_name=last,
                                               notes=rec["notes"])
            counts["new"] += 1
        else:
            counts["existing"] += 1
            changed = []
            if rec["name"] and not customer.full_name:
                customer.first_name, customer.last_name = _split_name(rec["name"])
                changed += ["first_name", "last_name"]
            if rec["notes"] and rec["notes"] not in customer.notes:
                customer.notes = (customer.notes + "\n" + rec["notes"]).strip()
                changed.append("notes")
            if changed:
                customer.save(update_fields=changed)
        bikes = list(customer.motorcycles.all())
        for b in rec["bikes"]:
            brand, model = split_bike(b["text"], brands)
            same = [m for m in bikes if (b["plate"] and m.plate == b["plate"])
                    or (not b["plate"] and m.brand == brand and m.model == model)]
            if same:
                continue
            bikes.append(Motorcycle.objects.create(customer=customer, brand=brand, model=model, plate=b["plate"],
                                                   current_km=b["km"]))
            counts["bikes"] += 1
    return counts
