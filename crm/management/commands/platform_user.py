"""
ساخت حساب پنل مدیریت پیستون، یا رمز تازه برای حساب موجود (فراموشی رمز):
    python manage.py platform_user            # حساب admin
    python manage.py platform_user mohammad
رمز تصادفی فقط یک بار نشان داده می‌شود. این حساب‌ها هیچ ربطی به کاربرهای تعمیرگاه‌ها ندارند.
"""
import re
import secrets

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from crm import tenancy

from .platform import ensure_platform_db


class Command(BaseCommand):
    help = "ساخت حساب پنل پیستون یا رمز تازه برای آن"

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?", default="admin")
        parser.add_argument("--password", default="", help="خالی = تصادفی")

    def handle(self, username, **opts):
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,40}", username):
            raise CommandError("نام کاربری فقط حروف انگلیسی، عدد، نقطه، - و _ (۲ تا ۴۰ حرف).")
        ensure_platform_db()
        password = opts["password"] or secrets.token_urlsafe(12)
        with tenancy.using(tenancy.PLATFORM):
            user, created = User.objects.get_or_create(username=username)
            user.is_staff = user.is_superuser = user.is_active = True
            user.set_password(password)
            user.save()
        self.stdout.write(self.style.SUCCESS("حساب پنل ساخته شد" if created else "رمز تازه گذاشته شد"))
        self.stdout.write(f"نام کاربری: {username}\nرمز عبور: {password}")
