"""صفحه معرفی پیستون: امکانات، آموزش، تعرفه، سؤال‌ها و تماس."""
import re
from fractions import Fraction

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from . import guides, ratings, seo, sitecfg, sms, subscription, tenancy
from .auth import SHOP_COOKIE
from .utils import normalize_phone, to_en_digits

# (آیکون، عنوان، توضیح کوتاه، تازه؟)
FEATURES = [
    ("wrench", "کارت کار با عکس", "ایراد، قطعه، اجرت و عکس قبل و بعد؛ همه روی یک کارت.", False),
    ("bell", "یادآوری سرویس", "وقت سرویس بعدی را از روی کیلومتر و استفادهٔ روزانه حساب می‌کند.", False),
    ("calendar", "نوبت آنلاین", "مشتری از لینک شما روز و ساعت را انتخاب می‌کند؛ شما فقط تأیید می‌کنید.", True),
    ("qr", "اسکن با دوربین", "برچسب روی موتور سابقه‌اش را باز می‌کند؛ بارکد قطعه هم اسکن می‌شود.", True),
    ("layers", "پکیج آماده", "«سرویس کامل» را بزنید تا همهٔ اجرت‌ها و قطعه‌هایش یک‌جا ثبت شود.", True),
    ("mic", "یادداشت صوتی", "به‌جای تایپ، روی کارت کار حرف بزنید و صدایتان را نگه دارید.", True),
    ("moon", "خلاصهٔ شب", "دریافتی امروز، موتورهای جامانده و نوبت‌های فردا در یک نگاه.", True),
    ("box", "انبار و فروش قطعه", "با هر کار یا فروش، موجودی کم می‌شود و قطعهٔ رو به اتمام را می‌بینید.", False),
    ("wallet", "صندوق و سود ماهانه", "کسری صندوق، هزینه‌ها، پورسانت و سود ماه را بدون دفتر ببینید.", False),
    ("users", "دسترسی شاگرد و پذیرش", "شاگرد فقط کار و سهم خودش را می‌بیند؛ نه مبلغ‌ها و نه مشتری‌ها.", False),
    ("file", "رسید و فاکتور رسمی", "رسید پذیرش یا فاکتور رسمی را چاپ کنید یا برای مشتری بفرستید.", False),
    ("shield", "گارانتی و برگشتی", "مهلت گارانتی را با تاریخ و کیلومتر تعیین کنید و برگشتی‌ها را جدا ببینید.", False),
]

STEPS = [
    ("bike", "پذیرش موتور", "با شمارهٔ موبایل، موتور مشتری را پیدا کنید. کیلومتر و ایرادهای امروز را بنویسید."),
    ("send", "تأیید هزینه", "قطعه و اجرت را ثبت کنید. مشتری با لینک پیگیری، هزینه را می‌بیند و تأیید می‌کند."),
    ("receipt", "تحویل و تسویه", "دریافت نقدی یا کارتی را ثبت کنید، رسید بدهید و وضعیت موتور را به «تحویل‌شده» تغییر دهید."),
]
TOUR = [
    ("job", "کارت کار", "هر موتور، از پذیرش تا تحویل", [
        "وضعیت موتور را با یک لمس عوض کنید.",
        "اجرت و قطعه را روی همان کارت ثبت کنید.",
        "رسید، فاکتور رسمی و لینک پیگیری آماده است.",
    ]),
    ("booking", "نوبت آنلاین", "مشتری خودش نوبت می‌گیرد", [
        "لینک نوبت را در اینستاگرام یا واتساپ بگذارید.",
        "مشتری روز و ساعت خالی را انتخاب می‌کند.",
        "تا شما تأیید نکنید، نوبتی قطعی نمی‌شود.",
    ]),
    ("due", "یادآوری", "نوبت سرویس کدام موتور رسیده؟", [
        "فهرست سرویس‌های سررسیدشده آماده است.",
        "با اعتبار پیامک یا از گوشی خودتان یادآوری کنید.",
        "ببینید چند مشتری بعد از پیامک برگشته‌اند.",
    ]),
    ("close", "صندوق", "صندوق را آخر شب ببندید", [
        "پول داخل کشو را با حساب برنامه مقایسه کنید.",
        "هزینه‌ها، پورسانت تعمیرکار و سود ماه را ببینید.",
        "معلوم است هر دریافت را چه کسی ثبت کرده.",
    ]),
    ("dashboard", "داشبورد", "امروز در تعمیرگاه چه خبر است؟", [
        "موتورهای در حال تعمیر و آمادهٔ تحویل را ببینید.",
        "دریافتی امروز و موجودی صندوق جلوی چشم شماست.",
        "قطعات رو به اتمام و یادآوری‌های عقب‌افتاده را پیدا کنید.",
    ]),
]
LESSONS = [
    ("3-1-paziresh", "پذیرش موتور در ۳۰ ثانیه"),
    ("3-2-bastan", "بستن صندوق آخر شب"),
    ("3-3-garanti", "ثبت برگشتی گارانتی"),
]

PRICING_FAQ = [
    ("چطور اشتراکم را تمدید کنم؟", "در بخش «اشتراک» برنامه، مدت را انتخاب کنید و آنلاین پرداخت کنید؛ اشتراک همان لحظه تمدید می‌شود. کارت‌به‌کارت هم ممکن است: کد پیگیری را ثبت کنید و بعد از تأیید واریز، اشتراک تمدید می‌شود."),
    ("اگر تمدید نکنم، اطلاعاتم پاک می‌شود؟", "خیر. بعد از پایان مهلت تمدید، دسترسی به برنامه تا زمان تمدید محدود می‌شود و اطلاعات تعمیرگاه باقی می‌ماند."),
    ("برای پیامک حتماً باید اعتبار بخرم؟", "اعتبار برای ارسال خودکار پیامک است و با هر مبلغی از داخل برنامه شارژ می‌شود. بدون اعتبار هم می‌توانید پیامک‌های آماده را از گوشی خودتان بفرستید."),
    ("چطور از اطلاعاتم نسخهٔ پشتیبان بگیرم؟", "مدیر تعمیرگاه می‌تواند از قسمت «پشتیبان» در تنظیمات، نسخهٔ پایگاه داده را دانلود کند."),
]
FAQ = [
    ("باید چیزی نصب کنم؟", "خیر. پیستون در مرورگر گوشی و کامپیوتر باز می‌شود. می‌توانید میان‌برش را به صفحهٔ اصلی گوشی اضافه کنید."),
    ("شاگرد مبلغ‌ها و مشتری‌ها را می‌بیند؟", "خیر. شاگرد فقط کارهای خودش و سهم خودش را می‌بیند؛ مبلغ‌ها، تعداد و فهرست مشتری‌ها و شمارهٔ موبایل‌ها برایش بسته است. برای مسئول پذیرش هم خودتان تعیین می‌کنید کدام بخش‌ها باز باشد. صندوق، سود و قیمت خرید فقط برای مدیر است."),
    ("پیامک چطور حساب می‌شود؟", "برای ارسال خودکار، کیف پول پیامک را از داخل برنامه با هر مبلغی که خواستید آنلاین شارژ کنید. بدون اعتبار هم می‌توانید پیامک‌های آماده را از گوشی خودتان بفرستید."),
    ("می‌توانم از اطلاعاتم نسخهٔ پشتیبان بگیرم؟", "بله. هر تعمیرگاه پایگاه دادهٔ جداگانه دارد. مدیر می‌تواند از بخش پشتیبان در تنظیمات، نسخهٔ پایگاه داده را دانلود کند."),
]


# «بدون پیستون / با پیستون»: کوتاه و از زبان خود تعمیرکار
COMPARE = [
    ("دفتر را ورق بزنید ببینید دفعهٔ قبل چه کاری شد", "سابقهٔ موتور با پلاک، موبایل یا اسکن برچسب"),
    ("مشتری مدام زنگ بزند «موتورم آماده شد؟»", "پیامک «آماده تحویل» با لینک فاکتور"),
    ("آخر شب، پول دخل با حساب جور درنیاید", "بستن صندوق در یک دقیقه و سود ماه"),
    ("یادتان برود وقت سرویس بعدی کیست", "یادآوری سرویس، خودکار و به‌موقع"),
]


def _sms_samples():
    """نمونه پیامک‌های صفحه اصلی از خود الگوهای تأییدشده ساخته می‌شود تا با پیامک واقعی فرق نکند."""
    name, bike, shop, code = "آقای علی جعفری", "هوندا ۱۲۵", "تعمیرگاه نمونه", "k7Qm2x"
    out = []
    for tag, at, kind, args in [
        ("پذیرش", "۱۰:۱۲", "intake", [name, bike, shop, "۱۲۴", code]),
        ("آماده تحویل", "۱۶:۴۰", "ready", [name, bike, "۸۵۰٬۰۰۰", code, shop]),
        ("یادآوری سرویس", "۲ ماه بعد", "reminder", [name, "تعویض روغن موتور", bike, "۴۸۲", shop]),
    ]:
        # لینک چپ‌به‌راست است؛ بدون bdi وسط متن فارسی جابه‌جا دیده می‌شود
        lines = [re.sub(r"(\S+/j/\w+)", r'<bdi class="lnk" dir="ltr">\1</bdi>', escape(line))
                 for line in sms.render_pattern(kind, args).split("\n")]
        out.append((tag, at, mark_safe("<br>".join(lines))))
    return out


def _contact():
    return sitecfg.contact_links()


def _billing_ctx():
    from . import signup

    billing = sitecfg.billing()
    return {"trial_days": billing["trial_days"], "signup_open": signup.signup_open()}


def _plans():
    from .models import Plan

    if tenancy.current() != tenancy.PLATFORM:
        return []
    return subscription.plan_options(list(Plan.objects.filter(is_active=True)))


def _best_plan_id(plans):
    """پلنی که هزینه ماهانه‌اش از همه کمتر است؛ فقط وقتی واقعاً یکی باشد."""
    # Compare exact monthly rates independently of display order and rounding.
    rates = {p.pk: Fraction(p.price, p.months) for p in plans if p.months}
    if len(rates) > 1:
        lowest = min(rates.values())
        winners = [pk for pk, rate in rates.items() if rate == lowest]
        if len(winners) == 1:
            return winners[0]
    return None


def _faq():
    """سؤال‌ها؛ اپ اندروید فقط وقتی در پنل منتشر شده گفته می‌شود."""
    if sitecfg.app_file() is None:
        return FAQ
    (question, answer), *rest = FAQ
    return [(question, answer + " اگر گوشی‌تان اندروید است، اپ پیستون را هم می‌توانید از همین سایت دانلود کنید."), *rest]


def home(request):
    contact = _contact()
    proof = ratings.site_summary()
    plans = _plans()
    return render(request, "site/index.html", {
        **_billing_ctx(),
        "features": FEATURES, "lessons": LESSONS, "faq": (questions := _faq()), "contact": contact, "steps": STEPS, "tour": TOUR,
        "has_contact": any(contact[k] for k in ("whatsapp", "instagram", "phone", "email", "telegram")),
        "app_url": settings.APP_URL, "demo_url": _demo_url(request), "proof": proof,
        "compare": COMPARE, "guides": guides.GUIDES[:3], "sms_samples": _sms_samples(),
        "plans": plans, "best_plan_id": _best_plan_id(plans), "sms_unit": sitecfg.sms_price()["unit"],
        "ld": seo.ld(seo.organization(request, contact), seo.website(request),
                     seo.software(request, plans, proof), seo.faq(questions)),
    })


def _demo_url(request):
    """آدرس «دموی زنده» (ورود بدون رمز به تعمیرگاه نمونه) یا خالی اگر دمو نیست."""
    if not settings.TENANT_DOMAIN or not tenancy.exists(tenancy.DEMO):
        return ""
    return f"{request.scheme}://{tenancy.host_for(tenancy.DEMO)}/try/"


def demo(request):
    """pistonlabs.ir/demo/ : لینک کوتاه دمو برای اینستاگرام و پیام‌ها."""
    url = _demo_url(request)
    return redirect(url or "/register/")


def robots(request):
    return seo.robots(request)


def sitemap(request):
    return seo.sitemap(request)


def guide_index(request):
    """pistonlabs.ir/guide/ : همه مقاله‌های راهنمای تعمیرگاه."""
    return render(request, "site/guide_index.html", {
        **_billing_ctx(), "contact": _contact(), "guides": guides.GUIDES,
        "ld": seo.ld(seo.breadcrumbs(request, ("پیستون", "/"), ("راهنمای تعمیرگاه", "/guide/")), {
            "@context": "https://schema.org", "@type": "CollectionPage", "name": "راهنمای تعمیرگاه موتور",
            "url": seo.absolute(request, "/guide/"), "inLanguage": "fa-IR",
            "hasPart": [{"@type": "Article", "headline": g["title"], "url": seo.absolute(request, f"/guide/{g['slug']}/")}
                        for g in guides.GUIDES],
        }),
    })


def guide_detail(request, slug):
    guide = guides.get(slug)
    if guide is None:
        raise Http404
    return render(request, f"site/guides/{slug}.html", {
        **_billing_ctx(), "contact": _contact(), "guide": guide, "related": guides.related(slug),
        "demo_url": _demo_url(request),
        "ld": seo.ld(seo.article(request, guide), seo.breadcrumbs(
            request, ("پیستون", "/"), ("راهنمای تعمیرگاه", "/guide/"), (guide["title"], f"/guide/{slug}/"))),
    })


def _shop_target(request, raw):
    """آدرس ورود تعمیرگاهی که کاربر نوشته (kavir-javadieh یا آدرس کامل)؛ None اگر نیست."""
    s = (raw or "").strip().lower().translate(sitecfg.PERSIAN_DIGITS)
    s = re.sub(r"^[a-z]+://", "", s).split("/", 1)[0].split(":", 1)[0]
    domain = settings.TENANT_DOMAIN
    if domain and s.endswith("." + domain):
        s = s[: -len(domain) - 1]
    if not s:
        return None
    if s == tenancy.main_slug() and settings.APP_URL:
        return settings.APP_URL + "/login/"
    slug = tenancy.resolve(s) if domain else None
    if slug:
        return f"{request.scheme}://{tenancy.host_for(slug)}/login/"
    return None


def _shops_for_phone(request, phone):
    from .models import ShopAccount

    if tenancy.current() != tenancy.PLATFORM:
        return []
    out = []
    for slug, name in ShopAccount.objects.filter(phone=phone).values_list("slug", "shop_name"):
        if tenancy.exists(slug) and not tenancy.is_disabled(slug):
            out.append({"slug": slug, "name": name, "host": tenancy.host_for(slug),
                        "url": f"{request.scheme}://{tenancy.host_for(slug)}/login/"})
    return out


def _shop_name(slug):
    try:
        with tenancy.using(None if slug == tenancy.main_slug() else slug):
            from .models import ShopSettings

            return ShopSettings.objects.filter(pk=1).values_list("name", flat=True).first() or ""
    except Exception:  # noqa: BLE001
        return ""


@never_cache
@sensitive_post_parameters("shop")
def shop_login(request):
    """ورود مرکزی: آدرس تعمیرگاه را می‌پرسد و به صفحه ورود همان تعمیرگاه می‌برد."""
    source = request.POST if request.method == "POST" else request.GET
    value = source.get("shop", "").strip()
    error, found = "", []
    # آدرس‌هایی که بخشی از نامشان عدد است، شماره موبایل نیستند.
    phone = normalize_phone(value) if re.fullmatch(r"\+?[0-9 ()\-]+", to_en_digits(value)) else None
    if phone:
        # شماره موبایل مدیر به جای آدرس (برای کسی که آدرس تعمیرگاهش را یادش نیست). فقط آدرس نشان داده می‌شود؛
        # ورود همچنان رمز می‌خواهد.
        found = _shops_for_phone(request, phone)
        if len(found) == 1:
            return redirect(found[0]["url"])
        if not found:
            error = "با این شماره تعمیرگاهی پیدا نشد. آدرس تعمیرگاه را بنویسید یا ثبت‌نام کنید."
    elif value:
        target = _shop_target(request, value)
        if target:
            return redirect(target)
        error = "تعمیرگاهی با این آدرس پیدا نشد. آدرس را از مدیر تعمیرگاه بپرسید."
    remembered = None
    saved = request.COOKIES.get(SHOP_COOKIE, "")
    if saved and not value:
        target = _shop_target(request, saved)
        if target:
            saved = tenancy.resolve(saved) or saved
            remembered = {"slug": saved, "name": _shop_name(saved), "url": target,
                          "host": target.split("://", 1)[-1].split("/", 1)[0]}
    return render(request, "site/login.html", {
        "value": value, "error": error, "remembered": remembered, "found": found, **_billing_ctx(),
        "domain": settings.TENANT_DOMAIN, "contact": _contact(),
    })


def pricing(request):
    plans = _plans()
    return render(request, "site/pricing.html", {
        **_billing_ctx(), "plans": plans, "best_plan_id": _best_plan_id(plans),
        "sms_unit": sitecfg.sms_price()["unit"], "contact": _contact(), "faq": PRICING_FAQ,
        "ld": seo.ld(seo.faq(PRICING_FAQ), seo.breadcrumbs(request, ("پیستون", "/"), ("تعرفه‌ها", "/pricing/"))),
    })


def cache_has_code(request, phone):
    """کد قبلی هنوز معتبر است؟ (اگر ارسال دوباره رد شد، شاید همان کد قبلی رسیده باشد)"""
    from django.core.cache import cache

    from . import otp

    return cache.get(otp._key(request, "signup-code", phone)) is not None


def _finish_signup(request, holder):
    """تعمیرگاه را می‌سازد. خروجی: (پاسخ موفق، None) یا (None، پیام خطا)."""
    from django.core.management.base import CommandError

    from . import activity, signup

    try:
        slug, token = signup.create_shop(holder)
    except signup.SignupConflict as exc:
        return None, str(exc)
    except Exception as exc:  # noqa: BLE001 - نیمه‌کاره نماند
        import logging

        logging.getLogger("crm.signup").exception("ثبت‌نام %s نشد", holder.cleaned_data.get("slug"))
        return None, ("ساخت تعمیرگاه نشد. چند دقیقه بعد دوباره امتحان کنید." if not isinstance(exc, CommandError)
                      else "این آدرس همین حالا گرفته شد؛ یکی دیگر انتخاب کنید.")
    d = holder.cleaned_data
    activity.record(request, activity.SETTINGS, f"ثبت‌نام تعمیرگاه تازه: «{d['shop_name']}» ({tenancy.host_for(slug)})")
    # اول همین‌جا (pistonlabs.ir که برایش باز شده) بگوییم تعمیرگاه ساخته شد؛ اگر آدرس تازه باز نشد
    # (مثلاً با فیلترشکن)، کاربر فکر نکند ثبت‌نام نشده و دوباره تعمیرگاه نسازد.
    request.session["signup_done"] = {"slug": slug, "token": token, "name": d["shop_name"], "phone": d["phone"]}
    return redirect("site_register_done"), None


@never_cache
@sensitive_post_parameters("password", "code")
def register(request):
    from . import otp, rewards, signup

    if not signup.signup_open():
        return render(request, "site/register.html", {"closed": True, "contact": _contact(), **_billing_ctx()}, status=200)

    ip = signup.form_ip(request)
    # کد معرف: از لینک ?ref=... (و تا ۳۰ روز در کوکی، اگر اول سایت را گشت)
    ref_code = (request.GET.get("ref") or request.COOKIES.get(rewards.REF_COOKIE) or "").strip().lower()[:30]
    referrer = rewards.referrer_for(ref_code) if ref_code else None
    ctx = {"domain": settings.TENANT_DOMAIN, "contact": _contact(), **_billing_ctx(), "referrer": referrer,
           "friend_days": sitecfg.rewards()["friend_days"]}

    # مرحله ۲: کد پیامکی
    if request.method == "POST" and request.POST.get("step") == "verify":
        pid = request.session.get("signup_pid")
        pending = signup.load_pending(pid)
        if pending is None:
            return render(request, "site/register.html", {
                **ctx, "form": signup.SignupForm(ip=ip),
                "form_notice": "مهلت تأیید تمام شد (۱۵ دقیقه). فرم را دوباره پر کنید."})
        phone = pending["data"]["phone"]
        action = request.POST.get("action", "verify")
        if action == "edit":
            signup.drop_pending(pid)
            request.session.pop("signup_pid", None)
            initial = {k: v for k, v in pending["data"].items() if k in signup.SignupForm.base_fields and k != "password"}
            return render(request, "site/register.html", {**ctx, "form": signup.SignupForm(ip=ip, initial=initial)})
        verify = {"phone": phone}
        if action == "resend":
            sent, message = otp.send_signup_code(request, phone)
            if sent:
                verify["message"] = "کد تازه فرستاده شد."
            else:
                verify.update(error=message, failed=not cache_has_code(request, phone))
        else:
            problem = otp.check_signup_code(request, phone, request.POST.get("code"))
            if not problem:
                response, problem = _finish_signup(request, signup.Verified(pending))
                if response is not None:
                    signup.drop_pending(pid)
                    request.session.pop("signup_pid", None)
                    return response
            verify["error"] = problem
        return render(request, "site/register.html", {**ctx, "otp_step": verify})

    initial = {"ref": referrer.slug if referrer else ""}
    form = signup.SignupForm(request.POST or None, ip=ip, initial=initial)
    if request.method == "POST" and form.is_valid():
        if signup.verify_needed():
            # مرحله ۱ درست بود: کد به همان موبایل؛ تعمیرگاه فقط بعد از کد درست ساخته می‌شود
            signup.drop_pending(request.session.get("signup_pid"))
            request.session["signup_pid"] = signup.save_pending(form)
            phone = form.cleaned_data["phone"]
            sent, message = otp.send_signup_code(request, phone)
            return render(request, "site/register.html",
                          {**ctx, "otp_step": {"phone": phone, "failed": not sent, "error": message}})
        response, problem = _finish_signup(request, form)
        if response is not None:
            return response
        form.add_error(None, problem)
    response = render(request, "site/register.html", {**ctx, "form": form})
    if referrer and request.GET.get("ref"):
        response.set_cookie(rewards.REF_COOKIE, referrer.slug, max_age=rewards.REF_COOKIE_DAYS * 86400,
                            samesite="Lax", secure=request.is_secure(), httponly=True)
    return response


def referral_link(request, code):
    """pistonlabs.ir/r/<آدرس تعمیرگاه>/ : لینک کوتاه معرفی برای پیام و استوری."""
    return redirect(f"/register/?ref={code.lower()}")


@never_cache
def register_done(request):
    """«تعمیرگاه شما ساخته شد»، روی همان دامنه‌ای که ثبت‌نام در آن انجام شد."""
    done = request.session.get("signup_done")
    if not done or not tenancy.exists(done.get("slug", "")):
        return redirect("site_register")
    from django.core.cache import cache

    from .views_account import welcome_key

    host = tenancy.host_for(done["slug"])
    available = cache.get(welcome_key(done["slug"], done["token"])) is not None
    return render(request, "site/register_done.html", {
        **done, "host": host, "welcome_url": f"{request.scheme}://{host}/welcome/{done['token']}/" if available else "",
        "login_url": f"{request.scheme}://{host}/login/", "contact": _contact(), **_billing_ctx(),
    })


def register_check(request):
    """بررسی زنده آدرس در فرم ثبت‌نام."""
    from django.http import JsonResponse

    from . import signup

    if not signup.signup_open():
        return JsonResponse({"ok": False, "error": "ثبت‌نام بسته است."})
    slug = (request.GET.get("slug") or "").strip().lower()[:40].translate(sitecfg.PERSIAN_DIGITS)
    problem = signup.slug_problem(slug)
    return JsonResponse({"ok": not problem, "error": problem, "host": tenancy.host_for(slug) if not problem else ""})


def short_link(request, code):
    """pistonlabs.ir/j/<کد> (لینک کوتاه پیامک) → صفحه همان کار در تعمیرگاه خودش."""
    from . import shortlinks

    found = shortlinks.target(code)
    if not found:
        raise Http404
    slug, token = found
    host = tenancy.host_for(slug) if slug else tenancy.main_host()
    if not host:
        raise Http404
    return redirect(f"{request.scheme}://{host}/j/{token}/")


def to_app(request):
    # «pistonlabs.ir/terms» بدون / آخر: صفحه خود سایت است، نه تعمیرگاه اصلی (APPEND_SLASH این‌جا کار نمی‌کند،
    # چون همین مسیر همه‌چیز را می‌گیرد)
    if not request.path.endswith("/"):
        from django.urls import Resolver404, resolve

        try:
            match = resolve(request.path + "/", urlconf=getattr(request, "urlconf", None))
        except Resolver404:
            match = None
        if match is not None and match.func is not to_app:
            query = request.META.get("QUERY_STRING", "")
            return redirect(request.path + "/" + (f"?{query}" if query else ""), permanent=True)
    if not settings.APP_URL:
        raise Http404
    return redirect(settings.APP_URL + request.get_full_path())


@never_cache
def pay_go(request, code):
    """رفتن به بانک از روی دامنه اصلی سایت (زرین‌پال Referer را با دامنه ثبت‌شده مقایسه می‌کند)."""
    import datetime

    from django.utils import timezone

    from . import payments
    from .models import OnlinePayment

    if tenancy.current() != tenancy.PLATFORM or not re.fullmatch(r"[A-Za-z0-9_-]{16,32}", code):
        raise Http404
    pay = OnlinePayment.objects.filter(code=code).first()
    fresh = pay is not None and pay.created_at >= timezone.now() - datetime.timedelta(minutes=30)
    if pay is None or pay.status != OnlinePayment.PENDING or not pay.token or not fresh:
        if pay is None:
            raise Http404
        return redirect(f"/pay/back/{pay.code}/")
    response = render(request, "site/pay_go.html", {"url": payments.gateway_url(pay), "pay": pay})
    # فقط نشانی اصلی سایت به بانک برسد (نه مسیر و نه زیردامنه)؛ بقیه سایت همان same-origin پیش‌فرض است
    response["Referrer-Policy"] = "origin"
    return response


@never_cache
def pay_back(request, code):
    """برگشت از درگاه پرداخت (زرین‌پال/زیبال). استعلام سرور به سرور؛ پارامترهای آدرس فقط شناسه‌اند."""
    from . import payments

    if tenancy.current() != tenancy.PLATFORM or not re.fullmatch(r"[A-Za-z0-9_-]{16,32}", code):
        raise Http404
    pay = payments.finish(code, request.GET)
    if pay is None:
        raise Http404
    test = pay.account_id is None or pay.sandbox
    back_url = ""
    if pay.account_id is None:
        back_url = "/panel/payment/"
    elif tenancy.exists(pay.account.slug):
        page = "/wallet/" if pay.kind == "sms" else "/account/"
        back_url = f"{request.scheme}://{tenancy.host_for(pay.account.slug)}{page}"
    return render(request, "site/pay_result.html", {"pay": pay, "test": test, "back_url": back_url, "contact": _contact()})


def terms(request):
    """قوانین، بازگشت وجه و حریم خصوصی (درگاه پرداخت و اینماد این صفحه را می‌خواهند)."""
    return render(request, "site/terms.html", {**_billing_ctx(), "contact": _contact()})


def agreement_page(request):
    """قرارداد استفاده؛ در ثبت‌نام تیکش اجباری است."""
    from . import agreement

    return render(request, "site/agreement.html", {**_billing_ctx(), "contact": _contact(),
                                                   "version": agreement.VERSION, "date": agreement.DATE})


def contact_page(request):
    """درباره ما و تماس."""
    return render(request, "site/contact.html", {**_billing_ctx(), "contact": _contact()})


def app_page(request):
    """pistonlabs.ir/app/ : دانلود اپ اندروید پیستون."""
    from .views_extra import qr_svg

    path = sitecfg.app_file()
    return render(request, "site/app.html", {
        **_billing_ctx(), "contact": _contact(), "app": sitecfg.app_release(), "published": path is not None,
        "size_mb": round(path.stat().st_size / 1048576, 1) if path else 0,
        # ?get=1 روی گوشی اندروید: دانلود شروع می‌شود و راه نصب همان بالا دیده می‌شود
        "start": path is not None and "get" in request.GET and "Android" in request.META.get("HTTP_USER_AGENT", ""),
        "qr": qr_svg(f"{request.scheme}://{request.get_host()}/app/?get=1", fit=True) if path else "",
    })


def app_download(request):
    """pistonlabs.ir/app/piston.apk : همان فایلی که در پنل گذاشته شده."""
    path = sitecfg.app_file()
    if path is None:
        raise Http404
    info = sitecfg.app_release()
    response = FileResponse(path.open("rb"), as_attachment=True,
                            filename=f"piston-{info['version_name'] or info['version_code']}.apk",
                            content_type="application/vnd.android.package-archive")
    response["Cache-Control"] = "no-cache"
    return response
