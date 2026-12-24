import datetime
import hashlib
import json
import math
import random
import secrets
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.db.models import Exists, Max, OuterRef, Q, Sum
from django.utils import timezone


DEFAULT_INTAKE_FAULTS = "\n".join([
    "روشن نمی‌شود", "سخت روشن می‌شود", "خاموش می‌کند", "روغن‌ریزی", "صدای موتور", "صدای زنجیر",
    "ترمز ضعیف است", "دود می‌کند", "باتری خالی می‌شود", "چراغ‌ها کار نمی‌کنند", "سرویس کامل", "تعویض روغن",
])
DEFAULT_INTAKE_CHECKS = "\n".join([
    "آینه‌ها", "چراغ جلو", "چراغ عقب و ترمز", "راهنماها", "بوق", "ترمز جلو", "ترمز عقب", "لاستیک‌ها",
    "باتری و استارت", "کیلومترشمار", "بدنه جلو - چپ", "بدنه جلو - راست", "بدنه عقب - چپ", "بدنه عقب - راست",
    "قفل و سوئیچ",
])
DEFAULT_INTAKE_ITEMS = "\n".join(["سوئیچ", "ریموت", "کلاه کاسکت", "مدارک موتور", "قفل", "باکس / خورجین"])


def default_booking_days():
    """روزهای کاری نوبت آنلاین: شنبه (۰) تا پنج‌شنبه (۵)؛ جمعه (۶) تعطیل."""
    return [0, 1, 2, 3, 4, 5]


class ShopSettings(models.Model):
    """تنظیمات مغازه. فقط یک ردیف دارد؛ با ShopSettings.load() بخوانید."""

    name = models.CharField("نام مغازه", max_length=100, default="تعمیرگاه موتور جاوید")
    phone = models.CharField("تلفن مغازه", max_length=30, blank=True)
    reminder_template = models.TextField(
        "متن پیامک یادآوری",
        default=(
            "سلام {name}\n"
            "وقت {service} برای {bike} رسیده.\n"
            "کد شما: {code}\n"
            "{shop} {phone}"
        ),
        help_text="جای‌نگهدارها: {name} نام مشتری، {service} نوع سرویس، {bike} مدل موتور، "
        "{code} کد پیگیری، {shop} نام مغازه، {phone} تلفن مغازه. "
        "هر ۷۰ حرف فارسی یک پیامک حساب می‌شود.",
    )
    lead_days = models.PositiveIntegerField(
        "چند روز قبل از سررسید یادآوری شود", default=2
    )
    experiment_enabled = models.BooleanField(
        "آزمایش با گروه کنترل فعال است",
        default=False,
        help_text="وقتی فعال است، به مشتریان گروه کنترل پیامک نمی‌رود تا اثر پیامک قابل اندازه‌گیری باشد.",
    )
    return_window_days = models.PositiveIntegerField(
        "تا چند روز بعد از یادآوری، مراجعه «برگشت» حساب شود", default=30
    )
    address = models.CharField("آدرس مغازه", max_length=200, blank=True)
    # فاکتور رسمی: مشخصات فروشنده
    legal_name = models.CharField("نام فروشنده روی فاکتور رسمی", max_length=120, blank=True,
                                  help_text="خالی = نام مغازه")
    economic_code = models.CharField("کد اقتصادی", max_length=20, blank=True)
    national_id = models.CharField("شناسه ملی / کد ملی", max_length=20, blank=True)
    registration_no = models.CharField("شماره ثبت", max_length=20, blank=True)
    postal_code = models.CharField("کد پستی", max_length=10, blank=True)
    vat_percent = models.DecimalField("مالیات بر ارزش افزوده (درصد)", max_digits=4, decimal_places=1, default=10)
    # دسترسی نقش‌ها: {"reception": {"prices": true, ...}, "worker": {...}}؛ کلید نبود = پیش‌فرض (permissions.SECTIONS)
    role_access = models.JSONField("دسترسی نقش‌ها", default=dict, blank=True)
    card_number = models.CharField(
        "شماره کارت برای کارت‌به‌کارت", max_length=25, blank=True,
        help_text="روی فاکتور و صفحه مشتری نمایش داده می‌شود.",
    )
    card_owner = models.CharField("نام صاحب کارت", max_length=60, blank=True)
    bank_name = models.CharField("نام بانک", max_length=40, blank=True)
    iban = models.CharField(
        "شماره شبا", max_length=34, blank=True, help_text="مثل IR12 3456 ...؛ روی فاکتور و صفحه مشتری می‌آید.",
    )
    estimate_template = models.TextField(
        "متن پیامک برآورد هزینه",
        default="سلام {name}\nبرآورد هزینه تعمیر {bike}: {total} تومان\nبرای دیدن جزئیات و تأیید:\n{link}\n{shop}",
        help_text="جای‌نگهدارها: {name} {bike} {total} {link} {shop} {phone}",
    )
    ready_template = models.TextField(
        "متن پیامک آماده تحویل",
        default="سلام {name}\n{bike} شما آماده تحویل است.\nمبلغ قابل پرداخت: {balance} تومان\nفاکتور: {link}\n{shop} {phone}",
        help_text="جای‌نگهدارها: {name} {bike} {total} {balance} {link} {shop} {phone}",
    )
    debt_template = models.TextField(
        "متن پیامک یادآوری بدهی",
        default="سلام {name}\nمانده حساب شما در {shop}: {balance} تومان\n{card}\nبا تشکر",
        help_text="جای‌نگهدارها: {name} {balance} {card} {shop} {phone}",
    )
    appointment_template = models.TextField(
        "متن پیامک یادآوری نوبت",
        default="سلام {name}\nنوبت شما در {shop}: {date} ساعت {time}\n{phone}",
        help_text="جای‌نگهدارها: {name} {date} {time} {shop} {phone}",
    )
    recommendation_template = models.TextField(
        "متن پیامک پیگیری کار پیشنهادی",
        default="سلام {name}\nدفعه قبل پیشنهاد کردیم «{work}» برای {bike} انجام شود.\nبرای نوبت تماس بگیرید: {phone}\n{shop}",
        help_text="جای‌نگهدارها: {name} {work} {bike} {shop} {phone}",
    )
    auto_status_sms = models.BooleanField(
        "پیامک خودکار «آماده تحویل»", default=True,
        help_text="اگر پنل پیامک تنظیم شده باشد، با زدن وضعیت «آماده تحویل» پیامک خودکار می‌رود.",
    )
    auto_intake_sms = models.BooleanField(
        "پیامک خودکار «پذیرش موتور»", default=True,
        help_text="اگر پنل پیامک تنظیم شده باشد، بعد از پذیرش، شماره کار و لینک پیگیری برای مشتری می‌رود.",
    )
    receipt_note = models.TextField(
        "متن پایین رسید پذیرش", blank=True,
        default="لطفاً این رسید را تا زمان تحویل موتور نگه دارید.\n"
        "وضعیت تعمیر را با اسکن کد بالا ببینید.\n"
        "مسئولیت وسایل داخل موتور با مشتری است.",
    )
    opening_cash = models.BigIntegerField(
        "موجودی اول صندوق (تومان)", default=0,
        help_text="پولی که روز شروع استفاده از نرم‌افزار در صندوق بود.",
    )
    opening_bank = models.BigIntegerField(
        "موجودی اول حساب بانکی (تومان)", default=0,
    )
    warranty_days = models.PositiveIntegerField(
        "گارانتی تعمیر (روز)", default=30,
        help_text="از روز تحویل. صفر یعنی گارانتی نمی‌دهیم. برای هر کار جدا هم قابل تغییر است.",
    )
    warranty_km = models.PositiveIntegerField(
        "گارانتی تعمیر (کیلومتر)", default=1000,
        help_text="هرکدام زودتر تمام شود. صفر یعنی محدودیت کیلومتر ندارد.",
    )
    warranty_note = models.TextField(
        "شرایط گارانتی", blank=True,
        default="خرابی ناشی از تصادف، دستکاری یا استفاده نادرست شامل گارانتی نمی‌شود.",
        help_text="زیر فاکتور و در لینک مشتری نشان داده می‌شود.",
    )
    job_number_start = models.PositiveIntegerField(
        "شماره اولین پذیرش", default=1,
        help_text="اگر از برنامه دیگری آمده‌اید، شماره‌ها از این عدد ادامه پیدا می‌کنند.",
    )
    intake_faults = models.TextField(
        "ایرادهای آماده", blank=True, default=DEFAULT_INTAKE_FAULTS,
        help_text="هر خط یک ایراد. در پذیرش با یک ضربه به شرح مشکل اضافه می‌شود.",
    )
    intake_checks = models.TextField(
        "چک‌لیست پذیرش (موارد سالم)", blank=True, default=DEFAULT_INTAKE_CHECKS,
        help_text="هر خط یک مورد. موقع پذیرش همه تیک‌خورده‌اند؛ هر کدام ایراد داشت، تیکش برداشته می‌شود.",
    )
    intake_items = models.TextField(
        "وسایلی که از مشتری تحویل گرفته می‌شود", blank=True, default=DEFAULT_INTAKE_ITEMS,
        help_text="هر خط یک مورد، مثل سوئیچ یا ریموت. روی رسید پذیرش چاپ می‌شود.",
    )
    # نوبت آنلاین (crm/booking.py): صفحه عمومی /book/ که لینکش در بیوی اینستاگرام می‌آید
    booking_on = models.BooleanField("نوبت آنلاین روشن است", default=False)
    booking_days = models.JSONField("روزهای کاری", default=default_booking_days, blank=True)
    booking_start = models.TimeField("از ساعت", default=datetime.time(9, 0))
    booking_end = models.TimeField("تا ساعت", default=datetime.time(18, 0))
    booking_slot = models.PositiveSmallIntegerField("فاصله نوبت‌ها (دقیقه)", default=60)
    booking_capacity = models.PositiveSmallIntegerField("در هر نوبت چند موتور", default=2)
    booking_closed = models.JSONField("روزهای تعطیل", default=list, blank=True)  # ["2026-03-21", ...]
    booking_note = models.CharField("توضیح بالای صفحه نوبت", max_length=200, blank=True)

    class Meta:
        verbose_name = "تنظیمات مغازه"
        verbose_name_plural = "تنظیمات مغازه"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @staticmethod
    def _lines(text):
        seen, out = set(), []
        for line in (text or "").splitlines():
            line = line.strip()[:60]
            if line and line not in seen:
                seen.add(line)
                out.append(line)
        return out[:40]

    @property
    def fault_list(self):
        return self._lines(self.intake_faults)

    @property
    def item_list(self):
        return self._lines(self.intake_items)

    @property
    def check_list(self):
        return self._lines(self.intake_checks)


def random_group():
    return random.choice([Customer.GROUP_TEST, Customer.GROUP_CONTROL])


class Customer(models.Model):
    GROUP_TEST = "test"
    GROUP_CONTROL = "control"
    GROUP_CHOICES = [(GROUP_TEST, "پیامک‌گیر"), (GROUP_CONTROL, "کنترل (بدون پیامک)")]

    TITLE_MR, TITLE_MS = "آقا", "خانم"
    TITLE_CHOICES = [(TITLE_MR, "آقا"), (TITLE_MS, "خانم")]

    title = models.CharField("عنوان", max_length=5, choices=TITLE_CHOICES, blank=True)
    first_name = models.CharField("نام", max_length=50, blank=True)
    last_name = models.CharField("نام خانوادگی", max_length=50, blank=True)
    phone = models.CharField("موبایل", max_length=11, unique=True)
    sms_consent = models.BooleanField("اجازه پیامک داده", default=True)
    # فاکتور رسمی (اختیاری؛ یک بار پر می‌شود و دفعه بعد آماده است)
    national_code = models.CharField("کد ملی / شناسه ملی", max_length=20, blank=True)
    economic_code = models.CharField("کد اقتصادی", max_length=20, blank=True)
    address = models.CharField("نشانی", max_length=250, blank=True)
    postal_code = models.CharField("کد پستی", max_length=10, blank=True)
    ab_group = models.CharField(
        "گروه آزمایش", max_length=10, choices=GROUP_CHOICES, default=random_group
    )
    notes = models.TextField("یادداشت", blank=True)
    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "مشتری"
        verbose_name_plural = "مشتریان"
        ordering = ["-created_at"]

    def __str__(self):
        return self.full_name or self.phone

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def formal_name(self):
        """برای پیامک و فاکتور: «آقای علی جعفری»، «خانم مریم احمدی»؛ بی‌نام: «مشتری گرامی»."""
        name = self.full_name
        if not name:
            return "مشتری گرامی"
        if self.title == self.TITLE_MR:
            return f"آقای {name}"
        if self.title == self.TITLE_MS:
            return f"خانم {name}"
        return name

    @property
    def is_control(self):
        return self.ab_group == self.GROUP_CONTROL

    def balance(self):
        """بدهی مشتری: جمع فاکتورهای تحویل‌شده منهای پرداخت‌ها (مثبت = بدهکار)."""
        billed = (
            Visit.objects.filter(motorcycle__customer=self, status=Visit.STATUS_DELIVERED)
            .aggregate(s=Sum("total_price"))["s"] or 0
        )
        paid = Payment.objects.filter(visit__motorcycle__customer=self).aggregate(s=Sum("amount"))["s"] or 0
        return billed - paid


class BikeBrand(models.Model):
    """کاتالوگ برند موتور برای انتخاب سریع در پذیرش. برند تازه خودکار اضافه می‌شود."""

    name = models.CharField("برند", max_length=40, unique=True)
    name_fa = models.CharField("نام فارسی", max_length=40, blank=True)
    is_iranian = models.BooleanField("تولید/مونتاژ داخل", default=False)
    order = models.PositiveIntegerField("ترتیب", default=100)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "برند موتور"
        verbose_name_plural = "برندها و مدل‌های موتور"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    @classmethod
    def learn(cls, brand, model=""):
        """برند/مدلی که در پذیرش تایپ شده و در کاتالوگ نیست، اضافه می‌شود."""
        brand, model = (brand or "").strip(), (model or "").strip()
        if not brand:
            return
        obj = cls.objects.filter(name__iexact=brand).first() or cls.objects.create(name=brand)
        if model and not obj.models.filter(name__iexact=model).exists():
            BikeModel.objects.create(brand=obj, name=model)


class BikeModel(models.Model):
    brand = models.ForeignKey(BikeBrand, on_delete=models.CASCADE, related_name="models", verbose_name="برند")
    name = models.CharField("مدل", max_length=60)
    order = models.PositiveIntegerField("ترتیب", default=100)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "مدل موتور"
        verbose_name_plural = "مدل‌های موتور"
        ordering = ["order", "name"]
        constraints = [models.UniqueConstraint(fields=["brand", "name"], name="unique_bike_model")]

    def __str__(self):
        return f"{self.brand} {self.name}"


class Motorcycle(models.Model):
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="motorcycles", verbose_name="مشتری"
    )
    brand = models.CharField("برند", max_length=40, blank=True)
    model = models.CharField("مدل موتور", max_length=60, blank=True)
    plate = models.CharField("پلاک", max_length=30, blank=True)
    current_km = models.PositiveIntegerField("آخرین کیلومتر", null=True, blank=True)
    daily_km = models.PositiveIntegerField(
        "میانگین کیلومتر روزانه", null=True, blank=True,
        help_text="برای پیش‌بینی زمان سرویس بعدی. پیک‌ها معمولاً خیلی بیشتر می‌رانند.",
    )
    # کد برچسب QR روی بدنه (/b/<کد>/)؛ تصادفی و بی‌معنی، تا از روی آن چیزی درباره مشتری معلوم نشود
    tag = models.CharField("کد برچسب QR", max_length=16, null=True, blank=True, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "موتور"
        verbose_name_plural = "موتورها"
        ordering = ["created_at"]

    def __str__(self):
        parts = [p for p in (self.title, self.plate) if p]
        return " - ".join(parts) or f"موتور #{self.pk}"

    @property
    def title(self):
        """«Honda ADV 150»"""
        return " ".join(p for p in (self.brand, self.model) if p)

    def ensure_tag(self):
        """کد برچسب؛ فقط وقتی اولین برچسب چاپ می‌شود ساخته می‌شود و بعد ثابت می‌ماند."""
        for _ in range(5):
            if self.tag:
                break
            code = secrets.token_hex(6)
            try:
                with transaction.atomic():
                    Motorcycle.objects.filter(pk=self.pk, tag__isnull=True).update(tag=code)
            except IntegrityError:
                continue
            self.refresh_from_db(fields=["tag"])
        return self.tag


class ServiceType(models.Model):
    name = models.CharField("نام خدمت", max_length=60, unique=True)
    interval_km = models.PositiveIntegerField(
        "فاصله سرویس بعدی (کیلومتر)", null=True, blank=True
    )
    interval_days = models.PositiveIntegerField(
        "فاصله سرویس بعدی (روز)", null=True, blank=True
    )
    default_price = models.PositiveIntegerField(
        "اجرت پیش‌فرض (تومان)", default=0,
        help_text="موقع ثبت کار خودکار پر می‌شود و قابل تغییر است.",
    )
    order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "نوع خدمت (تعرفه اجرت)"
        verbose_name_plural = "انواع خدمات (تعرفه اجرت)"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    @property
    def is_periodic(self):
        return bool(self.interval_km or self.interval_days)


class ServicePackage(models.Model):
    """پکیج آماده: چند اجرت و قطعه که همیشه با هم انجام می‌شوند («سرویس کامل ۱۲۵»).

    قیمت در پکیج ذخیره نمی‌شود؛ همیشه قیمت امروز تعرفه و انبار حساب می‌شود تا با گران شدن قطعه کهنه نشود.
    """

    name = models.CharField("نام پکیج", max_length=60, unique=True)
    order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "پکیج آماده"
        verbose_name_plural = "پکیج‌های آماده"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class ServicePackageItem(models.Model):
    """یک ردیف پکیج: یا یک خدمت از تعرفه، یا یک قطعه از انبار."""

    package = models.ForeignKey(ServicePackage, on_delete=models.CASCADE, related_name="items", verbose_name="پکیج")
    service_type = models.ForeignKey(ServiceType, on_delete=models.CASCADE, null=True, blank=True, related_name="+",
                                     verbose_name="خدمت")
    part = models.ForeignKey("Part", on_delete=models.CASCADE, null=True, blank=True, related_name="+",
                             verbose_name="قطعه")
    qty = models.DecimalField("تعداد", max_digits=10, decimal_places=2, default=1)

    class Meta:
        verbose_name = "ردیف پکیج"
        verbose_name_plural = "ردیف‌های پکیج"
        ordering = ["id"]
        constraints = [models.CheckConstraint(
            condition=(models.Q(service_type__isnull=False, part__isnull=True)
                       | models.Q(service_type__isnull=True, part__isnull=False)),
            name="package_item_service_or_part",
        )]

    def __str__(self):
        return self.name

    @property
    def name(self):
        return self.service_type.name if self.service_type_id else self.part.name

    @property
    def usable(self):
        return self.service_type.is_active if self.service_type_id else self.part.is_active

    @property
    def unit_price(self):
        return self.service_type.default_price if self.service_type_id else self.part.sell_price

    @property
    def amount(self):
        return int((self.qty * self.unit_price).quantize(Decimal(1)))


class Technician(models.Model):
    name = models.CharField("نام", max_length=60)
    phone = models.CharField("موبایل", max_length=11, blank=True)
    commission_percent = models.DecimalField(
        "پورسانت از اجرت (درصد)", max_digits=5, decimal_places=2, default=0
    )
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "تعمیرکار"
        verbose_name_plural = "تعمیرکاران"
        ordering = ["name"]

    def __str__(self):
        return self.name


# فهرست قبلی؛ فقط برای نشان دادن چک‌لیست کارهایی که پیش از قابل‌تنظیم شدن فهرست پذیرش شده‌اند
INTAKE_CHECKLIST = [
    "آینه‌ها", "چراغ جلو", "چراغ عقب و ترمز", "راهنماها", "بوق", "ترمز جلو",
    "ترمز عقب", "لاستیک‌ها", "باتری و استارت", "کیلومترشمار", "بدنه و قاب‌ها", "قفل و سوئیچ",
]


class Visit(models.Model):
    """کارت کار: یک بار آمدن موتور به تعمیرگاه، از پذیرش تا تحویل."""

    STATUS_RECEIVED = "received"
    STATUS_WAITING_APPROVAL = "approval"
    STATUS_IN_PROGRESS = "progress"
    STATUS_WAITING_PARTS = "parts"
    STATUS_READY = "ready"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_RECEIVED, "پذیرش شد"),
        (STATUS_WAITING_APPROVAL, "منتظر تأیید مشتری"),
        (STATUS_IN_PROGRESS, "در حال تعمیر"),
        (STATUS_WAITING_PARTS, "منتظر قطعه"),
        (STATUS_READY, "آماده تحویل"),
        (STATUS_DELIVERED, "تحویل شد"),
        (STATUS_CANCELLED, "لغو شد"),
    ]
    OPEN_STATUSES = [
        STATUS_RECEIVED, STATUS_WAITING_APPROVAL, STATUS_IN_PROGRESS,
        STATUS_WAITING_PARTS, STATUS_READY,
    ]

    motorcycle = models.ForeignKey(
        Motorcycle, on_delete=models.CASCADE, related_name="visits", verbose_name="موتور"
    )
    date = models.DateField("تاریخ پذیرش", default=datetime.date.today)
    km = models.PositiveIntegerField("کیلومتر", null=True, blank=True)
    status = models.CharField("وضعیت", max_length=12, choices=STATUS_CHOICES, default=STATUS_RECEIVED)
    complaint = models.TextField("شرح مشکل از زبان مشتری", blank=True)
    notes = models.TextField("یادداشت تعمیرکار", blank=True)
    technician = models.ForeignKey(
        Technician, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="visits", verbose_name="تعمیرکار",
    )
    intake_checklist = models.JSONField("چک‌لیست پذیرش (موارد سالم)", default=list, blank=True)
    intake_checks_all = models.JSONField("فهرست چک‌لیست هنگام پذیرش", default=list, blank=True)
    number = models.PositiveIntegerField("شماره پذیرش", null=True, blank=True, unique=True)
    promised_date = models.DateField("موعد تحویل", null=True, blank=True)
    estimate = models.PositiveIntegerField("هزینه تقریبی (تومان)", null=True, blank=True)
    urgent = models.BooleanField("فوری", default=False)
    customer_note = models.TextField(
        "توضیح برای مشتری", blank=True, help_text="روی رسید پذیرش چاپ می‌شود.",
    )
    items_received = models.JSONField("وسایل تحویل‌گرفته", default=list, blank=True)
    status_log = models.JSONField("تاریخچه وضعیت", default=list, blank=True)
    source = models.CharField("از کجا آمده", max_length=10, blank=True, help_text="مثلاً finty برای انتقال از اکسل.")
    opening = models.BooleanField(
        "بدهی قبلی", default=False,
        help_text="بدهی مشتری از قبل از پیستون (مثلاً انتقال از اکسل). در فروش و سود ماه حساب نمی‌شود.",
    )
    discount = models.PositiveIntegerField("تخفیف (تومان)", default=0)
    total_price = models.PositiveIntegerField(
        "مبلغ کل (تومان)", null=True, blank=True,
        help_text="خودکار از ردیف‌های کار حساب می‌شود.",
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    submission_id = models.UUIDField(unique=True, null=True, editable=False)
    approved_digest = models.CharField(max_length=64, blank=True, editable=False)
    approved_at = models.DateTimeField("زمان تأیید مشتری", null=True, blank=True)
    # فاکتور رسمی: نام خریدار (اگر غیر از مشتری است، مثلاً شرکت) و درصد مالیات؛ خالی = بدون مالیات
    invoice_buyer = models.CharField("خریدار روی فاکتور رسمی", max_length=120, blank=True)
    invoice_vat = models.DecimalField("مالیات فاکتور رسمی (درصد)", max_digits=4, decimal_places=1, null=True, blank=True)
    approved_total = models.PositiveBigIntegerField(
        "مبلغ تأییدشده", null=True, blank=True,
        help_text="مبلغی که مشتری تأیید کرد؛ اگر جمع کار از آن بیشتر شود، تأیید دوباره لازم است.",
    )
    delivered_at = models.DateTimeField("زمان تحویل", null=True, blank=True)
    pickup_sms_at = models.DateTimeField("آخرین یادآوری «موتورتان را ببرید»", null=True, blank=True, editable=False)
    warranty_days = models.PositiveIntegerField(
        "گارانتی (روز)", null=True, blank=True, help_text="خالی یعنی پیش‌فرض مغازه.",
    )
    warranty_of = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="comebacks",
        verbose_name="برگشتی کار",
        help_text="اگر موتور برای ایراد همان تعمیر برگشته، کار اصلی این‌جاست.",
    )
    warranty_covered = models.BooleanField(
        "رایگان (گارانتی)", default=False,
        help_text="مشتری بابت این کار پولی نمی‌دهد و پورسانتی هم حساب نمی‌شود.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "کارت کار"
        verbose_name_plural = "کارت‌های کار"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"کار #{self.no} - {self.motorcycle}"

    @property
    def no(self):
        """شماره پذیرش که به مشتری گفته و روی رسید چاپ می‌شود."""
        return self.number or self.pk

    @property
    def checklist_rows(self):
        """[(مورد، سالم بود؟)] با همان فهرستی که موقع پذیرش بود (کارهای قدیمی: فهرست قبلی)."""
        items = self.intake_checks_all or (INTAKE_CHECKLIST if self.intake_checklist else [])
        healthy = set(self.intake_checklist or [])
        return [(item, item in healthy) for item in items]

    @property
    def is_late(self):
        """موعد تحویل گذشته و موتور هنوز آماده نیست (آماده تحویل یعنی کار تعمیرگاه تمام شده)."""
        return (
            bool(self.promised_date) and self.is_open and self.status != self.STATUS_READY
            and self.promised_date < timezone.localdate()
        )

    # پیامی که مشتری در صفحه پیگیری برای هر وضعیت می‌بیند
    STATUS_MESSAGES = {
        STATUS_RECEIVED: "موتور شما پذیرش شد و در نوبت بررسی است.",
        STATUS_WAITING_APPROVAL: "برآورد هزینه آماده است؛ منتظر تأیید شما هستیم.",
        STATUS_IN_PROGRESS: "موتور شما در حال تعمیر است.",
        STATUS_WAITING_PARTS: "منتظر رسیدن قطعه هستیم.",
        STATUS_READY: "تعمیر تمام شد؛ موتور شما آماده تحویل است.",
        STATUS_DELIVERED: "موتور تحویل داده شد. ممنون که ما را انتخاب کردید.",
        STATUS_CANCELLED: "این کار لغو شد.",
    }

    def save(self, *args, **kwargs):
        auto_number = False
        if not self.pk:
            # بدهی قبلی شماره پذیرش نمی‌گیرد تا شماره کارهای واقعی پشت سر هم بماند
            if self.number is None and not self.opening:
                self.number, auto_number = Visit.next_number(), True
            if not self.status_log:
                self.status_log = [{"s": self.status, "at": timezone.now().isoformat()}]
        if not auto_number:
            return super().save(*args, **kwargs)
        # دو پذیرش هم‌زمان ممکن است یک شماره بگیرند؛ دومی شماره بعدی را می‌گیرد
        for attempt in range(3):
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if attempt == 2:
                    raise
                self.number = Visit.next_number() + attempt

    @property
    def timeline(self):
        """تغییرهای وضعیت برای صفحه پیگیری مشتری: [{label, at, message}]"""
        labels = dict(self.STATUS_CHOICES)
        rows = []
        for item in self.status_log or []:
            try:
                at = datetime.datetime.fromisoformat(item["at"])
            except (KeyError, TypeError, ValueError):
                continue
            code = item.get("s")
            rows.append({"code": code, "label": labels.get(code, code), "at": at,
                         "message": self.STATUS_MESSAGES.get(code, "")})
        return rows

    @property
    def ready_since(self):
        """روزی که کار «آماده تحویل» شد (آخرین بار)؛ برای موتورهای جامانده."""
        for item in reversed(self.status_log or []):
            if item.get("s") == self.STATUS_READY:
                try:
                    return timezone.localdate(datetime.datetime.fromisoformat(item["at"]))
                except (KeyError, TypeError, ValueError):
                    break
        return self.date

    @staticmethod
    def next_number():
        start = ShopSettings.objects.filter(pk=1).values_list("job_number_start", flat=True).first() or 1
        last = Visit.objects.aggregate(m=Max("number"))["m"] or 0
        return max(last + 1, start)

    @property
    def customer(self):
        return self.motorcycle.customer

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    def _sum(self, kind=None):
        total = Decimal(0)
        for line in self.lines.all():
            if kind is None or line.kind == kind:
                total += line.amount
        return int(total)

    @property
    def labor_total(self):
        return self._sum(JobLine.KIND_LABOR)

    @property
    def parts_total(self):
        return self._sum(JobLine.KIND_PART)

    @property
    def subtotal(self):
        return self._sum()

    @property
    def warranty_waived(self):
        """مبلغی که به‌خاطر گارانتی از مشتری گرفته نمی‌شود."""
        return max(0, self.subtotal - self.discount) if self.warranty_covered else 0

    @property
    def grand_total(self):
        if self.status == self.STATUS_CANCELLED:
            return 0
        return max(0, self.subtotal - self.discount - self.warranty_waived)

    @property
    def commission_labor(self):
        """اجرتی که پورسانت تعمیرکار از آن حساب می‌شود. کار گارانتی پورسانت ندارد."""
        return 0 if self.warranty_covered else self.labor_total

    # --- گارانتی -------------------------------------------------------

    def warranty_info(self, shop=None):
        """
        گارانتی این کار: {"days", "until", "km_until"} یا None.
        فقط کار تحویل‌شده گارانتی دارد. کار برگشتی گارانتی جدا ندارد؛ گارانتی کار اصلی حساب است.
        """
        if self.status != self.STATUS_DELIVERED or not self.delivered_at or self.warranty_of_id:
            return None
        shop = shop or ShopSettings.load()
        days = shop.warranty_days if self.warranty_days is None else self.warranty_days
        if not days:
            return None
        start = timezone.localdate(self.delivered_at)
        km_until = self.km + shop.warranty_km if (self.km and shop.warranty_km) else None
        return {"days": days, "until": start + datetime.timedelta(days=days), "km_until": km_until}

    def in_warranty(self, day=None, km=None, shop=None):
        info = self.warranty_info(shop)
        if not info:
            return False
        day = day or timezone.localdate()
        if day > info["until"]:
            return False
        return not (km and info["km_until"] and km > info["km_until"])

    def warranty_source(self, shop=None):
        """
        کار قبلی همین موتور که هنوز در گارانتی است (برای پیشنهاد «برگشتی گارانتی»).
        تاریخ و کیلومتر همین کار ملاک است.
        """
        shop = shop or ShopSettings.load()
        if not shop.warranty_days and not Visit.objects.filter(
            motorcycle_id=self.motorcycle_id, warranty_days__gt=0
        ).exists():
            return None
        candidates = (
            Visit.objects.filter(
                motorcycle_id=self.motorcycle_id, status=self.STATUS_DELIVERED,
                warranty_of__isnull=True, delivered_at__isnull=False,
            )
            .exclude(pk=self.pk)
            .order_by("-delivered_at")[:5]
        )
        for c in candidates:
            if self.created_at and c.delivered_at > self.created_at:
                continue
            if c.in_warranty(self.date, self.km, shop):
                return c
        return None

    @property
    def paid(self):
        return sum(p.amount for p in self.payments.all())

    @property
    def balance(self):
        return self.grand_total - self.paid

    @property
    def overpayment(self):
        return max(0, -self.balance)

    def quote_digest(self, *, include_discount=True):
        rows = [(line.pk, line.kind, line.part_id, line.service_type_id, line.description,
                 str(Decimal(line.qty).quantize(Decimal("0.01"))), line.unit_price) for line in self.lines.all()]
        payload = [self.token.hex, self.discount if include_discount else None, self.warranty_covered, rows]
        return hashlib.sha256(json.dumps(payload).encode()).hexdigest()

    @property
    def approval_changed(self):
        """مشتری تأیید کرده بود ولی جمع کار بعدش از مبلغ تأییدشده بیشتر شده؛ تأیید دوباره لازم است.

        قانون پیستون (تصمیم صاحب پروژه، دی ۱۴۰۵): فقط «بیشتر شدن مبلغ» تأیید دوباره می‌خواهد. ردیف رایگان،
        عوض شدن توضیح یا کم شدن مبلغ نه؛ و وضعیت کار هم خودکار عوض نمی‌شود (تعمیرکار وسط کار گیج نشود).
        از جمع ذخیره‌شده (total_price) تا فهرست کارها کوئری اضافه نزند.
        """
        return bool(self.approved_at) and self.approved_total is not None and (self.total_price or 0) > self.approved_total

    @property
    def approval_ok(self):
        return bool(self.approved_at) and not self.approval_changed

    @property
    def can_approve(self):
        if not self.lines.exists() or self.warranty_covered:
            return False
        if self.approval_changed:
            return self.is_open
        return not self.approved_at and self.status in (self.STATUS_WAITING_APPROVAL, self.STATUS_RECEIVED)

    def recalc(self, save=True):
        """جمع کل را از ردیف‌ها حساب می‌کند و خدمات دوره‌ای را همگام می‌کند."""
        self.total_price = self.grand_total
        if save:
            # تأیید مشتری این‌جا پاک نمی‌شود: approval_changed با بیشتر شدن جمع خودش «تأیید دوباره لازم» می‌شود
            # و با برگشتن جمع به مبلغ تأییدشده دوباره معتبر است. approved_digest فقط سابقه همان نسخه تأییدشده است.
            Visit.objects.filter(pk=self.pk).update(total_price=self.total_price)
        self.sync_service_items()

    def sync_service_items(self):
        """برای هر اجرت که نوع خدمت دارد، یک «خدمت انجام‌شده» برای یادآوری سرویس بعدی."""
        wanted = {l.service_type_id for l in self.lines.all() if l.service_type_id}
        if self.status == self.STATUS_CANCELLED:
            wanted = set()
        existing = {i.service_type_id: i for i in self.items.all()}
        for st_id, item in existing.items():
            if st_id not in wanted:
                item.delete()
        for st_id in wanted - existing.keys():
            VisitItem.objects.create(visit=self, service_type_id=st_id)

    @transaction.atomic
    def set_status(self, status, *, consumed=()):
        reopening = self.status == self.STATUS_CANCELLED and status != self.status
        if self.status != status and status == self.STATUS_CANCELLED:
            for line in self.lines.filter(kind=JobLine.KIND_PART, part__isnull=False).exclude(
                pk__in=consumed,
            ).select_related("stock_move", "part"):
                if hasattr(line, "stock_move"):
                    StockMove.objects.get_or_create(
                        return_for=line, defaults={"part": line.part, "qty": -line.stock_move.qty,
                        "unit_cost": line.unit_cost, "kind": StockMove.KIND_ADJUST,
                        "note": f"برگشت قطعه از کار لغوشده #{self.no}"})
        elif reopening:
            StockMove.objects.filter(return_for__visit=self).delete()
            # Before migration 0017 a cancelled line kept a zero-quantity stock move.
            for line in self.lines.filter(stock_move__qty=0, kind=JobLine.KIND_PART):
                StockMove.objects.filter(line=line).update(qty=-line.qty, note=f"کار #{self.no}")
        fields = ["status"]
        if status != self.status:
            self.status_log = list(self.status_log or []) + [{"s": status, "at": timezone.now().isoformat()}]
            fields.append("status_log")
        self.status = status
        if status == self.STATUS_DELIVERED and not self.delivered_at:
            self.delivered_at = timezone.now()
            fields.append("delivered_at")
        if status == self.STATUS_CANCELLED:
            self.approved_at = None
            self.total_price = 0
            self.approved_total = None
            self.approved_digest = ""
            fields.extend(["approved_at", "approved_total", "approved_digest", "total_price"])
        elif reopening:
            self.total_price = self.grand_total
            fields.append("total_price")
        self.save(update_fields=fields)
        self.sync_service_items()


def _photo_path(folder, filename):
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "jpg").lower()[:5]
    return f"{folder}/{uuid.uuid4().hex}.{ext}"


def part_photo_path(instance, filename):
    return _photo_path("parts", filename)


def purchase_photo_path(instance, filename):
    return _photo_path("purchases", filename)


def expense_photo_path(instance, filename):
    return _photo_path("expenses", filename)


class Part(models.Model):
    name = models.CharField("نام قطعه", max_length=100)
    code = models.CharField("کد / بارکد", max_length=50, blank=True)
    fits = models.CharField("مناسب برای (مدل‌ها)", max_length=150, blank=True)
    category = models.CharField("دسته", max_length=40, blank=True)
    brand = models.CharField("برند / سازنده", max_length=40, blank=True)
    location = models.CharField("محل در انبار (قفسه)", max_length=40, blank=True)
    unit = models.CharField("واحد", max_length=15, default="عدد")
    buy_price = models.PositiveIntegerField("آخرین قیمت خرید (تومان)", default=0)
    sell_price = models.PositiveIntegerField("قیمت فروش (تومان)", default=0)
    min_stock = models.DecimalField("حداقل موجودی (هشدار)", max_digits=10, decimal_places=2, default=0)
    photo = models.FileField("عکس قطعه", upload_to=part_photo_path, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "قطعه"
        verbose_name_plural = "قطعات (انبار)"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.fits})" if self.fits else self.name

    @property
    def stock(self):
        if hasattr(self, "stock_sum"):
            return self.stock_sum or Decimal(0)
        return self.moves.aggregate(s=Sum("qty"))["s"] or Decimal(0)


class StockMove(models.Model):
    KIND_PURCHASE = "purchase"
    KIND_JOB = "job"
    KIND_SALE = "sale"
    KIND_ADJUST = "adjust"
    KIND_CHOICES = [
        (KIND_PURCHASE, "خرید"), (KIND_JOB, "مصرف در کار"), (KIND_SALE, "فروش مستقیم"),
        (KIND_ADJUST, "اصلاح موجودی"),
    ]

    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="moves", verbose_name="قطعه")
    qty = models.DecimalField("تعداد (+ ورود / − خروج)", max_digits=10, decimal_places=2)
    kind = models.CharField("نوع", max_length=10, choices=KIND_CHOICES)
    unit_cost = models.PositiveIntegerField("قیمت واحد", default=0)
    line = models.OneToOneField(
        "JobLine", on_delete=models.CASCADE, null=True, blank=True, related_name="stock_move"
    )
    return_for = models.OneToOneField(
        "JobLine", on_delete=models.CASCADE, null=True, blank=True, related_name="return_move",
    )
    purchase_line = models.OneToOneField(
        "PurchaseLine", on_delete=models.CASCADE, null=True, blank=True, related_name="stock_move"
    )
    sale_line = models.OneToOneField(
        "SaleLine", on_delete=models.CASCADE, null=True, blank=True, related_name="stock_move"
    )
    note = models.CharField("توضیح", max_length=150, blank=True)
    created_at = models.DateTimeField("تاریخ", auto_now_add=True)

    class Meta:
        verbose_name = "ورود و خروج قطعه"
        verbose_name_plural = "ورود و خروج قطعات"
        ordering = ["-created_at"]


class JobLine(models.Model):
    KIND_LABOR = "labor"
    KIND_PART = "part"
    KIND_OTHER = "other"
    KIND_CHOICES = [(KIND_LABOR, "اجرت"), (KIND_PART, "قطعه"), (KIND_OTHER, "سایر")]

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="lines", verbose_name="کار")
    kind = models.CharField("نوع", max_length=6, choices=KIND_CHOICES)
    service_type = models.ForeignKey(
        ServiceType, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        verbose_name="خدمت",
    )
    part = models.ForeignKey(
        Part, on_delete=models.PROTECT, null=True, blank=True, related_name="+", verbose_name="قطعه"
    )
    description = models.CharField("شرح", max_length=150)
    qty = models.DecimalField("تعداد", max_digits=10, decimal_places=2, default=1)
    unit_price = models.PositiveIntegerField("قیمت واحد (تومان)", default=0)
    unit_cost = models.PositiveIntegerField("قیمت خرید واحد", default=0)

    class Meta:
        verbose_name = "ردیف کار"
        verbose_name_plural = "ردیف‌های کار"
        ordering = ["id"]

    def __str__(self):
        return self.description

    @property
    def amount(self):
        return (self.qty * self.unit_price).quantize(Decimal(1))

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.kind == self.KIND_PART and self.part_id:
            StockMove.objects.update_or_create(
                line=self,
                defaults={
                    "part_id": self.part_id, "qty": -self.qty, "kind": StockMove.KIND_JOB,
                    "unit_cost": self.unit_cost, "note": f"کار #{self.visit_id}",
                },
            )


class Payment(models.Model):
    submission_id = models.UUIDField(unique=True, null=True, editable=False)
    METHOD_CASH = "cash"
    METHOD_POS = "pos"
    METHOD_TRANSFER = "transfer"
    METHOD_CHOICES = [(METHOD_CASH, "نقد"), (METHOD_POS, "کارت‌خوان"), (METHOD_TRANSFER, "کارت‌به‌کارت")]

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="payments", verbose_name="کار")
    amount = models.PositiveIntegerField("مبلغ (تومان)")
    method = models.CharField("روش", max_length=10, choices=METHOD_CHOICES, default=METHOD_CASH)
    date = models.DateField("تاریخ", default=datetime.date.today)
    note = models.CharField("توضیح", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "پرداخت"
        verbose_name_plural = "پرداخت‌ها"
        ordering = ["-date", "-id"]


class VisitItemQuerySet(models.QuerySet):
    def tracked(self):
        return self.filter(next_due_date__isnull=False)

    def open(self):
        """آخرین مورد هر خدمت برای هر موتور؛ یعنی هنوز سرویس بعدی‌اش انجام نشده."""
        newer = VisitItem.objects.filter(
            visit__status=Visit.STATUS_DELIVERED,
            visit__motorcycle=OuterRef("visit__motorcycle"),
            service_type=OuterRef("service_type"),
        ).filter(
            Q(visit__date__gt=OuterRef("visit__date"))
            | Q(visit__date=OuterRef("visit__date"), id__gt=OuterRef("id"))
        )
        return self.tracked().filter(~Exists(newer), visit__status=Visit.STATUS_DELIVERED)


class VisitItem(models.Model):
    """یک خدمت انجام‌شده در یک مراجعه، به‌همراه پیش‌بینی سرویس بعدی."""

    visit = models.ForeignKey(
        Visit, on_delete=models.CASCADE, related_name="items", verbose_name="مراجعه"
    )
    service_type = models.ForeignKey(
        ServiceType, on_delete=models.PROTECT, related_name="+", verbose_name="خدمت"
    )
    next_due_date = models.DateField("تاریخ سرویس بعدی", null=True, blank=True)
    next_due_km = models.PositiveIntegerField("کیلومتر سرویس بعدی", null=True, blank=True)

    objects = VisitItemQuerySet.as_manager()

    class Meta:
        verbose_name = "خدمت انجام‌شده"
        verbose_name_plural = "خدمات انجام‌شده"

    def __str__(self):
        return str(self.service_type)

    def compute_due(self):
        st = self.service_type
        visit = self.visit
        candidates = []
        if st.interval_days:
            candidates.append(visit.date + datetime.timedelta(days=st.interval_days))
        daily = visit.motorcycle.daily_km
        if st.interval_km and daily:
            candidates.append(
                visit.date + datetime.timedelta(days=math.ceil(st.interval_km / daily))
            )
        self.next_due_date = min(candidates) if candidates else None
        self.next_due_km = (
            visit.km + st.interval_km if (st.interval_km and visit.km is not None) else None
        )

    def save(self, *args, **kwargs):
        self.compute_due()
        super().save(*args, **kwargs)


class Reminder(models.Model):
    """
    یک یادآوری برای یک سرویس سررسیده.
    برای مشتری گروه کنترل هم ردیف ساخته می‌شود (با وضعیت holdout) ولی پیامک نمی‌رود؛
    مقایسه برگشت این دو گروه نشان می‌دهد پیامک واقعاً چقدر اثر دارد.
    """

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_HOLDOUT = "holdout"
    STATUS_CHOICES = [
        (STATUS_PENDING, "در انتظار ارسال"),
        (STATUS_SENT, "ارسال شد"),
        (STATUS_FAILED, "خطا در ارسال"),
        (STATUS_HOLDOUT, "گروه کنترل (ارسال نمی‌شود)"),
    ]
    CHANNEL_PANEL = "panel"
    CHANNEL_PHONE = "phone"
    CHANNEL_CHOICES = [(CHANNEL_PANEL, "پنل پیامک"), (CHANNEL_PHONE, "گوشی مغازه")]

    visit_item = models.OneToOneField(
        VisitItem, on_delete=models.CASCADE, related_name="reminder", verbose_name="سرویس"
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="reminders", verbose_name="مشتری"
    )
    motorcycle = models.ForeignKey(
        Motorcycle, on_delete=models.CASCADE, related_name="reminders", verbose_name="موتور"
    )
    ab_group = models.CharField("گروه", max_length=10, choices=Customer.GROUP_CHOICES)
    code = models.CharField("کد پیگیری", max_length=6, db_index=True)
    status = models.CharField("وضعیت", max_length=10, choices=STATUS_CHOICES)
    channel = models.CharField("روش ارسال", max_length=10, choices=CHANNEL_CHOICES, blank=True)
    message = models.TextField("متن", blank=True)
    error = models.CharField("خطا", max_length=255, blank=True)
    created_at = models.DateTimeField("ساخته شده", auto_now_add=True)
    sent_at = models.DateTimeField("زمان ارسال", null=True, blank=True)
    returned_visit = models.ForeignKey(
        Visit, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="attributed_reminders", verbose_name="مراجعه برگشتی",
    )
    returned_with_code = models.BooleanField("با کد پیامک برگشت", default=False)

    class Meta:
        verbose_name = "یادآوری"
        verbose_name_plural = "یادآوری‌ها"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.customer} - {self.visit_item.service_type} ({self.get_status_display()})"

    @property
    def reference_date(self):
        """از کی پنجره برگشت شمرده شود: زمان ارسال، یا برای گروه کنترل زمان ساخت."""
        moment = self.sent_at or self.created_at
        return timezone.localdate(moment) if moment else None

    @staticmethod
    def new_code():
        return f"{random.randint(100, 999)}"

    def mark_sent(self, channel):
        self.status = self.STATUS_SENT
        self.channel = channel
        self.sent_at = timezone.now()
        self.error = ""
        self.save(update_fields=["status", "channel", "sent_at", "error"])


# ---------------------------------------------------------------------------
# حساب‌ها: صندوق نقدی و حساب بانکی

ACCOUNT_CASH = "cash"
ACCOUNT_BANK = "bank"
ACCOUNT_CHOICES = [(ACCOUNT_CASH, "صندوق (نقد)"), (ACCOUNT_BANK, "حساب بانکی")]


def account_for_method(method):
    """پرداخت نقدی به صندوق می‌رود؛ کارت‌خوان و کارت‌به‌کارت به حساب بانکی."""
    return ACCOUNT_CASH if method == Payment.METHOD_CASH else ACCOUNT_BANK


class Supplier(models.Model):
    """فروشنده قطعه (بنکدار، لوازم‌یدکی‌فروش و ...)."""

    name = models.CharField("نام", max_length=100)
    phone = models.CharField("تلفن", max_length=30, blank=True)
    address = models.CharField("آدرس", max_length=200, blank=True)
    notes = models.TextField("یادداشت", blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تأمین‌کننده"
        verbose_name_plural = "تأمین‌کنندگان"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def purchases_total(self):
        return sum(inv.total for inv in self.invoices.prefetch_related("lines"))

    def paid_total(self):
        return self.payments.aggregate(s=Sum("amount"))["s"] or 0

    def balance(self):
        """مثبت = ما به این فروشنده بدهکاریم."""
        return self.purchases_total() - self.paid_total()


class PurchaseInvoice(models.Model):
    """فاکتور خرید قطعه: با ثبت آن موجودی انبار زیاد می‌شود."""

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="invoices",
        verbose_name="فروشنده",
    )
    date = models.DateField("تاریخ", default=datetime.date.today)
    number = models.CharField("شماره فاکتور فروشنده", max_length=30, blank=True)
    note = models.CharField("توضیح", max_length=150, blank=True)
    photo = models.FileField("عکس فاکتور", upload_to=purchase_photo_path, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فاکتور خرید"
        verbose_name_plural = "فاکتورهای خرید"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"خرید #{self.pk}"

    @property
    def total(self):
        return int(sum((l.amount for l in self.lines.all()), Decimal(0)))

    @property
    def paid(self):
        return sum(p.amount for p in self.payments.all())


class PurchaseLine(models.Model):
    invoice = models.ForeignKey(
        PurchaseInvoice, on_delete=models.CASCADE, related_name="lines", verbose_name="فاکتور"
    )
    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="+", verbose_name="قطعه")
    qty = models.DecimalField("تعداد", max_digits=10, decimal_places=2)
    unit_cost = models.PositiveIntegerField("قیمت خرید واحد (تومان)", default=0)

    class Meta:
        verbose_name = "ردیف خرید"
        verbose_name_plural = "ردیف‌های خرید"
        ordering = ["id"]

    @property
    def amount(self):
        return (self.qty * self.unit_cost).quantize(Decimal(1))

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        supplier = self.invoice.supplier
        StockMove.objects.update_or_create(
            purchase_line=self,
            defaults={
                "part_id": self.part_id, "qty": self.qty, "kind": StockMove.KIND_PURCHASE,
                "unit_cost": self.unit_cost,
                "note": f"خرید #{self.invoice_id}" + (f" از {supplier}" if supplier else ""),
            },
        )


class SupplierPayment(models.Model):
    """پولی که به فروشنده قطعه داده شده."""

    supplier = models.ForeignKey(
        Supplier, on_delete=models.CASCADE, null=True, blank=True, related_name="payments",
        verbose_name="فروشنده",
    )
    invoice = models.ForeignKey(
        PurchaseInvoice, on_delete=models.CASCADE, null=True, blank=True, related_name="payments",
        verbose_name="فاکتور خرید",
    )
    date = models.DateField("تاریخ", default=datetime.date.today)
    amount = models.PositiveBigIntegerField("مبلغ (تومان)")
    account = models.CharField("از کجا پرداخت شد", max_length=6, choices=ACCOUNT_CHOICES, default=ACCOUNT_CASH)
    note = models.CharField("توضیح", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "پرداخت به فروشنده"
        verbose_name_plural = "پرداخت‌ها به فروشندگان"
        ordering = ["-date", "-id"]


class ExpenseCategory(models.Model):
    name = models.CharField("نام", max_length=50, unique=True)
    order = models.PositiveIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "دسته هزینه"
        verbose_name_plural = "دسته‌های هزینه"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Expense(models.Model):
    """هزینه‌های مغازه: اجاره، قبض، حقوق و پورسانت، ابزار و ..."""

    date = models.DateField("تاریخ", default=datetime.date.today)
    category = models.ForeignKey(
        ExpenseCategory, on_delete=models.PROTECT, related_name="expenses", verbose_name="دسته"
    )
    amount = models.PositiveBigIntegerField("مبلغ (تومان)")
    account = models.CharField("از کجا پرداخت شد", max_length=6, choices=ACCOUNT_CHOICES, default=ACCOUNT_CASH)
    technician = models.ForeignKey(
        Technician, on_delete=models.SET_NULL, null=True, blank=True, related_name="payouts",
        verbose_name="پرداخت به تعمیرکار",
        help_text="برای حقوق، پورسانت یا مساعده تعمیرکار.",
    )
    note = models.CharField("توضیح", max_length=150, blank=True)
    photo = models.FileField("عکس رسید", upload_to=expense_photo_path, blank=True)
    submission_id = models.UUIDField(unique=True, null=True, editable=False)  # ثبت تکراری از اپ
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "هزینه"
        verbose_name_plural = "هزینه‌ها"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.category} - {self.amount}"


class CashMove(models.Model):
    """جابه‌جایی پول که فروش یا هزینه نیست: آورده، برداشت شخصی، واریز صندوق به بانک."""

    KIND_IN = "in"
    KIND_OUT = "out"
    KIND_TO_BANK = "to_bank"
    KIND_TO_CASH = "to_cash"
    KIND_CHOICES = [
        (KIND_IN, "دریافت متفرقه / آورده"),
        (KIND_OUT, "برداشت شخصی"),
        (KIND_TO_BANK, "واریز صندوق به بانک"),
        (KIND_TO_CASH, "برداشت از بانک به صندوق"),
    ]

    date = models.DateField("تاریخ", default=datetime.date.today)
    kind = models.CharField("نوع", max_length=8, choices=KIND_CHOICES)
    amount = models.PositiveBigIntegerField("مبلغ (تومان)")
    account = models.CharField(
        "حساب", max_length=6, choices=ACCOUNT_CHOICES, default=ACCOUNT_CASH,
        help_text="برای دریافت و برداشت. در جابه‌جایی بین صندوق و بانک خودکار است.",
    )
    note = models.CharField("توضیح", max_length=150, blank=True)
    submission_id = models.UUIDField(unique=True, null=True, editable=False)  # ثبت تکراری از اپ
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "جابه‌جایی پول"
        verbose_name_plural = "جابه‌جایی‌های پول"
        ordering = ["-date", "-id"]


class Sale(models.Model):
    """فروش مستقیم قطعه پشت پیشخوان، بدون کارت کار. همیشه همان لحظه پرداخت می‌شود."""

    date = models.DateField("تاریخ", default=datetime.date.today)
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="sales",
        verbose_name="مشتری",
    )
    discount = models.PositiveIntegerField("تخفیف (تومان)", default=0)
    method = models.CharField("روش پرداخت", max_length=10, choices=Payment.METHOD_CHOICES, default=Payment.METHOD_CASH)
    note = models.CharField("توضیح", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فروش مستقیم"
        verbose_name_plural = "فروش‌های مستقیم"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"فروش #{self.pk}"

    @property
    def subtotal(self):
        return int(sum((l.amount for l in self.lines.all()), Decimal(0)))

    @property
    def grand_total(self):
        return max(0, self.subtotal - self.discount)

    @property
    def cost(self):
        return int(sum((l.qty * l.unit_cost for l in self.lines.all()), Decimal(0)))


class SaleLine(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines", verbose_name="فروش")
    part = models.ForeignKey(
        Part, on_delete=models.PROTECT, null=True, blank=True, related_name="+", verbose_name="قطعه"
    )
    description = models.CharField("شرح", max_length=150)
    qty = models.DecimalField("تعداد", max_digits=10, decimal_places=2, default=1)
    unit_price = models.PositiveIntegerField("قیمت واحد (تومان)", default=0)
    unit_cost = models.PositiveIntegerField("قیمت خرید واحد", default=0)

    class Meta:
        verbose_name = "ردیف فروش"
        verbose_name_plural = "ردیف‌های فروش"
        ordering = ["id"]

    @property
    def amount(self):
        return (self.qty * self.unit_price).quantize(Decimal(1))

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.part_id:
            StockMove.objects.update_or_create(
                sale_line=self,
                defaults={
                    "part_id": self.part_id, "qty": -self.qty, "kind": StockMove.KIND_SALE,
                    "unit_cost": self.unit_cost, "note": f"فروش #{self.sale_id}",
                },
            )


# ---------------------------------------------------------------------------
# عکس کار، کار پیشنهادی، نوبت


def job_photo_path(instance, filename):
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "jpg").lower()[:5]
    return f"jobs/{instance.visit_id}/{uuid.uuid4().hex}.{ext}"


class JobPhoto(models.Model):
    STAGE_BEFORE = "before"
    STAGE_AFTER = "after"
    STAGE_CHOICES = [(STAGE_BEFORE, "موقع پذیرش"), (STAGE_AFTER, "بعد از تعمیر")]

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="photos", verbose_name="کار")
    image = models.FileField("عکس", upload_to=job_photo_path)
    stage = models.CharField("مرحله", max_length=6, choices=STAGE_CHOICES, default=STAGE_BEFORE)
    caption = models.CharField("توضیح", max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عکس کار"
        verbose_name_plural = "عکس‌های کار"
        ordering = ["created_at"]


def job_voice_path(instance, filename):
    return f"voices/{instance.visit_id}/{uuid.uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()[:4]}"


class JobVoice(models.Model):
    """یادداشت صوتی تعمیرکار روی کارت کار؛ فقط داخل تعمیرگاه شنیده می‌شود (در لینک مشتری نیست)."""

    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="voices", verbose_name="کار")
    audio = models.FileField("صدا", upload_to=job_voice_path)
    seconds = models.PositiveSmallIntegerField("مدت (ثانیه)", default=0)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             verbose_name="کاربر")
    username = models.CharField("نام کاربر", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "یادداشت صوتی"
        verbose_name_plural = "یادداشت‌های صوتی"
        ordering = ["created_at", "id"]


class Recommendation(models.Model):
    """
    کاری که تعمیرکار پیشنهاد داد ولی مشتری فعلاً انجام نداد (مثلاً «لنت عقب تا ماه بعد»).
    سر وقتش پیگیری می‌شود؛ معمولاً پرسودترین فروش تعمیرگاه همین‌هاست.
    """

    STATUS_OPEN = "open"
    STATUS_DONE = "done"
    STATUS_DISMISSED = "dismissed"
    STATUS_CHOICES = [(STATUS_OPEN, "منتظر پیگیری"), (STATUS_DONE, "انجام شد"), (STATUS_DISMISSED, "منصرف شد")]

    visit = models.ForeignKey(
        Visit, on_delete=models.CASCADE, related_name="recommendations", verbose_name="کار"
    )
    motorcycle = models.ForeignKey(
        Motorcycle, on_delete=models.CASCADE, related_name="recommendations", verbose_name="موتور"
    )
    description = models.CharField("کار پیشنهادی", max_length=150)
    estimate = models.PositiveIntegerField("هزینه تقریبی (تومان)", default=0)
    follow_up = models.DateField("تاریخ پیگیری", null=True, blank=True)
    status = models.CharField("وضعیت", max_length=10, choices=STATUS_CHOICES, default=STATUS_OPEN)
    contacted_at = models.DateTimeField("آخرین پیگیری", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "کار پیشنهادی"
        verbose_name_plural = "کارهای پیشنهادی"
        ordering = ["follow_up", "id"]

    def __str__(self):
        return self.description


class Appointment(models.Model):
    STATUS_PENDING = "pending"
    STATUS_BOOKED = "booked"
    STATUS_ARRIVED = "arrived"
    STATUS_NO_SHOW = "noshow"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "منتظر تأیید"), (STATUS_BOOKED, "رزرو شده"), (STATUS_ARRIVED, "آمد"), (STATUS_NO_SHOW, "نیامد"),
        (STATUS_CANCELLED, "لغو شد"),
    ]

    date = models.DateField("تاریخ")
    time = models.TimeField("ساعت", null=True, blank=True)
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="appointments",
        verbose_name="مشتری",
    )
    title = models.CharField("عنوان", max_length=5, choices=Customer.TITLE_CHOICES, blank=True)
    name = models.CharField("نام", max_length=100, blank=True)
    phone = models.CharField("موبایل", max_length=11)
    bike = models.CharField("موتور", max_length=60, blank=True)
    service = models.CharField("کار درخواستی", max_length=150, blank=True)
    status = models.CharField("وضعیت", max_length=10, choices=STATUS_CHOICES, default=STATUS_BOOKED)
    visit = models.ForeignKey(
        Visit, on_delete=models.SET_NULL, null=True, blank=True, related_name="appointments",
        verbose_name="کارت کار",
    )
    # درخواست آنلاین: کد تصادفی صفحه پیگیری خود مشتری (/book/r/<کد>/)؛ خالی = نوبتی که خود تعمیرگاه ثبت کرده
    token = models.CharField("کد پیگیری نوبت آنلاین", max_length=32, blank=True, db_index=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نوبت"
        verbose_name_plural = "نوبت‌ها"
        ordering = ["date", "time", "id"]

    def __str__(self):
        return f"{self.name or self.phone} - {self.date}"

    @property
    def is_online(self):
        return bool(self.token)

    @property
    def formal_name(self):
        """نام رسمی برای پیامک: از پرونده مشتری، وگرنه همان که موقع گرفتن نوبت نوشته شده."""
        if self.customer_id and self.customer.full_name:
            return Customer(title=self.customer.title or self.title, first_name=self.customer.full_name).formal_name
        return Customer(title=self.title, first_name=self.name.strip()).formal_name


class PriceChange(models.Model):
    """گرانی یک‌جا: چه قیمت‌هایی، چند درصد، از چند به چند؛ برای «برگرداندن» اگر اشتباه شد."""

    TARGET_PARTS, TARGET_SERVICES = "parts", "services"
    TARGET_CHOICES = [(TARGET_PARTS, "قیمت فروش قطعه‌ها"), (TARGET_SERVICES, "اجرت خدمات")]

    target = models.CharField("چه چیزی", max_length=8, choices=TARGET_CHOICES)
    label = models.CharField("دسته", max_length=60, blank=True)
    percent = models.DecimalField("درصد", max_digits=5, decimal_places=1)
    items = models.JSONField("قیمت‌ها", default=list)  # [[شناسه، قیمت قبل، قیمت بعد], ...]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             verbose_name="کاربر")
    created_at = models.DateTimeField("زمان", auto_now_add=True)
    undone_at = models.DateTimeField("برگردانده شد", null=True, blank=True)

    class Meta:
        verbose_name = "تغییر یک‌جای قیمت"
        verbose_name_plural = "تغییرهای یک‌جای قیمت"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.get_target_display()} {self.label} {self.percent}%"


# ---------------------------------------------------------------------------
# بستن صندوق و گزارش کارها


class CashClosing(models.Model):
    """
    بستن صندوق آخر روز: پول داخل کشو شمرده می‌شود و با حساب برنامه مقایسه می‌شود.
    اختلاف (کسری یا اضافه) در دفتر صندوق ثبت می‌شود تا مانده برنامه با پول واقعی یکی شود.
    """

    date = models.DateField("تاریخ")
    expected = models.BigIntegerField("موجودی طبق برنامه (تومان)")
    counted = models.BigIntegerField("پول شمرده‌شده (تومان)")
    note = models.CharField("توضیح", max_length=150, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="کاربر",
    )
    username = models.CharField("نام کاربر", max_length=150, blank=True)
    submission_id = models.UUIDField(unique=True, null=True, editable=False)  # ثبت تکراری از اپ
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "بستن صندوق"
        verbose_name_plural = "بستن‌های صندوق"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"بستن صندوق {self.date}"

    @property
    def difference(self):
        """مثبت = پول اضافه، منفی = کسری"""
        return self.counted - self.expected


class ActivityLog(models.Model):
    """گزارش کارها: چه کسی، کی، چه کاری کرد. فقط مدیر می‌بیند و از داخل برنامه پاک نمی‌شود."""

    AREA_JOB = "job"
    AREA_MONEY = "money"
    AREA_STOCK = "stock"
    AREA_SETTINGS = "settings"
    AREA_LOGIN = "login"
    AREA_CHOICES = [
        (AREA_JOB, "کارها"),
        (AREA_MONEY, "پول"),
        (AREA_STOCK, "انبار"),
        (AREA_SETTINGS, "تنظیمات"),
        (AREA_LOGIN, "ورود"),
    ]

    created_at = models.DateTimeField("زمان", default=timezone.now, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="کاربر",
    )
    username = models.CharField("نام کاربر", max_length=150, blank=True)
    area = models.CharField("بخش", max_length=10, choices=AREA_CHOICES)
    text = models.CharField("شرح", max_length=300)
    amount = models.BigIntegerField("مبلغ (تومان)", null=True, blank=True)
    url = models.CharField("لینک", max_length=200, blank=True)
    visit = models.ForeignKey(
        Visit, on_delete=models.SET_NULL, null=True, blank=True, related_name="activity",
        verbose_name="کار",
    )
    important = models.BooleanField(
        "حساس", default=False, help_text="کار حساسی که شاگرد انجام داده (حذف پرداخت، تخفیف و …).",
    )
    seen = models.BooleanField("دیده شد", default=False)
    ip = models.CharField("آی‌پی", max_length=45, blank=True)

    class Meta:
        verbose_name = "گزارش کار"
        verbose_name_plural = "گزارش کارها"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["important", "seen"], name="crm_activity_unseen")]

    def __str__(self):
        return self.text


@receiver(post_delete, sender=JobPhoto)
def _delete_photo_file(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)


@receiver(post_delete, sender=JobVoice)
def _delete_voice_file(sender, instance, **kwargs):
    if instance.audio:
        instance.audio.delete(save=False)


@receiver(post_delete, sender=Part)
@receiver(post_delete, sender=PurchaseInvoice)
@receiver(post_delete, sender=Expense)
def _delete_record_photo(sender, instance, **kwargs):
    if instance.photo:
        instance.photo.delete(save=False)


# ---------------------------------------------------------------------------
class StaffProfile(models.Model):
    """نقش کاربرهای غیرمدیر و تعمیرکاری که به آن وصل است (برای «سهم من» و «فقط کارهای خودش»).
    مدیر = is_staff (همه‌چیز). کاربر بی‌پروفایل = «پذیرش» (همان دسترسی قبلی شاگردها)."""

    ROLE_RECEPTION = "reception"
    ROLE_WORKER = "worker"
    ROLE_CHOICES = [(ROLE_RECEPTION, "پذیرش"), (ROLE_WORKER, "تعمیرکار / شاگرد")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="staff_profile")
    role = models.CharField("نقش", max_length=12, choices=ROLE_CHOICES, default=ROLE_RECEPTION)
    technician = models.ForeignKey(Technician, on_delete=models.SET_NULL, null=True, blank=True, related_name="users",
                                   verbose_name="تعمیرکار (برای سهم من)")

    class Meta:
        verbose_name = "نقش کاربر"
        verbose_name_plural = "نقش کاربرها"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()}"


class ApiToken(models.Model):
    """ورود اپ اندروید (هر دستگاه یک توکن). فقط hash توکن نگه داشته می‌شود.

    با عوض شدن رمز کاربر (یا رمز تازه از پنل) همه توکن‌هایش باطل می‌شوند (session_hash).
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    session_hash = models.CharField(max_length=128)
    device = models.CharField("دستگاه", max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "ورود اپ"
        verbose_name_plural = "ورودهای اپ"

    def __str__(self):
        return f"{self.user} · {self.device or 'اپ'}"


# ---------------------------------------------------------------------------
class SmsLog(models.Model):
    """هر پیامکی که از سرور (پنل پیامک پیستون) برای مشتری این تعمیرگاه رفت یا نرفت؛ برای «کیف پول پیامک»."""

    kind = models.CharField("نوع", max_length=20, blank=True)
    phone = models.CharField("موبایل", max_length=20)
    parts = models.PositiveSmallIntegerField("تعداد پیامک", default=1)
    ok = models.BooleanField("رفت", default=True)
    error = models.CharField("خطا", max_length=200, blank=True)
    created_at = models.DateTimeField("زمان", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "پیامک ارسالی"
        verbose_name_plural = "پیامک‌های ارسالی"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.phone} ({self.kind or 'متن'})"


# پلتفرم پیستون: این جدول‌ها فقط در دیتابیس پلتفرم (tenancy.PLATFORM) پر می‌شوند

class Plan(models.Model):
    """پلن اشتراک یا بسته پیامک؛ روی صفحه تعرفه و صفحه اشتراک هر تعمیرگاه دیده می‌شود (از پنل پیستون)."""

    KIND_PLAN, KIND_SMS = "plan", "sms"
    KIND_CHOICES = [(KIND_PLAN, "اشتراک"), (KIND_SMS, "بسته پیامک")]

    kind = models.CharField("نوع", max_length=4, choices=KIND_CHOICES, default=KIND_PLAN)
    name = models.CharField("نام", max_length=60)
    months = models.PositiveSmallIntegerField("مدت (ماه)", default=1)
    sms_count = models.PositiveIntegerField("تعداد پیامک", default=0)
    price = models.PositiveBigIntegerField("قیمت (تومان)")
    note = models.CharField("توضیح کوتاه", max_length=120, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    order = models.PositiveIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "پلن اشتراک"
        verbose_name_plural = "پلن‌های اشتراک"
        ordering = ["order", "months", "id"]

    def __str__(self):
        return self.name

    @property
    def per_month(self):
        return self.price // max(self.months, 1)


class ShopAccount(models.Model):
    """حساب یک تعمیرگاه در پیستون: صاحب، و اشتراک تا کی."""

    SOURCE_SIGNUP = "signup"
    SOURCE_PANEL = "panel"

    slug = models.CharField("آدرس", max_length=30, unique=True)
    shop_name = models.CharField("نام تعمیرگاه", max_length=100)
    owner_name = models.CharField("نام صاحب", max_length=100, blank=True)
    phone = models.CharField("موبایل", max_length=11, blank=True, db_index=True)
    city = models.CharField("شهر", max_length=60, blank=True)
    paid_until = models.DateField("اشتراک تا", null=True, blank=True)
    sms_credit = models.PositiveIntegerField("اعتبار پیامک (تعداد)", default=0)
    source = models.CharField("از کجا", max_length=10, default=SOURCE_SIGNUP)
    signup_ip = models.CharField("آی‌پی ثبت‌نام", max_length=45, blank=True)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)
    # پیامک پیگیری برای ثبت‌نامی که هنوز کار ثبت نکرده (crm/followups.py)
    followups = models.PositiveSmallIntegerField("پیامک پیگیری فرستاده‌شده", default=0)
    followup_at = models.DateTimeField("آخرین تلاش پیامک پیگیری", null=True, blank=True)
    followup_queued = models.BooleanField("پیامک پیگیری در صف", default=False)
    followup_error = models.CharField("خطای آخرین پیامک پیگیری", max_length=200, blank=True)
    # جایزه شروع (crm/rewards.py): چند روز هدیه بعد از چند کار اول، فقط یک بار
    start_bonus_at = models.DateTimeField("هدیه شروع داده شد", null=True, blank=True)
    # معرفی به دوست: چه کسی این تعمیرگاه را معرفی کرده و هدیه معرف کی داده شد (بعد از اولین خرید اشتراک)
    referred_by = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="referrals", verbose_name="معرف",
    )
    referral_rewarded_at = models.DateTimeField("هدیه معرف داده شد", null=True, blank=True)
    # ثبت‌نام: موبایل با کد پیامکی تأیید شد؟ کدام نسخه قرارداد پذیرفته شد؟
    phone_verified_at = models.DateTimeField("تأیید موبایل", null=True, blank=True)
    terms_version = models.CharField("نسخه قرارداد", max_length=20, blank=True)
    terms_accepted_at = models.DateTimeField("پذیرش قرارداد", null=True, blank=True)

    class Meta:
        verbose_name = "حساب تعمیرگاه"
        verbose_name_plural = "حساب‌های تعمیرگاه"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.shop_name} ({self.slug})"


class ShortLink(models.Model):
    """لینک کوتاه پیامک: pistonlabs.ir/j/<code> → صفحه همان کار در همان تعمیرگاه (فقط در دیتابیس پلتفرم).

    فراپیامک لینک را داخل متغیر الگو قبول نمی‌کند؛ آدرس سایت در متن ثابت الگوست و متغیر فقط همین کد است.
    """

    code = models.CharField("کد", max_length=12, unique=True)
    slug = models.CharField("تعمیرگاه", max_length=40, blank=True, help_text="خالی = تعمیرگاه اصلی")
    token = models.CharField("توکن کار", max_length=32)
    created_at = models.DateTimeField("ساخت", auto_now_add=True)

    class Meta:
        verbose_name = "لینک کوتاه"
        verbose_name_plural = "لینک‌های کوتاه"
        constraints = [models.UniqueConstraint(fields=["slug", "token"], name="shortlink_one_per_job")]

    def __str__(self):
        return self.code


class RenewalRequest(models.Model):
    """درخواست تمدید: صاحب تعمیرگاه کارت‌به‌کارت کرده و منتظر تأیید در پنل پیستون است."""

    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
    STATUS_CHOICES = [(PENDING, "منتظر تأیید"), (APPROVED, "تأیید شد"), (REJECTED, "رد شد")]

    account = models.ForeignKey(ShopAccount, on_delete=models.CASCADE, related_name="renewals", verbose_name="تعمیرگاه")
    kind = models.CharField("نوع", max_length=4, choices=Plan.KIND_CHOICES, default=Plan.KIND_PLAN)
    plan_name = models.CharField("پلن", max_length=60)
    months = models.PositiveSmallIntegerField("مدت (ماه)", default=0)
    sms_count = models.PositiveIntegerField("تعداد پیامک", default=0)
    amount = models.PositiveBigIntegerField("مبلغ (تومان)")
    ref_code = models.CharField("کد پیگیری واریز", max_length=40)
    payer = models.CharField("نام واریزکننده / ۴ رقم آخر کارت", max_length=60, blank=True)
    paid_on = models.DateField("تاریخ واریز")
    status = models.CharField("وضعیت", max_length=10, choices=STATUS_CHOICES, default=PENDING)
    note = models.CharField("یادداشت پیستون", max_length=200, blank=True)
    requested_by = models.CharField("درخواست‌دهنده", max_length=150, blank=True)
    decided_by = models.CharField("تأییدکننده", max_length=150, blank=True)
    decided_at = models.DateTimeField("زمان تأیید/رد", null=True, blank=True)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "درخواست تمدید"
        verbose_name_plural = "درخواست‌های تمدید"
        ordering = ["-created_at"]



class OnlinePayment(models.Model):
    """پرداخت آنلاین (درگاه زرین‌پال یا زیبال) برای تمدید اشتراک یا بسته پیامک؛ فقط در دیتابیس پلتفرم.

    مبلغ همیشه از همین ردیف خوانده می‌شود، نه از چیزی که مرورگر برمی‌گرداند. account خالی = پرداخت آزمایشی پنل.
    """

    PENDING, PAID, FAILED = "pending", "paid", "failed"
    STATUS_CHOICES = [(PENDING, "در انتظار"), (PAID, "پرداخت شد"), (FAILED, "ناموفق")]

    account = models.ForeignKey(ShopAccount, on_delete=models.CASCADE, null=True, blank=True, related_name="online_payments",
                                verbose_name="تعمیرگاه")
    kind = models.CharField("نوع", max_length=4, choices=Plan.KIND_CHOICES, default=Plan.KIND_PLAN)
    plan_name = models.CharField("پلن", max_length=60)
    months = models.PositiveSmallIntegerField("مدت (ماه)", default=0)
    sms_count = models.PositiveIntegerField("تعداد پیامک", default=0)
    amount = models.PositiveBigIntegerField("مبلغ (تومان)")
    provider = models.CharField("درگاه", max_length=10)
    sandbox = models.BooleanField("آزمایشی", default=False)
    code = models.CharField("کد برگشت", max_length=32, unique=True)
    token = models.CharField("شناسه درگاه", max_length=64, blank=True, db_index=True)
    status = models.CharField("وضعیت", max_length=8, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    ref_id = models.CharField("کد پیگیری بانک", max_length=40, blank=True)
    card = models.CharField("کارت", max_length=30, blank=True)
    error = models.CharField("خطا", max_length=200, blank=True)
    requested_by = models.CharField("پرداخت‌کننده", max_length=150, blank=True)
    renewal = models.OneToOneField(RenewalRequest, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="online_payment", verbose_name="تمدید ثبت‌شده")
    created_at = models.DateTimeField("شروع", auto_now_add=True)
    paid_at = models.DateTimeField("پرداخت", null=True, blank=True)

    class Meta:
        verbose_name = "پرداخت آنلاین"
        verbose_name_plural = "پرداخت‌های آنلاین"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.plan_name} ({self.get_status_display()})"


class ShopRating(models.Model):
    """امتیاز صاحب تعمیرگاه به پیستون (۱ تا ۵)، فقط در دیتابیس پلتفرم.

    روی سایت فقط رأی واقعی می‌آید: میانگین وقتی رأی کافی باشد، و نظر متنی فقط با اجازه خود او و انتخاب پنل.
    """

    account = models.OneToOneField(ShopAccount, on_delete=models.CASCADE, related_name="rating", verbose_name="تعمیرگاه")
    score = models.PositiveSmallIntegerField("امتیاز")
    comment = models.CharField("نظر", max_length=300, blank=True)
    public_ok = models.BooleanField("اجازه نمایش روی سایت", default=False)
    featured = models.BooleanField("روی سایت", default=False)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        verbose_name = "امتیاز تعمیرگاه"
        verbose_name_plural = "امتیازهای تعمیرگاه‌ها"
        ordering = ["-updated_at"]
        constraints = [models.CheckConstraint(condition=models.Q(score__gte=1, score__lte=5), name="rating_score_1_to_5")]

    def __str__(self):
        return f"{self.account_id}: {self.score}"