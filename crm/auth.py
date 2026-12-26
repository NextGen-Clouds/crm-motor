"""ورود با محدودیت رمز اشتباه، تا کسی نتواند رمزها را پشت سر هم امتحان کند."""
import hashlib
import re

from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.exceptions import ValidationError

from . import limits
from .utils import normalize_phone, to_en_digits, to_fa_digits

# آخرین تعمیرگاهی که از این دستگاه وارد شده؛ صفحه ورود مرکزی (pistonlabs.ir/login) همان را پیشنهاد می‌دهد.
# فقط نام آدرس تعمیرگاه است، نه هیچ اطلاعات ورود.
SHOP_COOKIE = "piston_shop"


def remember_shop(request, response):
    from . import tenancy

    domain = settings.TENANT_DOMAIN
    if not domain or tenancy.current() == tenancy.PLATFORM:
        return
    host = request.get_host().split(":")[0].lower()
    slug = getattr(request, "tenant", None) or (tenancy.main_slug() if host == tenancy.main_host() else None)
    if slug and host.endswith("." + domain):
        response.set_cookie(SHOP_COOKIE, slug, max_age=365 * 24 * 3600, domain="." + domain,
                            secure=request.is_secure(), httponly=True, samesite="Lax")


def client_ip(request):
    # nginx آی‌پی واقعی را در X-Real-IP می‌گذارد (deploy/nginx.conf)
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")


def check_password_edges(value):
    if value != value.strip():
        raise ValidationError("فاصلهٔ اول یا آخر رمز را بردارید و دوباره وارد کنید.")


def clean_new_username(raw, keep=None):
    """نام کاربری تازه (ساخت کاربر یا تغییر نام)؛ keep = شناسه خود همین کاربر. خطا: ValidationError فارسی.

    موبایل به شکل ۰۹... با رقم انگلیسی ذخیره می‌شود تا ورود با کد پیامکی (crm/otp.py) پیدایش کند.
    """
    username = to_en_digits(raw or "").strip().lower()
    if re.fullmatch(r"\+?[0-9 ()\-]+", username):
        username = normalize_phone(username) or username
    if not username.isascii() or not username.replace("_", "").replace(".", "").isalnum():
        raise ValidationError("فقط حروف انگلیسی، عدد، نقطه و _")
    if len(username) > 150:
        raise ValidationError("نام کاربری خیلی بلند است.")
    taken = User.objects.exclude(pk=keep)
    if taken.filter(username__iexact=username).exists() or taken.filter(username=to_fa_digits(username)).exists():
        raise ValidationError("این نام کاربری قبلاً ثبت شده.")
    return username


class ShopLoginForm(AuthenticationForm):
    def clean_username(self):
        username = self.cleaned_data["username"]
        # فقط شمارهٔ موبایل، نه نام کاربری دلخواهی که در آن عدد هست.
        if re.fullmatch(r"\+?[0-9 ()\-]+", to_en_digits(username)):
            phone = normalize_phone(username)
            if phone and phone != username and not User.objects.filter(username=username).exists():
                return phone
        return username


# ---------- قفل ورود (رمز وب، رمز اپ و کد پیامکی یک شمارنده دارند) ----------

def _fail_keys(request, username=""):
    """شمارنده این دستگاه، و شمارنده همین نام کاربری از این دستگاه.

    دومی را فقط ورود موفق خود آن نام صفر می‌کند؛ وگرنه شاگرد می‌توانست رمز مدیر را چهار بار حدس بزند، با رمز خودش
    وارد شود تا شمارنده دستگاه صفر شود، و دوباره از اول. برای هر تعمیرگاه جدا: قفل دمو، تعمیرگاه واقعی را نمی‌بندد.
    """
    keys = [f"login-fail:{request.get_host()}:{client_ip(request)}"]
    name = to_en_digits(username or "").strip().lower()
    if name:
        name = normalize_phone(name) or name
        keys.append(f"{keys[0]}:{hashlib.sha256(name.encode('utf-8', 'replace')).hexdigest()[:24]}")
    return keys


def login_locked(request, username=""):
    return any((cache.get(key) or 0) >= settings.LOGIN_MAX_FAILURES for key in _fail_keys(request, username))


def login_attempt(request, username=""):
    """قبل از سنجیدن رمز یا کد صدا زده می‌شود تا درخواست‌های هم‌زمان هم شمرده شوند. خروجی: چندمین تلاش است؛
    بیشتر از LOGIN_MAX_FAILURES یعنی رمز را اصلاً نسنج."""
    return max(limits.bump(key, settings.LOGIN_LOCK_SECONDS) for key in _fail_keys(request, username))


def login_succeeded(request, username=""):
    for key in _fail_keys(request, username):
        cache.delete(key)


class ThrottledLoginView(LoginView):
    authentication_form = ShopLoginForm
    template_name = "crm/login.html"

    def get_context_data(self, **kwargs):
        from . import sms

        ctx = super().get_context_data(**kwargs)
        ready = sms.otp_ready()
        ctx["otp_ready"] = ready
        ctx["use_password"] = (not ready or self.request.method == "POST"
                               or self.request.GET.get("by") == "password")
        return ctx

    def post(self, request, *args, **kwargs):
        self.typed = request.POST.get("username") or ""
        self.failures = 0
        if not login_locked(request, self.typed):
            self.failures = login_attempt(request, self.typed)
        if not 0 < self.failures <= settings.LOGIN_MAX_FAILURES:
            form = self.get_form()
            return self.render_to_response(self.get_context_data(form=form, locked=True))
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        failures = self.failures
        if failures == settings.LOGIN_MAX_FAILURES:
            from . import activity

            username = self.typed[:40]
            activity.record(
                self.request, activity.LOGIN,
                f"{failures} بار رمز اشتباه با نام کاربری «{username}»؛ ورود از این دستگاه "
                f"{settings.LOGIN_LOCK_SECONDS // 60} دقیقه قفل شد",
                sensitive=True,
            )
        return self.render_to_response(self.get_context_data(form=form, locked=failures >= settings.LOGIN_MAX_FAILURES))

    def form_valid(self, form):
        login_succeeded(self.request, self.typed)
        response = super().form_valid(form)
        remember_shop(self.request, response)
        return response
