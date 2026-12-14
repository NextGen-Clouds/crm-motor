"""
پنل مدیریت پیستون (pistonlabs.ir/panel/): فهرست تعمیرگاه‌ها، ساختن تعمیرگاه تازه، غیرفعال کردن،
رمز تازه برای کاربر یک تعمیرگاه، و راه‌های تماس سایت معرفی.

حساب‌های پنل در دیتابیس پلتفرم‌اند (crm/tenancy.py، PLATFORM) و هیچ ربطی به کاربرهای تعمیرگاه‌ها ندارند.
حساب تازه یا فراموشی رمز، روی سرور: sudo bash /srv/motor-crm/app/deploy/panel-user.sh
"""
import datetime
import logging
import secrets
import shutil
from functools import wraps
from io import StringIO
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.db.models import Max
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import activity, sitecfg, tenancy
from .auth import ThrottledLoginView
from .models import ActivityLog, Customer, ShopSettings, Visit
from .version import app_version

log = logging.getLogger("crm.panel")
MAIN = "_main"  # کلید تعمیرگاه اصلی در آدرس پنل؛ «_» در نام تعمیرگاه‌ها مجاز نیست


def _not_ready(request):
    return render(request, "panel/not_ready.html", status=503)


def panel_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if tenancy.current() != tenancy.PLATFORM:
            return _not_ready(request)
        if not (request.user.is_authenticated and request.user.is_superuser):
            return redirect("/panel/login/?next=" + quote(request.get_full_path()))
        return view(request, *args, **kwargs)

    return wrapper


class PanelAuthForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError("این حساب به پنل دسترسی ندارد.", code="no_panel")


class PanelLoginView(ThrottledLoginView):
    template_name = "panel/login.html"
    authentication_form = PanelAuthForm

    def dispatch(self, request, *args, **kwargs):
        if tenancy.current() != tenancy.PLATFORM:
            return _not_ready(request)
        return super().dispatch(request, *args, **kwargs)

    def get_default_redirect_url(self):
        return "/panel/"


panel_login = PanelLoginView.as_view()
panel_logout = auth_views.LogoutView.as_view(next_page="/panel/login/")


# ---------- اطلاعات تعمیرگاه‌ها ----------

def _slug_from_key(key):
    if key == MAIN:
        return None
    if tenancy.exists(key):
        return key
    raise Http404


def _address(slug):
    return tenancy.main_host() if slug is None else tenancy.host_for(slug)


def _url(request, slug, path="/"):
    host = _address(slug)
    return f"{request.scheme}://{host}{path}" if host else ""


def shop_info(request, slug, users=False):
    """آمار یک تعمیرگاه از دیتابیس خودش. خراب بودن یک تعمیرگاه، پنل را از کار نمی‌اندازد."""
    info = {
        "key": slug or MAIN, "slug": slug, "main": slug is None, "demo": slug == tenancy.DEMO,
        "address": _address(slug), "url": _url(request, slug), "disabled": tenancy.is_disabled(slug),
        "reason": tenancy.disabled_reason(slug) if tenancy.is_disabled(slug) else "",
    }
    try:
        with tenancy.using(slug):
            month_ago = timezone.localdate() - datetime.timedelta(days=30)
            info.update(
                name=ShopSettings.objects.filter(pk=1).values_list("name", flat=True).first() or (slug or ""),
                customers=Customer.objects.count(),
                jobs=Visit.objects.count(),
                jobs_month=Visit.objects.filter(date__gte=month_ago).count(),
                last_job=Visit.objects.aggregate(d=Max("date"))["d"],
                last_login=User.objects.aggregate(d=Max("last_login"))["d"],
                size_mb=round(Path(connection.settings_dict["NAME"]).stat().st_size / 1048576, 1),
            )
            if users:
                info["users"] = list(
                    User.objects.order_by("-is_superuser", "-is_staff", "username").values(
                        "id", "username", "first_name", "last_name", "is_staff", "is_superuser",
                        "is_active", "last_login",
                    )
                )
    except Exception as exc:  # noqa: BLE001
        info["error"] = str(exc)[:200]
    return info


def _shops(request):
    shops = []
    if tenancy.main_host() or not settings.TENANT_DOMAIN:
        shops.append(shop_info(request, None))
    shops += [shop_info(request, slug) for slug in tenancy.all_slugs()]
    return shops


@panel_required
def home(request):
    shops = _shops(request)
    real = [s for s in shops if not s["demo"]]
    return render(request, "panel/home.html", {
        "shops": shops,
        "totals": {
            "shops": len(real),
            "active": sum(1 for s in real if not s["disabled"]),
            "customers": sum(s.get("customers", 0) for s in real),
            "jobs_month": sum(s.get("jobs_month", 0) for s in real),
        },
        "log": ActivityLog.objects.order_by("-created_at")[:15],
        "version": app_version(),
        "wildcard": settings.WILDCARD_HOSTS,
        "nav": "shops",
    })


def _log(request, text):
    activity.record(request, activity.SETTINGS, text)


@panel_required
def shop_detail(request, key):
    slug = _slug_from_key(key)
    return render(request, "panel/shop.html", {"s": shop_info(request, slug, users=True), "nav": "shops"})


@panel_required
@require_POST
def shop_toggle(request, key):
    slug = _slug_from_key(key)
    if slug is None:
        raise Http404  # تعمیرگاه اصلی غیرفعال نمی‌شود
    if request.POST.get("action") == "disable":
        reason = (request.POST.get("reason") or "").strip()[:300]
        tenancy.set_disabled(slug, reason or "حساب این تعمیرگاه موقتاً غیرفعال است.")
        _log(request, f"تعمیرگاه «{slug}» غیرفعال شد" + (f": {reason}" if reason else ""))
    else:
        tenancy.set_disabled(slug, None)
        _log(request, f"تعمیرگاه «{slug}» دوباره فعال شد")
    return redirect("panel_shop", key=key)


@panel_required
@require_POST
def shop_password(request, key):
    slug = _slug_from_key(key)
    if slug == tenancy.DEMO:
        raise Http404  # رمز دمو برای همه یکی است و هر شب از نو ساخته می‌شود
    try:
        user_id = int(request.POST.get("user", ""))
    except ValueError:
        raise Http404
    password = secrets.token_urlsafe(9)
    with tenancy.using(slug):
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            raise Http404
        user.set_password(password)
        user.save(update_fields=["password"])
        username = user.username
        # در گزارش «چه کسی چه کرد» خود تعمیرگاه هم دیده شود
        activity.record(None, activity.SETTINGS, f"رمز کاربر «{username}» را پشتیبانی پیستون عوض کرد")
    _log(request, f"رمز کاربر «{username}» در تعمیرگاه «{slug or tenancy.main_host()}» عوض شد")
    return render(request, "panel/password.html", {
        "s": shop_info(request, slug), "username": username, "password": password,
        "login_url": _url(request, slug, "/login/"), "nav": "shops",
    })


@panel_required
def shop_new(request):
    data, error = {"slug": "", "name": ""}, ""
    if request.method == "POST":
        data = {"slug": (request.POST.get("slug") or "").strip().lower(), "name": (request.POST.get("name") or "").strip()[:100]}
        slug = data["slug"]
        if not settings.TENANT_DOMAIN:
            error = "دامنه سایت تنظیم نشده (SITE_DOMAIN در نصب)."
        elif not tenancy.valid_slug(slug):
            error = "آدرس فقط حروف کوچک انگلیسی، عدد و خط تیره؛ ۱ تا ۳۰ حرف (مثل rezamotor)."
        elif slug in (tenancy.DEMO, tenancy.main_slug()) or tenancy.exists(slug):
            error = "این آدرس قبلاً گرفته شده."
        elif not data["name"]:
            error = "نام تعمیرگاه را بنویسید."
        else:
            password = secrets.token_urlsafe(9)
            try:
                call_command("create_tenant", slug, name=data["name"], password=password, stdout=StringIO())
            except Exception:
                # نیمه‌کاره نماند؛ آدرس دوباره قابل استفاده باشد
                log.exception("ساخت تعمیرگاه %s نشد", slug)
                shutil.rmtree(tenancy.db_path(slug).parent, ignore_errors=True)
                shutil.rmtree(tenancy.media_root(slug), ignore_errors=True)
                error = "ساخت تعمیرگاه نشد. چند دقیقه بعد دوباره امتحان کنید؛ اگر باز نشد، گزارش سرور را ببینید."
                return render(request, "panel/shop_new.html", {
                    "data": data, "error": error, "domain": settings.TENANT_DOMAIN, "nav": "new",
                })
            _log(request, f"تعمیرگاه تازه ساخته شد: «{data['name']}» ({tenancy.host_for(slug)})")
            return render(request, "panel/created.html", {
                "s": shop_info(request, slug), "username": "admin", "password": password,
                "login_url": _url(request, slug, "/login/"), "wildcard": settings.WILDCARD_HOSTS,
                "main_host": tenancy.main_host(), "nav": "new",
            })
    return render(request, "panel/shop_new.html", {
        "data": data, "error": error, "domain": settings.TENANT_DOMAIN, "nav": "new",
    })


@panel_required
def site_settings(request):
    values, errors, saved = sitecfg.contact(), {}, False
    if request.method == "POST":
        values, errors = sitecfg.clean_contact(request.POST)
        if not errors:
            sitecfg.save_contact(values)
            _log(request, "راه‌های تماس سایت معرفی عوض شد")
            saved = True
    wa = values.get("whatsapp", "")
    shown = dict(values, whatsapp="0" + wa[2:] if len(wa) == 12 and wa.startswith("98") else wa)
    return render(request, "panel/site.html", {"v": shown, "errors": errors, "saved": saved, "nav": "site"})
