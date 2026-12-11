from django.db import migrations

# فاصله‌ها فقط نقطه شروع‌اند؛ با تعمیرکار تنظیم شوند (پنل مدیریت ← انواع خدمات).
# None یعنی آن معیار استفاده نمی‌شود؛ خدمت بدون هیچ فاصله‌ای یادآوری ندارد.
SERVICES = [
    ("تعویض روغن موتور", 1500, 60),
    ("روغن‌کاری و تنظیم زنجیر", 1000, 30),
    ("تعویض زنجیر و دنده", 15000, None),
    ("لنت ترمز", 6000, None),
    ("شمع", 5000, 180),
    ("سرویس فیلتر هوا", 3000, 90),
    ("تنظیم سوپاپ", 4000, 120),
    ("سرویس کاربراتور", 6000, 180),
    ("لاستیک", None, None),
    ("باتری", None, 540),
    ("برق و سیم‌کشی", None, None),
    ("تعمیر موتور (کلی)", None, None),
]


def seed(apps, schema_editor):
    ServiceType = apps.get_model("crm", "ServiceType")
    ShopSettings = apps.get_model("crm", "ShopSettings")
    for order, (name, km, days) in enumerate(SERVICES):
        ServiceType.objects.get_or_create(
            name=name, defaults={"interval_km": km, "interval_days": days, "order": order}
        )
    ShopSettings.objects.get_or_create(pk=1, defaults={"name": "تعمیرگاه موتور جاوید"})


class Migration(migrations.Migration):
    dependencies = [("crm", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
