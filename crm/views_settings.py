"""بخش تنظیمات داخل برنامه، با همان ظاهر بقیه صفحه‌ها. همه‌چیز (جز تغییر رمز خود کاربر) فقط برای مدیر است."""
import os
from contextlib import closing
from io import BytesIO
from pathlib import Path
import shutil
import sqlite3
import tempfile

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import activity, permissions, services, tenancy
from .forms_settings import (
    ROLE_OWNER, BikeBrandFormSet, BikeModelFormSet, CustomerEditForm,
    ExpenseCategoryFormSet, MotorcycleFormSet, PasswordResetByOwnerForm, ServiceFormSet, ShopInfoForm,
    SmsSettingsForm, TechnicianFormSet, UserCreateForm,
)
from .models import (
    BikeBrand, BikeModel, Customer, ExpenseCategory, ServicePackage, ServiceType, ShopSettings, Technician,
)
from .permissions import owner_required, section_required
from .templatetags.crm_tags import jdate
from .version import app_version


def _demo_locked(request):
    """در نسخه دمو (که همه با یک رمز وارد می‌شوند) رمز و حساب‌ها عوض نمی‌شوند."""
    if tenancy.current() == tenancy.DEMO and request.method == "POST":
        messages.info(request, "در نسخه دمو رمز عبور و حساب کاربرها عوض نمی‌شود.")
        return True
    return False


def _saved(request, text="ذخیره شد.", log=None, area=activity.SETTINGS):
    """پیام «ذخیره شد» + یک ردیف در گزارش کارها."""
    messages.success(request, text)
    if log:
        activity.record(request, area, log)


@owner_required
def settings_home(request):
    shop = ShopSettings.load()
    services_qs = ServiceType.objects.filter(is_active=True)
    no_price = services_qs.filter(default_price=0).count()
    users = User.objects.filter(is_active=True)
    packages = ServicePackage.objects.filter(is_active=True).count()
    cards = [
        {"url": "crm:settings_shop", "icon": "store", "c": "brand", "title": "اطلاعات مغازه",
         "sub": shop.name, "warn": "" if shop.phone else "تلفن وارد نشده"},
        {"url": "crm:settings_services", "icon": "tag", "c": "blue", "title": "تعرفه اجرت و سرویس دوره‌ای",
         "sub": f"{services_qs.count()} خدمت فعال", "warn": f"{no_price} خدمت بدون قیمت" if no_price else ""},
        {"url": "crm:settings_packages", "icon": "box", "c": "brand", "title": "پکیج‌های آماده",
         "sub": f"{packages} پکیج؛ چند اجرت و قطعه با یک دکمه" if packages else "چند اجرت و قطعه با یک دکمه روی کارت کار",
         "warn": ""},
        {"url": "crm:settings_booking", "icon": "calendar", "c": "teal", "title": "نوبت آنلاین",
         "sub": "لینک نوبت برای بیوی اینستاگرام" + ("؛ روشن است" if shop.booking_on else "؛ خاموش است"), "warn": ""},
        {"url": "crm:prices_bulk", "icon": "percent", "c": "rose", "title": "گرانی یک‌جا",
         "sub": "قیمت یک دسته قطعه یا همه اجرت‌ها با یک درصد", "warn": ""},
        {"url": "crm:settings_sms", "icon": "message", "c": "violet", "title": "پیامک‌ها",
         "sub": "پیامک خودکار و یادآوری (متن‌ها ثابت و تأییدشده‌اند)", "warn": ""},
        {"url": "crm:settings_users", "icon": "users", "c": "teal", "title": "کاربران و دسترسی‌ها",
         "sub": f"{users.filter(is_staff=True).count()} مدیر، {users.filter(is_staff=False).count()} پذیرش/تعمیرکار؛ "
                "دسترسی هر نقش", "warn": ""},
        {"url": "crm:settings_technicians", "icon": "user", "c": "amber", "title": "تعمیرکاران و پورسانت",
         "sub": f"{Technician.objects.filter(is_active=True).count()} تعمیرکار فعال", "warn": ""},
        {"url": "crm:settings_bikes", "icon": "bike", "c": "green", "title": "برند و مدل موتورها",
         "sub": f"{BikeBrand.objects.filter(is_active=True).count()} برند، {BikeModel.objects.filter(is_active=True).count()} مدل", "warn": ""},
        {"url": "crm:settings_expense_categories", "icon": "list", "c": "rose", "title": "دسته‌های هزینه",
         "sub": f"{ExpenseCategory.objects.filter(is_active=True).count()} دسته", "warn": ""},
        {"url": "crm:settings_backup", "icon": "arrow-down", "c": "slate", "title": "پشتیبان (بکاپ)",
         "sub": "دانلود نسخه کامل اطلاعات", "warn": ""},
        {"url": "crm:import_customers", "icon": "users", "c": "green", "title": "مشتری‌های قبلی از اکسل",
         "sub": "هر لیست ساده‌ای با نام و موبایل (اکسل یا CSV)", "warn": ""},
        {"url": "crm:settings_import", "icon": "swap", "c": "blue", "title": "انتقال از برنامه قبلی",
         "sub": "مشتری‌ها، موتورها، کارها، قطعه‌ها و بدهی‌ها از خروجی اکسل برنامه قبلی", "warn": ""},
    ]
    sub = getattr(request, "subscription", None)
    if sub:
        cards.insert(0, {"url": "crm:account", "icon": "card", "c": "brand", "title": "اشتراک پیستون",
                         "sub": f"تا {jdate(sub['until'])}" if sub["days_left"] >= 0 else "تمام شده؛ تمدید کنید",
                         "warn": "" if sub["status"] == "ok" else "تمدید"})
    return render(request, "crm/settings/home.html", {
        "cards": cards, "checklist": services.setup_checklist(), "app_version": app_version(),
    })


@owner_required
def settings_shop(request):
    shop = ShopSettings.load()
    form = ShopInfoForm(request.POST or None, instance=shop)
    if request.method == "POST" and form.is_valid():
        form.save()
        _saved(request, log="تنظیمات «اطلاعات مغازه» عوض شد: " + "، ".join(
            str(form.fields[f].label) for f in form.changed_data) if form.changed_data else None)
        return redirect("crm:settings_shop")
    return render(request, "crm/settings/shop.html", {"form": form})


@owner_required
def settings_sms(request):
    from . import sms

    shop = ShopSettings.load()
    form = SmsSettingsForm(request.POST or None, instance=shop)
    if request.method == "POST" and form.is_valid():
        form.save()
        _saved(request, "تنظیمات پیامک ذخیره شد.", log="تنظیمات پیامک عوض شد" if form.changed_data else None)
        return redirect("crm:settings_sms")
    sign = " ".join(x for x in (shop.name, shop.phone) if x) or "رضا موتور ۰۲۱-۱۲۳۴۵۶۷۸"
    shop_name = shop.name or "رضا موتور"
    samples = {
        "intake": ["آقای علی جعفری", "هوندا کلیک ۱۶۰", shop_name, "۱۲۴", "a1b2c3d4"],
        "estimate": ["آقای علی جعفری", "هوندا کلیک ۱۶۰", "۸۵۰٬۰۰۰", "a1b2c3d4", sign],
        "ready": ["آقای علی جعفری", "هوندا کلیک ۱۶۰", "۸۵۰٬۰۰۰", "a1b2c3d4", sign],
        "reminder": ["آقای علی جعفری", "تعویض روغن موتور", "هوندا کلیک ۱۶۰", "۴۸۲", sign],
        "debt": ["آقای علی جعفری", shop_name, "۳۵۰٬۰۰۰", sign],
        "appointment": ["خانم مریم احمدی", shop_name, "۱۴۰۵/۱۰/۰۵", "۱۰:۳۰", sign],
        "recommendation": ["آقای علی جعفری", "تعویض لنت عقب", "هوندا کلیک ۱۶۰", sign],
    }
    texts = []
    for kind, args in samples.items():
        text = sms.render_pattern(kind, args)
        texts.append({"label": sms.PATTERNS[kind][0], "text": text, "parts": sms.parts(text)})
    return render(request, "crm/settings/sms.html", {
        "form": form, "texts": texts, "sms_status": sms.status(), "untitled": services.untitled_customers().count(),
        "has_account": bool(getattr(request, "tenant", None)) and tenancy.platform_ready(),
    })


def _formset_page(request, formset_class, queryset, template, success, extra_ctx=None, log=None):
    formset = formset_class(request.POST or None, queryset=queryset)
    if request.method == "POST":
        if formset.is_valid():
            with transaction.atomic():
                saved = formset.save()  # فقط ردیف‌های تغییرکرده؛ ردیف خالی آخر نادیده گرفته می‌شود
            names = "، ".join(str(obj) for obj in saved[:8])
            _saved(request, success, log=f"{log}: {names}" if log and saved else None)
            return redirect(request.path)
        messages.error(request, "بعضی ردیف‌ها خطا دارند؛ قرمزها را درست کنید.")
    ctx = {"formset": formset}
    ctx.update(extra_ctx or {})
    return render(request, template, ctx)


@owner_required
def settings_services(request):
    return _formset_page(request, ServiceFormSet, ServiceType.objects.all(), "crm/settings/services.html",
                         "تعرفه‌ها ذخیره شد.", log="تعرفه اجرت ویرایش شد")


@owner_required
def settings_technicians(request):
    return _formset_page(request, TechnicianFormSet, Technician.objects.order_by("-is_active", "name"),
                         "crm/settings/technicians.html", "تعمیرکاران ذخیره شد.",
                         log="تعمیرکاران / پورسانت ویرایش شد")


@owner_required
def settings_expense_categories(request):
    return _formset_page(request, ExpenseCategoryFormSet, ExpenseCategory.objects.all(),
                         "crm/settings/expense_categories.html", "دسته‌ها ذخیره شد.",
                         log="دسته‌های هزینه ویرایش شد")


@owner_required
def settings_bikes(request):
    brands = BikeBrand.objects.annotate(
        model_count=Count("models", filter=Q(models__is_active=True))
    ).order_by("-is_active", "order", "name")
    return _formset_page(request, BikeBrandFormSet, brands, "crm/settings/bikes.html", "برندها ذخیره شد.")


@owner_required
def settings_bike_brand(request, pk):
    brand = get_object_or_404(BikeBrand, pk=pk)
    formset = BikeModelFormSet(request.POST or None, queryset=brand.models.order_by("-is_active", "order", "name"))
    if request.method == "POST":
        if formset.is_valid():
            with transaction.atomic():
                for form in formset.forms:
                    if form.has_changed() and form.cleaned_data.get("name"):
                        model = form.save(commit=False)
                        model.brand = brand
                        if brand.models.filter(name__iexact=model.name).exclude(pk=model.pk).exists():
                            messages.warning(request, f"مدل «{model.name}» از قبل هست؛ دوباره اضافه نشد.")
                            continue
                        model.save()
            _saved(request, "مدل‌ها ذخیره شد.")
            return redirect("crm:settings_bike_brand", pk=pk)
        messages.error(request, "بعضی ردیف‌ها خطا دارند.")
    return render(request, "crm/settings/bike_brand.html", {"brand": brand, "formset": formset})


@owner_required
def settings_users(request):
    from .models import ApiToken

    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and request.POST.get("form") == "access":
        if not _demo_locked(request):
            permissions.save_access(request.POST)
            _saved(request, "دسترسی نقش‌ها ذخیره شد.", log="جدول دسترسی نقش‌ها عوض شد")
        return redirect(reverse("crm:settings_users") + "#access")
    if request.method == "POST" and form.is_valid():
        user = form.save()
        _saved(request, f"کاربر «{user.username}» ساخته شد. نام کاربری و رمز را به او بدهید.",
               log=f"کاربر جدید «{user.username}» ({permissions.ROLE_LABELS[permissions.role_of(user)]})")
        return redirect("crm:settings_users")
    users = list(User.objects.order_by("-is_active", "-is_staff", "username").select_related(
        "staff_profile__technician"))
    for u in users:  # نقش از همان select_related (بدون پرس‌وجوی جدا برای هر کاربر)
        profile = None if u.is_staff else getattr(u, "staff_profile", None)
        u.role = permissions.ROLE_OWNER if u.is_staff else (profile.role if profile else permissions.ROLE_RECEPTION)
        u.role_label = permissions.ROLE_LABELS.get(u.role, "")
        u.tech = profile.technician if profile else None
    table = permissions.access_table()
    access = [{"key": key, "label": label, "help": help_text,
               "cells": [(role, table[role][key]) for role in permissions.ROLES]}
              for key, label, help_text, *_d in permissions.SECTIONS]
    devices = ApiToken.objects.select_related("user").order_by("-last_used_at", "-created_at")
    return render(request, "crm/settings/users.html", {
        "form": form, "users": users, "devices": devices, "access": access,
        "role_heads": [permissions.ROLE_LABELS[r] for r in permissions.ROLES],
        "role_choices": [(r, permissions.ROLE_LABELS[r]) for r in (permissions.ROLE_OWNER, *permissions.ROLES)],
        "technicians": Technician.objects.filter(is_active=True),
    })


@owner_required
@require_POST
def settings_device_revoke(request, pk):
    """گوشی گم‌شده یا فروخته‌شده: خروج آن گوشی از اپ پیستون."""
    from .models import ApiToken

    if _demo_locked(request):
        return redirect("crm:settings_users")
    token = get_object_or_404(ApiToken.objects.select_related("user"), pk=pk)
    name = f"{token.device or 'اپ اندروید'} ({token.user.get_full_name() or token.user.username})"
    token.delete()
    activity.record(request, activity.LOGIN, f"خروج گوشی از اپ: {name}", sensitive=True)
    messages.success(request, f"«{name}» از اپ بیرون شد. برای ورود دوباره رمز لازم است.")
    return redirect("crm:settings_users")


@owner_required
@require_POST
def settings_user_action(request, pk):
    if _demo_locked(request):
        return redirect("crm:settings_users")
    target = get_object_or_404(User, pk=pk)
    action = request.POST.get("action")
    role = request.POST.get("role") if action == "role" else None
    if action in (ROLE_OWNER, "worker", "reception"):  # فرم‌های قدیمی
        role, action = action, "role"
    if target == request.user and (action == "deactivate" or (action == "role" and role != ROLE_OWNER)):
        messages.error(request, "دسترسی یا حساب خودتان را نمی‌توانید از اینجا کم کنید.")
        return redirect("crm:settings_users")
    if action == "role":
        tech_id = request.POST.get("technician") or ""
        tech = Technician.objects.filter(pk=tech_id).first() if tech_id.isdigit() else None
        permissions.set_role(target, role, tech)
        label = permissions.ROLE_LABELS[permissions.role_of(target)]
        _saved(request, f"نقش «{target.username}» شد «{label}».", log=f"نقش «{target.username}»: {label}")
    elif action == "deactivate":
        target.is_active = False
        target.save(update_fields=["is_active"])
        _saved(request, f"حساب «{target.username}» غیرفعال شد و دیگر نمی‌تواند وارد شود.",
               log=f"حساب «{target.username}» غیرفعال شد")
    elif action == "activate":
        target.is_active = True
        target.save(update_fields=["is_active"])
        _saved(request, f"حساب «{target.username}» فعال شد.", log=f"حساب «{target.username}» فعال شد")
    elif action == "password":
        form = PasswordResetByOwnerForm(target, request.POST)
        if form.is_valid():
            target.set_password(form.cleaned_data["password"])
            target.save(update_fields=["password"])
            if target == request.user:
                update_session_auth_hash(request, target)
            _saved(request, f"رمز «{target.username}» عوض شد.", log=f"رمز «{target.username}» را مدیر عوض کرد")
        else:
            messages.error(request, "رمز قبول نشد: " + "؛ ".join(form.errors.get("password", [])))
    return redirect("crm:settings_users")


@login_required
def settings_password(request):
    """هر کاربر (مدیر یا شاگرد) رمز خودش را عوض می‌کند."""
    if _demo_locked(request):
        return redirect("crm:dashboard")
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        _saved(request, "رمز عبور شما عوض شد.", log="رمز خودش را عوض کرد", area=activity.LOGIN)
        return redirect("crm:dashboard")
    return render(request, "crm/settings/password.html", {"form": form})


@owner_required
def settings_backup(request):
    # دیتابیس همین تعمیرگاه (در حالت چندتعمیرگاهی، اتصال فعلی؛ نه تنظیمات کلی)
    db = str(connection.settings_dict["NAME"])
    if request.GET.get("download") != "1":
        size = os.path.getsize(db) if os.path.exists(db) else 0
        return render(request, "crm/settings/backup.html", {"size_kb": size // 1024})
    memory = connection.creation.is_in_memory_db(db)
    if memory and hasattr(sqlite3.Connection, "serialize"):
        connection.ensure_connection()
        handle = BytesIO(connection.connection.serialize())
    else:
        # Keep the temporary file until FileResponse closes it (including on Windows).
        handle = tempfile.TemporaryFile()
        try:
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "snapshot.sqlite3"
                with closing(sqlite3.connect(target)) as dst:
                    if memory:
                        # Python 3.10 has no serialize(). Read from the active test transaction.
                        connection.ensure_connection()
                        dst.executescript("\n".join(connection.connection.iterdump()))
                    else:
                        uri = Path(db).resolve().as_uri() + "?mode=ro"
                        with closing(sqlite3.connect(uri, uri=True)) as src:
                            src.backup(dst)
                with target.open("rb") as snapshot:
                    shutil.copyfileobj(snapshot, handle)
            handle.seek(0)
        except Exception:
            handle.close()
            raise
    activity.record(request, activity.SETTINGS, "نسخه پشتیبان (بکاپ) کامل دانلود شد")
    stamp = timezone.localtime().strftime("%Y-%m-%d-%H%M")
    return FileResponse(handle, as_attachment=True, filename=f"piston-backup-{stamp}.sqlite3")


@section_required("customers")
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    form = CustomerEditForm(request.POST or None, instance=customer, prefix="c")
    bikes = MotorcycleFormSet(request.POST or None, instance=customer, prefix="b")
    if request.method == "POST" and form.is_valid() and bikes.is_valid():
        with transaction.atomic():
            form.save()
            bikes.save()
        changed = form.changed_data or any(f.has_changed() for f in bikes.forms)
        _saved(request, log=f"ویرایش اطلاعات مشتری «{customer.full_name or customer.phone}»" if changed else None,
               area=activity.JOB)
        return redirect("crm:customer_detail", pk=pk)
    return render(request, "crm/customer_edit.html", {
        "customer": customer, "form": form, "bikes": bikes, "catalog": services.bike_catalog(),
    })


# ---------------------------------------------------------------------------
# انتقال از اکسل برنامه قبلی (crm/excel_import.py)

IMPORT_MAX_FILES = 6
IMPORT_MAX_BYTES = 5 * 1024 * 1024


def _import_key(request, token):
    # برای هر تعمیرگاه جدا (آدرس در کلید)، و فقط یک ساعت
    return f"excel-import:{request.get_host()}:{token}"


@owner_required
def settings_import(request):
    import secrets as _secrets

    from django.core.cache import cache

    from . import excel_import
    from .xlsx import XlsxError

    if tenancy.current() == tenancy.DEMO and request.method == "POST":
        messages.info(request, "در نسخه دمو انتقال اطلاعات بسته است.")
        return redirect("crm:settings_import")
    ctx = {"labels": excel_import.KIND_LABELS}
    if request.method == "POST" and request.POST.get("step") == "confirm":
        token = request.POST.get("token", "")
        saved = cache.get(_import_key(request, token)) if token.isalnum() else None
        if not saved:
            messages.error(request, "مهلت تأیید تمام شد. فایل‌ها را دوباره انتخاب کنید.")
            return redirect("crm:settings_import")
        result = excel_import.run_import(saved["data"], divisor=saved["divisor"])
        cache.delete(_import_key(request, token))
        c = result["counts"]
        activity.record(
            request, activity.SETTINGS,
            f"انتقال از اکسل: {c.get('customers_new', 0)} مشتری، {c.get('jobs_new', 0)} کار، "
            f"{c.get('parts_new', 0)} قطعه، {c.get('debts_new', 0)} بدهی",
            amount=c.get("debt_total") or None, sensitive=True,
        )
        return render(request, "crm/settings/import.html", dict(ctx, result=result, done=True))
    if request.method == "POST":
        files = request.FILES.getlist("files")[:IMPORT_MAX_FILES]
        divisor = 1 if request.POST.get("unit") == "toman" else 10
        datasets, files_info, errors = {}, [], []
        for f in files:
            if f.size > IMPORT_MAX_BYTES:
                errors.append(f"«{f.name}» بزرگ‌تر از ۵ مگابایت است.")
                continue
            try:
                kind, rows = excel_import.parse_file(f)
            except XlsxError as exc:
                errors.append(f"«{f.name}»: {exc}")
                continue
            if kind is None:
                errors.append(f"ستون‌های «{f.name}» شناخته نشد؛ باید یکی از چهار لیست بالا باشد.")
                continue
            datasets.setdefault(kind, []).append(rows)
            files_info.append({"name": f.name, "kind": excel_import.KIND_LABELS[kind], "rows": len(rows)})
        if not files:
            errors.append("هیچ فایلی انتخاب نشد.")
        ctx.update(errors=errors, files_info=files_info, unit="toman" if divisor == 1 else "rial")
        if datasets:
            token = _secrets.token_hex(12)
            cache.set(_import_key(request, token), {"data": datasets, "divisor": divisor}, 3600)
            ctx.update(token=token, preview=excel_import.run_import(datasets, dry_run=True, divisor=divisor))
    return render(request, "crm/settings/import.html", ctx)


# ---------------------------------------------------------------------------
# مشتری‌های قبلی از هر فایل اکسل/CSV ساده (crm/customer_import.py)

@owner_required
def import_customers(request):
    import secrets as _secrets

    from django.core.cache import cache

    from . import customer_import as ci

    if tenancy.current() == tenancy.DEMO and request.method == "POST":
        messages.info(request, "در نسخه دمو وارد کردن فایل بسته است.")
        return redirect("crm:import_customers")
    ctx = {"labels": ci.FIELD_LABELS, "max_rows": ci.MAX_ROWS}
    if request.method == "POST" and request.POST.get("step") == "confirm":
        token = request.POST.get("token", "")
        saved = cache.get(_import_key(request, "c" + token)) if token.isalnum() else None
        if not saved:
            messages.error(request, "مهلت تأیید تمام شد. فایل را دوباره انتخاب کنید.")
            return redirect("crm:import_customers")
        counts = ci.run(saved)
        cache.delete(_import_key(request, "c" + token))
        activity.record(request, activity.SETTINGS,
                        f"ورود مشتری از اکسل: {counts['new']} مشتری تازه، {counts['bikes']} موتور")
        return render(request, "crm/settings/import_customers.html", dict(ctx, done=counts))
    if request.method == "POST":
        f = request.FILES.get("file")
        error = None
        if f is None:
            error = "فایلی انتخاب نشد."
        elif f.size > IMPORT_MAX_BYTES:
            error = "فایل بزرگ‌تر از ۵ مگابایت است."
        else:
            try:
                records, problems, mapping = ci.parse(ci.read_table(f, f.name))
            except ci.ImportProblem as exc:
                error = str(exc)
        if error:
            ctx["error"] = error
        elif not records:
            ctx.update(error="هیچ ردیفی با شماره موبایل درست پیدا نشد.", problems=problems[:20])
        else:
            token = _secrets.token_hex(12)
            cache.set(_import_key(request, "c" + token), records, 3600)
            ctx.update(token=token, name=f.name, preview=ci.summary(records), problems=problems[:20],
                       problem_count=len(problems), sample=records[:6],
                       mapping=[(ci.FIELD_LABELS[k], i + 1) for k, i in sorted(mapping.items(), key=lambda x: x[1])])
    return render(request, "crm/settings/import_customers.html", ctx)


@owner_required
def import_customers_sample(request):
    from django.http import HttpResponse

    from .xlsx import write_rows

    data = write_rows([
        ["نام و نام خانوادگی", "موبایل", "موتور", "پلاک", "کیلومتر", "یادداشت"],
        ["علی رضایی", "09121234567", "هوندا ۱۲۵", "۱۲۳ ب ۴۵۶۷۸", "۱۵۰۰۰", ""],
        ["محمد کریمی", "09351234567", "کلیک ۱۲۵", "", "", "مشتری قدیمی"],
    ], sheet_name="مشتری‌ها")
    response = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="piston-customers.xlsx"'
    return response
