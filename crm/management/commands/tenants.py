"""
اجرای یک دستور برای همه تعمیرگاه‌های جدا (غیر از تعمیرگاه اصلی):
    python manage.py tenants migrate --noinput
    python manage.py tenants reminders
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand

from crm import tenancy


class Command(BaseCommand):
    help = "اجرای یک دستور مدیریت برای همه تعمیرگاه‌ها"

    def add_arguments(self, parser):
        parser.add_argument("command_name")
        parser.add_argument("args", nargs="*")

    def run_from_argv(self, argv):
        # آرگومان‌های دستور اصلی (مثل --noinput) دست‌نخورده به همان دستور می‌رسند
        self._extra = argv[3:]
        super().run_from_argv(argv[:3])

    def handle(self, command_name, *args, **options):
        extra = getattr(self, "_extra", list(args))
        failed = 0
        for slug in tenancy.all_slugs():
            self.stdout.write(f"== {slug}")
            try:
                with tenancy.using(slug):
                    call_command(command_name, *extra)
            except Exception as exc:  # noqa: BLE001 - یک تعمیرگاه خراب نباید بقیه را متوقف کند
                failed += 1
                self.stderr.write(f"   ✘ {slug}: {exc}")
        if failed:
            raise SystemExit(1)
