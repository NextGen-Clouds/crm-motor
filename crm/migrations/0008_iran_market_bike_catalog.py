"""
کاتالوگ موتورهای رایج بازار ایران (بر اساس فهرست‌های قیمت و آگهی‌های ۱۴۰۴ و ۱۴۰۵).
مدل‌های قبلی که در ایران رایج نیستند غیرفعال می‌شوند، مگر اینکه موتوری با همان برند/مدل ثبت شده باشد.
هر برند/مدل تازه‌ای که در پذیرش تایپ شود، باز هم خودکار اضافه می‌شود.
"""
from django.db import migrations

# (نام ذخیره‌شده، نام فارسی، ایرانی؟، مدل‌ها) به ترتیب رواج
CATALOG = [
    ("Honda", "هوندا", False, [
        "CG 125", "CDI 125", "Click 125", "Click 150", "Click 160", "ADV 150", "ADV 160", "PCX 160",
        "DIO 125", "Hornet 185", "CB 150", "CB200X", "CBR 250",
    ]),
    ("Kavir", "کویر موتور", True, [
        "125", "150", "200", "S1 125", "S2 150", "S2 170", "S2 ADV 150", "S4 150", "S5 150", "S6 170",
        "S7 150", "S7 170", "AGV 150", "Defender 180", "C2 249", "C3 249",
    ]),
    ("Yamaha", "یاماها", False, ["NMAX 155", "Aerox 155", "XMAX 250"]),
    ("Bajaj", "باجاج", False, [
        "Pulsar 135", "Pulsar 180", "Pulsar 220F", "Pulsar NS150", "Pulsar NS200", "Pulsar RS200",
        "Avenger 220", "Boxer 150",
    ]),
    ("TVS", "تی‌وی‌اس", False, [
        "Apache RTR 160", "Apache RTR 180", "Apache RTR 200", "Rockz 125", "Ntorq 125", "Star HLX 150", "Wego",
    ]),
    ("Benelli", "بنلی", False, ["TNT 135", "TNT 150", "TNT 180S", "TNT 249S", "Leoncino 249", "Zafferano 250"]),
    ("رهرو", "", True, ["125", "150", "200"]),
    ("کبیر", "", True, ["125", "150", "150P", "200", "Click Up 170", "Click Up 180"]),
    ("تکتاز", "", True, ["125"]),
    ("پیشرو", "", True, ["200", "110 پاکشتی", "NMAX 170", "Gold 249"]),
    ("Galaxy", "گلکسی", True, ["JT200", "R155"]),
    ("زمرد کویر", "", True, ["125", "150", "200"]),
    ("KTM", "کی‌تی‌ام", False, ["Duke 200", "Duke 250", "Duke 390", "RC 200"]),
    ("SYM", "اس‌وای‌ام", False, ["J200", "Joyride"]),
    ("Vespa", "وسپا", False, ["Primavera"]),
    ("شهاب", "", True, ["125"]),
    ("نامی", "", True, ["125", "200", "TS 150"]),
    ("بهرو", "", True, ["125"]),
    ("پرواز", "", True, ["125"]),
    ("تیزتک", "", True, ["125"]),
    ("Peugeot", "پژو", False, []),
    ("طرح هوندا (سایر)", "", True, ["125", "150", "200"]),
]

# از کاتالوگ اولیه، در ایران رایج نیستند
RETIRE_BRANDS = ["Kawasaki", "Suzuki"]
RETIRE_MODELS = [
    ("Yamaha", "YBR 125"), ("Yamaha", "XMAX 300"), ("SYM", "Jet 14"), ("SYM", "Fiddle"),
    ("Bajaj", "Dominar 400"), ("Honda", "PCX 150"),
]


def apply(apps, schema_editor):
    BikeBrand = apps.get_model("crm", "BikeBrand")
    BikeModel = apps.get_model("crm", "BikeModel")
    Motorcycle = apps.get_model("crm", "Motorcycle")

    def used(brand, model=None):
        qs = Motorcycle.objects.filter(brand__iexact=brand)
        return qs.filter(model__iexact=model).exists() if model else qs.exists()

    for order, (name, fa, iranian, models) in enumerate(CATALOG):
        brand = BikeBrand.objects.filter(name__iexact=name).first() or BikeBrand(name=name)
        brand.name_fa = fa or brand.name_fa
        brand.is_iranian = iranian
        brand.order = order
        brand.is_active = True
        brand.save()
        for i, model in enumerate(models):
            obj = BikeModel.objects.filter(brand=brand, name__iexact=model).first() or BikeModel(brand=brand, name=model)
            obj.order = i
            obj.is_active = True
            obj.save()

    for name in RETIRE_BRANDS:
        if not used(name):
            BikeBrand.objects.filter(name__iexact=name).update(is_active=False)
    for brand, model in RETIRE_MODELS:
        if not used(brand, model):
            BikeModel.objects.filter(brand__name__iexact=brand, name__iexact=model).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("crm", "0007_bike_brand_iranian")]
    operations = [migrations.RunPython(apply, migrations.RunPython.noop)]
