"""ورود با محدودیت رمز اشتباه، تا کسی نتواند رمزها را پشت سر هم امتحان کند."""
import re

from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.exceptions import ValidationError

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


def fail_key(request):
    # برای هر تعمیرگاه جدا: قفل شدن در دمو، ورود به تعمیرگاه واقعی را نمی‌بندد. رمز و کد پیامکی یک شمارنده دارند.
    return f"login-fail:{request.get_host()}:{client_ip(request)}"


class ThrottledLoginView(LoginView):
    authentication_form = ShopLoginForm
    template_name = "crm/login.html"

    def _key(self):
        return fail_key(self.request)

    def get_context_data(self, **kwargs):
        from . import sms

        ctx = super().get_context_data(**kwargs)
        ready = sms.otp_ready()
        ctx["otp_ready"] = ready
        ctx["use_password"] = (not ready or self.request.method == "POST"
                               or self.request.GET.get("by") == "password")
        return ctx

    def is_locked(self):
        return cache.get(self._key(), 0) >= settings.LOGIN_MAX_FAILURES

    def post(self, request, *args, **kwargs):
        if self.is_locked():
            form = self.get_form()
            return self.render_to_response(self.get_context_data(form=form, locked=True))
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._key()
        failures = cache.get(key, 0) + 1
        cache.set(key, failures, settings.LOGIN_LOCK_SECONDS)
        if failures == settings.LOGIN_MAX_FAILURES:
            from . import activity

            username = (self.request.POST.get("username") or "")[:40]
            activity.record(
                self.request, activity.LOGIN,
                f"{failures} بار رمز اشتباه با نام کاربری «{username}»؛ ورود از این دستگاه "
                f"{settings.LOGIN_LOCK_SECONDS // 60} دقیقه قفل شد",
                sensitive=True,
            )
        return self.render_to_response(self.get_context_data(form=form, locked=failures >= settings.LOGIN_MAX_FAILURES))

    def form_valid(self, form):
        cache.delete(self._key())
        response = super().form_valid(form)
        remember_shop(self.request, response)
        return response
