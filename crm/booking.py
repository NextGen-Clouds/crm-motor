"""نوبت آنلاین: صفحه عمومی /book/ هر تعمیرگاه (لینک بیوی اینستاگرام).

- مشتری روز و ساعت خالی را انتخاب می‌کند؛ درخواستش «منتظر تأیید» می‌ماند تا تعمیرگاه با یک ضربه تأیید کند.
- صفحه عمومی هیچ اطلاعاتی از مشتری‌ها یا نوبت‌های دیگران نشان نمی‌دهد؛ فقط «پر» یا «خالی» بودن هر ساعت.
- جلوی سوءاستفاده: سقف درخواست از هر آی‌پی و هر شماره، سقف کل، و فیلد تله برای ربات‌ها.
  پیامک فقط بعد از تأیید تعمیرگاه می‌رود، پس با این صفحه نمی‌شود به شماره دیگران پیامک فرستاد.
"""
import datetime
import re
import secrets

import jdatetime
from django import forms
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from . import activity, services, sms
from .auth import client_ip
from .models import Appointment, Customer, ServiceType, ShopSettings
from .utils import normalize_phone, to_fa_digits

DAYS_AHEAD = 14          # تا چند روز بعد نوبت باز است
LEAD_MINUTES = 60        # نوبت امروز حداقل یک ساعت بعد
MAX_PER_IP = 15          # درخواست در هر ساعت از یک آی‌پی (اینترنت همراه: چند مشتری یک آی‌پی مشترک دارند)
MAX_PER_PHONE = 3        # درخواست باز هم‌زمان برای یک شماره
MAX_PENDING = 150        # سقف کل درخواست‌های منتظر (بالاتر یعنی کسی دارد صفحه را پر می‌کند)
SLOT_CHOICES = [(30, "هر نیم ساعت"), (60, "هر یک ساعت"), (90, "هر یک ساعت و نیم"), (120, "هر دو ساعت")]
WEEKDAYS = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"]
TAKEN = [Appointment.STATUS_PENDING, Appointment.STATUS_BOOKED, Appointment.STATUS_ARRIVED]


def weekday(date):
    """۰ = شنبه … ۶ = جمعه"""
    return jdatetime.date.fromgregorian(date=date).weekday()


def is_open(request, shop=None):
    """صفحه نوبت باز است؟ (روشن در تنظیمات، و اشتراک تعمیرگاه تمام نشده)"""
    shop = shop or ShopSettings.load()
    sub = getattr(request, "subscription", None)
    return shop.booking_on and not (sub and sub["status"] == "expired")


def slot_times(shop):
    """ساعت‌های هر روز کاری، از شروع تا پایان با فاصله تنظیم‌شده."""
    step = max(15, min(shop.booking_slot or 60, 480))
    minute = shop.booking_start.hour * 60 + shop.booking_start.minute
    end = shop.booking_end.hour * 60 + shop.booking_end.minute
    out = []
    while minute < end:
        out.append(datetime.time(minute // 60, minute % 60))
        minute += step
    return out


def works_on(shop, date):
    return weekday(date) in (shop.booking_days or []) and date.isoformat() not in (shop.booking_closed or [])


def open_days(shop, now=None):
    """روزهای باز با ساعت‌هایشان: [{"date", "times": [{"time", "free"}], "free": تعداد ساعت خالی}]"""
    now = timezone.localtime(now) if now else timezone.localtime()
    today = now.date()
    dates = [today + datetime.timedelta(days=i) for i in range(DAYS_AHEAD)]
    times = slot_times(shop)
    step = datetime.timedelta(minutes=max(15, min(shop.booking_slot or 60, 480)))
    taken = {}
    for date, time in Appointment.objects.filter(
            date__in=dates, time__isnull=False, status__in=TAKEN).values_list("date", "time"):
        taken.setdefault(date, []).append(time)
    earliest = now + datetime.timedelta(minutes=LEAD_MINUTES)
    capacity = max(1, shop.booking_capacity or 1)
    rows = []
    for date in dates:
        if not works_on(shop, date):
            continue
        slots = []
        for time in times:
            start = datetime.datetime.combine(date, time)
            if timezone.make_aware(start) < earliest:
                continue
            busy = sum(1 for t in taken.get(date, []) if start <= datetime.datetime.combine(date, t) < start + step)
            slots.append({"time": time, "free": busy < capacity})
        rows.append({"date": date, "times": slots, "free": sum(1 for s in slots if s["free"])})
    return rows


def service_names(limit=10):
    return list(ServiceType.objects.filter(is_active=True).values_list("name", flat=True)[:limit])


class BookingForm(forms.Form):
    slot = forms.CharField(max_length=16)
    title = forms.ChoiceField(choices=Customer.TITLE_CHOICES, required=False)
    name = forms.CharField(max_length=100)
    phone = forms.CharField(max_length=20)
    bike = forms.CharField(max_length=60, required=False)
    service = forms.CharField(max_length=150, required=False)
    website = forms.CharField(required=False)  # تله: آدم این فیلد را نمی‌بیند، ربات پرش می‌کند

    def clean_slot(self):
        try:
            value = datetime.datetime.strptime(self.cleaned_data["slot"], "%Y-%m-%dT%H:%M")
        except ValueError:
            raise forms.ValidationError("روز و ساعت را انتخاب کنید.")
        return value

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        # فقط حرف، فاصله و خط تیره: این نام در پیامک تعمیرگاه می‌آید، پس عدد، لینک و علامت قبول نیست
        if len(name) < 2 or len(name) > 60 or not re.fullmatch(r"[^\W\d_]+(?:[ \u200c'\-]+[^\W\d_]+)*", name):
            raise forms.ValidationError("نام و نام خانوادگی را فقط با حروف بنویسید.")
        return name

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("شماره موبایل معتبر نیست (مثلاً ۰۹۱۲۳۴۵۶۷۸۹).")
        return phone


class BookingError(Exception):
    pass


def _ip_key(request):
    return f"book:{request.get_host()}:{client_ip(request)}"


def create_request(request, form, shop=None):
    """درخواست نوبت تازه؛ BookingError با متن فارسی اگر نشد."""
    shop = shop or ShopSettings.load()
    d = form.cleaned_data
    key = _ip_key(request)
    if (cache.get(key) or 0) >= MAX_PER_IP:
        raise BookingError("چند درخواست پشت سر هم ثبت شد؛ یک ساعت دیگر دوباره امتحان کنید یا تماس بگیرید.")
    today = timezone.localdate()
    with transaction.atomic():  # قفل نوشتن: دو نفر آخرین جای خالی یک ساعت را با هم نمی‌گیرند
        pending = Appointment.objects.filter(status=Appointment.STATUS_PENDING, date__gte=today)
        if pending.count() >= MAX_PENDING:
            raise BookingError("الان درخواست‌ها زیاد است؛ لطفاً با تعمیرگاه تماس بگیرید.")
        if pending.filter(phone=d["phone"]).count() >= MAX_PER_PHONE:
            raise BookingError("با این شماره چند درخواست باز دارید؛ منتظر تأیید تعمیرگاه بمانید یا تماس بگیرید.")
        date, time = d["slot"].date(), d["slot"].time()
        free = any(day["date"] == date and any(s["time"] == time and s["free"] for s in day["times"])
                   for day in open_days(shop))
        if not free:
            raise BookingError("این ساعت همین الان پر شد. یک ساعت دیگر انتخاب کنید.")
        appt = Appointment.objects.create(
            date=date, time=time, title=d.get("title") or "", name=d["name"], phone=d["phone"],
            bike=d.get("bike", "").strip(), service=d.get("service", "").strip(),
            status=Appointment.STATUS_PENDING, token=secrets.token_hex(16),
        )
    cache.set(key, (cache.get(key) or 0) + 1, 3600)
    return appt


def decide(request, appt, status):
    """تأیید (booked) یا رد (cancelled) درخواست آنلاین. خروجی: None اگر قبلاً تعیین شده،
    وگرنه {"sms": "sent" | "failed" | "phone" | "", "error"}؛ phone یعنی پیامک از گوشی فرستاده شود."""
    from django.urls import reverse

    customer = Customer.objects.filter(phone=appt.phone).first()
    changed = Appointment.objects.filter(pk=appt.pk, status=Appointment.STATUS_PENDING).update(
        status=status, customer=customer)
    if not changed:
        return None
    appt.status, appt.customer = status, customer
    when = to_fa_digits(f"{jdatetime.date.fromgregorian(date=appt.date):%Y/%m/%d}"
                        + (f" ساعت {appt.time:%H:%M}" if appt.time else ""))
    verb = "تأیید شد" if status == Appointment.STATUS_BOOKED else "رد شد"
    activity.record(request, activity.JOB, f"نوبت آنلاین {appt.name} ({when}) {verb}",
                    url=reverse("crm:appointments") + f"?d={appt.date.isoformat()}")
    if status != Appointment.STATUS_BOOKED:
        return {"sms": "", "error": ""}
    if customer is not None and not customer.sms_consent or not sms.can_send("appointment"):
        return {"sms": "phone", "error": ""}
    shop = ShopSettings.load()
    sent, error = sms.send(appt.phone, services.appointment_message(appt, shop), "appointment",
                           services.appointment_sms_args(appt, shop))
    return {"sms": "sent" if sent else "failed", "error": error}


def pending_requests():
    """درخواست‌های آنلاینِ منتظر تأیید، از نزدیک‌ترین روز (روزهای گذشته نه)."""
    return Appointment.objects.filter(
        status=Appointment.STATUS_PENDING, date__gte=timezone.localdate()).select_related("customer")
