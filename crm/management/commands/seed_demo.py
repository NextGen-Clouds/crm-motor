"""
داده نمونه برای دیدن پنل قبل از استفاده واقعی:  python manage.py seed_demo
روی سرور اصلی اجرا نکنید.
"""
import datetime
import random

from django.core.management.base import BaseCommand
from django.utils import timezone

from crm.models import (
    Customer, JobLine, Motorcycle, Part, Payment, ServiceType, StockMove, Technician, Visit,
)

NAMES = [
    ("علی", "رضایی"), ("محمد", "کریمی"), ("حسین", "احمدی"), ("مهدی", "موسوی"),
    ("رضا", "حسینی"), ("امیر", "جعفری"), ("سعید", "نوری"), ("مجید", "صادقی"),
    ("جواد", "رحیمی"), ("حمید", "کاظمی"), ("وحید", "قاسمی"), ("یاسر", "عباسی"),
]
MODELS = ["هوندا ۱۲۵", "هوندا CG ۱۵۰", "باجاج پالس ۱۸۰", "کویر ۲۰۰", "یاماها", "تریل ۲۵۰"]
PRICES = {
    "تعویض روغن موتور": 150000, "روغن‌کاری و تنظیم زنجیر": 80000, "لنت ترمز": 120000,
    "شمع": 60000, "سرویس فیلتر هوا": 70000, "تنظیم سوپاپ": 250000, "سرویس کاربراتور": 300000,
}
PARTS = [
    ("روغن موتور ۱ لیتری", "همه", "عدد", 320000, 400000, 3),
    ("لنت ترمز جلو", "هوندا ۱۲۵", "دست", 180000, 260000, 2),
    ("شمع", "هوندا / باجاج", "عدد", 90000, 140000, 3),
    ("زنجیر و دنده", "هوندا ۱۲۵", "دست", 1400000, 1900000, 1),
    ("فیلتر هوا", "باجاج پالس", "عدد", 150000, 220000, 2),
]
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
            Technician.objects.get_or_create(name="جاوید", defaults={"commission_percent": 0})[0],
        ]
        parts = []
        for name, fits, unit, buy, sell, min_stock in PARTS:
            part, created = Part.objects.get_or_create(
                name=name, defaults=dict(fits=fits, unit=unit, buy_price=buy, sell_price=sell, min_stock=min_stock),
            )
            if created:
                StockMove.objects.create(part=part, qty=rnd.randint(1, 12), kind="purchase", unit_cost=buy, note="موجودی اولیه")
            parts.append(part)

        for i, (first, last) in enumerate(NAMES):
            customer, _ = Customer.objects.get_or_create(
                phone=f"0912{1000000 + i * 7919:07d}",
                defaults={"first_name": first, "last_name": last},
            )
            bike = Motorcycle.objects.create(
                customer=customer, model=rnd.choice(MODELS),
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
        self.stdout.write(self.style.SUCCESS("demo data created"))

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
