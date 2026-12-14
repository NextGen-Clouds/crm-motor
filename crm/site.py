"""
سایت معرفی پیستون (مثلاً pistonlabs.ir) و خود برنامه (مثلاً app.pistonlabs.ir) روی یک سرور و یک برنامه‌اند.
اگر درخواست به آدرس سایت معرفی بیاید، آدرس‌های crm/site_urls.py جواب می‌دهند.
"""
from django.conf import settings


class SiteHostMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.SITE_HOSTS and request.get_host().split(":")[0].lower() in settings.SITE_HOSTS:
            request.urlconf = "crm.site_urls"
        return self.get_response(request)
