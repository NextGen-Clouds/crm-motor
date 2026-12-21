"""
نقش‌ها و دسترسی‌ها:
  مدیر (is_staff): همه‌چیز، از جمله صندوق، سود، هزینه، قیمت خرید، تنظیمات و کاربران.
  پذیرش و تعمیرکار: هر کدام بخش‌هایی که مدیر در «تنظیمات ← کاربران و دسترسی» روشن کرده (SECTIONS).
  کاربر غیرمدیری که نقش ندارد «پذیرش» حساب می‌شود (همان دسترسی قبلی شاگردها).
  تعمیرکار پیش‌فرض فقط کارهای خودش را می‌بیند، بدون مبلغ، تعداد مشتری و آمار؛ و «سهم من» را.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

ROLE_OWNER = "owner"
ROLE_RECEPTION = "reception"
ROLE_WORKER = "worker"
ROLE_LABELS = {ROLE_OWNER: "مدیر", ROLE_RECEPTION: "پذیرش", ROLE_WORKER: "تعمیرکار / شاگرد"}
ROLES = (ROLE_RECEPTION, ROLE_WORKER)

# (کلید، عنوان، توضیح، پیش‌فرض پذیرش، پیش‌فرض تعمیرکار)
SECTIONS = [
    ("intake", "پذیرش موتور و ثبت سریع", "ثبت موتور تازه و مشتری تازه", True, False),
    ("all_jobs", "همه کارهای تعمیرگاه", "خاموش: فقط کارهایی که به خودش داده شده", True, False),
    ("prices", "مبلغ‌ها و دریافت پول", "اجرت، قیمت قطعه، جمع کار، پرداخت‌ها، فاکتور و پیامک‌های مبلغ‌دار", True, False),
    ("customers", "مشتری‌ها", "فهرست و پرونده مشتری‌ها و موبایلشان", True, False),
    ("stats", "آمار داشبورد", "تعداد پذیرش، مشتری‌ها و کارهای تعمیرگاه", True, False),
    ("parts", "انبار و قطعات", "موجودی قطعه‌ها (قیمت خرید همیشه فقط برای مدیر)", True, True),
    ("sales", "فروش قطعه", "فروش پشت پیشخوان", True, False),
    ("appointments", "نوبت‌ها", "تقویم نوبت مشتری‌ها", True, False),
    ("reminders", "یادآوری و پیگیری", "یادآوری سرویس و پیامک به مشتری‌ها", True, False),
]
SECTION_KEYS = [s[0] for s in SECTIONS]


def is_owner(user):
    return user.is_authenticated and user.is_staff


def _profile(user):
    from .models import StaffProfile

    if not hasattr(user, "_piston_profile"):
        user._piston_profile = StaffProfile.objects.filter(user=user).select_related("technician").first()
    return user._piston_profile


def role_of(user):
    if not user.is_authenticated:
        return None
    if user.is_staff:
        return ROLE_OWNER
    profile = _profile(user)
    return profile.role if profile else ROLE_RECEPTION


def my_technician(user):
    """تعمیرکاری که این کاربر به آن وصل است (سهم من، کارهای خودش)."""
    if not user.is_authenticated:
        return None
    profile = _profile(user)
    return profile.technician if profile else None


def access_table(saved=None):
    """{"reception": {کلید: bool}, "worker": {...}} با پیش‌فرض‌ها برای کلیدهای ذخیره‌نشده."""
    if saved is None:
        from .models import ShopSettings

        saved = ShopSettings.load().role_access or {}
    table = {}
    for i, role in enumerate(ROLES):
        mine = saved.get(role) if isinstance(saved.get(role), dict) else {}
        table[role] = {key: bool(mine.get(key, defaults[i])) for key, _l, _h, *defaults in SECTIONS}
    return table


def can(user, key):
    """این کاربر به این بخش دسترسی دارد؟ (در طول همین درخواست روی خود user نگه داشته می‌شود)"""
    if not user.is_authenticated:
        return False
    if user.is_staff:
        return True
    if not hasattr(user, "_piston_acl"):
        user._piston_acl = access_table()[role_of(user)]
    return bool(user._piston_acl.get(key, False))


def perms_for(user):
    """برای API و اپ: {کلید: bool} + owner"""
    return {"owner": is_owner(user), **{key: can(user, key) for key in SECTION_KEYS}}


def visible_jobs(user, qs):
    """کارهایی که این کاربر می‌بیند: همه، یا فقط کارهای تعمیرکار خودش."""
    if can(user, "all_jobs"):
        return qs
    tech = my_technician(user)
    return qs.filter(technician=tech) if tech else qs.none()


def job_visible(user, visit):
    if can(user, "all_jobs"):
        return True
    tech = my_technician(user)
    return tech is not None and visit.technician_id == tech.pk


def set_role(user, role, technician=None):
    """نقش کاربر را عوض می‌کند. تعمیرکار بدون تعمیرکارِ انتخاب‌شده، به تعمیرکاری با همان نام وصل
    (یا ساخته) می‌شود تا «سهم من» و «کارهای خودش» از روز اول کار کنند."""
    from django.db import transaction

    from .models import StaffProfile, Technician

    with transaction.atomic():
        _apply_role(user, role, technician, StaffProfile, Technician)
    for attr in ("_piston_profile", "_piston_acl"):
        if hasattr(user, attr):
            delattr(user, attr)
    return user


def _apply_role(user, role, technician, StaffProfile, Technician):
    if role == ROLE_OWNER:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
        StaffProfile.objects.filter(user=user).delete()
    else:
        if role not in ROLES:
            role = ROLE_RECEPTION
        user.is_staff = False
        user.save(update_fields=["is_staff"])
        if technician is None and role == ROLE_WORKER:
            name = (user.get_full_name() or user.first_name or user.username).strip()[:60]
            technician = (Technician.objects.filter(name=name, is_active=True).first()
                          or Technician.objects.create(name=name))
        StaffProfile.objects.update_or_create(user=user, defaults={"role": role, "technician": technician})


def save_access(post):
    """فرم جدول دسترسی (تیک‌ها: <نقش>__<بخش>) ← ShopSettings.role_access"""
    from .models import ShopSettings

    shop = ShopSettings.load()
    shop.role_access = {role: {key: f"{role}__{key}" in post for key in SECTION_KEYS} for role in ROLES}
    shop.save(update_fields=["role_access"])
    return shop.role_access


def owner_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not is_owner(request.user):
            messages.error(request, "این بخش فقط برای مدیر تعمیرگاه است.")
            return redirect("crm:dashboard")
        return view(request, *args, **kwargs)

    return wrapped


def section_required(*keys):
    """دسترسی به هر کدام از این بخش‌ها کافی است."""

    def deco(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if not any(can(request.user, key) for key in keys):
                messages.error(request, "این بخش برای شما باز نیست. اگر لازم دارید، به مدیر تعمیرگاه بگویید.")
                return redirect("crm:dashboard")
            return view(request, *args, **kwargs)

        return wrapped

    return deco


def job_access(view):
    """صفحه‌ها و کارهای یک کارت کار (pk): تعمیرگاهی که «همه کارها» را نمی‌بیند، فقط کارهای خودش."""

    @wraps(view)
    @login_required
    def wrapped(request, pk, *args, **kwargs):
        if not can(request.user, "all_jobs"):
            from .models import Visit

            tech = my_technician(request.user)
            owner_tech = Visit.objects.filter(pk=pk).values_list("technician_id", flat=True).first()
            if tech is None or owner_tech != tech.pk:
                messages.error(request, "این کار به شما داده نشده است.")
                return redirect("crm:jobs_board")
        return view(request, pk, *args, **kwargs)

    return wrapped


class Acl:
    """برای قالب‌ها: {% if acl.prices %} ... {% endif %}"""

    def __init__(self, user):
        self.user = user

    def __getattr__(self, key):
        if key in SECTION_KEYS:
            return can(self.user, key)
        raise AttributeError(key)

    @property
    def owner(self):
        return is_owner(self.user)

    @property
    def role(self):
        return role_of(self.user)

    @property
    def role_label(self):
        return ROLE_LABELS.get(role_of(self.user), "")

    @property
    def technician(self):
        return my_technician(self.user)


def safe_next(request, default):
    """آدرس next فقط اگر داخل همین سایت باشد."""
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return default
