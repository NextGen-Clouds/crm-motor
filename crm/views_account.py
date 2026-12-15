"""
داخل هر تعمیرگاه: صفحه «اشتراک و تمدید» و ورود خودکار بعد از ثبت‌نام.

اطلاعات اشتراک و درخواست‌های تمدید در دیتابیس پلتفرم است (tenancy.PLATFORM)؛ این‌جا فقط با
tenancy.using(PLATFORM) خوانده و نوشته می‌شود و هیچ اطلاعاتی از تعمیرگاه به آن‌جا نمی‌رود جز درخواست تمدید.
"""
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render

from . import activity, sitecfg, subscription, tenancy
from .auth import remember_shop
from .forms import JalaliDateField
from .models import Plan, RenewalRequest, ShopAccount
from .permissions import is_owner

WELCOME_TTL = 10 * 60


def welcome_key(slug, token):
    return f"welcome:{slug}:{token}"


def welcome(request, token):
    """لینک یک‌بارمصرف بعد از ثبت‌نام: صاحب تعمیرگاه بدون زدن رمز وارد می‌شود."""
    slug = getattr(request, "tenant", None)
    if not slug or not token.replace("-", "").replace("_", "").isalnum():
        raise Http404
    key = welcome_key(slug, token)
    username = cache.get(key)
    cache.delete(key)
    user = User.objects.filter(username=username, is_active=True).first() if username else None
    if user is None:
        messages.info(request, "این لینک دیگر معتبر نیست. با نام کاربری و رمز وارد شوید.")
        return redirect("login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, "خوش آمدید! تعمیرگاه شما آماده است. از «تنظیمات» شروع کنید.")
    response = redirect("crm:settings")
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
    with tenancy.using(tenancy.PLATFORM):
        acc = ShopAccount.objects.filter(slug=slug).first()
        plans = list(Plan.objects.filter(is_active=True))
        renewals = list(acc.renewals.all()[:10]) if acc else []
    if acc is None:
        return render(request, "crm/account.html", {"no_account": True})
    form = None
    if request.method == "POST":
        if not owner:
            raise Http404
        form = RenewalForm(request.POST, plans)
        if any(r.status == RenewalRequest.PENDING for r in renewals):
            messages.info(request, "یک درخواست تمدید منتظر تأیید دارید؛ کمی صبر کنید.")
            return redirect("crm:account")
        if form.is_valid():
            d = form.cleaned
            with tenancy.using(tenancy.PLATFORM):
                RenewalRequest.objects.create(
                    account=ShopAccount.objects.get(pk=acc.pk), plan_name=d["plan"].name, months=d["plan"].months,
                    amount=d["plan"].price, ref_code=d["ref_code"], payer=d["payer"], paid_on=d["paid_on"],
                    requested_by=request.user.get_username(),
                )
            activity.record(request, activity.SETTINGS, f"درخواست تمدید اشتراک پیستون: {d['plan'].name}",
                            amount=d["plan"].price)
            messages.success(request, "درخواست تمدید ثبت شد. بعد از تأیید واریز، اشتراک خودکار تمدید می‌شود.")
            return redirect("crm:account")
    return render(request, "crm/account.html", {
        "acc": acc, "state": state, "plans": plans, "renewals": renewals, "owner": owner, "form": form,
        "billing": sitecfg.billing(), "pending": any(r.status == RenewalRequest.PENDING for r in renewals),
        "grace_days": subscription.GRACE_DAYS,
    })
