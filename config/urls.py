from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from crm.auth import ThrottledLoginView

admin.site.site_header = f"{settings.BRAND_NAME} – تنظیمات پیشرفته"
admin.site.site_title = "مدیریت تعمیرگاه"
admin.site.index_title = "ویرایش اطلاعات و تنظیمات"

urlpatterns = [
    path("manage/", admin.site.urls),
    path("login/", ThrottledLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("crm.urls")),
]

if settings.DEBUG:
    # روی سرور، nginx خودش عکس‌ها را سرو می‌کند
    urlpatterns += static(settings.MEDIA_URL + "t/", document_root=settings.TENANT_MEDIA_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
