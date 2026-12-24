"""اندازه‌گیری شبانه برای صفحه «وضعیت سرور» پنل پیستون (deploy/crontab)."""
from django.core.management.base import BaseCommand

from crm import monitor, tenancy


class Command(BaseCommand):
    help = "ثبت حجم دیسک و مصرف هر تعمیرگاه"

    def handle(self, *args, **options):
        if not tenancy.platform_ready():
            return
        self.stdout.write(f"{monitor.sample()} تعمیرگاه اندازه‌گیری شد")
