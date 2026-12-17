"""Set a fixed introductory monthly price once, in the platform database only."""

from pathlib import Path

from django.conf import settings
from django.db import migrations


def add_monthly_plan(apps, schema_editor):
    db = schema_editor.connection
    # The same migrations run for the main shop and every independent shop.
    if Path(db.settings_dict["NAME"]).resolve() != Path(settings.PLATFORM_DB).resolve():
        return
    plans = apps.get_model("crm", "Plan").objects.using(db.alias)
    if plans.filter(kind="plan", is_active=True).exists():
        return
    # 27 Azar 1405: USD 8 at 288,900 toman. Future changes belong in the panel.
    plans.create(kind="plan", name="یک‌ماهه", months=1, price=2_311_200, is_active=True)


class Migration(migrations.Migration):
    dependencies = [("crm", "0017_week1_integrity")]

    # Rollback must not delete an offer the operator may have edited or sold.
    operations = [migrations.RunPython(add_monthly_plan, migrations.RunPython.noop)]
