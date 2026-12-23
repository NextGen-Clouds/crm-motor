"""
ساخت تعمیرگاه تازه با دیتابیس و پوشه عکس جدا:
    python manage.py create_tenant rezamotor --name "تعمیرگاه رضا موتور"
آدرسش می‌شود rezamotor.<TENANT_DOMAIN>. روی سرور از deploy/add-shop.sh استفاده کنید (گواهی HTTPS هم می‌گیرد).
"""
import secrets
import shutil
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from crm import tenancy
from crm.models import ShopSettings

DEMO_USER, DEMO_PASSWORD = "demo", "demo"


class Command(BaseCommand):
    help = "ساخت تعمیرگاه تازه با دیتابیس جدا"

    def add_arguments(self, parser):
        parser.add_argument("slug", help="نام انگلیسی آدرس، مثل rezamotor (حروف کوچک، عدد و خط تیره)")
        parser.add_argument("--name", default="", help="نام تعمیرگاه")
        parser.add_argument("--demo", action="store_true", help="با داده نمونه و کاربر demo/demo")
        parser.add_argument("--password", default="", help="رمز کاربر admin (خالی = تصادفی)")
        parser.add_argument("--username", default="admin", help="نام کاربری مدیر (مثلاً موبایل صاحب تعمیرگاه)")
        parser.add_argument("--owner", default="", help="نام صاحب تعمیرگاه")
        parser.add_argument("--phone", default="", help="تلفن تعمیرگاه")

    def handle(self, *args, **opts):
        slug = opts["slug"].strip().lower()
        if not tenancy.valid_slug(slug):
            raise CommandError("نام آدرس فقط حروف کوچک انگلیسی، عدد و خط تیره (۱ تا ۳۰ حرف)، و غیر از نام‌های رزرو.")
        if not tenancy.exists(slug) and tenancy.resolve(slug):
            raise CommandError(f"«{slug}» آدرس قبلی تعمیرگاه «{tenancy.resolve(slug)}» است و لینک‌هایش به آن می‌رود.")
        folder = tenancy.db_path(slug).parent
        media = tenancy.media_root(slug)
        # Exclusive mkdir is the reservation. Only its creator may clean it up.
        try:
            folder.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise CommandError(f"تعمیرگاه «{slug}» از قبل هست.") from exc
        try:
            (folder / ".creating").touch()
            media.mkdir(parents=True, exist_ok=False)
            try:
                self.initialize(slug, opts)
                (folder / ".creating").unlink()
            except Exception:
                shutil.rmtree(media)
                raise
        except Exception:
            shutil.rmtree(folder)
            raise

    def initialize(self, slug, opts):
        with tenancy.using(slug):
            call_command("migrate", interactive=False, verbosity=0)
            shop = ShopSettings.load()
            shop.name = opts["name"] or ("تعمیرگاه نمونه" if opts["demo"] else slug)
            if opts["phone"]:
                shop.phone = opts["phone"]
            shop.save()
            if opts["demo"]:
                call_command("seed_demo", verbosity=0, stdout=StringIO())
                user = User.objects.create_superuser(DEMO_USER, password=DEMO_PASSWORD)
                username, password = DEMO_USER, DEMO_PASSWORD
            else:
                password = opts["password"] or secrets.token_urlsafe(9)
                user = User.objects.create_superuser(opts["username"] or "admin", password=password)
                if opts["owner"]:
                    user.first_name = opts["owner"][:150]
                    user.save(update_fields=["first_name"])
                username = user.username
        self.stdout.write(self.style.SUCCESS(f"تعمیرگاه «{slug}» ساخته شد: {tenancy.host_for(slug) or slug}"))
        self.stdout.write(f"نام کاربری: {username}\nرمز عبور: {password}")
