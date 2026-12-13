from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = f"{settings.BRAND_NAME} – تنظیمات پیشرفته"
admin.site.site_title = "مدیریت تعمیرگاه"
admin.site.index_title = "ویرایش اطلاعات و تنظیمات"

urlpatterns = [
    path("manage/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="crm/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("crm.urls")),
]

if settings.DEBUG:
    # روی سرور، nginx خودش عکس‌ها را سرو می‌کند
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
