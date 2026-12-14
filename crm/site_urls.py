from django.urls import path, re_path

from . import views_site

urlpatterns = [
    path("", views_site.home, name="site_home"),
    path("robots.txt", views_site.robots),
    # هر آدرس دیگری (مثل /login/ یا لینک مشتری) مال خود برنامه است
    re_path(r"^.+$", views_site.to_app),
]
