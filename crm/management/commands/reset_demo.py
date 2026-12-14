"""هر شب: نسخه دمو (demo.<دامنه>) پاک و دوباره با داده نمونه ساخته می‌شود. اگر دمو نباشد، کاری نمی‌کند."""
import shutil
from io import StringIO

from django.core.management import call_command
from django.core.management.base import BaseCommand

from crm import tenancy


class Command(BaseCommand):
    help = "بازسازی نسخه دمو با داده نمونه"

    def handle(self, *args, **options):
        if not tenancy.exists(tenancy.DEMO):
            self.stdout.write("دمو وجود ندارد.")
            return
        shutil.rmtree(tenancy.db_path(tenancy.DEMO).parent)
        shutil.rmtree(tenancy.media_root(tenancy.DEMO), ignore_errors=True)
        call_command("create_tenant", tenancy.DEMO, demo=True, name="تعمیرگاه نمونه", verbosity=0, stdout=StringIO())
        self.stdout.write("دمو از نو ساخته شد.")
