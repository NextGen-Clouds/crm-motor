"""
اجرای یک دستور مدیریت روی دیتابیس پلتفرم (حساب‌های پنل مدیریت پیستون):
    python manage.py platform migrate --noinput
اگر دیتابیس هنوز نیست، ساخته می‌شود.
"""
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from crm import tenancy


def ensure_platform_db():
    settings.PLATFORM_DB.parent.mkdir(parents=True, exist_ok=True)
    with tenancy.using(tenancy.PLATFORM):
        call_command("migrate", interactive=False, verbosity=0)


class Command(BaseCommand):
    help = "اجرای یک دستور مدیریت روی دیتابیس پلتفرم"

    def add_arguments(self, parser):
        parser.add_argument("command_name")
        parser.add_argument("args", nargs="*")

    def run_from_argv(self, argv):
        self._extra = argv[3:]
        super().run_from_argv(argv[:3])

    def handle(self, command_name, *args, **options):
        extra = getattr(self, "_extra", list(args))
        settings.PLATFORM_DB.parent.mkdir(parents=True, exist_ok=True)
        with tenancy.using(tenancy.PLATFORM):
            call_command(command_name, *extra)
