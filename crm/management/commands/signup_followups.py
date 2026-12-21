"""
اجرای دوره‌ای (cron، هر ۱۵ دقیقه بین ۹ تا ۲۰):  python manage.py signup_followups
پیامک پیگیری برای ثبت‌نامی‌هایی که هنوز کاری ثبت نکرده‌اند (crm/followups.py).
"""
from django.core.management.base import BaseCommand

from crm import followups


class Command(BaseCommand):
    help = "پیامک پیگیری برای تعمیرگاه‌های تازه‌ای که هنوز کار ثبت نکرده‌اند"

    def handle(self, *args, **options):
        result = followups.run(stdout=self.stdout)
        if any(result.values()):
            self.stdout.write(f"sent: {result['sent']}, failed: {result['failed']}, skipped: {result['skipped']}")
