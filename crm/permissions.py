"""
دو نوع کاربر داریم:
  مدیر (تیک «وضعیت کارمندی» در پنل مدیریت): همه‌چیز، از جمله صندوق، سود، هزینه و قیمت خرید.
  شاگرد / تعمیرکار: کار روزانه (پذیرش، کارت کار، مشتری، انبار، فروش قطعه)، بدون دیدن حساب‌ها.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme


def is_owner(user):
    return user.is_authenticated and user.is_staff


def owner_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not is_owner(request.user):
            messages.error(request, "این بخش فقط برای مدیر تعمیرگاه است.")
            return redirect("crm:dashboard")
        return view(request, *args, **kwargs)

    return wrapped


def safe_next(request, default):
    """آدرس next فقط اگر داخل همین سایت باشد."""
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return default
