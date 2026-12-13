"""صفحه‌های حساب و کتاب و انبار: صندوق، هزینه‌ها، فروشندگان، خرید، فروش مستقیم، تعمیرکاران."""
import datetime

import jdatetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import accounting, services
from .permissions import is_owner, owner_required, safe_next
from .forms import (
    CashMoveForm, ExpenseForm, PurchaseForm, SaleForm, SupplierForm, SupplierPaymentForm,
    TechnicianPayoutForm,
)
from .models import (
    ACCOUNT_BANK, ACCOUNT_CASH, CashMove, Expense, Part, PurchaseInvoice, Sale, ShopSettings,
    Supplier, SupplierPayment, Technician,
)


def _errors(form):
    return "؛ ".join(e for errs in form.errors.values() for e in errs)


def _month(request):
    """ماه شمسی انتخاب‌شده با پارامتر m (صفر = ماه جاری)."""
    start, end, jmonth = services.month_bounds()
    offset = services.parse_offset(request.GET.get("m"))
    if offset:
        jmonth = services.shift_month(jmonth, offset)
        start = jmonth.togregorian()
        end = services.shift_month(jmonth, 1).togregorian() - datetime.timedelta(days=1)
    return {
        "start": start, "end": end, "offset": offset,
        "label": f"{jdatetime.date.j_months_fa[jmonth.month - 1]} {jmonth.year}",
        "prev": offset - 1, "next": offset + 1 if offset < 0 else None,
    }


# ---------------------------------------------------------------------------
# صندوق و بانک


@owner_required
def money(request):
    month = _month(request)
    account = request.GET.get("acc")
    if account not in (ACCOUNT_CASH, ACCOUNT_BANK):
        account = None
    move_form = CashMoveForm(prefix="mv")
    if request.method == "POST":
        move_form = CashMoveForm(request.POST, prefix="mv")
        if move_form.is_valid():
            move_form.save()
            messages.success(request, "ثبت شد.")
            return redirect("crm:money")
        messages.error(request, "ثبت نشد: " + _errors(move_form))
    return render(request, "crm/money.html", {
        "month": month,
        "account": account,
        "book": accounting.cashbook(month["start"], month["end"], account),
        "balances": accounting.balances(),
        "today": accounting.day_summary(),
        "move_form": move_form,
        "shop": ShopSettings.load(),
        "nav_extra": f"acc={account}" if account else "",
    })


@owner_required
@require_POST
def cashmove_delete(request, pk):
    get_object_or_404(CashMove, pk=pk).delete()
    messages.success(request, "حذف شد.")
    return redirect("crm:money")


# ---------------------------------------------------------------------------
# هزینه‌ها


@owner_required
def expenses(request):
    month = _month(request)
    form = ExpenseForm()
    if request.method == "POST":
        form = ExpenseForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "هزینه ثبت شد.")
            return redirect("crm:expenses")
    rows = Expense.objects.filter(date__gte=month["start"], date__lte=month["end"]).select_related("category", "technician")
    by_cat = accounting.expenses_by_category(month["start"], month["end"])
    total = sum(c["amount"] for c in by_cat)
    for c in by_cat:
        c["pct"] = round(100 * c["amount"] / total) if total else 0
    return render(request, "crm/expenses.html", {
        "form": form, "rows": rows, "by_cat": by_cat, "total": total, "month": month,
    })


@owner_required
@require_POST
def expense_delete(request, pk):
    get_object_or_404(Expense, pk=pk).delete()
    messages.success(request, "هزینه حذف شد.")
    return redirect(safe_next(request, reverse("crm:expenses")))


# ---------------------------------------------------------------------------
# تعمیرکاران


@owner_required
def technicians(request):
    month = _month(request)
    form = TechnicianPayoutForm()
    if request.method == "POST":
        form = TechnicianPayoutForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "پرداخت به تعمیرکار ثبت شد.")
            return redirect("crm:technicians")
    payouts = Expense.objects.filter(technician__isnull=False).select_related("technician", "category")[:30]
    return render(request, "crm/technicians.html", {
        "rows": accounting.technician_accounts(month["start"], month["end"]),
        "form": form, "payouts": payouts, "month": month,
        "has_techs": Technician.objects.exists(),
    })


# ---------------------------------------------------------------------------
# فروشندگان و خرید


@owner_required
def suppliers(request):
    form = SupplierForm(initial={"is_active": True})
    if request.method == "POST":
        form = SupplierForm(request.POST)
        if form.is_valid():
            supplier = form.save()
            messages.success(request, "فروشنده ثبت شد.")
            return redirect("crm:supplier_detail", pk=supplier.pk)
    rows = accounting.supplier_rows()
    recent = PurchaseInvoice.objects.select_related("supplier").prefetch_related("lines", "payments")[:15]
    return render(request, "crm/suppliers.html", {
        "rows": rows, "form": form, "recent": recent,
        "payable": sum(max(r["balance"], 0) for r in rows),
    })


@owner_required
def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    pay_form = SupplierPaymentForm(prefix="pay")
    edit_form = SupplierForm(instance=supplier, prefix="ed")
    if request.method == "POST":
        if "pay-amount" in request.POST:
            pay_form = SupplierPaymentForm(request.POST, prefix="pay")
            if pay_form.is_valid():
                payment = pay_form.save(commit=False)
                payment.supplier = supplier
                payment.save()
                messages.success(request, "پرداخت ثبت شد.")
                return redirect("crm:supplier_detail", pk=pk)
        else:
            edit_form = SupplierForm(request.POST, instance=supplier, prefix="ed")
            if edit_form.is_valid():
                edit_form.save()
                messages.success(request, "ذخیره شد.")
                return redirect("crm:supplier_detail", pk=pk)
    invoices = supplier.invoices.prefetch_related("lines__part", "payments")
    bought = sum(inv.total for inv in invoices)
    paid = supplier.paid_total()
    return render(request, "crm/supplier_detail.html", {
        "supplier": supplier, "invoices": invoices, "payments": supplier.payments.all(),
        "bought": bought, "paid": paid, "balance": bought - paid,
        "pay_form": pay_form, "edit_form": edit_form,
    })


@owner_required
@require_POST
def supplier_payment_delete(request, pk):
    payment = get_object_or_404(SupplierPayment, pk=pk)
    back = (
        reverse("crm:supplier_detail", args=[payment.supplier_id]) if payment.supplier_id
        else reverse("crm:purchase_detail", args=[payment.invoice_id]) if payment.invoice_id
        else reverse("crm:suppliers")
    )
    payment.delete()
    messages.success(request, "پرداخت حذف شد.")
    return redirect(back)


def _parts_json(show_cost=True):
    return {
        str(p.pk): {
            "name": p.name, "fits": p.fits, "buy": p.buy_price if show_cost else None, "sell": p.sell_price,
            "stock": float(p.stock), "unit": p.unit, "code": p.code,
        }
        for p in services.parts_with_stock().filter(is_active=True)
    }


@owner_required
def purchase_new(request):
    initial = {}
    if request.GET.get("supplier"):
        initial["supplier"] = request.GET["supplier"]
    form = PurchaseForm(initial=initial)
    prefill = []
    if request.method == "POST":
        form = PurchaseForm(request.POST)
        if form.is_valid():
            invoice = form.save()
            messages.success(request, f"خرید ثبت شد و {len(form.lines)} قلم به انبار اضافه شد.")
            return redirect("crm:purchase_detail", pk=invoice.pk)
    elif request.GET.get("part"):
        prefill = [{"part": request.GET["part"], "qty": "1"}]
    elif request.GET.get("from") == "shopping":
        prefill = [{"part": r["part"].pk, "qty": str(r["suggest"])} for r in services.shopping_list()]
    if request.method == "POST":
        prefill = _posted_lines(request)
    return render(request, "crm/purchase_form.html", {
        "form": form, "parts": _parts_json(), "prefill": prefill, "part_list": _part_list(),
    })


def _part_list():
    return services.parts_with_stock().filter(is_active=True).order_by("category", "name")


def _posted_lines(request):
    from itertools import zip_longest

    return [
        {"part": p, "desc": d, "qty": q, "price": pr}
        for p, d, q, pr in zip_longest(
            request.POST.getlist("line_part"), request.POST.getlist("line_desc"),
            request.POST.getlist("line_qty"), request.POST.getlist("line_price"), fillvalue="",
        )
        if p or d
    ]


@owner_required
def purchase_detail(request, pk):
    invoice = get_object_or_404(
        PurchaseInvoice.objects.select_related("supplier").prefetch_related("lines__part", "payments"), pk=pk
    )
    return render(request, "crm/purchase_detail.html", {"invoice": invoice})


@owner_required
@require_POST
def purchase_delete(request, pk):
    invoice = get_object_or_404(PurchaseInvoice, pk=pk)
    invoice.payments.all().delete()
    invoice.delete()
    messages.success(request, "فاکتور خرید حذف شد و موجودی انبار برگشت.")
    return redirect("crm:suppliers")


# ---------------------------------------------------------------------------
# فروش مستقیم قطعه


@owner_required
def sales(request):
    month = _month(request)
    rows = Sale.objects.filter(date__gte=month["start"], date__lte=month["end"]).select_related("customer").prefetch_related("lines")
    summary = accounting.sales_summary(month["start"], month["end"])
    return render(request, "crm/sales.html", {"rows": rows, "summary": summary, "month": month})


@login_required
def sale_new(request):
    form = SaleForm()
    if request.method == "POST":
        form = SaleForm(request.POST)
        if form.is_valid():
            sale = form.save()
            messages.success(request, "فروش ثبت شد.")
            low = [l.part.name for l in sale.lines.select_related("part") if l.part and l.part.stock < 0]
            if low:
                messages.warning(request, "موجودی این قطعه‌ها منفی شد: " + "، ".join(low))
            return redirect("crm:sale_detail", pk=sale.pk)
    prefill = _posted_lines(request) if request.method == "POST" else []
    if not prefill and request.GET.get("part"):
        prefill = [{"part": request.GET["part"], "qty": "1"}]
    return render(request, "crm/sale_form.html", {
        "form": form, "parts": _parts_json(is_owner(request.user)), "prefill": prefill, "part_list": _part_list(),
    })


@login_required
def sale_detail(request, pk):
    sale = get_object_or_404(Sale.objects.select_related("customer").prefetch_related("lines"), pk=pk)
    return render(request, "crm/sale_detail.html", {
        "sale": sale, "shop": ShopSettings.load(), "profit": sale.grand_total - sale.cost,
    })


@owner_required
@require_POST
def sale_delete(request, pk):
    get_object_or_404(Sale, pk=pk).delete()
    messages.success(request, "فروش حذف شد و قطعه‌ها به انبار برگشت.")
    return redirect("crm:sales")


# ---------------------------------------------------------------------------
# فهرست خرید (قطعه‌های رو به اتمام)


@login_required
def shopping(request):
    rows = services.shopping_list()
    shop = ShopSettings.load()
    return render(request, "crm/shopping.html", {
        "rows": rows, "text": services.shopping_list_text(rows, shop) if rows else "",
        "suppliers": Supplier.objects.filter(is_active=True).exclude(phone=""),
    })


@owner_required
@require_POST
def part_delete(request, pk):
    part = get_object_or_404(Part, pk=pk)
    try:
        part.delete()
    except ProtectedError:
        part.is_active = False
        part.save(update_fields=["is_active"])
        messages.warning(request, "این قطعه در کار یا خرید استفاده شده؛ به‌جای حذف، غیرفعال شد.")
        return redirect("crm:part_detail", pk=pk)
    messages.success(request, "قطعه حذف شد.")
    return redirect("crm:parts_list")


def search_parts_q(q):
    return Q(name__icontains=q) | Q(code__icontains=q) | Q(fits__icontains=q) | Q(brand__icontains=q) | Q(category__icontains=q)
