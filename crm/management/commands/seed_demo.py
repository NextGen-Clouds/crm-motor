"""
داده نمونه برای دیدن پنل قبل از استفاده واقعی:  python manage.py seed_demo
روی سرور اصلی اجرا نکنید.
"""
import datetime
import random
import secrets

from django.core.management.base import BaseCommand
from django.utils import timezone

from crm.models import (
    Appointment, CashMove, Customer, Expense, ExpenseCategory, JobLine, Motorcycle, Part, Payment,
    PurchaseInvoice, PurchaseLine, Recommendation, Sale, SaleLine, ServicePackage, ServicePackageItem, ServiceType, ShopSettings,
    StockMove, Supplier, SupplierPayment, Technician, Visit,
)

NAMES = [
    ("علی", "رضایی"), ("محمد", "کریمی"), ("حسین", "احمدی"), ("مهدی", "موسوی"),
    ("رضا", "حسینی"), ("امیر", "جعفری"), ("سعید", "نوری"), ("مجید", "صادقی"),
    ("جواد", "رحیمی"), ("حمید", "کاظمی"), ("وحید", "قاسمی"), ("یاسر", "عباسی"),
    ("بهزاد", "مرادی"), ("کامران", "شریفی"), ("نیما", "زارعی"), ("پویا", "یوسفی"),
    ("سجاد", "اکبری"), ("میلاد", "باقری"), ("عرفان", "سلیمانی"), ("آرش", "نجفی"),
]
MODELS = [("Honda", "CG 125"), ("Honda", "ADV 150"), ("SYM", "J200"), ("Bajaj", "Pulsar 180"), ("Yamaha", "NMAX 155"), ("Benelli", "TNT 150")]
PRICES = {
    "تعویض روغن موتور": 250000, "روغن‌کاری و تنظیم زنجیر": 150000, "لنت ترمز": 200000,
    "شمع": 100000, "سرویس فیلتر هوا": 120000, "تنظیم سوپاپ": 450000, "سرویس کاربراتور": 550000,
}
PARTS = [
    # name, fits, unit, buy, sell, min, category, brand, code
    ("روغن موتور ۱ لیتری", "همه", "عدد", 320000, 400000, 6, "روغن و روانکار", "بهران", "1001"),
    ("روغن موتور ۱ لیتری ۲۰W50", "همه", "عدد", 380000, 470000, 4, "روغن و روانکار", "اسپیدی", "1002"),
    ("لنت ترمز جلو", "هوندا ۱۲۵", "دست", 180000, 260000, 2, "ترمز", "فرودو", "2001"),
    ("لنت ترمز عقب", "هوندا ۱۲۵", "دست", 150000, 220000, 2, "ترمز", "فرودو", "2002"),
    ("شمع", "هوندا / باجاج", "عدد", 90000, 140000, 4, "برق و باتری", "NGK", "3001"),
    ("باتری ۱۲ ولت ۵ آمپر", "هوندا ۱۲۵", "عدد", 1100000, 1450000, 1, "برق و باتری", "صبا", "3002"),
    ("زنجیر و دنده", "هوندا ۱۲۵", "دست", 1400000, 1900000, 1, "زنجیر و دنده", "KMC", "4001"),
    ("فیلتر هوا", "باجاج پالس", "عدد", 150000, 220000, 2, "فیلتر", "", "5001"),
    ("سیم کلاچ", "هوندا ۱۲۵", "عدد", 85000, 130000, 2, "کلاچ و گیربکس", "", "6001"),
    ("تیوپ عقب ۱۸", "همه", "عدد", 160000, 230000, 2, "لاستیک و تیوپ", "کویر", "7001"),
]
SUPPLIERS = [("لوازم یدکی برادران رضایی", "02133912345"), ("بنکداری موتور امین", "02155667788"), ("روغن‌فروشی سپهر", "09121112222")]
COMPLAINTS = ["صدای زنجیر می‌آید", "دیر روشن می‌شود", "ترمز جلو ضعیف است", "سرویس کامل", "دود می‌کند"]


class Command(BaseCommand):
    help = "ساخت داده نمونه"

    def handle(self, *args, **options):
        rnd = random.Random(7)
        today = timezone.localdate()
        for name, price in PRICES.items():
            ServiceType.objects.filter(name=name).update(default_price=price)
        services = list(ServiceType.objects.filter(is_active=True, default_price__gt=0))
        oil = ServiceType.objects.get(name="تعویض روغن موتور")
        techs = [
            Technician.objects.get_or_create(name="رضا (شاگرد)", defaults={"commission_percent": 20})[0],
            Technician.objects.get_or_create(name="امیر (سرپرست)", defaults={"commission_percent": 0})[0],
        ]
        shop = ShopSettings.load()
        shop.name = "تعمیرگاه نمونه"
        shop.phone, shop.address = "021-12345678", "تهران"
        shop.card_number, shop.card_owner = "6037000000000000", "تعمیرگاه نمونه"
        shop.opening_cash, shop.opening_bank = 2500000, 45000000
        shop.save()
        suppliers = [Supplier.objects.get_or_create(name=n, defaults={"phone": ph})[0] for n, ph in SUPPLIERS]
        parts = []
        for name, fits, unit, buy, sell, min_stock, cat, brand, code in PARTS:
            part, created = Part.objects.get_or_create(
                name=name, defaults=dict(
                    fits=fits, unit=unit, buy_price=buy, sell_price=sell, min_stock=min_stock,
                    category=cat, brand=brand, code=code, location=f"{rnd.choice('ABC')}{rnd.randint(1, 6)}",
                ),
            )
            if created:
                StockMove.objects.create(part=part, qty=rnd.randint(0, 3), kind="purchase", unit_cost=buy, note="موجودی اولیه")
            parts.append(part)
        # فاکتورهای خرید از فروشنده‌ها
        for i in range(5):
            supplier = suppliers[i % len(suppliers)]
            date = today - datetime.timedelta(days=rnd.randint(3, 50))
            inv = PurchaseInvoice.objects.create(supplier=supplier, date=date, number=str(rnd.randint(1000, 9999)))
            for part in rnd.sample(parts, rnd.randint(2, 4)):
                PurchaseLine.objects.create(invoice=inv, part=part, qty=rnd.randint(2, 8), unit_cost=part.buy_price)
            if rnd.random() < 0.6:
                SupplierPayment.objects.create(supplier=supplier, invoice=inv, date=date, amount=inv.total, account="bank")
            else:
                SupplierPayment.objects.create(supplier=supplier, invoice=inv, date=date, amount=inv.total // 2, account="cash")

        for i, (first, last) in enumerate(NAMES):
            customer, _ = Customer.objects.get_or_create(
                phone=f"0912{1000000 + i * 7919:07d}",
                defaults={"title": Customer.TITLE_MR, "first_name": first, "last_name": last},
            )
            brand, model = rnd.choice(MODELS)
            bike = Motorcycle.objects.create(
                customer=customer, brand=brand, model=model,
                plate=f"{rnd.randint(100, 999)}-{rnd.randint(10000, 99999)}",
                daily_km=rnd.choice([20, 30, 50, 80, 120]),
            )
            km = rnd.randint(5000, 40000)
            for days_ago in sorted(rnd.sample(range(3, 70), 2), reverse=True):
                km += rnd.randint(800, 2500)
                date = today - datetime.timedelta(days=days_ago)
                visit = Visit.objects.create(
                    motorcycle=bike, date=date, km=km, status=Visit.STATUS_DELIVERED,
                    technician=rnd.choice(techs),
                    delivered_at=timezone.now() - datetime.timedelta(days=days_ago - rnd.randint(0, 2)),
                )
                self._lines(visit, {oil, *rnd.sample(services, rnd.randint(0, 2))}, rnd, parts)
                if rnd.random() < 0.8:
                    Payment.objects.create(visit=visit, amount=visit.total_price, date=date, method=rnd.choice(["cash", "pos", "transfer"]))
                elif rnd.random() < 0.5:
                    Payment.objects.create(visit=visit, amount=visit.total_price // 2, date=date)
            bike.current_km = km
            bike.save()

        # چند موتور داخل تعمیرگاه
        for status in ["received", "approval", "progress", "parts", "ready", "progress"]:
            bike = rnd.choice(list(Motorcycle.objects.all()))
            visit = Visit.objects.create(
                motorcycle=bike, date=today - datetime.timedelta(days=rnd.randint(0, 3)),
                km=(bike.current_km or 10000) + 300, status=status,
                complaint=rnd.choice(COMPLAINTS), technician=rnd.choice(techs),
                intake_checklist=["آینه‌ها", "چراغ جلو", "بوق", "ترمز عقب"],
            )
            if status != "received":
                self._lines(visit, set(rnd.sample(services, 2)), rnd, parts)

        # فروش مستقیم پشت پیشخوان
        for _ in range(9):
            date = today - datetime.timedelta(days=rnd.randint(0, 20))
            sale = Sale.objects.create(date=date, method=rnd.choice(["cash", "pos", "transfer"]))
            for part in rnd.sample(parts[:6], rnd.randint(1, 2)):
                SaleLine.objects.create(sale=sale, part=part, description=part.name, qty=rnd.randint(1, 2),
                                        unit_price=part.sell_price, unit_cost=part.buy_price)

        # هزینه‌ها
        cats = {c.name: c for c in ExpenseCategory.objects.all()}
        month_start = today - datetime.timedelta(days=today.day - 1 if today.day > 1 else 0)
        for name, amount, acc in [
            ("اجاره", 6000000, "bank"), ("قبض‌ها (آب، برق، گاز، تلفن)", 1200000, "bank"),
            ("مواد مصرفی (گریس، اسپری، دستمال)", 450000, "cash"), ("پذیرایی و نظافت", 200000, "cash"),
            ("ابزار و تجهیزات", 900000, "cash"),
        ]:
            if name in cats:
                Expense.objects.create(category=cats[name], amount=amount, account=acc,
                                       date=today - datetime.timedelta(days=rnd.randint(0, 12)))
        if "حقوق و پورسانت تعمیرکار" in cats:
            Expense.objects.create(category=cats["حقوق و پورسانت تعمیرکار"], technician=techs[0], amount=1000000,
                                   account="cash", note="مساعده", date=today - datetime.timedelta(days=6))
        CashMove.objects.create(kind="to_bank", amount=5000000, date=today - datetime.timedelta(days=4), note="واریز فروش هفته")

        # کار پیشنهادی و نوبت
        delivered = list(Visit.objects.filter(status=Visit.STATUS_DELIVERED)[:4])
        for visit, (desc, est, days) in zip(delivered, [
            ("لنت عقب نصفه است، تا ماه بعد عوض شود", 380000, -2), ("زنجیر کشیده شده", 1900000, 0),
            ("لاستیک جلو ترک دارد", 1200000, 5), ("سرویس کاربراتور", 300000, 20),
        ]):
            Recommendation.objects.create(visit=visit, motorcycle=visit.motorcycle, description=desc, estimate=est,
                                          follow_up=today + datetime.timedelta(days=days))
        customers = list(Customer.objects.all()[:5])
        for i, (hour, service) in enumerate([(9, "تعویض روغن"), (10, "صدای موتور"), (11, "سرویس کامل"), (16, "ترمز"), (17, "تعویض زنجیر")]):
            c = customers[i % len(customers)]
            bike = c.motorcycles.first()
            Appointment.objects.create(
                date=today + datetime.timedelta(days=i // 2), time=datetime.time(hour, 30 if i % 2 else 0),
                customer=c, name=c.full_name, phone=c.phone, bike=bike.title if bike else "", service=service,
            )
        self._new_tools(today, customers, techs)
        self._today(today, services, techs)
        for part in parts:  # مصرف تصادفی بالا نباید موجودی منفی نشان بدهد
            if part.stock < 0:
                StockMove.objects.create(part=part, qty=1 - part.stock, kind="purchase", unit_cost=part.buy_price, note="خرید")
        self.stdout.write(self.style.SUCCESS("demo data created"))

    @staticmethod
    def _today(today, services, techs):
        """چند کار تحویل‌شده و پول‌گرفته‌ی امروز، تا داشبورد و خلاصه شب دمو خالی نباشد."""
        bikes = Motorcycle.objects.exclude(visits__status__in=Visit.OPEN_STATUSES).order_by("-pk")[:3]
        for i, (bike, method) in enumerate(zip(bikes, ("cash", "pos", "transfer"))):
            visit = Visit.objects.create(
                motorcycle=bike, date=today, km=(bike.current_km or 10000) + 900, status=Visit.STATUS_DELIVERED,
                technician=techs[i % len(techs)], complaint=COMPLAINTS[i], delivered_at=timezone.now(),
            )
            for st in services[i:i + 3]:
                JobLine.objects.create(visit=visit, kind="labor", service_type=st, description=st.name, unit_price=st.default_price)
            visit.recalc()
            Payment.objects.create(visit=visit, amount=visit.total_price, date=today, method=method)

    @staticmethod
    def _new_tools(today, customers, techs):
        """پکیج آماده، نوبت آنلاین و یک موتور جامانده، تا در دمو دیده شوند."""
        for name, services, parts in [
            ("سرویس کامل", ["تعویض روغن موتور", "سرویس کاربراتور"], ["روغن", "شمع"]), ("ترمز کامل", ["لنت ترمز"], ["لنت"]),
        ]:
            package = ServicePackage.objects.create(name=name)
            for word in services:
                st = ServiceType.objects.filter(name__startswith=word, is_active=True).first()
                if st:
                    ServicePackageItem.objects.create(package=package, service_type=st)
            for word in parts:
                part = Part.objects.filter(name__startswith=word, is_active=True).first()
                if part:
                    ServicePackageItem.objects.create(package=package, part=part)
        shop = ShopSettings.load()
        shop.booking_on, shop.booking_days = True, list(range(7))
        shop.save(update_fields=["booking_on", "booking_days"])
        for days, hour, title, name, bike, service in [
            (1, 11, "آقا", "سعید مرادی", "هوندا کلیک ۱۶۰", "تعویض روغن"), (2, 16, "خانم", "نرگس شریفی", "وسپا", "صدای ترمز"),
        ]:
            Appointment.objects.create(date=today + datetime.timedelta(days=days), time=datetime.time(hour), title=title,
                                       name=name, phone=f"0912000{hour:02d}{days:02d}", bike=bike, service=service,
                                       status=Appointment.STATUS_PENDING, token=secrets.token_hex(16))
        bike = customers[0].motorcycles.first() if customers else None
        if bike:
            visit = Visit.objects.create(motorcycle=bike, date=today - datetime.timedelta(days=7), technician=techs[0],
                                         complaint="سرویس کامل")
            for st in ServiceType.objects.filter(is_active=True, default_price__gt=0)[:2]:
                JobLine.objects.create(visit=visit, kind="labor", service_type=st, description=st.name,
                                       unit_price=st.default_price)
            visit.recalc()
            visit.set_status(Visit.STATUS_READY)
            log = visit.status_log
            log[-1]["at"] = (timezone.now() - datetime.timedelta(days=5)).isoformat()
            Visit.objects.filter(pk=visit.pk).update(status_log=log)

    @staticmethod
    def _lines(visit, chosen, rnd, parts):
        for st in chosen:
            JobLine.objects.create(visit=visit, kind="labor", service_type=st, description=st.name, unit_price=st.default_price)
        if rnd.random() < 0.6:
            part = rnd.choice(parts)
            JobLine.objects.create(
                visit=visit, kind="part", part=part, description=part.name,
                qty=1, unit_price=part.sell_price, unit_cost=part.buy_price,
            )
        visit.recalc()
