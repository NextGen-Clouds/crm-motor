"""
ثبت‌نام تعمیرگاه تازه روی سایت پیستون (pistonlabs.ir/register).

همان لحظه دیتابیس و آدرس تعمیرگاه ساخته می‌شود، دوره رایگان شروع می‌شود و صاحب تعمیرگاه با یک
لینک یک‌بارمصرف وارد تعمیرگاه خودش می‌شود. تا وقتی پیامک تأیید شماره نداریم، جلوی سوءاستفاده:
- از هر آی‌پی حداکثر SIGNUPS_PER_IP ثبت‌نام در روز
- با هر موبایل حداکثر SHOPS_PER_PHONE تعمیرگاه
- فیلد مخفی برای ربات‌ها (honeypot)
"""
import datetime
import re
import secrets
from io import StringIO

from django import forms
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.utils import timezone

from . import sitecfg, subscription, tenancy
from .auth import check_password_edges, client_ip
from .models import ShopAccount
from .utils import normalize_phone, to_en_digits

SIGNUPS_PER_IP = 3
SHOPS_PER_PHONE = 1  # بعد از ریلزهای اینستاگرام: هر نفر چند تعمیرگاه تکراری می‌ساخت
BLOCKED_SLUGS = {"pistonlabs", "piston", "support", "test", "shop", "mail", "www2", "dev", "staging"}


def signup_open():
    return bool(
        settings.TENANT_DOMAIN and settings.WILDCARD_HOSTS and tenancy.current() == tenancy.PLATFORM
        and sitecfg.billing()["signup_open"]
    )


def slug_problem(slug):
    """متن خطا اگر این آدرس قابل استفاده نیست؛ وگرنه خالی."""
    if not tenancy.valid_slug(slug) or slug in BLOCKED_SLUGS:
        return "فقط حروف کوچک انگلیسی، عدد و خط تیره؛ ۳ تا ۳۰ حرف (مثل rezamotor)."
    if len(slug) < 3:
        return "حداقل ۳ حرف."
    if slug in (tenancy.DEMO, tenancy.main_slug()) or tenancy.exists(slug) or ShopAccount.objects.filter(slug=slug).exists():
        return "این آدرس گرفته شده؛ یکی دیگر انتخاب کنید."
    return ""


def suggest_slug(text):
    text = re.sub(r"[^a-z0-9-]+", "-", to_en_digits(text or "").lower()).strip("-")
    return re.sub(r"-{2,}", "-", text)[:30]


class SignupForm(forms.Form):
    owner_name = forms.CharField(label="نام و نام خانوادگی شما", max_length=100)
    phone = forms.CharField(label="موبایل", max_length=20, widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}))
    shop_name = forms.CharField(label="نام تعمیرگاه", max_length=100)
    city = forms.CharField(label="شهر", max_length=60, required=False)
    slug = forms.CharField(
        label="آدرس تعمیرگاه", max_length=30,
        widget=forms.TextInput(attrs={"autocapitalize": "none", "spellcheck": "false", "autocomplete": "off", "dir": "ltr"}),
    )
    password = forms.CharField(
        label="رمز عبور", min_length=8, strip=False, validators=[check_password_edges],
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    accept = forms.BooleanField(
        label="قوانین استفاده را قبول دارم",
        error_messages={"required": "برای ساخت حساب، این گزینه را تأیید کنید."},
    )
    website = forms.CharField(required=False)  # مخفی؛ فقط ربات‌ها پرش می‌کنند
    ref = forms.CharField(label="کد معرف", max_length=30, required=False,
                          widget=forms.TextInput(attrs={"autocapitalize": "none", "spellcheck": "false", "dir": "ltr",
                                                        "placeholder": "آدرس تعمیرگاه معرف، مثل rezamotor"}))

    def __init__(self, *args, ip="", **kwargs):
        self.ip = ip
        super().__init__(*args, **kwargs)
        for key, placeholder, autocomplete in (
            ("owner_name", "مثلاً رضا محمدی", "name"),
            ("phone", "۰۹۱۲۱۲۳۴۵۶۷", "tel"),
            ("shop_name", "مثلاً رضا موتور", "organization"),
            ("city", "تهران", "address-level2"),
        ):
            self.fields[key].widget.attrs.update(placeholder=placeholder, autocomplete=autocomplete)
        self.fields["phone"].widget.attrs["dir"] = "ltr"
        self.fields["slug"].widget.attrs.update({
            "placeholder": "rezamotor", "aria-describedby": "slug-hint slug-status slug-errors",
        })
        self.fields["password"].widget.attrs.update(placeholder="حداقل ۸ کاراکتر", dir="auto")

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise ValidationError("شماره موبایل را درست بنویسید، مثل ۰۹۱۲۱۲۳۴۵۶۷.")
        if ShopAccount.objects.filter(phone=phone).count() >= SHOPS_PER_PHONE:
            raise ValidationError("با این شماره قبلاً تعمیرگاه ساخته شده و حسابتان آماده است. "
                                  "از «ورود» با همین شماره موبایل وارد شوید؛ دوباره ثبت‌نام لازم نیست.")
        return phone

    def clean_ref(self):
        from . import rewards

        code = re.sub(r"^[a-z]+://", "", to_en_digits(self.cleaned_data.get("ref") or "").strip().lower())
        # لینک معرفی (/r/<کد>/ یا ?ref=<کد>) یا آدرس تعمیرگاه (rezamotor.pistonlabs.ir) هم قبول است
        found = re.search(r"(?:/r/|[?&]ref=)([a-z0-9-]+)", code)
        code = found.group(1) if found else code.split("/", 1)[0].split(".", 1)[0]
        if code and rewards.referrer_for(code) is None:
            raise ValidationError("این کد معرف پیدا نشد. خالی بگذارید یا آدرس تعمیرگاه معرف را درست بنویسید.")
        return code

    def clean_slug(self):
        slug = to_en_digits(self.cleaned_data["slug"]).strip().lower()
        problem = slug_problem(slug)
        if problem:
            raise ValidationError(problem)
        return slug

    def clean(self):
        data = super().clean()
        if data.get("website"):
            raise ValidationError("ثبت‌نام انجام نشد.")
        if self.ip and cache.get(f"signup:{self.ip}", 0) >= SIGNUPS_PER_IP:
            raise ValidationError("از این اینترنت امروز چند بار ثبت‌نام شده. فردا دوباره امتحان کنید یا پیام بدهید.")
        if data.get("password") and data.get("phone"):
            try:
                validate_password(data["password"])
            except ValidationError as exc:
                self.add_error("password", exc)
        return data


class SignupConflict(Exception):
    """پیام قابل نمایش وقتی دو درخواست هم‌زمان از بررسی اولیه عبور کرده‌اند."""


def create_shop(form):
    """تعمیرگاه، حساب اشتراک و لینک ورود یک‌بارمصرف. خروجی: (slug, token)"""
    d = form.cleaned_data
    keys = [("mobile", d["phone"]), ("shop", d["slug"])]
    if form.ip:
        keys.append(("signup-ip", form.ip))
    with tenancy.platform_lock(*keys) as acquired:
        if not acquired:
            raise SignupConflict("ثبت‌نام در حال انجام است. کمی صبر کنید و از «ورود» با موبایل بررسی کنید.")
        if ShopAccount.objects.filter(phone=d["phone"]).count() >= SHOPS_PER_PHONE:
            raise SignupConflict("با این موبایل قبلاً ثبت‌نام شده است. از «ورود» وارد شوید.")
        if form.ip and cache.get(f"signup:{form.ip}", 0) >= SIGNUPS_PER_IP:
            raise SignupConflict("سقف ثبت‌نام امروز از این اینترنت پر شده است.")
        problem = slug_problem(d["slug"])
        if problem:
            raise SignupConflict(problem)
        return _create_shop(form)


def _create_shop(form):
    d = form.cleaned_data
    call_command(
        "create_tenant", d["slug"], name=d["shop_name"], password=d["password"], username=d["phone"],
        owner=d["owner_name"], phone=d["phone"], stdout=StringIO(),
    )
    from . import rewards

    trial = sitecfg.billing()["trial_days"]
    # معرفی به دوست: روز رایگان بیشتر برای دوست؛ هدیه معرف بعد از اولین خرید (rewards.reward_referrer)
    referrer = rewards.referrer_for(d.get("ref"), d["phone"])
    if referrer is not None:
        trial += sitecfg.rewards()["friend_days"]
    until = timezone.localdate() + datetime.timedelta(days=trial)
    ShopAccount.objects.create(
        slug=d["slug"], shop_name=d["shop_name"], owner_name=d["owner_name"], phone=d["phone"], city=d.get("city", ""),
        paid_until=until, source=ShopAccount.SOURCE_SIGNUP, signup_ip=form.ip[:45], referred_by=referrer,
    )
    subscription.write_state(d["slug"], until)
    if form.ip:
        key = f"signup:{form.ip}"
        cache.set(key, cache.get(key, 0) + 1, 24 * 3600)
    token = secrets.token_urlsafe(24)
    from .views_account import WELCOME_TTL, welcome_key

    with tenancy.using(d["slug"]):
        owner = User.objects.get(username=d["phone"])
        ticket = (owner.username, owner.get_session_auth_hash())
    cache.set(welcome_key(d["slug"], token), ticket, WELCOME_TTL)
    return d["slug"], token


def form_ip(request):
    return client_ip(request)
