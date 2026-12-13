from django.apps import AppConfig


class CrmConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "crm"

    def ready(self):
        from . import activity  # noqa: F401  ثبت ورود کاربران در گزارش کارها
