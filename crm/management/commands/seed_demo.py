"""
داده نمونه برای دیدن پنل قبل از استفاده واقعی:  python manage.py seed_demo
روی سرور اصلی اجرا نکنید.
"""
import datetime
import random

from django.core.management.base import BaseCommand
from django.utils import timezone

from crm.models import Customer, Motorcycle, ServiceType, Visit, VisitItem

NAMES = [
    ("علی", "رضایی"), ("محمد", "کریمی"), ("حسین", "احمدی"), ("مهدی", "موسوی"),
    ("رضا", "حسینی"), ("امیر", "جعفری"), ("سعید", "نوری"), ("مجید", "صادقی"),
    ("جواد", "رحیمی"), ("حمید", "کاظمی"), ("وحید", "قاسمی"), ("یاسر", "عباسی"),
]
MODELS = ["هوندا ۱۲۵", "هوندا CG ۱۵۰", "باجاج پالس ۱۸۰", "کویر ۲۰۰", "یاماها", "تریل ۲۵۰"]


class Command(BaseCommand):
    help = "ساخت داده نمونه"

    def handle(self, *args, **options):
        rnd = random.Random(7)
        today = timezone.localdate()
        services = list(ServiceType.objects.filter(is_active=True))
        oil = ServiceType.objects.get(name="تعویض روغن موتور")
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
                visit = Visit.objects.create(
                    motorcycle=bike, date=today - datetime.timedelta(days=days_ago), km=km,
                    total_price=rnd.choice([450, 600, 850, 1200, 2500]) * 1000,
                )
                chosen = {oil, *rnd.sample(services, rnd.randint(0, 2))}
                for st in chosen:
                    VisitItem.objects.create(visit=visit, service_type=st)
            bike.current_km = km
            bike.save()
        self.stdout.write(self.style.SUCCESS("demo data created"))
