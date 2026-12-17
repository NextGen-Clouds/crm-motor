"""صفحه معرفی پیستون: امکانات، آموزش، تعرفه، سؤال‌ها و تماس."""
import re

from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render

from . import sitecfg, tenancy
from .auth import SHOP_COOKIE

FEATURES = [
    ("wrench", "کارت کار دیجیتال", "مدل موتور، ایرادها و عکس‌های قبل و بعد از تعمیر را یک‌جا نگه دارید."),
    ("bell", "یادآوری سرویس", "پیستون با توجه به کیلومتر موتور و میزان استفادهٔ روزانه، زمان سرویس بعدی را تخمین می‌زند."),
    ("box", "انبار و فروش قطعه", "با ثبت قطعه در کارت کار یا فروش مستقیم، موجودی کم می‌شود. قطعات رو به اتمام را هم می‌بینید."),
    ("wallet", "صندوق و سود ماهانه", "کسری یا اضافهٔ صندوق را آخر شب بررسی کنید و هزینه‌ها، پورسانت و سود ماه را ببینید."),
    ("history", "حساب جدا برای شاگرد", "هر کس با حساب خودش وارد می‌شود. می‌توانید ببینید چه کسی پرداخت یا تخفیف را ثبت کرده است."),
    ("shield", "گارانتی و برگشتی", "برای هر تعمیر مهلت گارانتی را بر اساس تاریخ و کیلومتر تعیین کنید و برگشتی‌ها را جدا ببینید."),
]

STEPS = [
    ("bike", "پذیرش موتور", "با شمارهٔ موبایل، موتور مشتری را پیدا کنید. کیلومتر و ایرادهای امروز را بنویسید."),
    ("send", "تأیید هزینه", "قطعه و اجرت را ثبت کنید. مشتری با لینک پیگیری، هزینه را می‌بیند و تأیید می‌کند."),
    ("receipt", "تحویل و تسویه", "دریافت نقدی یا کارتی را ثبت کنید، رسید بدهید و وضعیت موتور را به «تحویل‌شده» تغییر دهید."),
]
TOUR = [
    ("job", "کارت کار", "هر موتور، از پذیرش تا تحویل", [
        "وضعیت هر موتور را از «در حال تعمیر» تا «آمادهٔ تحویل» به‌روز کنید.",
        "اجرت و قطعات مصرفی را روی همان کارت ثبت کنید.",
        "لینک پیگیری و تأیید هزینه را برای مشتری بفرستید.",
    ]),
    ("due", "یادآوری", "نوبت سرویس کدام موتور رسیده؟", [
        "فهرست سرویس‌های سررسیدشده را ببینید.",
        "از گوشی خودتان یا با بستهٔ پیامک، سرویس را یادآوری کنید.",
        "ببینید چند مشتری بعد از دریافت پیامک برگشته‌اند.",
    ]),
    ("close", "صندوق", "صندوق را آخر شب ببندید", [
        "مبلغ ثبت‌شده را با پول واقعی صندوق مقایسه کنید.",
        "هزینه‌ها، پورسانت تعمیرکار و سود ماه را ببینید.",
        "بررسی کنید چه کسی پرداخت‌ها را ثبت کرده است.",
    ]),
    ("dashboard", "داشبورد", "امروز در تعمیرگاه چه خبر است؟", [
        "موتورهای در حال تعمیر و آمادهٔ تحویل را ببینید.",
        "فروش امروز و موجودی صندوق را بررسی کنید.",
        "قطعات رو به اتمام و یادآوری‌های عقب‌افتاده را پیدا کنید.",
    ]),
]
LESSONS = [
    ("3-1-paziresh", "پذیرش موتور در ۳۰ ثانیه"),
    ("3-2-bastan", "بستن صندوق آخر شب"),
    ("3-3-garanti", "ثبت برگشتی گارانتی"),
]

PRICING_FAQ = [
    ("دوره رایگان چطور است؟", "بعد از ثبت‌نام، تعمیرگاه شما همان لحظه آماده است و تا آخر دوره رایگان همه امکانات را دارید. کارت بانکی نمی‌خواهد."),
    ("بعد از دوره رایگان چه می‌شود؟", "از داخل برنامه (منوی اشتراک) یکی از پلن‌ها را انتخاب و تمدید می‌کنید. اگر تمدید نکنید، چند روز مهلت دارید و بعد برنامه تا تمدید بسته می‌شود؛ اطلاعات‌تان پاک نمی‌شود."),
    ("پرداخت چطور است؟", "فعلاً کارت‌به‌کارت؛ کد پیگیری را در برنامه وارد می‌کنید و بعد از تأیید، اشتراک خودکار تمدید می‌شود."),
    ("پیامک‌ها چطور فرستاده می‌شود؟", "با خرید بسته پیامک از داخل برنامه، پیامک پذیرش، آماده تحویل و یادآوری سرویس خودکار از طرف تعمیرگاه شما می‌رود. بدون بسته هم پیامک‌ها با یک دکمه از گوشی خودتان فرستاده می‌شود."),
    ("اطلاعاتم مال کیست؟", "مال خودتان. هر وقت بخواهید از «تنظیمات ← پشتیبان» نسخه کامل اطلاعات را دانلود کنید."),
]
FAQ = [
    ("باید چیزی نصب کنم؟", "خیر. پیستون در مرورگر گوشی و کامپیوتر باز می‌شود. می‌توانید میان‌برش را به صفحهٔ اصلی گوشی اضافه کنید."),
    ("شاگرد به حساب‌های مالی دسترسی دارد؟", "خیر. شاگرد می‌تواند موتور پذیرش کند، کارت کار بنویسد و قطعه بفروشد. صندوق، سود، قیمت خرید و هزینه‌ها فقط برای مدیر باز است."),
    ("برای پیامک باید بسته بخرم؟", "برای ارسال خودکار، بستهٔ پیامک را از داخل برنامه تهیه کنید. بدون بسته هم می‌توانید پیامک را از گوشی خودتان بفرستید."),
    ("می‌توانم از اطلاعاتم نسخهٔ پشتیبان بگیرم؟", "بله. هر تعمیرگاه پایگاه دادهٔ جداگانه دارد. مدیر می‌تواند از بخش پشتیبان در تنظیمات، نسخهٔ پایگاه داده را دانلود کند."),
]


def _contact():
    c = sitecfg.contact()
    return {
        "whatsapp": f"https://wa.me/{c['whatsapp'].lstrip('+')}" if c.get("whatsapp") else "",
        "instagram": f"https://instagram.com/{c['instagram'].lstrip('@')}" if c.get("instagram") else "",
        "instagram_id": c.get("instagram", "").lstrip("@"),
        "phone": c.get("phone", ""),
        "email": c.get("email", ""),
    }


def _billing_ctx():
    from . import signup

    billing = sitecfg.billing()
    return {"trial_days": billing["trial_days"], "signup_open": signup.signup_open()}


def home(request):
    contact = _contact()
    return render(request, "site/index.html", {
        **_billing_ctx(),
        "features": FEATURES, "lessons": LESSONS, "faq": FAQ, "contact": contact, "steps": STEPS, "tour": TOUR,
        "has_contact": any(contact[k] for k in ("whatsapp", "instagram", "phone", "email")),
        "app_url": settings.APP_URL,
        "canonical": request.build_absolute_uri("/"),
    })


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /panel/\nDisallow: /j/\nAllow: /\n", content_type="text/plain")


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
    if domain and tenancy.exists(s):
        return f"{request.scheme}://{tenancy.host_for(s)}/login/"
    return None


def _shop_name(slug):
    try:
        with tenancy.using(None if slug == tenancy.main_slug() else slug):
            from .models import ShopSettings

            return ShopSettings.objects.filter(pk=1).values_list("name", flat=True).first() or ""
    except Exception:  # noqa: BLE001
        return ""


def shop_login(request):
    """ورود مرکزی: آدرس تعمیرگاه را می‌پرسد و به صفحه ورود همان تعمیرگاه می‌برد."""
    value = request.GET.get("shop", "")
    error = ""
    if value:
        target = _shop_target(request, value)
        if target:
            return redirect(target)
        error = "تعمیرگاهی با این آدرس پیدا نشد. آدرس را از مدیر تعمیرگاه بپرسید."
    remembered = None
    saved = request.COOKIES.get(SHOP_COOKIE, "")
    if saved and not value:
        target = _shop_target(request, saved)
        if target:
            remembered = {"slug": saved, "name": _shop_name(saved), "url": target,
                          "host": target.split("://", 1)[-1].split("/", 1)[0]}
    return render(request, "site/login.html", {
        "value": value, "error": error, "remembered": remembered, **_billing_ctx(),
        "domain": settings.TENANT_DOMAIN, "contact": _contact(),
    })


def pricing(request):
    from .models import Plan

    offers = list(Plan.objects.filter(is_active=True)) if tenancy.current() == tenancy.PLATFORM else []
    return render(request, "site/pricing.html", {
        **_billing_ctx(), "plans": [p for p in offers if p.kind == Plan.KIND_PLAN],
        "packs": [p for p in offers if p.kind == Plan.KIND_SMS], "contact": _contact(), "faq": PRICING_FAQ,
        "canonical": request.build_absolute_uri("/pricing/"),
    })


def register(request):
    from django.core.management.base import CommandError

    from . import signup

    if not signup.signup_open():
        return render(request, "site/register.html", {"closed": True, "contact": _contact(), **_billing_ctx()}, status=200)
    ip = signup.form_ip(request)
    form = signup.SignupForm(request.POST or None, ip=ip)
    if request.method == "POST" and form.is_valid():
        try:
            slug, token = signup.create_shop(form)
        except Exception as exc:  # noqa: BLE001 - نیمه‌کاره نماند
            import logging

            logging.getLogger("crm.signup").exception("ثبت‌نام %s نشد", form.cleaned_data.get("slug"))
            form.add_error(None, "ساخت تعمیرگاه نشد. چند دقیقه بعد دوباره امتحان کنید." if not isinstance(exc, CommandError)
                           else "این آدرس همین حالا گرفته شد؛ یکی دیگر انتخاب کنید.")
        else:
            from . import activity

            activity.record(request, activity.SETTINGS,
                            f"ثبت‌نام تعمیرگاه تازه: «{form.cleaned_data['shop_name']}» ({tenancy.host_for(slug)})")
            return redirect(f"{request.scheme}://{tenancy.host_for(slug)}/welcome/{token}/")
    return render(request, "site/register.html", {
        "form": form, "domain": settings.TENANT_DOMAIN, "contact": _contact(), **_billing_ctx(),
    })


def register_check(request):
    """بررسی زنده آدرس در فرم ثبت‌نام."""
    from django.http import JsonResponse

    from . import signup

    if not signup.signup_open():
        return JsonResponse({"ok": False, "error": "ثبت‌نام بسته است."})
    slug = (request.GET.get("slug") or "").strip().lower()[:40]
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
    if not settings.APP_URL:
        raise Http404
    return redirect(settings.APP_URL + request.get_full_path())
