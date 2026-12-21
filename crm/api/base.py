"""پایه API: توکن، دکوراتور، پاسخ JSON و خطاها.

- ورود با «Authorization: Token <کلید>». کوکی نشست (session) در API هیچ‌وقت قبول نمی‌شود، پس CSRF هم لازم نیست.
- توکن در دیتابیس همان تعمیرگاه است (فقط hash)؛ توکن یک تعمیرگاه در تعمیرگاه دیگر کار نمی‌کند.
- رمز کاربر که عوض شود، همه توکن‌هایش باطل می‌شود.
"""
import hashlib
import json
import secrets
from functools import wraps

from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from ..permissions import can, is_owner

TOKEN_PREFIX = "pst_"
TOUCH_EVERY = 300  # ثانیه؛ زمان «آخرین استفاده» هر چند دقیقه یک بار نوشته می‌شود


class ApiError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def error(status, code, message, **extra):
    return JsonResponse({"error": code, "message": message, **extra}, status=status,
                        json_dumps_params={"ensure_ascii": False})


def ok(data=None, status=200):
    return JsonResponse(data if data is not None else {"ok": True}, status=status,
                        json_dumps_params={"ensure_ascii": False})


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def issue_token(user, device=""):
    from ..models import ApiToken

    key = TOKEN_PREFIX + secrets.token_urlsafe(32)
    ApiToken.objects.create(user=user, key_hash=_hash(key), session_hash=user.get_session_auth_hash(),
                            device=(device or "")[:80])
    return key


def token_from(request):
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if not header.startswith("Token "):
        return ""
    key = header[6:].strip()
    return key if key.startswith(TOKEN_PREFIX) and len(key) < 100 else ""


def authenticate(request):
    """(کاربر, توکن) یا (None, None)"""
    from ..models import ApiToken

    key = token_from(request)
    if not key:
        return None, None
    token = ApiToken.objects.select_related("user").filter(key_hash=_hash(key)).first()
    if token is None or not token.user.is_active:
        return None, None
    if not constant_time_compare(token.session_hash, token.user.get_session_auth_hash()):
        token.delete()  # رمز عوض شده
        return None, None
    now = timezone.now()
    if token.last_used_at is None or (now - token.last_used_at).total_seconds() > TOUCH_EVERY:
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=now)
    return token.user, token


def body(request):
    """داده درخواست: JSON یا فرم (برای آپلود عکس)."""
    if request.content_type == "application/json":
        try:
            data = json.loads(request.body or b"{}")
        except ValueError as exc:
            raise ApiError(400, "bad_json", "بدنه درخواست JSON درست نیست.") from exc
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "بدنه درخواست باید شیء JSON باشد.")
        return data
    return request.POST


def form_errors(form):
    out = {}
    for field, errs in form.errors.items():
        out[field] = [str(e) for e in errs]
    return out


def invalid(form):
    first = next((e for errs in form.errors.values() for e in errs), "اطلاعات درست نیست.")
    return ApiError(400, "invalid", str(first), fields=form_errors(form))


def api(methods=("GET",), auth=True, owner=False, need=()):
    """دکوراتور همه نقطه‌های API. need: دسترسی به یکی از این بخش‌ها لازم است (permissions.SECTIONS)."""

    def deco(view):
        @csrf_exempt
        @never_cache
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                return error(405, "method", "این روش درخواست پشتیبانی نمی‌شود.")
            if auth:
                user, token = authenticate(request)
                if user is None:
                    return error(401, "auth", "دوباره وارد شوید.")
                request.user, request.api_token = user, token
                if owner and not is_owner(user):
                    return error(403, "owner_only", "این بخش فقط برای مدیر تعمیرگاه است.")
                if need and not any(can(user, key) for key in need):
                    return error(403, "no_access", "این بخش برای شما باز نیست. اگر لازم دارید، به مدیر تعمیرگاه بگویید.")
            try:
                return view(request, *args, **kwargs)
            except ApiError as exc:
                return error(exc.status, exc.code, exc.message, **exc.extra)
            except Http404:
                return error(404, "not_found", "پیدا نشد.")
            except PermissionDenied:
                return error(403, "forbidden", "اجازه این کار را ندارید.")
            except ValidationError as exc:
                return error(400, "invalid", "؛ ".join(exc.messages))

        wrapper.is_api = True
        return wrapper

    return deco
