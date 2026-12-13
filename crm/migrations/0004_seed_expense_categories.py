from django.db import migrations

CATEGORIES = [
    "اجاره", "قبض‌ها (آب، برق، گاز، تلفن)", "حقوق و پورسانت تعمیرکار", "ابزار و تجهیزات",
    "مواد مصرفی (گریس، اسپری، دستمال)", "حمل و پیک", "پذیرایی و نظافت", "پیامک و تبلیغات",
    "مالیات و عوارض", "سایر",
]


def seed(apps, schema_editor):
    ExpenseCategory = apps.get_model("crm", "ExpenseCategory")
    for order, name in enumerate(CATEGORIES):
        ExpenseCategory.objects.get_or_create(name=name, defaults={"order": order})


class Migration(migrations.Migration):
    dependencies = [("crm", "0003_accounting_inventory_features")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
