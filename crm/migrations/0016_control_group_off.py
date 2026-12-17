"""گروه کنترل (نیمی از مشتری‌ها یادآوری نمی‌گیرند) برای همه تعمیرگاه‌های موجود خاموش می‌شود.

تصمیم صاحب پیستون (دی ۱۴۰۵): اثر پیامک در گزارش اندازه گرفته شده؛ از این به بعد همه مشتری‌هایی که اجازه
پیامک داده‌اند یادآوری می‌گیرند. سابقه گزارش (یادآوری‌های holdout قبلی) پاک نمی‌شود. هر تعمیرگاه می‌تواند از
«تنظیمات ← متن پیامک‌ها» دوباره روشنش کند.
"""
from django.db import migrations


def turn_off(apps, schema_editor):
    ShopSettings = apps.get_model("crm", "ShopSettings")
    ShopSettings.objects.using(schema_editor.connection.alias).update(experiment_enabled=False)


class Migration(migrations.Migration):
    dependencies = [("crm", "0015_approval_amount_and_fixes")]

    operations = [migrations.RunPython(turn_off, migrations.RunPython.noop)]
