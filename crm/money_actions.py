"""کارهای مشترک صندوق و هزینه‌ها، برای صفحه‌های وب و API اپ اندروید (مثل job_actions برای کارت کار).

هر تابع خود کار را انجام می‌دهد و در «چه کسی چه کرد» ثبت می‌کند. key شناسه یک‌بارمصرف فرم اپ است: اگر اینترنت وسط کار
قطع شد و اپ دوباره فرستاد، همان ردیف قبلی برمی‌گردد و پول دو بار ثبت نمی‌شود.
"""
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from . import accounting, activity
from .models import CashClosing
from .templatetags.crm_tags import jdate


def _save_once(item, key):
    """(ردیف، تازه ساخته شد؟)"""
    model = type(item)
    if key:
        old = model.objects.filter(submission_id=key).first()
        if old:
            return old, False
        item.submission_id = key
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError:  # همان لحظه با درخواست دیگری ثبت شد
        old = model.objects.filter(submission_id=key).first() if key else None
        if old is None:
            raise
        return old, False
    return item, True


def add_move(request, form, key=None):
    move, created = _save_once(form.save(commit=False), key)
    if created:
        activity.record(request, activity.MONEY, f"{move.get_kind_display()}" + (f" – {move.note}" if move.note else ""),
                        amount=move.amount, url=reverse("crm:money"))
    return move


def delete_move(request, move):
    move.delete()
    activity.record(request, activity.MONEY, f"حذف «{move.get_kind_display()}» (تاریخ {jdate(move.date)})",
                    amount=move.amount, url=reverse("crm:money"))


def add_expense(request, form, key=None):
    """(هزینه، تازه ساخته شد؟)؛ عکس رسید با صدا زننده است (photos.set_photo)."""
    expense, created = _save_once(form.save(commit=False), key)
    if created:
        activity.record(
            request, activity.MONEY,
            f"هزینه «{expense.category}»" + (f" – {expense.note}" if expense.note else "")
            + (f" (پرداخت به {expense.technician})" if expense.technician_id else ""),
            amount=expense.amount, url=reverse("crm:expenses"),
        )
    return expense, created


def delete_expense(request, expense):
    expense.delete()
    activity.record(request, activity.MONEY, f"حذف هزینه «{expense.category}» (تاریخ {jdate(expense.date)})",
                    amount=expense.amount, url=reverse("crm:expenses"))


def close_cash(request, form, key=None):
    """بستن صندوق امروز؛ اختلاف با حساب برنامه در دفتر می‌آید."""
    today = timezone.localdate()
    closing, created = _save_once(CashClosing(
        date=today, expected=accounting.cash_expected(today), counted=form.cleaned_data["counted"],
        note=form.cleaned_data.get("note", ""), user=request.user, username=request.user.get_username(),
    ), key)
    if created:
        diff = closing.difference
        result = "درست بود" if diff == 0 else f"{'کسری' if diff < 0 else 'اضافه'} {activity.toman(abs(diff))}"
        activity.record(
            request, activity.MONEY,
            f"بستن صندوق: شمرده‌شده {activity.toman(closing.counted)}، طبق برنامه {activity.toman(closing.expected)} – {result}",
            amount=diff or None, url=reverse("crm:cash_close"),
        )
    return closing
