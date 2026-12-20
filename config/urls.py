from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from crm.auth import ThrottledLoginView

admin.site.site_header = f"{settings.BRAND_NAME} – تنظیمات پیشرفته"
admin.site.site_title = "مدیریت تعمیرگاه"
admin.site.index_title = "ویرایش اطلاعات و تنظیمات"
_admin_allowed = admin.site.has_permission


def _no_admin_in_demo(request):
    """دمو با یک کلیک و بدون رمز باز می‌شود؛ مدیریت پیشرفته (حذف کاربر و ...) آن‌جا بسته است."""
    from crm import tenancy

    return tenancy.current() != tenancy.DEMO and _admin_allowed(request)


admin.site.has_permission = _no_admin_in_demo

urlpatterns = [
    path("manage/", admin.site.urls),
    path("login/", ThrottledLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("crm.urls")),
]
