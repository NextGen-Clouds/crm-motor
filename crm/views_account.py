"""
داخل هر تعمیرگاه: صفحه «اشتراک و تمدید» و ورود خودکار بعد از ثبت‌نام.

اطلاعات اشتراک و درخواست‌های تمدید در دیتابیس پلتفرم است (tenancy.PLATFORM)؛ این‌جا فقط با
tenancy.using(PLATFORM) خوانده و نوشته می‌شود و هیچ اطلاعاتی از تعمیرگاه به آن‌جا نمی‌رود جز درخواست تمدید.
"""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_POST

from . import activity, payments, ratings, sitecfg, sms, subscription, tenancy
from .auth import remember_shop
from .forms import JalaliDateField
from .models import Plan, RenewalRequest, ShopAccount
from .permissions import is_owner, owner_required, safe_next

WELCOME_TTL = 30 * 60  # وقت کافی برای خاموش کردن فیلترشکن و دوباره زدن لینک


def welcome_key(slug, token):
    return f"welcome:v2:{slug}:{token}"


def welcome(request, token):
    """لینک یک‌بارمصرف بعد از ثبت‌نام: صاحب تعمیرگاه بدون زدن رمز وارد می‌شود."""
    slug = getattr(request, "tenant", None)
    if not slug or not token.replace("-", "").replace("_", "").isalnum():
        raise Http404
    key = welcome_key(slug, token)
    ticket = cache.get(key)
    claimed = False
    if ticket and cache.delete(key):
        username, auth_hash = ticket
        user = User.objects.filter(username=username, is_active=True).first()
        if user and constant_time_compare(auth_hash, user.get_session_auth_hash()):
            # لینک فقط برای اولین ورود است. حتی اگر دو worker هم‌زمان کش را بخوانند،
            # تنها یک UPDATE می‌تواند اولین ورود حساب با همان رمز را ثبت کند.
            claimed = User.objects.filter(
                pk=user.pk, username=username, password=user.password, is_active=True, last_login__isnull=True,
            ).update(last_login=timezone.now())
    if not claimed:
        messages.info(request, "این لینک دیگر معتبر نیست. با نام کاربری و رمز وارد شوید.")
        return redirect("login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, "خوش آمدید! تعمیرگاه شما آماده است. با اولین پذیرش شروع کنید.")
    # اول کار اصلی (پذیرش)، نه تنظیمات؛ تور آموزشی روی داشبورد خودش شروع می‌شود
    response = redirect(reverse("crm:dashboard") + "?tour=1")
    remember_shop(request, response)
    return response


class RenewalForm:
    """فرم ساده تمدید؛ پلن از دیتابیس پلتفرم می‌آید."""

    def __init__(self, data, plans):
        self.data, self.plans, self.errors, self.cleaned = data, plans, {}, {}

    def is_valid(self):
        plan = next((p for p in self.plans if str(p.pk) == (self.data.get("plan") or "")), None)
        if plan is None:
            self.errors["plan"] = "یک پلن انتخاب کنید."
        ref = (self.data.get("ref_code") or "").strip()[:40]
        if len(ref) < 4:
            self.errors["ref_code"] = "کد پیگیری واریز را بنویسید."
        try:
            paid_on = JalaliDateField(required=True).clean(self.data.get("paid_on", ""))
        except Exception as exc:  # noqa: BLE001 - پیام همان فیلد
            self.errors["paid_on"] = getattr(exc, "messages", ["تاریخ درست نیست."])[0]
            paid_on = None
        self.cleaned = {"plan": plan, "ref_code": ref, "paid_on": paid_on,
                        "payer": (self.data.get("payer") or "").strip()[:60]}
        return not self.errors


@login_required
def account(request):
    slug = getattr(request, "tenant", None)
    state = getattr(request, "subscription", None)
    owner = is_owner(request.user)
    if not slug or not tenancy.platform_ready():
        return render(request, "crm/account.html", {"no_account": True})
    if not owner:
        if request.method == "POST":
            raise Http404
        return render(request, "crm/account.html", {"owner": False, "state": state})
    with tenancy.using(tenancy.PLATFORM):
        acc = ShopAccount.objects.filter(slug=slug).first()
        offers = list(Plan.objects.filter(is_active=True))
        if acc is not None:
            waiting = list(acc.renewals.filter(status=RenewalRequest.PENDING))
            history = acc.renewals.exclude(status=RenewalRequest.PENDING)
            renewals = waiting + list(history[:max(0, 10 - len(waiting))])
    if acc is None:
        return render(request, "crm/account.html", {"no_account": True})
    plans = subscription.plan_options(offers)
    packs = []  # بسته ثابت پیامک دیگر فروخته نمی‌شود؛ شارژ دلخواه در «کیف پول پیامک»
    pending = {r.kind for r in waiting}
    form, form_kind = None, None
    if request.method == "POST":
        response, form, form_kind = submit_purchase(request, slug, acc, {Plan.KIND_PLAN: plans}, pending)
        if response:
            return response
    return render(request, "crm/account.html", {
        "acc": acc, "state": state, "plans": plans, "packs": packs, "renewals": renewals if owner else [], "owner": owner,
        "form": form, "form_kind": form_kind, "billing": sitecfg.billing(), "online_pay": payments.ready(),
        "my_rating": ratings.current(slug)[1] if owner else None,
        "pending": Plan.KIND_PLAN in pending, "pending_sms": Plan.KIND_SMS in pending,
        "grace_days": subscription.GRACE_DAYS, "sms_mode": sms.mode(),
    })


def submit_purchase(request, slug, acc, choices, pending):
    """درخواست تمدید یا خرید بسته پیامک (کارت‌به‌کارت) را ثبت می‌کند. (پاسخ یا None, فرم, نوع)

    بسته پیامک به «کیف پول پیامک» برمی‌گردد و تمدید به صفحه اشتراک.
    """
    form_kind = Plan.KIND_SMS if request.POST.get("kind") == Plan.KIND_SMS else Plan.KIND_PLAN
    back = redirect("crm:sms_wallet" if form_kind == Plan.KIND_SMS else "crm:account")
    form = RenewalForm(request.POST, choices.get(form_kind, []))
    if form_kind in pending:
        messages.info(request, "یک درخواست دیگر منتظر تأیید دارید؛ کمی صبر کنید.")
        return back, form, form_kind
    if not form.is_valid():
        return None, form, form_kind
    d, plan = form.cleaned, form.cleaned["plan"]
    with tenancy.using(tenancy.PLATFORM), tenancy.platform_lock(("shop", slug)) as acquired:
        if not acquired:
            messages.info(request, "درخواست دیگری در حال ثبت است. چند لحظه بعد وضعیت را بررسی کنید.")
            return back, form, form_kind
        # فرم ممکن است هم‌زمان از دو گوشی فرستاده شود. وضعیت را زیر قفل دوباره بخوانید.
        current = ShopAccount.objects.filter(pk=acc.pk, slug=slug).first()
        if current is None:
            raise Http404
        if current.renewals.filter(kind=plan.kind, status=RenewalRequest.PENDING).exists():
            messages.info(request, "درخواست شما قبلاً ثبت شده و منتظر تأیید است.")
            return back, form, form_kind
        RenewalRequest.objects.create(
            account=current, kind=plan.kind, plan_name=plan.name,
            months=plan.months, sms_count=plan.sms_count, amount=plan.price, ref_code=d["ref_code"],
            payer=d["payer"], paid_on=d["paid_on"], requested_by=request.user.get_username(),
        )
    if plan.kind == Plan.KIND_SMS:
        activity.record(request, activity.SETTINGS, f"درخواست خرید پیامک پیستون: {plan.name}", amount=plan.price)
        messages.success(request, "درخواست خرید پیامک ثبت شد. بعد از تأیید واریز، اعتبار خودکار اضافه می‌شود.")
    else:
        activity.record(request, activity.SETTINGS, f"درخواست تمدید اشتراک پیستون: {plan.name}", amount=plan.price)
        messages.success(request, "درخواست تمدید ثبت شد. بعد از تأیید واریز، اشتراک خودکار تمدید می‌شود.")
    return back, form, form_kind


@require_POST
def login_code(request):
    """ورود با کد پیامکی، کنار ورود با رمز در /login/ (crm/otp.py)."""
    from . import otp
    from .auth import ShopLoginForm, fail_key

    if not sms.otp_ready():
        return redirect("/login/?by=password")
    next_url = safe_next(request, "/")
    ctx = {"otp_ready": True, "use_password": False, "next": next_url, "form": ShopLoginForm(request),
           "otp_step": "phone", "otp_phone": "", "otp_error": "", "otp_info": ""}
    lock = fail_key(request)
    if request.POST.get("action") == "verify":
        phone = request.session.get("otp_phone", "")
        ctx.update(otp_step="code" if phone else "phone", otp_phone=phone)
        if not phone:
            ctx["otp_error"] = "اول شماره موبایل را بزنید و کد بگیرید."
        elif (cache.get(lock) or 0) >= settings.LOGIN_MAX_FAILURES:
            ctx["locked"] = True
        else:
            user, error = otp.check_code(request, phone, request.POST.get("code"))
            if user is not None:
                cache.delete(lock)
                request.session.pop("otp_phone", None)
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                response = redirect(next_url)
                remember_shop(request, response)
                return response
            cache.set(lock, (cache.get(lock) or 0) + 1, settings.LOGIN_LOCK_SECONDS)
            ctx["otp_error"] = error
            if "دوباره کد بگیرید" in error:
                ctx["otp_step"] = "phone"
    else:
        phone = otp.clean_phone(request.POST.get("phone"))
        ctx["otp_phone"] = phone or (request.POST.get("phone") or "")[:20]
        if not phone:
            ctx["otp_error"] = "شماره موبایل را درست بنویسید، مثل ۰۹۱۲۱۲۳۴۵۶۷."
        else:
            sent, message = otp.send_code(request, phone)
            if sent or request.session.get("otp_phone") == phone:
                request.session["otp_phone"] = phone
                ctx["otp_step"] = "code"
            if sent:
                ctx["otp_info"] = "اگر این شماره در این تعمیرگاه حساب داشته باشد، تا چند ثانیه دیگر کد ۵ رقمی پیامک می‌شود."
            else:
                ctx["otp_error"] = message
    return render(request, "crm/login.html", ctx)


@owner_required
@require_POST
def rate(request):
    """امتیاز صاحب تعمیرگاه به پیستون (از کارت داشبورد یا صفحه اشتراک)."""
    acc, _rating = ratings.current(getattr(request, "tenant", None))
    if acc is None:
        raise Http404
    back = redirect(safe_next(request, "/"))
    if request.POST.get("action") == "later":
        back.set_cookie(ratings.SNOOZE_COOKIE, "1", max_age=ratings.SNOOZE_DAYS * 86400, samesite="Lax",
                        secure=request.is_secure(), httponly=True)
        return back
    raw = (request.POST.get("score") or "").strip()
    if raw not in {"1", "2", "3", "4", "5"}:
        messages.error(request, "یک امتیاز از ۱ تا ۵ ستاره انتخاب کنید.")
        return back
    comment = " ".join((request.POST.get("comment") or "").split())[:300]
    ratings.save(acc, int(raw), comment, request.POST.get("public_ok") == "1")
    activity.record(request, activity.SETTINGS, f"امتیاز به پیستون: {raw} از ۵")
    messages.success(request, "ممنون از نظرتان! به بهتر شدن پیستون کمک می‌کند.")
    return back


def demo_try(request):
    """دموی زنده با یک کلیک (فقط demo.pistonlabs.ir): بدون رمز با کاربر نمونه وارد می‌شود.

    دمو هر شب از نو ساخته می‌شود، پیامک نمی‌فرستد و رمز و کاربرهایش قفل است (views_settings._demo_locked).
    """
    from .management.commands.create_tenant import DEMO_USER

    if getattr(request, "tenant", None) != tenancy.DEMO:
        raise Http404
    user = User.objects.filter(username=DEMO_USER, is_active=True).first()
    if user is None:
        raise Http404
    if request.user != user:
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("crm:dashboard")


@owner_required
@require_POST
def pay_start(request):
    """«پرداخت آنلاین»: پلن یا بسته انتخاب‌شده → درگاه. مبلغ از دیتابیس پلتفرم است، نه از فرم."""
    slug = getattr(request, "tenant", None)
    kind = Plan.KIND_SMS if request.POST.get("kind") == Plan.KIND_SMS else Plan.KIND_PLAN
    back = redirect("crm:sms_wallet" if kind == Plan.KIND_SMS else "crm:account")
    if not slug or slug == tenancy.DEMO or not tenancy.platform_ready() or not payments.ready():
        raise Http404
    with tenancy.using(tenancy.PLATFORM):
        acc = ShopAccount.objects.filter(slug=slug).first()
        offers = list(Plan.objects.filter(is_active=True))
        waiting = acc is not None and acc.renewals.filter(kind=kind, status=RenewalRequest.PENDING).exists()
    if acc is None:
        raise Http404
    if waiting:
        messages.info(request, "یک درخواست کارت‌به‌کارت منتظر تأیید دارید؛ کمی صبر کنید.")
        return back
    choices = subscription.plan_options(offers) if kind == Plan.KIND_PLAN else [p for p in offers if p.kind == kind]
    plan = next((p for p in choices if str(p.pk) == (request.POST.get("plan") or "")), None)
    if plan is None:
        messages.error(request, "یک پلن انتخاب کنید.")
        return back
    try:
        url = payments.start(payments.callback_base(request), plan, acc, request.user.get_username())
    except payments.PaymentError as exc:
        messages.error(request, str(exc))
        return back
    activity.record(request, activity.SETTINGS, f"رفتن به درگاه پرداخت: {plan.name}", amount=plan.price)
    return redirect(url)


@owner_required
def sms_wallet(request):
    """کیف پول پیامک: موجودی، شارژ با هر مبلغ (درگاه) و سابقه پیامک‌هایی که از سرور برای مشتری‌ها رفته."""
    from django.db.models import Count, Sum

    from . import services
    from .models import SmsLog

    slug = getattr(request, "tenant", None)
    mode = sms.mode()
    start, _end, _jmonth = services.month_bounds()
    month = SmsLog.objects.filter(ok=True, created_at__date__gte=start).aggregate(n=Count("id"), parts=Sum("parts"))
    price = sitecfg.sms_price()
    unit = price["unit"]
    ctx = {
        "mode": mode, "unlimited": slug is None, "demo": slug == tenancy.DEMO,
        "logs": list(SmsLog.objects.all()[:60]), "month_sent": month["n"] or 0, "month_parts": month["parts"] or 0,
        "acc": None, "pending_sms": False, "online_pay": payments.ready(), "unit": unit,
        "topup_min": sitecfg.TOPUP_MIN, "topup_max": sitecfg.TOPUP_MAX,
        "chips": [(amount, amount // unit if unit else 0) for amount in sitecfg.TOPUP_CHIPS],
    }
    if slug and slug != tenancy.DEMO and tenancy.platform_ready():
        with tenancy.using(tenancy.PLATFORM):
            acc = ShopAccount.objects.filter(slug=slug).first()
            pending = acc is not None and acc.renewals.filter(kind=Plan.KIND_SMS, status=RenewalRequest.PENDING).exists()
            recent = list(acc.renewals.filter(kind=Plan.KIND_SMS)[:5]) if acc else []
        if acc is not None:
            ctx.update(acc=acc, pending_sms=pending, purchases=recent)
    return render(request, "crm/sms_wallet.html", ctx)


@owner_required
@require_POST
def wallet_topup(request):
    """شارژ کیف پول پیامک با هر مبلغ: (مبلغ ÷ قیمت هر پیامک) پیامک، پرداخت با درگاه."""
    from .forms import FlexibleIntegerField

    slug = getattr(request, "tenant", None)
    if not slug or slug == tenancy.DEMO or not tenancy.platform_ready() or not payments.ready():
        raise Http404
    back = redirect("crm:sms_wallet")
    try:
        amount = FlexibleIntegerField(required=True).clean(request.POST.get("amount", ""))
    except Exception:  # noqa: BLE001 - پیام ساده
        amount = None
    if not amount or not sitecfg.TOPUP_MIN <= amount <= sitecfg.TOPUP_MAX:
        messages.error(request, f"مبلغ شارژ را بین {sitecfg.TOPUP_MIN:,} و {sitecfg.TOPUP_MAX:,} تومان بنویسید.")
        return back
    with tenancy.using(tenancy.PLATFORM):
        acc = ShopAccount.objects.filter(slug=slug).first()
    if acc is None:
        raise Http404
    try:
        url = payments.start(payments.callback_base(request), account=acc, username=request.user.get_username(), topup=amount)
    except payments.PaymentError as exc:
        messages.error(request, str(exc))
        return back
    activity.record(request, activity.SETTINGS, "رفتن به درگاه برای شارژ کیف پول پیامک", amount=amount)
    return redirect(url)


@owner_required
def invite(request):
    """معرفی به دوست: لینک اختصاصی، راه‌های فرستادن و دوستانی که با آن آمده‌اند."""
    from urllib.parse import quote

    from . import rewards

    slug = tenancy.current()
    stats = rewards.referral_stats(slug)
    cfg = sitecfg.rewards()
    ctx = {"stats": stats, "cfg": cfg, "demo": slug == tenancy.DEMO}
    if stats:
        site = settings.SITE_HOSTS[0] if settings.SITE_HOSTS else request.get_host()
        link = f"{request.scheme}://{site}/r/{slug}/"
        text = ("سلام، من برای تعمیرگاهم از پیستون استفاده می‌کنم: پذیرش موتور، کارت کار، پیامک یادآوری و "
                "حساب و کتاب، همه روی گوشی.")
        if cfg["friend_days"]:
            text += f" با این لینک ثبت‌نام کنی {cfg['friend_days']} روز بیشتر رایگان داری:"
        ctx.update(link=link, share={
            "whatsapp": f"https://wa.me/?text={quote(text + ' ' + link)}",
            "telegram": f"https://t.me/share/url?url={quote(link)}&text={quote(text)}",
            "sms": f"sms:?&body={quote(text + ' ' + link)}",
        }, text=text)
    return render(request, "crm/invite.html", ctx)
