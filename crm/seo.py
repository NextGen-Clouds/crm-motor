"""دیده‌شدن pistonlabs.ir در گوگل: آدرس اصلی، نقشه سایت، robots و داده ساخت‌یافته (JSON-LD).

قاعده‌ها:
- فقط سایت معرفی (SITE_HOSTS[0]) در گوگل می‌آید. www به همان آدرس بی‌www منتقل می‌شود (۳۰۱).
- تعمیرگاه‌ها، دمو و پنل هیچ‌وقت ایندکس نمی‌شوند: robots.txt همه‌چیز را می‌بندد و هر پاسخ
  سرآیند X-Robots-Tag: noindex دارد (اطلاعات مشتری‌ها و صفحه‌های ورود تکراری در گوگل نمی‌آیند،
  و ربات‌ها فشاری روی سرور کوچک نمی‌آورند).
"""
import json

from django.conf import settings
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.templatetags.static import static
from django.utils.safestring import mark_safe

from . import sitecfg

# مسیرهای سایت معرفی که نباید در گوگل بیایند
PRIVATE_SITE_PATHS = ("/panel/", "/pay/", "/register/done/", "/register/check/", "/j/")

# فایل تأیید مالکیت در Google Search Console (روش «HTML file»). گوگل هر چند وقت یک بار دوباره می‌خواندش؛ پاک نشود.
# این کد مخفی نیست (خود گوگل روی سایت می‌خواندش) و فقط همین نام دقیق جواب می‌گیرد، نه هر google*.html.
GOOGLE_FILES = ("googleb578323c416a17cf.html",)

SHOP_ROBOTS = "User-agent: *\nDisallow: /\n"


def _host(request):
    return request.get_host().split(":")[0].lower()


def site_host():
    return settings.SITE_HOSTS[0] if settings.SITE_HOSTS else ""


def base_url(request):
    """آدرس اصلی سایت معرفی، مثل https://pistonlabs.ir (بدون www و بدون / آخر)."""
    host = site_host() or request.get_host()
    return f"{request.scheme}://{host}"


def absolute(request, path):
    return base_url(request) + path


def is_site(request):
    return bool(settings.SITE_HOSTS) and _host(request) in settings.SITE_HOSTS


class SeoMiddleware:
    """قبل از انتخاب تعمیرگاه: www → آدرس اصلی، robots.txt بسته برای تعمیرگاه‌ها، noindex برای همه‌جا جز سایت."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = _host(request)
        main = site_host()
        if main and host == "www." + main:
            return HttpResponsePermanentRedirect(f"{request.scheme}://{main}{request.get_full_path()}")
        site = bool(settings.SITE_HOSTS) and host in settings.SITE_HOSTS
        if not site and request.path == "/robots.txt":
            response = HttpResponse(SHOP_ROBOTS, content_type="text/plain")
        else:
            response = self.get_response(request)
        if not site or request.path.startswith(PRIVATE_SITE_PATHS):
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response


def _dump(data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # داخل <script> هیچ «<»، «>» یا «&» خام نمی‌ماند
    return mark_safe(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def ld(*objects):
    """بلوک‌های JSON-LD آماده برای قالب (site/base.html هر کدام را در یک <script> می‌گذارد)."""
    return [_dump(o) for o in objects if o]


def organization(request, contact):
    org = {
        "@context": "https://schema.org", "@type": "Organization", "@id": absolute(request, "/#org"),
        "name": settings.BRAND_COMPANY, "alternateName": [settings.BRAND_NAME, settings.BRAND_NAME_EN],
        "url": absolute(request, "/"), "logo": absolute(request, static("crm/icon-512.png")),
    }
    same = [contact[k] for k in ("instagram", "telegram") if contact.get(k)]
    if same:
        org["sameAs"] = same
    if contact.get("phone"):
        org["contactPoint"] = {"@type": "ContactPoint", "telephone": contact["phone"], "contactType": "customer support",
                               "areaServed": "IR", "availableLanguage": "fa"}
    return org


def website(request):
    return {"@context": "https://schema.org", "@type": "WebSite", "@id": absolute(request, "/#site"),
            "name": settings.BRAND_NAME, "alternateName": settings.BRAND_NAME_EN, "url": absolute(request, "/"),
            "inLanguage": "fa-IR", "publisher": {"@id": absolute(request, "/#org")}}


def software(request, plans=(), proof=None):
    """خود نرم‌افزار. قیمت از پلن‌های واقعی (تومان × ۱۰ = ریال) و امتیاز فقط وقتی روی سایت هم نشان داده می‌شود."""
    app = {
        "@context": "https://schema.org", "@type": "SoftwareApplication", "@id": absolute(request, "/#app"),
        "name": settings.BRAND_NAME, "alternateName": settings.BRAND_NAME_EN,
        "description": "نرم‌افزار تعمیرگاه موتورسیکلت روی گوشی و کامپیوتر: پذیرش و کارت کار، نوبت آنلاین، پیامک یادآوری سرویس، "
                       "انبار قطعه، صندوق، بدهکاران و سود ماهانه.",
        "applicationCategory": "BusinessApplication", "applicationSubCategory": "نرم‌افزار تعمیرگاه موتور",
        "operatingSystem": "Web, Android, iOS, Windows", "inLanguage": "fa", "url": absolute(request, "/"),
        "image": absolute(request, static("site/img/og.jpg")),
        "publisher": {"@id": absolute(request, "/#org")}, "countriesSupported": "IR",
    }
    release = sitecfg.app_release()
    if release["url"]:
        app.update(downloadUrl=absolute(request, "/app/"), softwareVersion=release["version_name"])
    prices = [p.price for p in plans if getattr(p, "price", 0)]
    if prices:
        app["offers"] = {"@type": "AggregateOffer", "priceCurrency": "IRR", "lowPrice": min(prices) * 10,
                         "highPrice": max(prices) * 10, "offerCount": len(prices), "url": absolute(request, "/pricing/")}
    if proof and proof.get("avg") and proof.get("votes"):
        app["aggregateRating"] = {"@type": "AggregateRating", "ratingValue": proof["avg"],
                                  "ratingCount": proof["votes"], "bestRating": 5, "worstRating": 1}
    return app


def faq(items):
    if not items:
        return None
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items
    ]}


def breadcrumbs(request, *trail):
    """trail: (نام، مسیر) از صفحه اصلی تا همین صفحه."""
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": absolute(request, path)}
        for i, (name, path) in enumerate(trail, 1)
    ]}


def article(request, guide):
    url = absolute(request, f"/guide/{guide['slug']}/")
    return {
        "@context": "https://schema.org", "@type": "Article", "@id": url + "#article", "mainEntityOfPage": url,
        "headline": guide["title"], "description": guide["description"], "inLanguage": "fa-IR",
        "datePublished": guide["published"].isoformat(), "dateModified": guide["updated"].isoformat(),
        "image": absolute(request, static("site/img/og.jpg")),
        "author": {"@id": absolute(request, "/#org")}, "publisher": {"@id": absolute(request, "/#org")},
    }


def sitemap_entries():
    """(مسیر، آخرین تغییر یا None). فقط صفحه‌هایی که باید در گوگل بیایند."""
    from . import guides, signup

    pages = [("/", None), ("/pricing/", None), ("/guide/", guides.latest_update())]
    if signup.signup_open():
        pages.append(("/register/", None))
    pages += [(f"/guide/{g['slug']}/", g["updated"]) for g in guides.GUIDES]
    pages += [("/app/", None), ("/contact/", None), ("/agreement/", None), ("/terms/", None)]
    return pages


def sitemap(request):
    rows = []
    for path, lastmod in sitemap_entries():
        mod = f"<lastmod>{lastmod.isoformat()}</lastmod>" if lastmod else ""
        rows.append(f"  <url><loc>{absolute(request, path)}</loc>{mod}</url>")
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>\n")
    return HttpResponse(body, content_type="application/xml")


def google_file(request, name):
    return HttpResponse(f"google-site-verification: {name}", content_type="text/html")


def robots(request):
    lines = ["User-agent: *"] + [f"Disallow: {p}" for p in PRIVATE_SITE_PATHS] + [
        "Allow: /", "", f"Sitemap: {absolute(request, '/sitemap.xml')}", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain")
