import datetime
import math
import random

from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone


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
        default=True,
        help_text="وقتی فعال است، به مشتریان گروه کنترل پیامک نمی‌رود تا اثر پیامک قابل اندازه‌گیری باشد.",
    )
    return_window_days = models.PositiveIntegerField(
        "تا چند روز بعد از یادآوری، مراجعه «برگشت» حساب شود", default=30
    )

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


def random_group():
    return random.choice([Customer.GROUP_TEST, Customer.GROUP_CONTROL])


class Customer(models.Model):
    GROUP_TEST = "test"
    GROUP_CONTROL = "control"
    GROUP_CHOICES = [(GROUP_TEST, "پیامک‌گیر"), (GROUP_CONTROL, "کنترل (بدون پیامک)")]

    first_name = models.CharField("نام", max_length=50, blank=True)
    last_name = models.CharField("نام خانوادگی", max_length=50, blank=True)
    phone = models.CharField("موبایل", max_length=11, unique=True)
    sms_consent = models.BooleanField("اجازه پیامک داده", default=True)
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
    def is_control(self):
        return self.ab_group == self.GROUP_CONTROL


class Motorcycle(models.Model):
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="motorcycles", verbose_name="مشتری"
    )
    model = models.CharField("مدل موتور", max_length=60, blank=True)
    plate = models.CharField("پلاک", max_length=30, blank=True)
    current_km = models.PositiveIntegerField("آخرین کیلومتر", null=True, blank=True)
    daily_km = models.PositiveIntegerField(
        "میانگین کیلومتر روزانه", null=True, blank=True,
        help_text="برای پیش‌بینی زمان سرویس بعدی. پیک‌ها معمولاً خیلی بیشتر می‌رانند.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "موتور"
        verbose_name_plural = "موتورها"
        ordering = ["created_at"]

    def __str__(self):
        parts = [p for p in (self.model, self.plate) if p]
        return " - ".join(parts) or f"موتور #{self.pk}"


class ServiceType(models.Model):
    name = models.CharField("نام خدمت", max_length=60, unique=True)
    interval_km = models.PositiveIntegerField(
        "فاصله سرویس بعدی (کیلومتر)", null=True, blank=True
    )
    interval_days = models.PositiveIntegerField(
        "فاصله سرویس بعدی (روز)", null=True, blank=True
    )
    order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "نوع خدمت"
        verbose_name_plural = "انواع خدمات"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    @property
    def is_periodic(self):
        return bool(self.interval_km or self.interval_days)


class Visit(models.Model):
    motorcycle = models.ForeignKey(
        Motorcycle, on_delete=models.CASCADE, related_name="visits", verbose_name="موتور"
    )
    date = models.DateField("تاریخ مراجعه", default=datetime.date.today)
    km = models.PositiveIntegerField("کیلومتر", null=True, blank=True)
    total_price = models.PositiveIntegerField("مبلغ کل (تومان)", null=True, blank=True)
    notes = models.TextField("توضیحات", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مراجعه"
        verbose_name_plural = "مراجعه‌ها"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.motorcycle} - {self.date}"


class VisitItemQuerySet(models.QuerySet):
    def tracked(self):
        return self.filter(next_due_date__isnull=False)

    def open(self):
        """آخرین مورد هر خدمت برای هر موتور؛ یعنی هنوز سرویس بعدی‌اش انجام نشده."""
        newer = VisitItem.objects.filter(
            visit__motorcycle=OuterRef("visit__motorcycle"),
            service_type=OuterRef("service_type"),
        ).filter(
            Q(visit__date__gt=OuterRef("visit__date"))
            | Q(visit__date=OuterRef("visit__date"), id__gt=OuterRef("id"))
        )
        return self.tracked().filter(~Exists(newer))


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
