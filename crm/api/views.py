"""نقطه‌های API نسخه ۱ برای اپ اندروید. همه روی آدرس خود تعمیرگاه: https://<slug>.pistonlabs.ir/api/v1/...

قانون‌ها همان قانون‌های وب است (crm/job_actions.py): شاگرد پول و سود را نمی‌بیند، کارت بسته فقط با مدیر، و
هر کار در «چه کسی چه کرد» ثبت می‌شود.
"""
import datetime
import mimetypes
import secrets
import uuid
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import login as auth_login, user_logged_in
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.http import FileResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from .. import accounting, activity, booking, job_actions, money_actions, rewards, scan, services, sitecfg, sms, tenancy
from ..auth import ShopLoginForm, login_attempt, login_locked, login_succeeded, remember_shop
from ..forms import (
    CashClosingForm, CashMoveForm, ExpenseForm, JobEditForm, JobIntakeForm, JobLineForm, PaymentForm, QuickVisitForm,
)
from ..models import (
    ApiToken, Appointment, CashClosing, CashMove, Customer, Expense, ExpenseCategory, JobLine, JobPhoto, JobVoice, Reminder,
    ServicePackage, ServiceType, ShopSettings, Technician, Visit,
)
from ..permissions import ROLE_LABELS, can, is_owner, job_visible, my_technician, perms_for, role_of, safe_next, visible_jobs
from ..photos import ERROR_NOT_IMAGE, read_image, set_photo
from ..templatetags.crm_tags import jdate
from ..utils import jalali_str, normalize_phone, to_en_digits
from . import serialize as S
from .base import ApiError, api, body, invalid, issue_token, ok

API_VERSION = 1
MIN_APP_VERSION = 1  # اپ قدیمی‌تر از این باید به‌روز شود


# ---------- ورود ----------

def _attempt(request, username):
    """این تلاش را می‌شمارد؛ اگر قفل است همان‌جا خطا می‌دهد."""
    failures = 0 if login_locked(request, username) else login_attempt(request, username)
    if not 0 < failures <= settings.LOGIN_MAX_FAILURES:
        raise _locked_error()
    return failures


def _failed(request, username, failures):
    if failures == settings.LOGIN_MAX_FAILURES:
        activity.record(
            request, activity.LOGIN,
            f"{failures} بار رمز اشتباه در اپ با نام کاربری «{username[:40]}»؛ ورود از این دستگاه "
            f"{settings.LOGIN_LOCK_SECONDS // 60} دقیقه قفل شد",
            sensitive=True,
        )


def _locked_error():
    return ApiError(429, "locked", f"چند بار اشتباه زده شد؛ {settings.LOGIN_LOCK_SECONDS // 60} دقیقه دیگر دوباره امتحان کنید.")


def _signed_in(request, user, device):
    token = issue_token(user, device)
    request.user = user
    user_logged_in.send(sender=user.__class__, request=request, user=user)  # last_login + گزارش ورود
    return ok({"token": token, **_me(request, user)})


@api(methods=("POST",), auth=False)
def login(request):
    data = body(request)
    username = str(data.get("username", ""))[:150]
    failures = _attempt(request, username)
    form = ShopLoginForm(request, data={"username": username,
                                        "password": str(data.get("password", ""))[:256]})
    if not form.is_valid():
        _failed(request, username, failures)
        raise ApiError(400, "bad_credentials", "نام کاربری یا رمز درست نیست.")
    login_succeeded(request, username)
    return _signed_in(request, form.get_user(), str(data.get("device", "")))


@api(methods=("POST",), auth=False)
def login_code(request):
    """ورود با کد پیامکی: {"action": "send", "phone"} بعد {"action": "verify", "phone", "code"}"""
    from .. import otp

    data = body(request)
    if not sms.otp_ready():
        raise ApiError(400, "otp_off", "ورود با کد پیامکی برای این تعمیرگاه روشن نیست؛ با رمز وارد شوید.")
    phone = otp.clean_phone(str(data.get("phone", "")))
    if not phone:
        raise ApiError(400, "phone", "شماره موبایل را درست بنویسید، مثل ۰۹۱۲۱۲۳۴۵۶۷.")
    if data.get("action") == "verify":
        failures = _attempt(request, phone)
        user, message = otp.check_code(request, phone, str(data.get("code", "")))
        if user is None:
            _failed(request, phone, failures)
            raise ApiError(400, "bad_code", message)
        login_succeeded(request, phone)
        return _signed_in(request, user, str(data.get("device", "")))
    sent, message = otp.send_code(request, phone)
    if not sent:
        raise ApiError(429, "otp_wait", message)
    return ok({"sent": True, "message": "اگر این شماره در این تعمیرگاه حساب داشته باشد، کد ۵ رقمی پیامک می‌شود."})


@api(methods=("POST",), auth=False)
def login_demo(request):
    """نسخه نمایشی بدون رمز (فقط demo.pistonlabs.ir)، مثل /try/ در وب."""
    from django.contrib.auth.models import User

    from ..management.commands.create_tenant import DEMO_USER

    if tenancy.current() != tenancy.DEMO:
        raise ApiError(404, "not_found", "پیدا نشد.")
    user = User.objects.filter(username=DEMO_USER, is_active=True).first()
    if user is None:
        raise ApiError(404, "not_found", "نسخه نمایشی آماده نیست.")
    return _signed_in(request, user, "demo")


@api(methods=("POST",))
def logout(request):
    request.api_token.delete()
    return ok()


@api(methods=("POST",))
def web_session(request):
    """لینک یک‌بارمصرف ورود به نسخه وب (برای صفحه‌هایی که اپ خودش ندارد، داخل WebView)."""
    code = secrets.token_urlsafe(24)
    nxt = str(body(request).get("next") or "/")
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = "/"
    cache.set(_web_key(request, code), (request.user.pk, request.user.get_session_auth_hash()), 60)
    return ok({"url": request.build_absolute_uri(f"/api/v1/auth/web/{code}/?next={quote(nxt, safe='/')}")})


def _web_key(request, code):
    return f"api-web:{request.get_host()}:{code}"


def web_enter(request, code):
    """باز کردن همان لینک در WebView: نشست وب ساخته می‌شود و به صفحه خواسته‌شده می‌رود."""
    from django.contrib.auth.models import User

    key = _web_key(request, code)
    ticket = cache.get(key) if code.replace("-", "").replace("_", "").isalnum() else None
    if not ticket or not cache.delete(key):
        return HttpResponseRedirect("/login/")
    user = User.objects.filter(pk=ticket[0], is_active=True).first()
    if user is None or not constant_time_compare(ticket[1], user.get_session_auth_hash()):
        return HttpResponseRedirect("/login/")
    auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    response = HttpResponseRedirect(safe_next(request, "/"))
    remember_shop(request, response)
    return response


# ---------- من و تعمیرگاه ----------

def _me(request, user):
    shop = ShopSettings.load()
    sub = getattr(request, "subscription", None)
    slug = tenancy.current()
    owner = is_owner(user)
    tech = my_technician(user)
    return {
        "api": API_VERSION, "min_app": MIN_APP_VERSION,
        "user": {"id": user.pk, "username": user.get_username(), "name": user.get_full_name() or user.get_username(),
                 "owner": owner, "role": role_of(user), "role_label": ROLE_LABELS.get(role_of(user), ""),
                 "technician": {"id": tech.pk, "name": tech.name} if tech else None,
                 "perms": perms_for(user)},
        "shop": {"name": shop.name, "slug": slug or tenancy.main_slug(), "phone": shop.phone, "host": request.get_host(),
                 "demo": slug == tenancy.DEMO},
        "subscription": ({"until": S.d(sub["until"]), "days_left": sub["days_left"], "status": sub["status"]}
                         if sub else None),
        "sms": {"auto": sms.can_send("ready"), "credit": sms.credit() if owner and sms.mode() == "panel" else None},
    }


@api()
def me(request):
    return ok(_me(request, request.user))


# ---------- داشبورد ----------

@api()
def dashboard(request):
    from ..accounting import balances, day_summary

    services.prepare_reminders()
    today = timezone.localdate()
    user = request.user
    owner = is_owner(user)
    mine = visible_jobs(user, Visit.objects.filter(status__in=Visit.OPEN_STATUSES))
    open_jobs = mine.select_related("motorcycle__customer", "technician").order_by("-urgent", "date", "id")[:12]
    stats = None
    if can(user, "stats"):
        stats = services.dashboard_stats(today)
        if not can(user, "prices"):
            stats["month_revenue"] = None
    counts = {}
    for code in mine.values_list("status", flat=True):
        counts[code] = counts.get(code, 0) + 1
    data = {
        "today": S.d(today),
        "stats": stats,
        "statuses": [{"code": c, "label": l, "count": counts.get(c, 0)}
                     for c, l in Visit.STATUS_CHOICES if c in Visit.OPEN_STATUSES],
        "open_jobs": [S.job_brief(v, user) for v in open_jobs],
        "appointments": [{"id": a.pk, "name": a.name, "phone": a.phone, "time": a.time.strftime("%H:%M") if a.time else "",
                          "service": a.service, "bike": a.bike}
                         for a in Appointment.objects.filter(date=today, status=Appointment.STATUS_BOOKED)[:8]]
        if can(user, "appointments") else [],
        # درخواست‌های نوبت آنلاین که منتظر تأییدند
        "requests": [S.appointment(a) for a in booking.pending_requests()[:10]] if can(user, "appointments") else [],
        "left_behind": [{"job": S.job_brief(r["job"], user), "days": r["days"], "sms_ok": r["sms_ok"],
                         "balance": r["job"].balance} for r in services.left_behind(today)[:10]]
        if can(user, "all_jobs") and can(user, "prices") else [],
        "recos_due": services.recommendations_due(today, extra_days=0).count() if can(user, "reminders") else 0,
        "first_job": can(user, "intake") and not Visit.objects.exists(),
        "start_bonus": rewards.start_progress(tenancy.current()) if owner else None,
        "money": None,
    }
    if owner:
        day = day_summary(today)
        bal = balances()
        data["money"] = {"in": day["in"], "out": day["out"], "cash": bal["cash"], "bank": bal["bank"]}
    return ok(data)


# ---------- اطلاعات ثابت برای فرم‌ها ----------

@api()
def catalog(request):
    shop = ShopSettings.load()
    return ok({
        "bikes": services.bike_catalog(),
        "services": [{"id": s.pk, "name": s.name, "price": s.default_price if can(request.user, "prices") else None}
                     for s in ServiceType.objects.filter(is_active=True).order_by("name")],
        "packages": [services.package_info(p, can(request.user, "prices")) for p in services.active_packages()],
        "technicians": [{"id": t.pk, "name": str(t)} for t in Technician.objects.filter(is_active=True)],
        "faults": shop.fault_list, "checks": shop.check_list, "items": shop.item_list,
        "statuses": [{"code": c, "label": l, "open": c in Visit.OPEN_STATUSES} for c, l in Visit.STATUS_CHOICES],
        "pay_methods": [{"code": c, "label": l} for c, l in PaymentForm.base_fields["method"].choices],
        "photo_stages": [{"code": c, "label": l} for c, l in JobPhoto.STAGE_CHOICES],
        "line_kinds": [{"code": c, "label": l} for c, l in JobLine.KIND_CHOICES],
    })


# ---------- کارها ----------

BUCKETS = {
    "open": Q(status__in=Visit.OPEN_STATUSES),
    "ready": Q(status=Visit.STATUS_READY),
    "progress": Q(status__in=[Visit.STATUS_RECEIVED, Visit.STATUS_WAITING_APPROVAL, Visit.STATUS_IN_PROGRESS,
                              Visit.STATUS_WAITING_PARTS]),
    "delivered": Q(status=Visit.STATUS_DELIVERED, opening=False),
    "all": Q(opening=False),
}


def _page(request, qs, fn, per=30):
    page = Paginator(qs, per).get_page(request.GET.get("page"))
    return {"results": [fn(x) for x in page.object_list], "page": page.number, "pages": page.paginator.num_pages,
            "count": page.paginator.count}


@api(methods=("GET", "POST"))
def jobs(request):
    if request.method == "POST":
        _need(request, "intake")
        return _intake(request, JobIntakeForm, quick=False)
    bucket = request.GET.get("bucket", "open")
    qs = visible_jobs(request.user, Visit.objects.filter(BUCKETS.get(bucket, BUCKETS["open"]))).select_related(
        "motorcycle__customer", "technician")
    q = to_en_digits(request.GET.get("q", "")).strip()
    if q:
        cond = (Q(motorcycle__customer__first_name__icontains=q) | Q(motorcycle__customer__last_name__icontains=q)
                | Q(motorcycle__customer__phone__contains=q) | Q(motorcycle__plate__icontains=q)
                | Q(motorcycle__model__icontains=q))
        if q.lstrip("#").isdigit():
            cond |= Q(number=int(q.lstrip("#")))
        qs = qs.filter(cond)
    order = ("-urgent", "promised_date", "date", "id") if bucket in ("open", "progress", "ready") else ("-date", "-id")
    return ok(_page(request, qs.order_by(*order), lambda v: S.job_brief(v, request.user)))


def _need(request, *keys):
    if not any(can(request.user, key) for key in keys):
        raise ApiError(403, "no_access", "این بخش برای شما باز نیست. اگر لازم دارید، به مدیر تعمیرگاه بگویید.")


@api(methods=("POST",), need=("intake",))
def quick(request):
    return _intake(request, QuickVisitForm, quick=True)


def _offline_note(data, quick):
    """پذیرشی که اپ بدون اینترنت ثبت کرده و حالا می‌فرستد. پول بدون اینترنت ثبت نمی‌شود."""
    raw = str(data.pop("offline_at", "") or "")
    if not raw:
        return ""
    if quick:
        raise ApiError(400, "offline_money", "ثبت سریع (با دریافت پول) فقط با اینترنت انجام می‌شود.")
    if str(data.get("deposit") or "").strip() not in ("", "0"):
        raise ApiError(400, "offline_money", "بیعانه فقط با اینترنت ثبت می‌شود.")
    try:
        when = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if timezone.is_naive(when):
            when = timezone.make_aware(when)
    except ValueError:
        return " (ثبت بدون اینترنت در اپ)"
    return f" (ثبت بدون اینترنت در اپ، {jdate(timezone.localtime(when))} ساعت {timezone.localtime(when):%H:%M})"


def _match_offline_bike(data):
    """بدون اینترنت اپ موتورهای مشتری را نمی‌دید و «موتور جدید» فرستاده؛ اگر همان موتور قبلاً هست، همان را بگیر."""
    from ..models import Motorcycle

    if str(data.get("motorcycle") or "new") != "new":
        return
    phone = normalize_phone(str(data.get("phone", "")))
    if not phone:
        return
    bikes = Motorcycle.objects.filter(customer__phone=phone)
    plate = to_en_digits(str(data.get("plate") or "")).strip()
    brand, model = str(data.get("bike_brand") or "").strip(), str(data.get("bike_model") or "").strip()
    match = None
    if plate:
        match = bikes.filter(plate__iexact=plate).first()
    if match is None and (brand or model):
        same = [b for b in bikes if (b.brand or "").strip().lower() == brand.lower()
                and (b.model or "").strip().lower() == model.lower()]
        match = same[0] if len(same) == 1 else None
    if match is None and not (plate or brand or model) and bikes.count() == 1:
        match = bikes.first()
    if match is not None:
        data["motorcycle"] = str(match.pk)


def _intake(request, form_class, quick):
    raw = body(request)
    data = dict(raw) if isinstance(raw, dict) else raw.dict()
    offline_note = _offline_note(data, quick)
    if offline_note:
        _match_offline_bike(data)
    data.setdefault("date", jalali_str(timezone.localdate()))
    data.setdefault("sms_consent", True)
    form = form_class(job_actions.intake_data(request.user, data))
    if not form.is_valid():
        raise invalid(form)
    with transaction.atomic():
        key = form.cleaned_data.get("submission_id")
        existing = Visit.objects.filter(submission_id=key).first() if key else None
        if existing:
            return ok({"job": S.job_full(request, existing), "created": False})
        visit = form.save()
        notes = []
        if quick:
            if job_actions.record_quick(request, visit):
                notes.append("این مشتری با پیامک یادآوری برگشته است. ✔")
        else:
            job_actions.record_intake(request, visit, form.deposit_payment, offline_note=offline_note)
        notes += form.work_warnings
    sms_result = None if quick else job_actions.job_sms(request, visit, "intake")
    days = rewards.check_start(tenancy.current())
    if days:
        notes.append(f"🎁 {days} روز هدیه به اشتراک پیستون شما اضافه شد.")
    visit = _job(visit.pk)
    return ok({"job": S.job_full(request, visit), "created": True, "sms": sms_result, "notes": notes}, status=201)


def _job(pk):
    return get_object_or_404(
        Visit.objects.select_related("motorcycle__customer", "technician").prefetch_related(
            "lines", "payments", "photos", "voices"), pk=pk)


def _mine(request, pk):
    """کارهایی که به این کاربر داده نشده (وقتی «همه کارها» را نمی‌بیند) ← 403"""
    if can(request.user, "all_jobs"):
        return
    visit = get_object_or_404(Visit.objects.only("id", "technician_id"), pk=pk)
    if not job_visible(request.user, visit):
        raise ApiError(403, "not_yours", "این کار به شما داده نشده است.")


@api()
def job(request, pk):
    _mine(request, pk)
    return ok(S.job_full(request, _job(pk)))


@api(methods=("POST",))
def job_status(request, pk):
    _mine(request, pk)
    data = body(request)
    status = str(data.get("status", ""))
    with transaction.atomic():
        visit = get_object_or_404(Visit.objects.select_for_update(), pk=pk)
        if status == visit.status:
            return ok({"job": S.job_full(request, _job(pk))})
        problem = job_actions.status_problem(request.user, visit, status)
        if problem:
            raise ApiError(403 if "مدیر" in problem else 400, "status", problem)
        consumed = []
        if status == Visit.STATUS_CANCELLED:
            parts = list(visit.lines.filter(kind="part", part__isnull=False))
            decisions = data.get("parts") if isinstance(data.get("parts"), dict) else None
            if (parts or visit.paid) and (
                    decisions is None or any(str(decisions.get(str(l.pk))) not in ("used", "return") for l in parts)
                    or int(data.get("paid", -1) or 0) != visit.paid):
                raise ApiError(409, "cancel_details", "برای لغو، تکلیف قطعه‌ها و پرداخت‌ها را مشخص کنید.",
                               parts=[{"id": l.pk, "description": l.description, "qty": float(l.qty)} for l in parts],
                               paid=visit.paid)
            consumed = [l.pk for l in parts if decisions.get(str(l.pk)) == "used"] if parts else []
        job_actions.change_status(request, visit, status, consumed)
    sms_result = job_actions.job_sms(request, visit, "ready") if status == Visit.STATUS_READY else None
    return ok({"job": S.job_full(request, _job(pk)), "sms": sms_result})


@api(methods=("POST",))
def job_edit(request, pk):
    """ویرایش کارت کار (همان فرم وب). فیلدهایی که فرستاده نشوند، همان مقدار قبلی می‌مانند."""
    _mine(request, pk)
    money_keys = () if can(request.user, "prices") else ("discount", "estimate", "warranty_days")
    with transaction.atomic():
        visit = get_object_or_404(Visit.objects.select_for_update(), pk=pk)
        if job_actions.locked(request.user, visit):
            raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
        current = {
            "complaint": visit.complaint, "notes": visit.notes, "customer_note": visit.customer_note,
            "technician": visit.technician_id or "", "km": visit.km if visit.km is not None else "",
            "discount": visit.discount or 0,
            "warranty_days": visit.warranty_days if visit.warranty_days is not None else "",
            "promised_date": jalali_str(visit.promised_date) if visit.promised_date else "",
            "estimate": visit.estimate or "", "urgent": visit.urgent,
        }
        data = body(request)
        current.update({k: ("" if v is None else v) for k, v in dict(data).items()
                        if k in current and k not in money_keys})
        form = JobEditForm(current, instance=visit)
        if not form.is_valid():
            raise invalid(form)
        job_actions.edit_job(request, visit, form)
    return ok({"job": S.job_full(request, _job(pk))})


@api(methods=("POST",))
def job_lines(request, pk):
    _mine(request, pk)
    raw = body(request)
    data = dict(raw) if isinstance(raw, dict) else raw.dict()
    if not can(request.user, "prices"):  # بدون دیدن مبلغ: همان قیمت تعرفه/انبار
        data["unit_price"] = ""
    with transaction.atomic():
        visit = get_object_or_404(Visit, pk=pk)
        if job_actions.locked(request.user, visit):
            raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
        form = JobLineForm(data)
        if not form.is_valid():
            raise invalid(form)
        _line, warning = job_actions.add_line(request, visit, form)
    return ok({"job": S.job_full(request, _job(pk)), "warning": warning}, status=201)


@api(methods=("DELETE",))
def job_line(request, pk, line_id):
    _mine(request, pk)
    with transaction.atomic():
        line = get_object_or_404(JobLine.objects.select_related("visit"), pk=line_id, visit_id=pk)
        if job_actions.locked(request.user, line.visit):
            raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
        job_actions.delete_line(request, line)
    return ok({"job": S.job_full(request, _job(pk))})


@api(methods=("POST",), need=("prices",))
def job_payments(request, pk):
    _mine(request, pk)
    raw = body(request)
    data = dict(raw) if isinstance(raw, dict) else raw.dict()
    data.setdefault("date", jalali_str(timezone.localdate()))
    with transaction.atomic():
        visit = get_object_or_404(Visit, pk=pk)
        if job_actions.locked(request.user, visit, allow_payment=True):
            raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
        form = PaymentForm(data)
        if not form.is_valid():
            raise invalid(form)
        created = job_actions.add_payment(request, visit, form) is not None
    return ok({"job": S.job_full(request, _job(pk)), "created": created}, status=201 if created else 200)


@api(methods=("DELETE",), need=("prices",))
def job_payment(request, pk, payment_id):
    from ..models import Payment

    _mine(request, pk)
    with transaction.atomic():
        payment = get_object_or_404(Payment.objects.select_related("visit"), pk=payment_id, visit_id=pk)
        if job_actions.locked(request.user, payment.visit):
            raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
        problem = job_actions.payment_delete_problem(request.user, payment)
        if problem:
            raise ApiError(403, "closed_day", problem)
        job_actions.delete_payment(request, payment)
    return ok({"job": S.job_full(request, _job(pk))})


@api(methods=("POST",))
def job_photos(request, pk):
    _mine(request, pk)
    visit = get_object_or_404(Visit, pk=pk)
    stage = request.POST.get("stage")
    if stage not in dict(JobPhoto.STAGE_CHOICES):
        stage = JobPhoto.STAGE_BEFORE
    saved = 0
    for upload in request.FILES.getlist("photos")[:10]:
        content, ext = read_image(upload)
        if content is None:
            raise ApiError(400, "not_image", ERROR_NOT_IMAGE)
        photo = JobPhoto(visit=visit, stage=stage, caption=request.POST.get("caption", "")[:100])
        photo.image.save(f"photo.{ext}", content, save=True)
        saved += 1
    if not saved:
        raise ApiError(400, "no_photo", "عکسی فرستاده نشد.")
    activity.record(request, activity.JOB, f"{saved} عکس به کار #{visit.no} اضافه شد (اپ)",
                    url=f"/jobs/{visit.pk}/", visit=visit)
    return ok({"job": S.job_full(request, _job(pk))}, status=201)


def _image(file):
    if not file:
        raise ApiError(404, "not_found", "عکس پیدا نشد.")
    try:
        handle = file.open("rb")
    except (OSError, ValueError) as exc:
        raise ApiError(404, "not_found", "عکس پیدا نشد.") from exc
    response = FileResponse(handle, content_type=mimetypes.guess_type(file.name)[0] or "image/jpeg")
    response["Cache-Control"] = "private, max-age=86400"
    return response


@api()
def photo_file(request, photo_id):
    photo = get_object_or_404(JobPhoto, pk=photo_id)
    _mine(request, photo.visit_id)
    return _image(photo.image)


@api(methods=("POST",), need=("prices",))
def job_sms(request, pk):
    """{"kind": "ready" | "estimate"} از سرور (اگر ممکن است)؛ وگرنه متن برای ارسال از گوشی برمی‌گردد."""
    _mine(request, pk)
    visit = _job(pk)
    kind = str(body(request).get("kind", "ready"))
    if kind not in ("ready", "estimate"):
        raise ApiError(400, "kind", "نوع پیامک درست نیست.")
    link = job_actions.public_link(request, visit)
    text = services.job_message(visit, kind, link)
    if sms.can_send(kind) and visit.customer.sms_consent:
        result = job_actions.send_job_sms(request, visit, kind)
        return ok({"sent": result["ok"], "error": result["error"], "text": text, "phone": visit.customer.phone})
    return ok({"sent": False, "error": "", "text": text, "phone": visit.customer.phone})


@api(methods=("POST",), need=("prices",))
def job_pickup_sms(request, pk):
    """موتور جامانده: پیامک «آماده تحویل» دوباره. sent=false و error خالی: متن را از گوشی بفرستید."""
    _mine(request, pk)
    return ok(job_actions.pickup_sms(request, _job(pk)))


# ---------- پکیج آماده، مثل دفعه قبل، یادداشت صوتی ----------

def _editable(request, pk):
    _mine(request, pk)
    visit = get_object_or_404(Visit.objects.select_related("motorcycle"), pk=pk)
    if job_actions.locked(request.user, visit):
        raise ApiError(403, "locked", job_actions.LOCKED_TEXT)
    return visit


@api(methods=("POST",))
def job_package(request, pk):
    """{"package": شناسه} همه ردیف‌های پکیج با قیمت امروز."""
    key = str(body(request).get("package", ""))
    with transaction.atomic():
        visit = _editable(request, pk)
        package = ServicePackage.objects.filter(pk=key, is_active=True).first() if key.isdigit() and len(key) < 12 else None
        if package is None:
            raise ApiError(404, "not_found", "این پکیج پیدا نشد.")
        lines, warnings = job_actions.add_package(request, visit, package)
    return ok({"job": S.job_full(request, _job(pk)), "added": len(lines), "warning": " ".join(warnings)}, status=201)


@api(methods=("POST",))
def job_repeat(request, pk):
    with transaction.atomic():
        source, lines, warnings = job_actions.repeat_last(request, _editable(request, pk))
        if source is None:
            raise ApiError(404, "not_found", "برای این موتور کار تحویل‌شده قبلی پیدا نشد.")
    return ok({"job": S.job_full(request, _job(pk)), "added": len(lines), "warning": " ".join(warnings)}, status=201)


@api(methods=("POST",))
def job_voices(request, pk):
    """فرم چندبخشی: audio (webm، ogg یا m4a) و seconds"""
    from ..photos import ERROR_NOT_AUDIO

    _mine(request, pk)
    visit = get_object_or_404(Visit, pk=pk)
    if visit.voices.count() >= job_actions.MAX_VOICES:
        raise ApiError(400, "too_many", "برای این کار ۲۰ یادداشت صوتی هست؛ قدیمی‌ها را حذف کنید.")
    if job_actions.add_voice(request, visit, request.FILES.get("audio"), request.POST.get("seconds")) is None:
        raise ApiError(400, "not_audio", ERROR_NOT_AUDIO)
    return ok({"job": S.job_full(request, _job(pk))}, status=201)


@api(methods=("GET", "DELETE"))
def voice(request, voice_id):
    from ..views_extra import voice_response

    item = get_object_or_404(JobVoice.objects.select_related("visit"), pk=voice_id)
    _mine(request, item.visit_id)
    if request.method == "DELETE":
        pk = item.visit_id
        job_actions.delete_voice(request, item)
        return ok({"job": S.job_full(request, _job(pk))})
    return voice_response(request, item)


# ---------- نوبت آنلاین، اسکن، خلاصه شب ----------

@api(methods=("POST",), need=("appointments",))
def appointment_status(request, pk):
    """{"status": "booked" | "cancelled"} برای درخواست آنلاین. sms=phone یعنی متن را از گوشی بفرستید."""
    appt = get_object_or_404(Appointment, pk=pk)
    status = str(body(request).get("status", ""))
    if status not in (Appointment.STATUS_BOOKED, Appointment.STATUS_CANCELLED):
        raise ApiError(400, "status", "وضعیت نوبت درست نیست.")
    result = booking.decide(request, appt, status)
    if result is None:
        raise ApiError(409, "decided", "این درخواست قبلاً تعیین تکلیف شده.")
    appt = Appointment.objects.select_related("customer").get(pk=pk)
    return ok({"appointment": S.appointment(appt), **result, "text": services.appointment_message(appt),
               "phone": appt.phone})


@api()
def scan_code(request):
    """?c=<متن QR یا بارکد> ← {"type": "bike" | "job" | "part" | "none", ...}"""
    from ..models import Motorcycle

    found = scan.resolve(request.user, request.GET.get("c", ""))
    if found["type"] == "bike":
        bike = Motorcycle.objects.select_related("customer").get(pk=found["id"])
        found.update(bike=S.bike(bike), customer=S.customer_brief(bike.customer), last=S.last_job(services.last_job_info(bike)))
        job = scan.job_for_bike(request.user, bike)
        found["open_job"] = job.pk if job and job.is_open else None
    return ok(found)


@api(owner=True)
def evening(request):
    """خلاصه امروز برای اعلان ساعت ۹ شب صاحب تعمیرگاه."""
    s = services.evening_summary()
    return ok({
        "day": S.d(s["day"]), "text": services.evening_text(s), "web_url": "/evening/",
        **{k: s[k] for k in ("intakes", "delivered", "received", "unpaid_total", "debtors", "debt_total", "cash_closed",
                             "inside", "left_behind", "tomorrow", "requests")},
        "unpaid": len(s["unpaid"]),
        "quiet": not (s["intakes"] or s["delivered"] or s["received"]),
    })


# ---------- مشتری‌ها ----------

@api(need=("customers",))
def customers(request):
    q = to_en_digits(request.GET.get("q", "")).strip()
    qs = Customer.objects.annotate(last_visit=Max("motorcycles__visits__date"))
    if q:
        cond = (Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(phone__contains=q)
                | Q(motorcycles__plate__icontains=q) | Q(motorcycles__model__icontains=q))
        phone = normalize_phone(q)
        if phone:
            cond |= Q(phone=phone)
        qs = qs.filter(cond).distinct()
    qs = qs.order_by("-last_visit", "-created_at").prefetch_related("motorcycles")

    def row(c):
        return {**S.customer_brief(c), "last_visit": S.d(c.last_visit),
                "bikes": [b.title or "موتور" for b in c.motorcycles.all()][:3]}

    return ok(_page(request, qs, row))


@api(need=("customers",))
def customer(request, pk):
    c = get_object_or_404(Customer, pk=pk)
    visits = visible_jobs(request.user, Visit.objects.filter(motorcycle__customer=c)).select_related(
        "motorcycle__customer", "technician")
    return ok({
        **S.customer_brief(c), "notes": c.notes, "bikes": [S.bike(b) for b in c.motorcycles.all()],
        "jobs": [S.job_brief(v, request.user) for v in visits.order_by("-date", "-id")[:50]],
        "balance": c.balance() if can(request.user, "prices") else None,
        "web_url": f"/customers/{c.pk}/",
    })


@api(need=("intake", "customers"))
def lookup(request):
    """برای فرم پذیرش: با موبایل (یا ?plate= پلاک)، مشتری قبلی و موتورهایش."""
    if "plate" in request.GET:
        # بدون دسترسی «مشتری‌ها» فقط پلاک کامل جواب می‌دهد
        found = services.bikes_by_plate(request.GET["plate"], exact=not can(request.user, "customers"))
        return ok({"found": bool(found), "valid": True,
                   "plates": [{"bike": S.bike(b), "customer": S.customer_brief(b.customer)} for b in found]})
    phone = normalize_phone(request.GET.get("phone", ""))
    if not phone:
        return ok({"found": False, "valid": False})
    c = Customer.objects.filter(phone=phone).prefetch_related("motorcycles").first()
    if not c:
        return ok({"found": False, "valid": True})
    return ok({"found": True, "valid": True, "customer": {**S.customer_brief(c), "first_name": c.first_name,
                                                          "last_name": c.last_name},
               "bikes": [{**S.bike(b), "last": S.last_job(services.last_job_info(b))} for b in c.motorcycles.all()]})


@api()
def parts(request):
    """فهرست قطعه (انبار، و انتخاب قطعه در کارت کار). قیمت فروش فقط با «مبلغ‌ها»."""
    q = to_en_digits(request.GET.get("q", "")).strip()
    qs = services.parts_with_stock().filter(is_active=True)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__iexact=q) | Q(fits__icontains=q))
    owner = is_owner(request.user)
    prices = can(request.user, "prices")
    return ok({"results": [
        {"id": p.pk, "name": p.name, "code": p.code, "price": p.sell_price if prices else None,
         "stock": float(p.stock), "unit": p.unit,
         **({"buy": p.buy_price} if owner else {})}
        for p in qs.order_by("name")[:40]
    ]})


@api()
def search(request):
    user = request.user
    results = services.search_all(request.GET.get("q", ""))
    if not results:
        return ok({"customers": [], "jobs": [], "bikes": [], "parts": []})
    customers_ok, prices = can(user, "customers"), can(user, "prices")
    return ok({
        "customers": [S.customer_brief(c) for c in results["customers"]] if customers_ok else [],
        "jobs": [S.job_brief(v, user) for v in results["jobs"] if job_visible(user, v)],
        "bikes": [{**S.bike(b), "customer": S.customer_brief(b.customer)} for b in results["bikes"]]
        if customers_ok else [],
        "parts": [{"id": p.pk, "name": p.name, "price": p.sell_price if prices else None, "stock": float(p.stock)}
                  for p in results["parts"]] if can(user, "parts") else [],
    })


# ---------- یادآوری‌ها ----------

@api(need=("reminders",))
def due(request):
    services.prepare_reminders()
    groups = services.pending_groups()
    return ok({
        "auto": sms.auto_send_enabled(),
        "reminders": [{
            "id": r.pk, "customer": S.customer_brief(r.customer), "bike": r.motorcycle.title or "موتور",
            "service": r.visit_item.service_type.name, "due": S.d(r.visit_item.next_due_date), "message": r.message,
            "status": r.status,
        } for r in groups],
        "recos": [{"id": r.pk, "customer": S.customer_brief(r.motorcycle.customer), "bike": r.motorcycle.title,
                   "text": r.description, "estimate": r.estimate, "message": services.recommendation_message(r)}
                  for r in services.recommendations_due(timezone.localdate())],
    })


@api(methods=("POST",), need=("reminders",))
def due_sent(request, pk):
    reminder = get_object_or_404(services.pending_reminders(), pk=pk)
    services.mark_group_sent(reminder, Reminder.CHANNEL_PHONE)
    return ok()


@api(methods=("POST",), need=("reminders",))
def due_send_all(request):
    if not sms.auto_send_enabled():
        raise ApiError(400, "sms_off", "پنل پیامک تنظیم نیست؛ از گوشی خودتان بفرستید.")
    sent, failed = services.send_pending_via_panel()
    return ok({"sent": sent, "failed": failed})


# ---------- صندوق، هزینه‌ها و بدهکاران (فقط مدیر) ----------

MAX_BOOK_ROWS = 400  # ردیف‌های یک ماه در اپ؛ بیشترش در نسخه وب


def _month_info(request):
    from ..views_money import _month

    m = _month(request)
    return m, {"label": m["label"], "offset": m["offset"], "prev": m["prev"], "next": m["next"]}


def _submission(data):
    try:
        return uuid.UUID(str(data.get("submission_id") or ""))
    except ValueError:
        return None


@api(methods=("GET", "POST"), owner=True)
def money(request):
    """?m=0|-1|… ماه شمسی، ?acc=cash|bank. POST: جابه‌جایی پول (kind, amount, date, account, note)."""
    if request.method == "POST":
        data = body(request)
        form = CashMoveForm(data)
        if not form.is_valid():
            raise invalid(form)
        move = money_actions.add_move(request, form, _submission(data))
        return ok({"id": move.pk}, status=201)
    month, info = _month_info(request)
    account = request.GET.get("acc")
    if account not in accounting.ACCOUNT_LABELS:
        account = None
    book = accounting.cashbook(month["start"], month["end"], account)
    today = accounting.day_summary()
    return ok({
        "balances": accounting.balances(), "today": today, "month": info, "account": account or "",
        "opening": book["opening"], "closing": book["closing"], "total_in": book["total_in"], "total_out": book["total_out"],
        "rows": [{
            "title": e.title, "sub": e.sub, "kind": e.kind, "date": S.d(e.date), "account": e.account,
            "account_label": e.account_label, "amount": e.amount, "balance": e.balance, "job": e.job or None,
            "move": e.order if e.kind == "move" else None, "web_url": e.url,
        } for e in book["rows"][:MAX_BOOK_ROWS]],
        "more": max(0, len(book["rows"]) - MAX_BOOK_ROWS),
        "closed_today": CashClosing.objects.filter(date=timezone.localdate()).exists(),
        "kinds": [{"code": c, "label": l} for c, l in CashMove.KIND_CHOICES],
    })


@api(methods=("DELETE",), owner=True)
def money_move(request, pk):
    money_actions.delete_move(request, get_object_or_404(CashMove, pk=pk))
    return ok()


@api(methods=("GET", "POST"), owner=True)
def money_close(request):
    """بستن صندوق امروز. GET: پول نقدی که باید در کشو باشد. POST: {counted, note} ← اختلاف."""
    today = timezone.localdate()
    if request.method == "POST":
        data = body(request)
        form = CashClosingForm(data)
        if not form.is_valid():
            raise invalid(form)
        closing = money_actions.close_cash(request, form, _submission(data))
        return ok({"expected": closing.expected, "counted": closing.counted, "difference": closing.difference}, status=201)
    expected = accounting.cash_expected(today)
    rows = accounting.cash_day_rows(today)
    flows = [e.amount for e in rows if e.kind != "closing"]
    closings = list(CashClosing.objects.all()[:10])
    return ok({
        "expected": expected, "opening": expected - sum(e.amount for e in rows),
        "cash_in": sum(a for a in flows if a > 0), "cash_out": -sum(a for a in flows if a < 0),
        "adjusted": sum(e.amount for e in rows if e.kind == "closing"),
        "closed_today": any(c.date == today for c in closings),
        "closings": [{"id": c.pk, "at": S.d(c.created_at), "expected": c.expected, "counted": c.counted,
                      "difference": c.difference, "note": c.note, "by": c.username} for c in closings],
    })


def _expense(e):
    return {"id": e.pk, "category": str(e.category), "amount": e.amount, "date": S.d(e.date), "account": e.account,
            "account_label": e.get_account_display(), "technician": str(e.technician) if e.technician_id else "",
            "note": e.note, "photo": f"/api/v1/expenses/{e.pk}/photo/" if e.photo else ""}


@api(methods=("GET", "POST"), owner=True)
def expenses(request):
    """هزینه‌های یک ماه (?m=). POST: JSON یا فرم چندبخشی با photo (عکس رسید)."""
    if request.method == "POST":
        data = body(request)
        form = ExpenseForm(data)
        if not form.is_valid():
            raise invalid(form)
        expense, created = money_actions.add_expense(request, form, _submission(data))
        photo, warning = request.FILES.get("photo"), ""
        if created and photo and not set_photo(expense, photo):
            warning = "هزینه ثبت شد ولی " + ERROR_NOT_IMAGE
        return ok({"id": expense.pk, "warning": warning}, status=201)
    month, info = _month_info(request)
    rows = Expense.objects.filter(date__gte=month["start"], date__lte=month["end"]).select_related("category", "technician")
    by_category = accounting.expenses_by_category(month["start"], month["end"])
    return ok({
        "month": info, "total": sum(c["amount"] for c in by_category), "by_category": by_category,
        "rows": [_expense(e) for e in rows[:MAX_BOOK_ROWS]], "more": max(0, len(rows) - MAX_BOOK_ROWS),
        "categories": [{"id": c.pk, "name": c.name} for c in ExpenseCategory.objects.filter(is_active=True)],
        "technicians": [{"id": t.pk, "name": t.name} for t in Technician.objects.filter(is_active=True)],
    })


@api(methods=("DELETE",), owner=True)
def expense(request, pk):
    money_actions.delete_expense(request, get_object_or_404(Expense.objects.select_related("category"), pk=pk))
    return ok()


@api(owner=True)
def expense_photo(request, pk):
    return _image(get_object_or_404(Expense, pk=pk).photo)


@api(owner=True)
def debtors(request):
    """بدهکاران و کارهای تسویه‌نشده هر کدام (برای «دریافت پول» از همین صفحه)."""
    shop = ShopSettings.load()
    rows = services.debtors()
    unpaid = {}
    visits = (Visit.objects.filter(status=Visit.STATUS_DELIVERED).annotate(got=Coalesce(Sum("payments__amount"), 0))
              .filter(total_price__gt=F("got")).select_related("motorcycle").order_by("date", "id"))
    for v in visits:
        unpaid.setdefault(v.motorcycle.customer_id, []).append(
            {"id": v.pk, "no": v.no, "date": S.d(v.date), "bike": v.motorcycle.title or "موتور",
             "balance": v.total_price - v.got})
    return ok({"total": sum(b for _, b in rows), "results": [
        {"customer": S.customer_brief(c), "balance": b, "message": services.debt_message(c, b, shop),
         "jobs": unpaid.get(c.pk, [])} for c, b in rows]})


# ---------- خبرهای تازه (برای اعلان گوشی، هر ۱۵ دقیقه) ----------

@api()
def events(request):
    """از ?since= (ISO) به بعد: مشتری‌هایی که برآورد را با لینک تأیید کردند. حداکثر ۷ روز عقب."""
    now = timezone.now()
    try:
        since = datetime.datetime.fromisoformat(request.GET.get("since", "").replace("Z", "+00:00"))
        if timezone.is_naive(since):
            since = timezone.make_aware(since)
    except ValueError:
        since = now - datetime.timedelta(hours=1)
    since = max(since, now - datetime.timedelta(days=7))
    approved = (visible_jobs(request.user, Visit.objects.filter(approved_at__gt=since))
                .select_related("motorcycle__customer", "technician").order_by("approved_at")[:20])
    requests = booking.pending_requests().filter(created_at__gt=since)[:20] if can(request.user, "appointments") else []
    return ok({"now": now.isoformat(),
               "approvals": [{**S.job_brief(v, request.user), "at": S.d(v.approved_at)} for v in approved],
               "requests": [S.appointment(a) for a in requests]})


# ---------- دستگاه‌های واردشده ----------

def _devices_for(user):
    qs = ApiToken.objects.select_related("user").order_by("-last_used_at", "-created_at")
    return qs if is_owner(user) else qs.filter(user=user)


@api()
def devices(request):
    """مدیر همه گوشی‌های واردشده را می‌بیند؛ شاگرد فقط گوشی‌های خودش."""
    return ok({"devices": [{
        "id": t.pk, "user": t.user.get_full_name() or t.user.username, "device": t.device or "اپ اندروید",
        "created": S.d(t.created_at), "last_used": S.d(t.last_used_at), "current": t.pk == request.api_token.pk,
    } for t in _devices_for(request.user)]})


@api(methods=("DELETE",))
def device(request, pk):
    token = get_object_or_404(_devices_for(request.user), pk=pk)
    name = f"{token.device or 'اپ اندروید'} ({token.user.get_full_name() or token.user.username})"
    token.delete()
    activity.record(request, activity.LOGIN, f"خروج گوشی از اپ: {name}", sensitive=True)
    return ok()


# ---------- نسخه اپ ----------

def app_info(request):
    """بدون ورود: آخرین نسخه اپ و لینک دانلود (روی سایت هم کار می‌کند)."""
    from django.http import JsonResponse

    info = {**sitecfg.app_release(), **sitecfg.app_checksum()}
    return JsonResponse({"api": API_VERSION, "min_app": MIN_APP_VERSION, **info},
                        json_dumps_params={"ensure_ascii": False})
