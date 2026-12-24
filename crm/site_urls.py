from django.urls import path, re_path

from . import osta, seo, views_panel, views_site
from .api import site as api_site, views as api_views

urlpatterns = [
    path("", views_site.home, name="site_home"),
    path("robots.txt", views_site.robots),
    path("sitemap.xml", views_site.sitemap),
    *[path(name, seo.google_file, {"name": name}) for name in seo.GOOGLE_FILES],
    path("api/v1/find-shop/", api_site.find_shop, name="site_api_find_shop"),
    path("api/v1/app/", api_views.app_info, name="site_api_app"),
    path("api/v1/crash/", api_site.crash_report, name="site_api_crash"),
    path("guide/", views_site.guide_index, name="site_guides"),
    path("guide/<slug:slug>/", views_site.guide_detail, name="site_guide"),
    # ورود مرکزی: «آدرس تعمیرگاه» را می‌پرسد و به همان تعمیرگاه می‌برد
    path("login/", views_site.shop_login, name="site_login"),
    path("register/", views_site.register, name="site_register"),
    path("register/check/", views_site.register_check, name="site_register_check"),
    path("register/done/", views_site.register_done, name="site_register_done"),
    path("r/<slug:code>/", views_site.referral_link, name="site_referral"),
    path("pricing/", views_site.pricing, name="site_pricing"),
    path("demo/", views_site.demo, name="site_demo"),
    path("osta/topic/", osta.suggest, name="site_osta_topic"),
    path("terms/", views_site.terms, name="site_terms"),
    path("agreement/", views_site.agreement_page, name="site_agreement"),
    path("contact/", views_site.contact_page, name="site_contact"),
    path("app/", views_site.app_page, name="site_app"),
    path("app/piston.apk", views_site.app_download, name="site_app_download"),
    # برگشت از درگاه پرداخت (دامنه ثبت‌شده در درگاه همین سایت است، نه زیردامنه تعمیرگاه)
    path("pay/go/<str:code>/", views_site.pay_go, name="site_pay_go"),
    path("pay/back/<str:code>/", views_site.pay_back, name="site_pay_back"),
    # پنل مدیریت پیستون (حساب‌های جدا در دیتابیس پلتفرم)
    path("panel/", views_panel.home, name="panel_home"),
    path("panel/login/", views_panel.panel_login, name="panel_login"),
    path("panel/logout/", views_panel.panel_logout, name="panel_logout"),
    path("panel/shops/new/", views_panel.shop_new, name="panel_shop_new"),
    path("panel/empty-shops/", views_panel.empty_shops, name="panel_empty_shops"),
    path("panel/shops/<str:key>/", views_panel.shop_detail, name="panel_shop"),
    path("panel/shops/<str:key>/toggle/", views_panel.shop_toggle, name="panel_shop_toggle"),
    path("panel/shops/<str:key>/delete/", views_panel.shop_delete, name="panel_shop_delete"),
    path("panel/shops/<str:key>/password/", views_panel.shop_password, name="panel_shop_password"),
    path("panel/shops/<str:key>/username/", views_panel.shop_username, name="panel_shop_username"),
    path("panel/shops/<str:key>/address/", views_panel.shop_address, name="panel_shop_address"),
    path("panel/site/", views_panel.site_settings, name="panel_site"),
    path("panel/shops/<str:key>/subscription/", views_panel.shop_subscription, name="panel_shop_subscription"),
    path("panel/renewals/", views_panel.renewals, name="panel_renewals"),
    path("panel/renewals/<int:pk>/", views_panel.renewal_decide, name="panel_renewal_decide"),
    path("panel/plans/", views_panel.plans, name="panel_plans"),
    path("panel/sms/", views_panel.sms_settings, name="panel_sms"),
    path("panel/payment/", views_panel.gateway_settings, name="panel_payment"),
    path("panel/ratings/", views_panel.ratings_list, name="panel_ratings"),
    path("panel/activation/", views_panel.activation, name="panel_activation"),
    path("panel/app/", views_panel.app_release, name="panel_app"),
    path("panel/backup/", views_panel.backup_status, name="panel_backup"),
    path("panel/monitor/", views_panel.monitor_page, name="panel_monitor"),
    path("panel/shops/<str:key>/sms/", views_panel.shop_sms, name="panel_shop_sms"),
    # لینک کوتاه پیامک (۸ حرف)؛ لینک‌های قدیمی /j/<۳۲ حرف>/ مثل قبل به تعمیرگاه اصلی می‌روند
    re_path(r"^j/(?P<code>[A-Za-z0-9]{6,12})/?$", views_site.short_link, name="site_short_link"),
    # هر آدرس دیگری (مثل لینک مشتری در پیامک‌های قدیمی) مال تعمیرگاه اصلی است
    re_path(r"^.+$", views_site.to_app),
]
