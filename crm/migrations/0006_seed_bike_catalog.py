from django.db import migrations

# نقطه شروع کاتالوگ. در «تنظیمات ← برندها و مدل‌های موتور» قابل ویرایش است
# و هر برند/مدل تازه‌ای که در پذیرش تایپ شود خودکار اضافه می‌شود.
CATALOG = [
    ("Honda", "هوندا", ["CG 125", "CDI 125", "ADV 150", "PCX 150", "Click 125", "CB 150"]),
    ("Yamaha", "یاماها", ["NMAX 155", "Aerox 155", "XMAX 300", "YBR 125"]),
    ("SYM", "اس‌وای‌ام", ["J200", "Jet 14", "Fiddle"]),
    ("Bajaj", "باجاج", ["Pulsar 180", "Pulsar NS200", "Pulsar RS200", "Dominar 400", "Boxer 150"]),
    ("Benelli", "بنلی", ["TNT 150", "TNT 25", "180S", "Leoncino 250"]),
    ("KTM", "کی‌تی‌ام", ["Duke 200", "Duke 250", "Duke 390"]),
    ("Kawasaki", "کاوازاکی", ["Ninja 250", "Ninja 400", "Z250"]),
    ("Suzuki", "سوزوکی", ["GN 125", "Burgman 200"]),
    ("TVS", "تی‌وی‌اس", ["Apache RTR 160", "Apache RTR 200"]),
    ("Kavir", "کویر", []),
]


def seed(apps, schema_editor):
    BikeBrand = apps.get_model("crm", "BikeBrand")
    BikeModel = apps.get_model("crm", "BikeModel")
    for order, (name, fa, models) in enumerate(CATALOG):
        brand, _ = BikeBrand.objects.get_or_create(name=name, defaults={"name_fa": fa, "order": order})
        for i, model in enumerate(models):
            BikeModel.objects.get_or_create(brand=brand, name=model, defaults={"order": i})


class Migration(migrations.Migration):
    dependencies = [("crm", "0005_bike_catalog")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
