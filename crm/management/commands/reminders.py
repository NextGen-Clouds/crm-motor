"""
اجرای روزانه (با cron):  python manage.py reminders
یادآوری‌های سررسیده را می‌سازد و اگر پنل پیامک تنظیم شده باشد، ارسال می‌کند.
"""
from django.core.management.base import BaseCommand

from crm import services, sms


class Command(BaseCommand):
    help = "ساخت و ارسال یادآوری‌های سرویس"

    def handle(self, *args, **options):
        created = services.prepare_reminders()
        self.stdout.write(f"new reminders: {created}")
        if sms.auto_send_enabled():
            sent, failed = services.send_pending_via_panel()
            self.stdout.write(f"sent: {sent}, failed: {failed}")
        else:
            self.stdout.write("SMS_BACKEND=console: send manually from the phone (due list page)")
