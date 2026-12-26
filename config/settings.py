"""
تنظیمات پروژه. مقادیر حساس از متغیرهای محیطی خوانده می‌شوند
(روی سرور از فایل .env که systemd می‌خواند؛ نمونه در .env.example).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", True)

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off")
    SECRET_KEY = "dev-only-insecure-key-change-me"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "crm",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "crm.monitor.RequestMeter",
    "crm.seo.SeoMiddleware",
    "crm.tenancy.TenantMiddleware",
    "crm.site.SiteHostMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "crm.context_processors.shop",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(env("SQLITE_PATH", BASE_DIR / "db.sqlite3")),
        "OPTIONS": {
            # WAL برای کار همزمان گوشی و کامپیوتر بهتر است
            "init_command": "PRAGMA journal_mode=WAL;",
            "transaction_mode": "IMMEDIATE",
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "fa"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# عکس‌های کارت کار. روی سرور nginx مستقیم از این پوشه سرو می‌کند.
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", BASE_DIR / "media"))
# عکس‌ها در مرورگر کوچک می‌شوند؛ این سقف برای اطمینان است.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
# شمارش انبار و گرانی یک‌جا برای هر قطعه یک فیلد می‌فرستند؛ انبار بزرگ بیشتر از ۱۰۰۰ قطعه (پیش‌فرض جنگو) دارد
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000
PHOTO_MAX_BYTES = 6 * 1024 * 1024

# --- برند ---
BRAND_NAME = env("BRAND_NAME", "پیستون")
BRAND_NAME_EN = env("BRAND_NAME_EN", "Piston")
BRAND_TAGLINE = env("BRAND_TAGLINE", "نرم‌افزار هوشمند تعمیرگاه موتورسیکلت")
# نام شرکت سازنده؛ کوچک زیر نام برنامه می‌آید (ورود، منو، صفحه مشتری)
BRAND_COMPANY = env("BRAND_COMPANY", "Piston Labs")

# چند تعمیرگاه (crm/tenancy.py): هر تعمیرگاه دیگر روی <slug>.<TENANT_DOMAIN> با دیتابیس و عکس جدا
TENANT_DOMAIN = env("TENANT_DOMAIN", "").lower()
TENANTS_DIR = Path(env("TENANTS_DIR", DATABASES["default"]["NAME"].parent / "tenants"))
TENANT_MEDIA_ROOT = Path(env("TENANT_MEDIA_ROOT", DATABASES["default"]["NAME"].parent / "tenant-media"))
# دیتابیس پلتفرم: حساب‌های پنل مدیریت پیستون (pistonlabs.ir/panel)، جدا از همه تعمیرگاه‌ها
PLATFORM_DB = Path(env("PLATFORM_DB", DATABASES["default"]["NAME"].parent / "platform" / "db.sqlite3"))
# تنظیمات سایت معرفی که از پنل عوض می‌شوند (راه‌های تماس)
SITE_CONFIG_FILE = Path(env("SITE_CONFIG_FILE", PLATFORM_DB.parent / "site.json"))
# وقتی گواهی همه زیرآدرس‌ها را دارد (deploy/https-arvan.sh)، تعمیرگاه تازه بدون نصب دوباره کار می‌کند
WILDCARD_HOSTS = env_bool("WILDCARD_HOSTS", False)
if TENANT_DOMAIN and WILDCARD_HOSTS:
    ALLOWED_HOSTS.append("." + TENANT_DOMAIN)
    CSRF_TRUSTED_ORIGINS.append(f"https://*.{TENANT_DOMAIN}")

# سایت معرفی (مثلاً pistonlabs.ir): روی این آدرس‌ها صفحه معرفی می‌آید، نه خود برنامه
SITE_HOSTS = [h.lower() for h in env_list("SITE_HOSTS", "")]

# Public help only. The optional second opinion is restricted to a loopback model.
OSTA_ENABLED = env_bool("OSTA_ENABLED", True)
OSTA_LOCAL_MODEL = env("OSTA_LOCAL_MODEL", "").strip()
OSTA_LOCAL_PORT = env("OSTA_LOCAL_PORT", "8080")
# آدرس تعمیرگاه اصلی (مثلاً https://kavir-javadieh.pistonlabs.ir)؛ لینک‌های قدیمی سایت معرفی به این‌جا می‌روند
APP_URL = env("APP_URL", "").rstrip("/")
# راه‌های تماس روی سایت معرفی (پیش‌فرض‌ها؛ از پنل پیستون عوض می‌شوند و در SITE_CONFIG_FILE می‌مانند)
SITE_CONTACT = {
    "whatsapp": env("SITE_WHATSAPP", ""),    # مثل 989121234567
    "instagram": env("SITE_INSTAGRAM", "piston.labs"),
    "phone": env("SITE_PHONE", ""),          # مثل 09121234567
    "email": env("SITE_EMAIL", ""),
    "address": env("SITE_ADDRESS", ""),
    "telegram": env("SITE_TELEGRAM", ""),
    "support_hours": env("SITE_SUPPORT_HOURS", ""),
}
STORAGES = {
    "default": {"BACKEND": "crm.tenancy.TenantFileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "crm:dashboard"
LOGOUT_REDIRECT_URL = "login"

# نشست طولانی تا برادرتان هر روز مجبور به ورود دوباره نباشد
SESSION_COOKIE_AGE = 60 * 60 * 24 * 60

# DJANGO_HTTPS=0 فقط برای آزمایش روی IP، تا وقتی دامنه و گواهی HTTPS نداریم.
# در این حالت رمز عبور رمزنگاری‌نشده در اینترنت می‌رود؛ زود دامنه و HTTPS بگیرید.
HTTPS = env_bool("DJANGO_HTTPS", True)

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = HTTPS
    CSRF_COOKIE_SECURE = HTTPS
    SECURE_SSL_REDIRECT = HTTPS and env_bool("DJANGO_SSL_REDIRECT", True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # HSTS: مرورگر تا ۳۰ روز فقط با HTTPS وصل می‌شود. فقط وقتی HTTPS واقعاً فعال است.
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", 30 * 24 * 3600)) if HTTPS else 0

# عمداً روشن نمی‌کنیم: HSTS برای همه زیردامنه‌ها و فهرست preload مرورگرها تقریباً برگشت‌ناپذیرند
# و شاید بعداً زیردامنه‌ای (مثلاً برای هر تعمیرگاه) بدون HTTPS داشته باشیم.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

# کش مشترک بین workerهای gunicorn (برای قفل ورود). کنار دیتابیس نگه داشته می‌شود.
CACHES = {
    "default": {
        "BACKEND": "crm.limits.FileCache",
        "LOCATION": str(DATABASES["default"]["NAME"].parent / "cache"),
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}

# قفل ورود: بعد از این تعداد رمز اشتباه از یک IP، ورود تا چند دقیقه بسته می‌شود
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 15 * 60

# --- پیامک ---
# console: پیامک واقعی نمی‌فرستد، فقط در لاگ می‌نویسد (برای تست)
# kavenegar: ارسال واقعی از طریق کاوه‌نگار
SMS_BACKEND = env("SMS_BACKEND", "console")
KAVENEGAR_API_KEY = env("KAVENEGAR_API_KEY", "")
SMS_SENDER = env("SMS_SENDER", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"crm": {"handlers": ["console"], "level": "INFO"}},
}
