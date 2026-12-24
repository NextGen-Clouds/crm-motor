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
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.signing import Signer
from django.db import IntegrityError, connection
from django.db.models import Exists, Max
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from . import activity, address, monitor, sitecfg, sms, subscription, tenancy
from .auth import ThrottledLoginView, check_password_edges, clean_new_username
from .forms import JalaliDateField
from .models import (
    ActivityLog, Appointment, CashClosing, CashMove, Customer, Expense, Part, Plan, PurchaseInvoice,
    RenewalRequest, Sale, ShopAccount, ShopSettings, ShortLink, StaffProfile, Supplier, Technician, Visit,
)
from .permissions import ROLE_LABELS, ROLE_OWNER, ROLE_RECEPTION
from .sitecfg import PERSIAN_DIGITS
from .utils import to_fa_digits
from .version import app_version

log = logging.getLogger("crm.panel")
MAIN = "_main"  # کلید تعمیرگاه اصلی در آدرس پنل؛ «_» در نام تعمیرگاه‌ها مجاز نیست


# منوی پنل: پنج گروه (روی گوشی نوار پایین)؛ بخش‌های هر گروه بالای صفحه تب می‌شوند. (کلید، عنوان، آیکون، بخش‌ها)
NAV = (
    ("خانه", "home", (("shops", "/panel/", "همه تعمیرگاه‌ها"), ("new", "/panel/shops/new/", "تعمیرگاه تازه"),
                      ("empty", "/panel/empty-shops/", "خالی‌ها"))),
    ("پیگیری", "trending", (("activation", "/panel/activation/", "فعال‌شدن"), ("ratings", "/panel/ratings/", "نظرها"),
                             ("monitor", "/panel/monitor/", "وضعیت سرور"))),
    ("پول", "wallet", (("renewals", "/panel/renewals/", "تمدیدها"), ("plans", "/panel/plans/", "پلن‌ها"),
                       ("payment", "/panel/payment/", "درگاه پرداخت"))),
    ("پیامک", "message", (("sms", "/panel/sms/", "پنل پیامک"),)),
    ("سایت و اپ", "sliders", (("site", "/panel/site/", "سایت"), ("app", "/panel/app/", "اپ اندروید"),
                                ("backup", "/panel/backup/", "پشتیبان"))),
)


def _menu(current, pending):
    groups = []
    for label, icon, tabs in NAV:
        rows = [{"url": url, "label": text, "on": key == current, "badge": pending if key == "renewals" else 0}
                for key, url, text in tabs]
        groups.append({"label": label, "icon": icon, "url": rows[0]["url"], "tabs": rows,
                       "on": any(r["on"] for r in rows), "badge": sum(r["badge"] for r in rows)})
    return groups


def _render(request, template, ctx, **kwargs):
    ctx.setdefault("pending_count", RenewalRequest.objects.filter(status=RenewalRequest.PENDING).count())
    ctx["menu"] = _menu(ctx.get("nav"), ctx["pending_count"])
    ctx["tabs"] = next((g["tabs"] for g in ctx["menu"] if g["on"] and len(g["tabs"]) > 1), [])
    return render(request, template, ctx, **kwargs)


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


def _reset_signature(key, uid, username, encoded):
    # شناسه‌ها در دیتابیس‌های جدا تکرار می‌شوند. فرم کهنه بعد از تغییر رمز هم معتبر نیست.
    return Signer(salt="crm.panel.reset").signature(f"{key}:{uid}:{username}:{encoded}")


_UNSET = object()


def _unused_shop(slug):
    """فقط داخل دیتابیس همان تعمیرگاه و بعد از بررسی مشتری و کارت کار."""
    # یک پرس‌وجو برای هر دیتابیس، حتی اگر مغازه فقط از انبار یا فروش نقدی شروع کرده باشد.
    used = Exists(ActivityLog.objects.exclude(area=activity.LOGIN))
    for model in (Part, Supplier, PurchaseInvoice, Sale, Expense, CashMove, CashClosing, Technician, Appointment):
        used |= Exists(model.objects.all())
    users = User.objects.annotate(used=used).values_list("is_superuser", "used")[:2]
    if list(users) != [(True, False)]:
        return False
    media = tenancy.media_root(slug)
    return not media.exists() or not any(media.iterdir())


def shop_info(request, slug, users=False, account=_UNSET, check_empty=False):
    """آمار یک تعمیرگاه از دیتابیس خودش. خراب بودن یک تعمیرگاه، پنل را از کار نمی‌اندازد."""
    info = {
        "key": slug or MAIN, "slug": slug, "main": slug is None, "demo": slug == tenancy.DEMO,
        "address": _address(slug), "url": _url(request, slug), "disabled": tenancy.is_disabled(slug),
        "reason": tenancy.disabled_reason(slug) if tenancy.is_disabled(slug) else "",
        "account": account if account is not _UNSET else (ShopAccount.objects.filter(slug=slug).first() if slug else None),
        "sub": subscription.state(slug),
    }
    try:
        candidate = (users or check_empty) and slug and slug not in (tenancy.DEMO, tenancy.main_slug())
        acc = info["account"]
        if candidate:
            # داده‌های پرداخت و لینک کوتاه فقط در پلتفرم هستند.
            candidate = not (
                (acc and (acc.sms_credit or acc.renewals.exists() or acc.online_payments.exists()))
                or ShortLink.objects.filter(slug=slug).exists()
            )
        with tenancy.using(slug):
            month_ago = timezone.localdate() - datetime.timedelta(days=30)
            db = connection.settings_dict["NAME"]
            size = 0 if connection.creation.is_in_memory_db(db) else Path(db).stat().st_size
            info.update(
                name=ShopSettings.objects.filter(pk=1).values_list("name", flat=True).first() or (slug or ""),
                customers=Customer.objects.count(),
                jobs=Visit.objects.count(),
                jobs_month=Visit.objects.filter(date__gte=month_ago).count(),
                last_job=Visit.objects.aggregate(d=Max("date"))["d"],
                last_login=User.objects.aggregate(d=Max("last_login"))["d"],
                size_mb=round(size / 1048576, 1),
            )
            info["can_remove"] = bool(candidate and not info["customers"] and not info["jobs"] and _unused_shop(slug))
            if users:
                info["users"] = []
                roles = dict(StaffProfile.objects.values_list("user_id", "role"))
                for row in User.objects.order_by("-is_superuser", "-is_staff", "username").values(
                    "id", "username", "first_name", "last_name", "is_staff", "is_superuser",
                    "is_active", "last_login", "password",
                ):
                    row["target"] = _reset_signature(info["key"], row["id"], row["username"], row.pop("password"))
                    row["role"] = ROLE_LABELS[ROLE_OWNER if row["is_staff"] else roles.get(row["id"], ROLE_RECEPTION)]
                    info["users"].append(row)
    except Exception as exc:  # noqa: BLE001
        info["error"] = str(exc)[:200]
    # حرف آواتار: «تعمیرگاه علی موتور» ← «ع»، نه «ت» برای همه
    info["short"] = (info.get("name") or slug or "").removeprefix("تعمیرگاه").strip() or slug or ""
    return info


def _shops(request):
    shops = []
    if tenancy.main_host() or not settings.TENANT_DOMAIN:
        shops.append(shop_info(request, None))
    accounts = {a.slug: a for a in ShopAccount.objects.all()}
    shops += [shop_info(request, slug, account=accounts.get(slug)) for slug in tenancy.all_slugs()]
    return shops


RENEW_TEXT = "سلام، از پیستون پیام می‌دهم. اشتراک تعمیرگاه شما رو به پایان است؛ برای تمدید کمکی لازم دارید؟"
FOLLOWUP_TEXT = "سلام، از پیستون پیام می‌دهم. ثبت‌نام تعمیرگاه‌تان را دیدیم؛ برای اولین پذیرش موتور کمکی لازم دارید؟"
TODO_MAX = 5  # از هر دسته چند تعمیرگاه در «کارهای امروز» بیاید؛ بقیه با فیلتر فهرست


def _reach(acc, text=""):
    """لینک تماس و واتساپ صاحب تعمیرگاه (خالی اگر موبایل درست ندارد)."""
    phone = (acc.phone if acc else "") or ""
    if not (len(phone) == 11 and phone.startswith("09")):
        return {}
    return {"tel": phone, "wa": f"https://wa.me/98{phone[1:]}" + (f"?text={quote(text)}" if text else "")}


def _tag_shop(shop, week_ago):
    """برچسب‌های فهرست: رو به پایان، تازه، ساکت (۳۰ روز بی‌کار)، غیرفعال؛ و متن وضعیت اشتراک."""
    acc, sub, tags = shop["account"], shop["sub"], []
    fresh = bool(acc and acc.created_at >= week_ago)
    if not shop["demo"]:
        if sub and sub["status"] != "ok":
            tags.append("ending")
        if fresh:
            tags.append("fresh")
        elif not shop.get("error") and not shop["disabled"] and not shop.get("jobs_month"):
            tags.append("quiet")
        if shop["disabled"]:
            tags.append("off")
    shop["tags"] = tags
    shop.update(_reach(acc, RENEW_TEXT if "ending" in tags else ""))


def _ending_text(sub):
    left = sub["days_left"]
    if left > 0:
        return f"اشتراک {to_fa_digits(left)} روز دیگر تمام می‌شود"
    if left == 0:
        return "اشتراک امروز تمام می‌شود"
    return f"اشتراک {to_fa_digits(-left)} روز پیش تمام شده"


def _todo(shops, pending):
    """«کارهای امروز» پنل: چیزهایی که همین حالا یک تصمیم یا تماس می‌خواهند."""
    now, out = timezone.now(), []
    if pending:
        out.append({"icon": "card", "tone": "amber", "title": f"{to_fa_digits(pending)} درخواست منتظر تأیید",
                    "text": "تمدید یا خرید پیامک با کارت‌به‌کارت", "url": "/panel/renewals/", "go": "بررسی"})
    alerts = []
    if sitecfg.billing()["verify_phone"] and not sms.signup_code_ready():
        alerts.append(("message", "کد ثبت‌نام فرستاده نمی‌شود", "الگوی «کد تأیید» تنظیم نیست؛ کسی نمی‌تواند ثبت‌نام کند",
                       "/panel/sms/"))
    crashes = len(sitecfg.crashes())
    if crashes:
        alerts.append(("alert", f"{to_fa_digits(crashes)} نوع خرابی در اپ گزارش شده", "گوشی‌های کاربران گزارش داده‌اند",
                       "/panel/app/#crashes"))
    for gauge in monitor.alerts():
        out.append({"icon": gauge["icon"], "tone": gauge["tone"], "title": f"{gauge['label']}: {to_fa_digits(gauge['percent'])}٪",
                    "text": gauge["advice"] or to_fa_digits(gauge["text"]), "url": "/panel/monitor/", "go": "دیدن"})
    offsite = sitecfg.offsite()
    if offsite and offsite["late"]:
        late = " و ".join(t["label"] for t in offsite["targets"] if t["late"])
        alerts.append(("shield", f"پشتیبان به {late} نرسیده", "بیشتر از یک شب گذشته است", "/panel/backup/"))
    out += [{"icon": icon, "tone": "rose", "title": title, "text": text, "url": url, "go": "دیدن"}
            for icon, title, text, url in alerts]
    if offsite is None:
        out.append({"icon": "shield", "tone": "amber", "title": "پشتیبان بیرون از سرور روشن نیست",
                    "text": "اگر سرور از بین برود، پشتیبان‌ها هم می‌روند", "url": "/panel/backup/", "go": "روشن کردن"})
    real = [s for s in shops if not s["demo"] and not s["disabled"]]
    # تا دو هفته بعد از پایان هم یک تماس می‌ارزد؛ قدیمی‌ترها با فیلتر «رو به پایان»
    ending = sorted((s for s in real if "ending" in s["tags"] and s["sub"]["days_left"] >= -14),
                    key=lambda s: s["sub"]["days_left"])
    stuck = [s for s in real if "fresh" in s["tags"] and not s.get("error") and not s.get("jobs")
             and "ending" not in s["tags"]]
    stuck.sort(key=lambda s: s["account"].created_at, reverse=True)
    for s in ending[:TODO_MAX]:
        out.append({"icon": "clock", "tone": "rose" if s["sub"]["days_left"] < 0 else "amber", "title": s.get("name") or s["key"],
                    "text": _ending_text(s["sub"]), "url": f"/panel/shops/{s['key']}/", **_reach(s["account"], RENEW_TEXT)})
    for s in stuck[:TODO_MAX]:
        days = max(0, (now - s["account"].created_at).days)
        when = f"{to_fa_digits(days)} روز پیش" if days else "امروز"
        out.append({"icon": "user", "tone": "blue", "title": s.get("name") or s["key"],
                    "text": f"{when} ثبت‌نام کرد، هنوز کاری ثبت نکرده", "url": f"/panel/shops/{s['key']}/",
                    **_reach(s["account"], FOLLOWUP_TEXT)})
    return {"rows": out, "more_ending": max(0, len(ending) - TODO_MAX), "more_stuck": max(0, len(stuck) - TODO_MAX)}


def _income():
    """درآمد پیستون در ماه شمسی جاری و ماه قبل: تمدیدها و خریدهای پیامک تأییدشده (کارت‌به‌کارت و درگاه)."""
    from django.db.models import Sum

    from . import services

    start, end, jmonth = services.month_bounds()
    before = services.shift_month(jmonth, -1).togregorian()
    paid = RenewalRequest.objects.filter(status=RenewalRequest.APPROVED)
    total = lambda a, b: paid.filter(decided_at__date__gte=a, decided_at__date__lte=b).aggregate(s=Sum("amount"))["s"] or 0
    return {"now": total(start, end), "before": total(before, start - datetime.timedelta(days=1)),
            "label": services.jdatetime_month_name(jmonth)}


@panel_required
def home(request):
    shops = _shops(request)
    week_ago = timezone.now() - datetime.timedelta(days=7)
    for shop in shops:
        _tag_shop(shop, week_ago)
    # اصلی اول، دمو آخر؛ بقیه: هر کس تازه‌تر کار کرده بالاتر
    shops.sort(key=lambda s: s["last_job"].toordinal() if s.get("last_job") else 0, reverse=True)
    shops.sort(key=lambda s: 0 if s["main"] else 2 if s["demo"] else 1)
    real = [s for s in shops if not s["demo"]]
    count = lambda tag: sum(1 for s in real if tag in s["tags"])
    pending = RenewalRequest.objects.filter(status=RenewalRequest.PENDING).count()
    events = ActivityLog.objects.exclude(area=activity.LOGIN).order_by("-created_at")
    return _render(request, "panel/home.html", {
        "shops": shops, "pending_count": pending, "todo": _todo(shops, pending), "income": _income(),
        "totals": {
            "shops": len(real),
            "active": sum(1 for s in real if not s["disabled"]),
            "customers": sum(s.get("customers", 0) for s in real),
            "jobs_month": sum(s.get("jobs_month", 0) for s in real),
            "ending": count("ending"), "fresh": count("fresh"),
        },
        "filters": [("", "همه", len(shops)), ("ending", "رو به پایان", count("ending")), ("fresh", "تازه", count("fresh")),
                    ("quiet", "ساکت", count("quiet")), ("off", "غیرفعال", count("off"))],
        "log": events[:20],
        "last_login": ActivityLog.objects.filter(area=activity.LOGIN).order_by("-created_at")[1:2].first(),
        "version": app_version(),
        "wildcard": settings.WILDCARD_HOSTS,
        "nav": "shops",
    })


def _log(request, text):
    activity.record(request, activity.SETTINGS, text)


@panel_required
@never_cache
def shop_detail(request, key):
    now = tenancy.resolve(key)
    if now and now != key:  # لینک قدیمی پنل بعد از تغییر آدرس
        return redirect("panel_shop", key=now)
    slug = _slug_from_key(key)
    info = shop_info(request, slug, users=True)
    info.update(_reach(info["account"], RENEW_TEXT if info["sub"] and info["sub"]["status"] != "ok" else ""))
    return _render(request, "panel/shop.html", {
        "s": info, "nav": "shops", "domain": settings.TENANT_DOMAIN, "wildcard": settings.WILDCARD_HOSTS,
        "old_addresses": [tenancy.host_for(old) for old in address.previous_addresses(slug)] if slug else [], "trial_days": sitecfg.billing()["trial_days"],
        "login_url": _url(request, slug, "/login/"), "lock_minutes": settings.LOGIN_LOCK_SECONDS // 60,
        "max_failures": settings.LOGIN_MAX_FAILURES,
    })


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


class PanelSetPasswordForm(SetPasswordForm):
    def clean_new_password1(self):
        value = self.cleaned_data["new_password1"]
        check_password_edges(value)
        return value


@panel_required
@require_POST
@never_cache
@sensitive_post_parameters()
@sensitive_variables()
def shop_password(request, key):
    slug = _slug_from_key(key)
    if slug == tenancy.DEMO:
        raise Http404
    raw_id = request.POST.get("user", "")
    if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 18:
        raise Http404
    mode = request.POST.get("mode")
    stale = "اطلاعات کاربر تغییر کرده یا فرم قدیمی است. صفحه را دوباره بررسی کنید."
    error = ""
    with tenancy.using(slug):
        user = User.objects.filter(pk=int(raw_id), is_active=True).first()
        if user is None:
            raise Http404
        username, previous = user.username, user.password
        target = _reset_signature(key, user.pk, username, previous)
        if not constant_time_compare(target, request.POST.get("target", "")):
            error = stale
        elif mode == "manual":
            form = PanelSetPasswordForm(user, request.POST)
            if form.is_valid():
                form.save(commit=False)
            else:
                error = " ".join(message for field in form.errors.values() for message in field)
        elif mode == "random":
            password = secrets.token_urlsafe(12)
            user.set_password(password)
        else:
            error = "روش تغییر رمز را انتخاب کنید."
        if not error:
            # یک درخواست هم‌زمان یا ارسال مجدد نباید رمز جدیدتر را بازنویسی کند.
            changed = User.objects.filter(
                pk=user.pk, username=username, is_active=True, password=previous,
            ).update(password=user.password)
            if changed:
                activity.record(None, activity.SETTINGS, f"رمز کاربر «{username}» را پشتیبانی پیستون عوض کرد")
            else:
                error = stale
    if error:
        messages.error(request, f"رمز عوض نشد. {error}")
        return redirect("panel_shop", key=key)
    _log(request, f"رمز کاربر «{username}» در تعمیرگاه «{slug or tenancy.main_host()}» عوض شد")
    if mode == "manual":
        messages.success(request, f"رمز «{username}» تغییر کرد. از کاربر بخواهید با رمز جدید وارد شود.")
        return redirect("panel_shop", key=key)
    return _render(request, "panel/password.html", {
        "s": shop_info(request, slug), "username": username, "password": password,
        "login_url": _url(request, slug, "/login/"), "nav": "shops",
    })


@panel_required
@require_POST
@never_cache
def shop_username(request, key):
    """تغییر نام کاربری یک کاربر تعمیرگاه؛ رمز، نقش، کارها و دستگاه‌های واردشده‌اش دست نمی‌خورد."""
    slug = _slug_from_key(key)
    if slug == tenancy.DEMO:
        raise Http404
    raw_id = request.POST.get("user", "")
    if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 18:
        raise Http404
    error = username = ""
    with tenancy.using(slug):
        user = User.objects.filter(pk=int(raw_id)).first()
        if user is None:
            raise Http404
        previous = user.username
        target = _reset_signature(key, user.pk, previous, user.password)
        if not constant_time_compare(target, request.POST.get("target", "")):
            error = "اطلاعات کاربر تغییر کرده یا فرم قدیمی است. صفحه را دوباره بررسی کنید."
        else:
            try:
                username = clean_new_username(request.POST.get("username"), keep=user.pk)
                if username == previous:
                    error = "این همان نام کاربری فعلی است."
                elif not User.objects.filter(pk=user.pk, username=previous).update(username=username):
                    error = "نام کاربری هم‌زمان عوض شد. صفحه را دوباره بررسی کنید."
            except ValidationError as exc:
                error = " ".join(exc.messages)
            except IntegrityError:
                error = "این نام کاربری قبلاً ثبت شده."
        if not error:
            activity.record(None, activity.SETTINGS, f"نام کاربری «{previous}» را پشتیبانی پیستون به «{username}» تغییر داد")
    if error:
        messages.error(request, f"نام کاربری عوض نشد. {error}")
    else:
        _log(request, f"نام کاربری «{previous}» در تعمیرگاه «{slug or tenancy.main_host()}» شد «{username}»")
        messages.success(request, f"نام کاربری «{previous}» شد «{username}». رمز همان رمز قبلی است.")
    return redirect(f"/panel/shops/{key}/#login-help")


@panel_required
@require_POST
def shop_address(request, key):
    """تغییر آدرس تعمیرگاه؛ کار اصلی در crm/address.py."""
    slug = _slug_from_key(key)
    new = (request.POST.get("slug") or "").strip().lower().translate(PERSIAN_DIGITS)
    new = new.split("://", 1)[-1].split("/", 1)[0].removesuffix("." + settings.TENANT_DOMAIN)
    try:
        address.change(slug, new)
    except address.AddressError as exc:
        messages.error(request, f"آدرس عوض نشد. {exc}")
        return redirect("panel_shop", key=key)
    _log(request, f"آدرس تعمیرگاه از «{tenancy.host_for(slug)}» به «{tenancy.host_for(new)}» عوض شد")
    messages.success(request, f"آدرس شد {tenancy.host_for(new)}. لینک قبلی هم به همین‌جا می‌آید. "
                              "کاربرها در آدرس تازه یک بار با همان نام کاربری و رمز وارد شوند.")
    return redirect("panel_shop", key=new)


@panel_required
@never_cache
def shop_new(request):
    data, error = {"slug": "", "name": ""}, ""
    if request.method == "POST":
        data = {"slug": (request.POST.get("slug") or "").strip().lower(), "name": (request.POST.get("name") or "").strip()[:100]}
        slug = data["slug"]
        if not settings.TENANT_DOMAIN:
            error = "دامنه سایت تنظیم نشده (SITE_DOMAIN در نصب)."
        elif not tenancy.valid_slug(slug):
            error = "آدرس فقط حروف کوچک انگلیسی، عدد و خط تیره؛ ۱ تا ۳۰ حرف (مثل rezamotor)."
        elif slug in (tenancy.DEMO, tenancy.main_slug()) or tenancy.resolve(slug) or ShopAccount.objects.filter(slug=slug).exists():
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
                error = "ساخت تعمیرگاه نشد. چند دقیقه بعد دوباره امتحان کنید؛ اگر باز نشد، گزارش سرور را ببینید."
                return _render(request, "panel/shop_new.html", {
                    "data": data, "error": error, "domain": settings.TENANT_DOMAIN, "nav": "new",
                })
            until = timezone.localdate() + datetime.timedelta(days=sitecfg.billing()["trial_days"])
            ShopAccount.objects.create(slug=slug, shop_name=data["name"], paid_until=until, source=ShopAccount.SOURCE_PANEL)
            subscription.write_state(slug, until)
            _log(request, f"تعمیرگاه تازه ساخته شد: «{data['name']}» ({tenancy.host_for(slug)})")
            return _render(request, "panel/created.html", {
                "s": shop_info(request, slug), "username": "admin", "password": password,
                "login_url": _url(request, slug, "/login/"), "wildcard": settings.WILDCARD_HOSTS,
                "main_host": tenancy.main_host(), "nav": "new",
            })
    return _render(request, "panel/shop_new.html", {
        "data": data, "error": error, "domain": settings.TENANT_DOMAIN, "nav": "new",
    })


@panel_required
def site_settings(request):
    values, errors, saved = sitecfg.contact(), {}, ""
    bill, bill_errors = sitecfg.billing(), {}
    seo_values, seo_errors = sitecfg.seo(), {}
    rw, rw_errors = sitecfg.rewards(), {}
    if request.method == "POST" and request.POST.get("section") == "rewards":
        rw, rw_errors = sitecfg.clean_rewards(request.POST)
        if not rw_errors:
            sitecfg.save_rewards(rw)
            _log(request, f"هدیه‌ها: شروع {rw['start_jobs']} کار → {rw['start_days']} روز، "
                          f"معرف {rw['referrer_days']} روز، دوست {rw['friend_days']} روز")
            saved = "rewards"
    elif request.method == "POST" and request.POST.get("section") == "seo":
        seo_values, seo_errors = sitecfg.clean_seo(request.POST)
        if not seo_errors:
            sitecfg.save_seo(seo_values)
            _log(request, "کدهای تأیید گوگل و بینگ عوض شد")
            saved = "seo"
    elif request.method == "POST" and request.POST.get("section") == "billing":
        bill, bill_errors = sitecfg.clean_billing(request.POST)
        if not bill_errors:
            sitecfg.save_billing(bill)
            _log(request, "تنظیمات ثبت‌نام و تمدید عوض شد")
            saved = "billing"
    elif request.method == "POST":
        values, errors = sitecfg.clean_contact(request.POST)
        if not errors:
            sitecfg.save_contact(values)
            _log(request, "راه‌های تماس سایت معرفی عوض شد")
            saved = "contact"
    wa = values.get("whatsapp", "")
    shown = dict(values, whatsapp="0" + wa[2:] if len(wa) == 12 and wa.startswith("98") else wa)
    return _render(request, "panel/site.html", {
        "v": shown, "errors": errors, "saved": saved, "nav": "site", "b": bill, "b_errors": bill_errors,
        "seo": seo_values, "s_errors": seo_errors,
        "rw": rw, "rw_errors": rw_errors,
        "wildcard": settings.WILDCARD_HOSTS, "otp_ready": sms.signup_code_ready(),
    })


def _delete_empty_shop(request, slug):
    """(حذف شد؟, پیام). فقط تعمیرگاه بدون مشتری و کار و بدون پرداخت. پوشه به data/deleted/ می‌رود، پاک نمی‌شود."""
    if not slug or slug in (tenancy.DEMO, tenancy.main_slug()) or not tenancy.exists(slug):
        return False, f"«{slug}» پیدا نشد."
    with tenancy.platform_lock(("shop", slug)) as acquired:
        if not acquired:
            return False, f"«{slug}» در حال تغییر است. بعداً بررسی کنید."
        return _archive_if_unused(request, slug)


def _archive_if_unused(request, slug):
    # به فهرستی که قبل‌تر در مرورگر دیده شده اتکا نکن.
    if not tenancy.exists(slug):
        return False, f"«{slug}» پیدا نشد."
    info = shop_info(request, slug, check_empty=True)
    if info.get("error") or not info.get("can_remove"):
        return False, f"خالی بودن «{slug}» تأیید نشد. حذف انجام نشد."
    acc = info["account"]
    stamp = timezone.now().strftime("%Y%m%d-%H%M%S-%f")
    trash = Path(settings.TENANTS_DIR).parent / "deleted" / f"{slug}-{stamp}"
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tenancy.db_path(slug).parent), str(trash / "tenant"))
    media = tenancy.media_root(slug)
    if media.exists():
        shutil.move(str(media), str(trash / "media"))
    if acc:
        acc.delete()
    address.forget(slug)
    _log(request, f"تعمیرگاه خالی «{slug}» حذف شد (پوشه در {trash})")
    return True, f"«{slug}» حذف شد."


@panel_required
@require_POST
def shop_delete(request, key):
    ok, text = _delete_empty_shop(request, _slug_from_key(key))
    if not ok:
        messages.error(request, text)
        return redirect("panel_shop", key=key)
    messages.success(request, text + " آدرسش دوباره آزاد است.")
    return redirect("panel_home")


@panel_required
def empty_shops(request):
    """تعمیرگاه‌های خالی (بدون مشتری و کار)، برای پاک کردن ثبت‌نام‌های تکراری با هم."""
    if request.method == "POST":
        done = failed = 0
        for slug in request.POST.getlist("slug"):
            ok, text = _delete_empty_shop(request, slug)
            if ok:
                done += 1
            else:
                failed += 1
                messages.error(request, text)
        if done:
            messages.success(request, f"{done} تعمیرگاه خالی حذف شد.")
        return redirect("panel_empty_shops")
    accounts = {a.slug: a for a in ShopAccount.objects.all()}
    rows = []
    for slug in tenancy.all_slugs():
        if slug in (tenancy.DEMO, tenancy.main_slug()):
            continue
        info = shop_info(request, slug, account=accounts.get(slug), check_empty=True)
        if info.get("error") or not info.get("can_remove"):
            continue
        acc = info["account"]
        rows.append({"slug": slug, "name": info.get("name", slug), "acc": acc,
                     "who": (acc.phone if acc and acc.phone else "") or (acc.owner_name if acc else "") or slug,
                     "created": acc.created_at if acc else None, "last_login": info.get("last_login")})
    # نام مشابه دلیل تکراری بودن نیست. هیچ موردی پیشاپیش برای حذف انتخاب نمی‌شود.
    rows.sort(key=lambda r: (r["who"], r["created"] or timezone.now()), reverse=True)
    seen = set()
    for r in rows:
        phone = r["acc"].phone if r["acc"] else ""
        r["duplicate"] = bool(phone and phone in seen)
        if phone:
            seen.add(phone)
    rows.sort(key=lambda r: (r["who"], r["created"] or timezone.now()))
    return _render(request, "panel/empty_shops.html", {"rows": rows, "nav": "empty",
                                                         "dupes": sum(r["duplicate"] for r in rows)})


# ---------- اشتراک، پلن‌ها و تمدید ----------

@panel_required
@require_POST
def shop_subscription(request, key):
    slug = _slug_from_key(key)
    if slug is None or slug == tenancy.DEMO:
        raise Http404  # تعمیرگاه اصلی و دمو اشتراک ندارند
    acc = ShopAccount.objects.filter(slug=slug).first()
    previous = acc.paid_until if acc else None
    action = request.POST.get("action")
    if acc is None:
        if action != "start":
            raise Http404
        with tenancy.using(slug):
            name = ShopSettings.objects.filter(pk=1).values_list("name", flat=True).first() or slug
        acc = ShopAccount(slug=slug, shop_name=name, source=ShopAccount.SOURCE_PANEL,
                          paid_until=timezone.localdate() + datetime.timedelta(days=sitecfg.billing()["trial_days"]))
    elif action == "extend":
        try:
            months = int(request.POST.get("months", ""))
        except ValueError:
            months = 0
        if months not in (1, 2, 3, 6, 12):
            raise Http404
        acc.paid_until = subscription.extended(acc.paid_until, months)
    elif action == "date":
        try:
            acc.paid_until = JalaliDateField(allow_future=True).clean(request.POST.get("until", ""))
        except ValidationError:
            messages.error(request, "تاریخ را به شکل ۱۴۰۵/۰۹/۲۰ بنویسید.")
            return redirect("panel_shop", key=key)
    elif action == "unlimited":
        acc.paid_until = None
    else:
        raise Http404
    if acc.pk is None:
        acc.save(force_insert=True)
    else:
        # فقط تاریخ را بنویس تا برداشت هم‌زمان پیامک یا تمدید دیگری بازنویسی نشود.
        changed = ShopAccount.objects.filter(pk=acc.pk, slug=slug, paid_until=previous).update(paid_until=acc.paid_until)
        if not changed:
            messages.error(request, "اشتراک هم‌زمان تغییر کرد. تاریخ تازه را بررسی کنید.")
            return redirect("panel_shop", key=key)
    subscription.write_state(slug, acc.paid_until)
    until = acc.paid_until.isoformat() if acc.paid_until else "بدون محدودیت"
    _log(request, f"اشتراک «{slug}»: تا {until}")
    return redirect("panel_shop", key=key)


@panel_required
def renewals(request):
    pending = list(RenewalRequest.objects.filter(status=RenewalRequest.PENDING).select_related("account"))
    done = list(RenewalRequest.objects.exclude(status=RenewalRequest.PENDING).select_related("account")[:30])
    return _render(request, "panel/renewals.html", {"pending": pending, "done": done, "nav": "renewals"})


@panel_required
@require_POST
def renewal_decide(request, pk):
    from django.db import transaction

    action = request.POST.get("action")
    if action not in ("approve", "reject"):
        raise Http404
    with transaction.atomic():
        # فقط یک بار: دو کلیک هم‌زمان نباید دو بار تمدید کند یا دو بار پیامک اضافه کند
        taken = RenewalRequest.objects.filter(pk=pk, status=RenewalRequest.PENDING).update(
            status=RenewalRequest.APPROVED if action == "approve" else RenewalRequest.REJECTED)
        if not taken:
            if RenewalRequest.objects.filter(pk=pk).exists():
                return redirect("panel_renewals")  # قبلاً تصمیم گرفته شده
            raise Http404
        req = RenewalRequest.objects.select_related("account").get(pk=pk)
        req.decided_by, req.decided_at = request.user.get_username(), timezone.now()
        if action == "approve":
            req.account = subscription.apply_renewal(req)
            req.status = RenewalRequest.APPROVED
        elif action == "reject":
            req.status = RenewalRequest.REJECTED
            req.note = (request.POST.get("note") or "").strip()[:200]
        else:
            raise Http404
        req.save()
    if req.status == RenewalRequest.APPROVED and req.kind == Plan.KIND_SMS:
        _log(request, f"بسته پیامک «{req.account.slug}» تأیید شد: {req.sms_count} پیامک، مانده {req.account.sms_credit}")
    elif req.status == RenewalRequest.APPROVED:
        if tenancy.exists(req.account.slug):
            subscription.write_state(req.account.slug, req.account.paid_until)
        _log(request, f"تمدید «{req.account.slug}» تأیید شد: {req.plan_name}، تا {req.account.paid_until.isoformat()}")
    else:
        _log(request, f"تمدید «{req.account.slug}» رد شد" + (f": {req.note}" if req.note else ""))
    return redirect("panel_renewals")


@panel_required
def plans(request):
    from .forms import FlexibleIntegerField

    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "toggle":
            plan = Plan.objects.filter(pk=request.POST.get("id")).first()
            if plan:
                plan.is_active = not plan.is_active
                plan.save(update_fields=["is_active"])
                _log(request, f"پلن «{plan.name}» {'فعال' if plan.is_active else 'غیرفعال'} شد")
            return redirect("panel_plans")
        name = (request.POST.get("name") or "").strip()[:60]
        note = (request.POST.get("note") or "").strip()[:120]
        plan = Plan.objects.filter(pk=request.POST.get("id")).first() if action == "edit" else Plan()
        if plan is None:
            raise Http404
        if action != "edit":
            plan.kind = Plan.KIND_SMS if request.POST.get("kind") == Plan.KIND_SMS else Plan.KIND_PLAN
        try:
            amount = FlexibleIntegerField().clean(request.POST.get("amount") or request.POST.get("months") or "")
            price = FlexibleIntegerField(money=True).clean(request.POST.get("price") or "")
        except ValidationError:
            amount = price = None
        if plan.kind == Plan.KIND_SMS:
            valid = bool(name and amount and 1 <= amount <= 1_000_000 and price)
            error = "" if valid else "نام، تعداد پیامک (۱ تا ۱٬۰۰۰٬۰۰۰) و قیمت را درست بنویسید."
        else:
            valid = bool(name and amount and 1 <= amount <= 36 and price)
            error = "" if valid else "نام، مدت (۱ تا ۳۶ ماه) و قیمت را درست بنویسید."
        if valid:
            plan.name, plan.price, plan.note = name, price, note
            if plan.kind == Plan.KIND_SMS:
                plan.sms_count, plan.months = amount, 0
            else:
                plan.months, plan.sms_count = amount, 0
            if action != "edit":
                plan.order = (Plan.objects.aggregate(m=Max("order"))["m"] or 0) + 1
            plan.save()
            what = f"{amount} پیامک" if plan.kind == Plan.KIND_SMS else f"{amount} ماه"
            _log(request, f"{plan.get_kind_display()} «{plan.name}» ذخیره شد: {what}، {price:,} تومان")
            return redirect("panel_plans")
    all_plans = list(Plan.objects.all())
    return _render(request, "panel/plans.html", {
        "plans": [p for p in all_plans if p.kind == Plan.KIND_PLAN],
        "packs": [p for p in all_plans if p.kind == Plan.KIND_SMS],
        "error": error, "nav": "plans", "kind": request.POST.get("kind") or request.GET.get("kind") or "plan",
    })


# ---------- پنل پیامک (فراپیامک) ----------

def _signed_int(value):
    text = (value or "").translate(PERSIAN_DIGITS).replace(",", "").replace("٬", "").strip()
    negative = text.startswith(("-", "−"))
    digits = "".join(ch for ch in text if ch.isdigit())
    if not digits or len(digits) > 7:
        return None
    return -int(digits) if negative else int(digits)


@panel_required
@require_POST
def shop_sms(request, key):
    """افزودن (یا با عدد منفی، کم کردن) اعتبار پیامک یک تعمیرگاه."""
    from django.db.models import F
    from django.db.models.functions import Greatest

    slug = _slug_from_key(key)
    acc = ShopAccount.objects.filter(slug=slug).first() if slug else None
    if acc is None:
        raise Http404
    count = _signed_int(request.POST.get("count"))
    if not count:
        messages.error(request, "تعداد پیامک را بنویسید (مثلاً ۵۰۰، یا ۵۰- برای کم کردن).")
        return redirect("panel_shop", key=key)
    ShopAccount.objects.filter(pk=acc.pk).update(sms_credit=Greatest(F("sms_credit") + count, 0))
    acc.refresh_from_db(fields=["sms_credit"])
    _log(request, f"اعتبار پیامک «{slug}»: {'+' if count > 0 else ''}{count}، مانده {acc.sms_credit}")
    return redirect("panel_shop", key=key)


@panel_required
@never_cache
def ratings_list(request):
    """امتیازهای صاحبان تعمیرگاه به پیستون؛ نظرهایی که خودشان اجازه داده‌اند را می‌شود روی سایت گذاشت."""
    from django.db.models import Avg, Count

    from . import ratings
    from .models import ShopRating

    if request.method == "POST":
        rating = ShopRating.objects.filter(pk=request.POST.get("id")).select_related("account").first()
        if rating is None:
            raise Http404
        show = request.POST.get("action") == "feature"
        if show and not (rating.public_ok and rating.comment):
            messages.error(request, "این نظر اجازه نمایش ندارد یا متن ندارد.")
        else:
            ShopRating.objects.filter(pk=rating.pk).update(featured=show)
            _log(request, f"نظر «{rating.account.slug}» {'روی سایت رفت' if show else 'از سایت برداشته شد'}")
        return redirect("/panel/ratings/")
    rows = sorted(ShopRating.objects.select_related("account"), key=lambda r: not r.comment)  # نظرهای متنی اول
    agg = ShopRating.objects.aggregate(n=Count("id"), avg=Avg("score"))
    spread = {n: 0 for n in range(5, 0, -1)}
    for r in rows:
        spread[r.score] += 1
    return _render(request, "panel/ratings.html", {
        "rows": rows, "count": agg["n"] or 0, "avg": round(agg["avg"], 1) if agg["avg"] else None,
        "spread": [(n, c, round(100 * c / len(rows)) if rows else 0) for n, c in spread.items()],
        "min_votes": ratings.PUBLIC_MIN_VOTES, "nav": "ratings",
    })


ACTIVATION_STAGES = (
    ("signup", "ثبت‌نام کرد"),
    ("entered", "وارد برنامه شد"),
    ("customer", "اولین مشتری را ثبت کرد"),
    ("job", "اولین کارت کار را ثبت کرد"),
    ("five", "۵ کار یا بیشتر"),
    ("active", "در ۷ روز اخیر کار ثبت کرد"),
)
ACTIVATION_FILTERS = {"stuck": "بدون کار", "quiet": "کار داشته، ساکت شده", "all": "همه"}


def _activation_row(acc, week_ago):
    """قدم‌هایی که یک تعمیرگاه رفته، فقط از دیتابیس خودش؛ خرابی یکی، صفحه را از کار نمی‌اندازد."""
    from django.db.models import Count

    row = {"acc": acc, "entered": False, "logins": 0, "customers": 0, "jobs": 0, "last_job": None,
           "active": False, "error": ""}
    try:
        with tenancy.using(acc.slug):
            row["entered"] = User.objects.filter(last_login__isnull=False).exists()
            row["logins"] = ActivityLog.objects.filter(area=activity.LOGIN).count()
            row["customers"] = Customer.objects.count()
            jobs = Visit.objects.aggregate(n=Count("id"), last=Max("date"))
            row["jobs"], row["last_job"] = jobs["n"], jobs["last"]
            row["active"] = bool(row["last_job"] and row["last_job"] >= week_ago)
    except Exception as exc:  # noqa: BLE001
        row["error"] = str(exc)[:120]
    jobs = row["jobs"]
    row["reached"] = {
        "signup": True, "entered": row["entered"] or jobs > 0, "customer": row["customers"] > 0 or jobs > 0,
        "job": jobs > 0, "five": jobs >= 5, "active": row["active"],
    }
    if row["error"]:
        row["stage"], row["tone"] = "خطا در خواندن", "rose"
    elif not row["reached"]["entered"]:
        row["stage"], row["tone"] = "لینک را باز نکرده", "rose"
    elif not row["reached"]["customer"]:
        row["stage"], row["tone"] = "وارد شد، چیزی ثبت نکرد", "amber"
    elif not jobs:
        row["stage"], row["tone"] = "مشتری ثبت کرد، کار نه", "amber"
    elif not row["active"]:
        row["stage"], row["tone"] = "ساکت شده", "slate"
    elif jobs < 5:
        row["stage"], row["tone"] = "شروع کرده", "blue"
    else:
        row["stage"], row["tone"] = "فعال", "green"
    row.update(_reach(acc, FOLLOWUP_TEXT))
    return row


@panel_required
@never_cache
def activation(request):
    """چند نفر از ثبت‌نامی‌ها واقعاً کار کرده‌اند و چه کسانی وسط راه مانده‌اند (برای تماس)."""
    from collections import Counter

    from . import followups

    if request.method == "POST":
        return _followup_action(request)
    week_ago = timezone.localdate() - datetime.timedelta(days=7)
    accounts = [a for a in ShopAccount.objects.order_by("-created_at")
                if a.slug != tenancy.DEMO and tenancy.exists(a.slug)]
    rows = [_activation_row(a, week_ago) for a in accounts]
    phones = Counter(r["acc"].phone for r in rows if r["acc"].phone)
    now = timezone.now()
    for r in rows:
        r["dup"] = phones.get(r["acc"].phone, 0) > 1
        r["days"] = max(0, (now - r["acc"].created_at).days)
    total = len(rows)
    funnel = []
    for code, label in ACTIVATION_STAGES:
        n = sum(1 for r in rows if r["reached"][code])
        funnel.append({"code": code, "label": label, "count": n, "pct": round(100 * n / total) if total else 0})
    picks = {
        "stuck": lambda r: not r["jobs"],
        "quiet": lambda r: r["jobs"] and not r["active"],
        "all": lambda r: True,
    }
    current = request.GET.get("f") if request.GET.get("f") in ACTIVATION_FILTERS else "stuck"
    return _render(request, "panel/activation.html", {
        "funnel": funnel, "total": total, "rows": [r for r in rows if picks[current](r)],
        "filters": [{"code": c, "label": lbl, "on": c == current, "count": sum(1 for r in rows if picks[c](r))}
                    for c, lbl in ACTIVATION_FILTERS.items()],
        "dups": sum(1 for p, n in phones.items() if n > 1),
        "nav": "activation",
        "fu": {
            "enabled": sitecfg.followup()["enabled"], "ready1": followups.ready(1), "ready2": followups.ready(2),
            "phone": followups.support_phone(), "labels": [sms.PATTERNS[k][0] for k in followups.KINDS.values()],
            "waiting": sum(1 for r in rows if _can_queue(r) and not r["acc"].followups),
            "queued": sum(1 for r in rows if r["acc"].followup_queued),
            "window": followups.AUTO_WINDOW.days, "hours": followups.SEND_HOURS,
        },
    })


def _can_queue(row):
    from . import followups

    acc = row["acc"]
    return (not row["jobs"] and not row["error"] and acc.followups < 2 and not acc.followup_queued
            and followups.valid_phone(acc.phone))


def _followup_action(request):
    """روشن/خاموش کردن پیامک پیگیری خودکار، یا گذاشتن یک یا همه تعمیرگاه‌های بی‌کار در صف ارسال."""
    action = request.POST.get("action")
    back = "/panel/activation/" + (f"?f={request.POST['f']}" if request.POST.get("f") in ACTIVATION_FILTERS else "")
    if action == "auto":
        on = request.POST.get("enabled") == "1"
        sitecfg.save_followup(on)
        _log(request, f"پیامک پیگیری خودکار ثبت‌نامی‌ها {'روشن' if on else 'خاموش'} شد")
        messages.success(request, "پیامک پیگیری خودکار " + ("روشن شد." if on else "خاموش شد."))
        return redirect(back)
    week_ago = timezone.localdate() - datetime.timedelta(days=7)
    if action == "queue":
        acc = ShopAccount.objects.filter(slug=request.POST.get("slug")).first()
        if acc is None or acc.slug == tenancy.DEMO or not tenancy.exists(acc.slug):
            raise Http404
        targets = [acc]
    elif action == "queue_all":
        targets = [a for a in ShopAccount.objects.filter(followups=0, followup_queued=False).exclude(slug=tenancy.DEMO)
                   if tenancy.exists(a.slug)]
    else:
        raise Http404
    picked = [r["acc"].pk for r in (_activation_row(a, week_ago) for a in targets) if _can_queue(r)]
    n = ShopAccount.objects.filter(pk__in=picked).update(followup_queued=True)
    if n:
        _log(request, f"پیامک پیگیری برای {n} تعمیرگاه در صف رفت")
        messages.success(request, f"پیامک پیگیری برای {n} تعمیرگاه در صف رفت؛ بین ساعت ۹ تا ۲۰، حداکثر ۱۵ دقیقه بعد فرستاده می‌شود.")
    else:
        messages.info(request, "تعمیرگاهی برای پیامک پیگیری نبود (کار ثبت کرده، شماره ندارد یا هر دو پیامک را گرفته).")
    return redirect(back)


@panel_required
@never_cache
def gateway_settings(request):
    """درگاه پرداخت آنلاین (زرین‌پال/زیبال) + پرداخت آزمایشی + فهرست پرداخت‌ها."""
    from . import payments
    from .models import OnlinePayment as Payment

    cfg, errors = sitecfg.gateway(), {}
    if request.method == "POST" and request.POST.get("action") == "test":
        try:
            url = payments.start(payments.callback_base(request), username=request.user.get_username())
        except payments.PaymentError as exc:
            messages.error(request, str(exc))
            return redirect("/panel/payment/")
        _log(request, f"پرداخت آزمایشی {payments.TEST_AMOUNT} تومانی با درگاه {payments.PROVIDERS[cfg['provider']]}")
        return redirect(url)
    if request.method == "POST":
        cfg, errors = sitecfg.clean_gateway(request.POST, current=cfg)
        if not errors:
            sitecfg.save_gateway(cfg)
            _log(request, f"تنظیم درگاه پرداخت عوض شد: {payments.PROVIDERS[cfg['provider']]}"
                          + ("، آزمایشی" if cfg["sandbox"] else "") + ("، روشن" if cfg["enabled"] else "، خاموش"))
            return redirect("/panel/payment/?saved=1")
    shown = cfg["merchant"]
    return _render(request, "panel/payment.html", {
        "c": cfg, "providers": payments.PROVIDERS, "errors": errors, "saved": request.GET.get("saved"), "nav": "payment",
        "merchant_hint": f"{shown[:4]}…{shown[-4:]}" if len(shown) > 10 else ("ذخیره شده" if shown else ""),
        "live": payments.ready(cfg), "can_test": payments.can_test(cfg), "test_amount": payments.TEST_AMOUNT,
        "site": payments.callback_base(request),
        "payments": list(Payment.objects.select_related("account")[:60]),
    })


@panel_required
def sms_settings(request):
    kinds = list(sms.PATTERNS)
    cfg, errors, test = sitecfg.sms(), {}, None
    price, price_errors = sitecfg.sms_price(), {}
    if request.method == "POST" and request.POST.get("action") == "price":
        values, price_errors = sitecfg.clean_sms_price(request.POST)
        if not price_errors:
            sitecfg.save_sms_price(values)
            price = sitecfg.sms_price()
            _log(request, f"قیمت پیامک تعمیرگاه‌ها: نرخ پایه {values['base']} + {values['markup']}٪ = {price['unit']} تومان")
            return redirect("/panel/sms/?saved=price#price")
    elif request.method == "POST" and request.POST.get("action") == "test":
        phone = "".join(ch for ch in (request.POST.get("phone") or "").translate(PERSIAN_DIGITS) if ch.isdigit())
        kind = request.POST.get("kind") if request.POST.get("kind") in sms.PATTERNS else None
        if not (len(phone) == 11 and phone.startswith("09")):
            test = {"ok": False, "error": "شماره موبایل را مثل ۰۹۱۲۱۲۳۴۵۶۷ بنویسید.", "phone": phone}
        else:
            ok, error = sms.send_test(phone, kind)
            test = {"ok": ok, "error": error, "phone": phone, "kind": kind}
            _log(request, f"پیامک آزمایشی به {phone[:4]}…{phone[-3:]}: {'رفت' if ok else 'نرفت'}")
    elif request.method == "POST":
        cfg, errors = sitecfg.clean_sms(request.POST, kinds, current=cfg)
        if not errors:
            sitecfg.save_sms(cfg)
            _log(request, "تنظیمات پنل پیامک عوض شد" + (" (روشن)" if cfg["enabled"] else " (خاموش)"))
            return redirect("/panel/sms/?saved=1")
    balance = balance_error = None
    if request.GET.get("credit"):
        balance, balance_error = sms.fara_credit(cfg)
    rows = [{"kind": k, "label": label, "text": sms.pattern_text(k), "code": cfg["bodies"].get(k, ""),
             "vars": sms.var_count(k)} for k, (label, _text) in sms.PATTERNS.items()]
    accounts = list(ShopAccount.objects.order_by("-sms_credit", "slug"))
    return _render(request, "panel/sms.html", {
        "c": {k: v for k, v in cfg.items() if k != "password"}, "has_password": bool(cfg.get("password")),
        "errors": errors, "rows": rows, "test": test, "saved": request.GET.get("saved"),
        "balance": balance, "balance_error": balance_error, "nav": "sms",
        "accounts": accounts, "credit_total": sum(a.sms_credit for a in accounts),
        "with_credit": sum(1 for a in accounts if a.sms_credit), "missing_codes": sum(1 for r in rows if not r["code"]),
        "ready": sms._panel(cfg) is not None,
        "price": price, "price_errors": price_errors,
    })


APK_MAX = 24 * 1024 * 1024  # nginx تا ۲۵ مگابایت اجازه می‌دهد


def _apk_problem(upload):
    """(خطا، نسخه): فایل باید APK واقعی خود پیستون باشد؛ شماره نسخه از داخل فایل خوانده می‌شود."""
    import zipfile

    from . import apk

    if upload.size > APK_MAX:
        return "فایل بزرگ‌تر از ۲۴ مگابایت است؛ نسخه release بسازید.", None
    if not upload.name.lower().endswith(".apk"):
        return "فایل باید ‎.apk‎ باشد.", None
    try:
        upload.seek(0)
        with zipfile.ZipFile(upload) as z:
            names = set(z.namelist())
    except (zipfile.BadZipFile, OSError):
        return "این فایل APK نیست.", None
    finally:
        upload.seek(0)
    if not {"AndroidManifest.xml", "classes.dex"} <= names:
        return "این فایل APK اندروید نیست.", None
    found = apk.info(upload)
    if not found or not found["version_code"] or not found["version_name"]:
        return "نسخه از داخل فایل خوانده نشد؛ همان فایلی را بگذارید که برایتان ساخته شده.", None
    if found["package"] != apk.PACKAGE:
        return "این فایل اپ پیستون نیست.", None
    return "", found


MONITOR_STALE = datetime.timedelta(hours=26)


@panel_required
@never_cache
def monitor_page(request):
    """پنل ← وضعیت سرور: دیسک، حافظه، سرعت، خطا و مصرف هر تعمیرگاه (crm/monitor.py)."""
    if request.method == "POST":
        monitor.sample()
        return redirect("panel_monitor")
    data = monitor.report()
    if data["sampled"] is None or timezone.now() - data["sampled"] > MONITOR_STALE:
        monitor.sample()  # بار اول، یا شبی که cron اجرا نشده
        data = monitor.report()
    names = dict(ShopAccount.objects.values_list("slug", "shop_name"))
    names.update({monitor.MAIN: "تعمیرگاه اصلی", monitor.SITE: "سایت و پنل", tenancy.DEMO: "نسخه نمایشی"})
    for row in (*data["shops"], *data["errors"]):
        key = row.get("key") or row["shop"]
        row["name"] = names.get(key) or key
    worst = next((t for t in ("rose", "amber") if any(g["tone"] == t for g in data["gauges"])), "green")
    return _render(request, "panel/monitor.html", {"nav": "monitor", "m": data, "worst": worst})


@panel_required
@never_cache
def backup_status(request):
    """پنل ← پشتیبان: آخرین باری که پشتیبان به سرور شخصی و تلگرام رسید. راه‌اندازی فقط روی خود سرور است، نه از پنل."""
    return _render(request, "panel/backup.html", {"nav": "backup", "o": sitecfg.offsite()})


@panel_required
@never_cache
def app_release(request):
    """پنل ← اپ: انتشار نسخه تازه اپ اندروید؛ گوشی‌ها با هر ورود و هر بار باز شدن اپ خبر می‌گیرند."""
    current = sitecfg.app_release()
    errors, saved = {}, ""
    if request.method == "POST" and request.POST.get("action") == "clear_crashes":
        sitecfg.clear_crashes()
        _log(request, "گزارش‌های خرابی اپ پاک شد")
        return redirect("/panel/app/#crashes")
    if request.method == "POST" and request.POST.get("action") == "remove":
        sitecfg.unpublish_app()
        _log(request, "فایل اپ اندروید از سایت برداشته شد")
        return redirect("/panel/app/?saved=removed")
    if request.method == "POST":
        upload = request.FILES.get("apk")
        notes = " ".join(request.POST.get("notes", "").split())[:300]
        if upload is None and not current["file"]:
            errors["apk"] = "فایل APK را انتخاب کنید."
        if upload is not None:
            problem, found = _apk_problem(upload)
            if problem:
                errors["apk"] = problem
            elif current["url"] and found["version_code"] <= current["version_code"]:
                errors["apk"] = (f"این فایل نسخه {found['version_name']} است و از نسخه منتشرشده "
                                 f"({current['version_name']}) تازه‌تر نیست.")
        if not errors:
            if upload is not None:
                sitecfg.publish_app(upload, found["version_code"], found["version_name"], notes)
                _log(request, f"اپ اندروید نسخه {found['version_name']} ({found['version_code']}) منتشر شد")
            else:
                sitecfg.save_app_release({**current, "notes": notes})
                _log(request, "توضیح نسخه اپ اندروید عوض شد")
            return redirect("/panel/app/?saved=1")
        current = {**current, "notes": notes}
    path = sitecfg.app_file()
    return _render(request, "panel/app.html", {
        "nav": "app", "a": current, "errors": errors, "saved": request.GET.get("saved", saved),
        "size": path.stat().st_size if path else 0, "published": path is not None,
        "crashes": [dict(g, last=datetime.datetime.fromtimestamp(g["last"], tz=datetime.timezone.utc))
                    for g in sitecfg.crashes()[:30]],
    })
