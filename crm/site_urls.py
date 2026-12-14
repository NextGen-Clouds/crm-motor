from django.urls import path, re_path

from . import views_panel, views_site

urlpatterns = [
    path("", views_site.home, name="site_home"),
    path("robots.txt", views_site.robots),
    # ورود مرکزی: «آدرس تعمیرگاه» را می‌پرسد و به همان تعمیرگاه می‌برد
    path("login/", views_site.shop_login, name="site_login"),
    # پنل مدیریت پیستون (حساب‌های جدا در دیتابیس پلتفرم)
    path("panel/", views_panel.home, name="panel_home"),
    path("panel/login/", views_panel.panel_login, name="panel_login"),
    path("panel/logout/", views_panel.panel_logout, name="panel_logout"),
    path("panel/shops/new/", views_panel.shop_new, name="panel_shop_new"),
    path("panel/shops/<str:key>/", views_panel.shop_detail, name="panel_shop"),
    path("panel/shops/<str:key>/toggle/", views_panel.shop_toggle, name="panel_shop_toggle"),
    path("panel/shops/<str:key>/password/", views_panel.shop_password, name="panel_shop_password"),
    path("panel/site/", views_panel.site_settings, name="panel_site"),
    # هر آدرس دیگری (مثل لینک مشتری در پیامک‌های قدیمی) مال تعمیرگاه اصلی است
    re_path(r"^.+$", views_site.to_app),
]
