"""Round the original platform offer and add discounted 3- and 12-month terms."""

from pathlib import Path

from django.conf import settings
from django.db import migrations


def add_terms(apps, schema_editor):
    db = schema_editor.connection
    if Path(db.settings_dict["NAME"]).resolve() != Path(settings.PLATFORM_DB).resolve():
        return

    active = apps.get_model("crm", "Plan").objects.using(db.alias).filter(kind="plan", is_active=True)
    monthly = active.filter(months=1)
    # Only update the original monthly offer from 0018, never a custom price list.
    if list(monthly.values_list("name", "price")) != [("یک‌ماهه", 2_311_200)]:
        return
    monthly.update(price=2_300_000)
    for months, name, price in ((3, "سه‌ماهه", 6_300_000), (12, "یک‌ساله", 21_600_000)):
        if not active.filter(months=months).exists():
            active.create(kind="plan", name=name, months=months, price=price, is_active=True)


class Migration(migrations.Migration):
    dependencies = [("crm", "0018_initial_monthly_plan")]

    # Reverting code must not remove offers or reset prices edited in the panel.
    operations = [migrations.RunPython(add_terms, migrations.RunPython.noop)]
