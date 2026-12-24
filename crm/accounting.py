"""
حسابداری ساده مغازه: صندوق و بانک، هزینه‌ها، فروشندگان قطعه، حساب تعمیرکاران و سود و زیان.

همه مبالغ به تومان است. دفتر صندوق از روی خود پرداخت‌ها، فروش‌ها و هزینه‌ها ساخته می‌شود
(سند جداگانه‌ای ذخیره نمی‌شود)، پس هیچ‌وقت با بقیه برنامه ناهمگام نمی‌شود.
"""
import datetime
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from .models import (
    ACCOUNT_BANK, ACCOUNT_CASH, CashClosing, CashMove, Expense, Payment, PurchaseInvoice, Sale, ShopSettings,
    Supplier, SupplierPayment, Technician, Visit, account_for_method,
)

ACCOUNT_LABELS = {ACCOUNT_CASH: "صندوق", ACCOUNT_BANK: "بانک"}


@dataclass
class Entry:
    date: datetime.date
    account: str
    amount: int  # مثبت = ورود پول، منفی = خروج پول
    title: str
    kind: str  # job | sale | supplier | expense | move | closing
    url: str = ""
    sub: str = ""
    order: int = 0
    job: int = 0  # شماره کارت کار، برای باز کردنش در اپ
    balance: int = field(default=0)

    @property
    def account_label(self):
        return ACCOUNT_LABELS.get(self.account, self.account)


def _in_range(qs, start, end):
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    return qs


def entries(start=None, end=None):
    """همه ورود و خروج‌های پول بین دو تاریخ، از قدیم به جدید."""
    rows = []
    for p in _in_range(Payment.objects.select_related("visit__motorcycle__customer"), start, end):
        customer = p.visit.motorcycle.customer
        rows.append(Entry(
            p.date, account_for_method(p.method), p.amount,
            f"دریافت از {customer.full_name or customer.phone}", "job",
            reverse("crm:job_detail", args=[p.visit_id]),
            f"کار #{p.visit_id} – {p.get_method_display()}", p.pk, p.visit_id,
        ))
    for s in _in_range(Sale.objects.prefetch_related("lines"), start, end):
        rows.append(Entry(
            s.date, account_for_method(s.method), s.grand_total, f"فروش مستقیم #{s.pk}", "sale",
            reverse("crm:sale_detail", args=[s.pk]), s.get_method_display(), s.pk,
        ))
    for sp in _in_range(SupplierPayment.objects.select_related("supplier"), start, end):
        name = sp.supplier.name if sp.supplier else "خرید آزاد"
        url = (
            reverse("crm:supplier_detail", args=[sp.supplier_id]) if sp.supplier_id
            else reverse("crm:purchase_detail", args=[sp.invoice_id]) if sp.invoice_id else ""
        )
        rows.append(Entry(sp.date, sp.account, -sp.amount, f"پرداخت به {name}", "supplier", url, sp.note, sp.pk))
    for e in _in_range(Expense.objects.select_related("category", "technician"), start, end):
        sub = " – ".join(x for x in [str(e.technician or ""), e.note] if x)
        rows.append(Entry(e.date, e.account, -e.amount, str(e.category), "expense",
                          reverse("crm:expenses"), sub, e.pk))
    for m in _in_range(CashMove.objects.all(), start, end):
        label = m.get_kind_display()
        if m.kind == CashMove.KIND_IN:
            rows.append(Entry(m.date, m.account, m.amount, label, "move", "", m.note, m.pk))
        elif m.kind == CashMove.KIND_OUT:
            rows.append(Entry(m.date, m.account, -m.amount, label, "move", "", m.note, m.pk))
        else:
            src, dst = (
                (ACCOUNT_CASH, ACCOUNT_BANK) if m.kind == CashMove.KIND_TO_BANK
                else (ACCOUNT_BANK, ACCOUNT_CASH)
            )
            rows.append(Entry(m.date, src, -m.amount, label, "move", "", m.note, m.pk))
            rows.append(Entry(m.date, dst, m.amount, label, "move", "", m.note, m.pk))
    for c in _in_range(CashClosing.objects.exclude(counted=models.F("expected")), start, end):
        diff = c.difference
        rows.append(Entry(
            c.date, ACCOUNT_CASH, diff, "اضافه صندوق" if diff > 0 else "کسری صندوق", "closing",
            reverse("crm:cash_close"), " – ".join(x for x in [c.username, c.note] if x), c.pk,
        ))
    # بستن صندوق آخر همان روز است، پس بعد از همه ردیف‌های آن روز می‌آید
    rows.sort(key=lambda r: (r.date, r.kind == "closing", r.kind, r.order))
    return rows


def balances(until=None):
    """مانده صندوق و بانک تا پایان یک روز (پیش‌فرض: همه)."""
    shop = ShopSettings.load()
    result = {ACCOUNT_CASH: shop.opening_cash, ACCOUNT_BANK: shop.opening_bank}
    for e in entries(end=until):
        result[e.account] += e.amount
    return result


def cashbook(start, end, account=None):
    """
    دفتر یک دوره: مانده اول، ردیف‌ها با مانده بعد از هر ردیف، جمع ورود و خروج و مانده آخر.
    account خالی یعنی صندوق و بانک با هم.
    """
    before = balances(start - datetime.timedelta(days=1))
    opening = before[account] if account else sum(before.values())
    running = opening
    rows = []
    total_in = total_out = 0
    for e in entries(start, end):
        if account and e.account != account:
            continue
        running += e.amount
        e.balance = running
        if e.amount >= 0:
            total_in += e.amount
        else:
            total_out -= e.amount
        rows.append(e)
    rows.reverse()  # جدیدترین بالا
    return {"opening": opening, "rows": rows, "total_in": total_in, "total_out": total_out, "closing": running}


def cash_expected(day=None):
    """پولی که طبق برنامه باید الان در صندوق (کشو) باشد."""
    return balances(day or timezone.localdate())[ACCOUNT_CASH]


def cash_day_rows(day=None):
    """ورود و خروج‌های نقدی یک روز (برای صفحه بستن صندوق)."""
    day = day or timezone.localdate()
    return [e for e in entries(day, day) if e.account == ACCOUNT_CASH]


def closing_difference_total(start, end):
    """جمع کسری (منفی) و اضافه (مثبت) صندوق در یک دوره، برای سود و زیان."""
    return sum(c.difference for c in CashClosing.objects.filter(date__gte=start, date__lte=end))


def day_summary(day=None):
    day = day or timezone.localdate()
    rows = entries(day, day)
    return {
        "in": sum(e.amount for e in rows if e.amount > 0),
        "out": -sum(e.amount for e in rows if e.amount < 0),
        "cash_in": sum(e.amount for e in rows if e.amount > 0 and e.account == ACCOUNT_CASH),
    }


def daily_income(days=14, today=None):
    """دریافتی هر روز (پرداخت مشتری + فروش مستقیم) برای نمودار داشبورد."""
    today = today or timezone.localdate()
    start = today - datetime.timedelta(days=days - 1)
    totals = {start + datetime.timedelta(days=i): 0 for i in range(days)}
    for row in Payment.objects.filter(date__gte=start, date__lte=today).values("date").annotate(s=Sum("amount")):
        totals[row["date"]] += row["s"] or 0
    for s in Sale.objects.filter(date__gte=start, date__lte=today).prefetch_related("lines"):
        totals[s.date] += s.grand_total
    return list(totals.items())


# ---------------------------------------------------------------------------
# هزینه‌ها و سود و زیان


def expenses_by_category(start, end):
    rows = (
        Expense.objects.filter(date__gte=start, date__lte=end)
        .values("category__name").annotate(s=Sum("amount")).order_by("-s")
    )
    return [{"name": r["category__name"], "amount": r["s"] or 0} for r in rows]


def sales_summary(start, end):
    sales = list(Sale.objects.filter(date__gte=start, date__lte=end).prefetch_related("lines"))
    revenue = sum(s.grand_total for s in sales)
    cost = sum(s.cost for s in sales)
    return {"count": len(sales), "revenue": revenue, "cost": cost, "profit": revenue - cost}


def profit_and_loss(month):
    """
    month: خروجی services.monthly_report برای همان دوره.
    سود ناخالص = فروش کارها + فروش مستقیم − قیمت خرید قطعه‌های فروخته‌شده
    سود خالص = سود ناخالص − هزینه‌ها
    """
    start, end = month["start"], month["end"]
    sales = sales_summary(start, end)
    expenses = expenses_by_category(start, end)
    expense_total = sum(e["amount"] for e in expenses)
    revenue = month["revenue"] + sales["revenue"]
    cogs = month["parts_cost"] + sales["cost"]
    gross = revenue - cogs
    cash_diff = closing_difference_total(start, end)
    return {
        "sales": sales,
        "revenue": revenue,
        "cogs": cogs,
        "gross": gross,
        "expenses": expenses,
        "expense_total": expense_total,
        "cash_diff": cash_diff,
        "net": gross - expense_total + cash_diff,
    }


# ---------------------------------------------------------------------------
# تعمیرکاران و فروشندگان


def _commission(visit, tech):
    return int(Decimal(visit.commission_labor) * tech.commission_percent / 100)


def technician_accounts(start=None, end=None):
    """
    برای هر تعمیرکار: پورسانت این دوره، کل پورسانت، کل پرداختی و مانده.
    مانده مثبت یعنی مغازه به تعمیرکار بدهکار است.
    """
    rows = []
    for tech in Technician.objects.all().order_by("-is_active", "name"):
        visits = Visit.objects.filter(technician=tech, status=Visit.STATUS_DELIVERED).prefetch_related("lines")
        earned_total = period_earned = period_jobs = 0
        for v in visits:
            c = _commission(v, tech)
            earned_total += c
            if start and end and start <= v.date <= end:
                period_earned += c
                period_jobs += 1
        paid = tech.payouts.aggregate(s=Sum("amount"))["s"] or 0
        period_paid = (
            tech.payouts.filter(date__gte=start, date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
            if start and end else 0
        )
        rows.append({
            "tech": tech, "period_jobs": period_jobs, "period_earned": period_earned,
            "period_paid": period_paid, "earned": earned_total, "paid": paid,
            "balance": earned_total - paid,
        })
    return rows


def supplier_rows():
    rows = []
    suppliers = Supplier.objects.annotate(payment_sum=Sum("payments__amount")).prefetch_related("invoices__lines")
    for s in suppliers:
        bought = sum(inv.total for inv in s.invoices.all())
        paid = s.payment_sum or 0
        rows.append({"supplier": s, "bought": bought, "paid": paid, "balance": bought - paid})
    rows.sort(key=lambda r: (-r["balance"], r["supplier"].name))
    return rows


def payables_total():
    return sum(max(r["balance"], 0) for r in supplier_rows())


def purchases_in(start, end):
    invoices = PurchaseInvoice.objects.filter(date__gte=start, date__lte=end).prefetch_related("lines")
    return sum(inv.total for inv in invoices)
