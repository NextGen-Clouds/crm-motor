from django import forms
from django.db import transaction
from django.utils import timezone

from .models import Customer, Motorcycle, ServiceType, Visit, VisitItem
from .services import attribute_return
from .utils import jalali_str, normalize_phone, parse_int, parse_jalali, to_en_digits


MAX_DAILY_KM = 400


class FlexibleIntegerField(forms.CharField):
    """عدد با رقم فارسی یا جداکننده هزارگان را هم قبول می‌کند."""

    def to_python(self, value):
        value = super().to_python(value)
        if value in ("", None):
            return None
        number = parse_int(value)
        if number is None:
            raise forms.ValidationError("یک عدد وارد کنید.")
        return number


class QuickVisitForm(forms.Form):
    phone = forms.CharField(
        label="موبایل مشتری", max_length=20,
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off", "placeholder": "۰۹۱۲..."}),
    )
    first_name = forms.CharField(label="نام", max_length=50, required=False)
    last_name = forms.CharField(label="نام خانوادگی", max_length=50, required=False)
    motorcycle = forms.CharField(required=False, widget=forms.HiddenInput)
    bike_model = forms.CharField(
        label="مدل موتور", max_length=60, required=False,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً هوندا ۱۲۵", "list": "bike-models"}),
    )
    plate = forms.CharField(label="پلاک", max_length=30, required=False)
    km = FlexibleIntegerField(
        label="کیلومتر فعلی", required=False,
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )
    daily_km = FlexibleIntegerField(
        label="روزی چقدر می‌راند؟ (کیلومتر)", required=False,
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
        help_text="اگر خالی بماند، از روی مراجعه‌های قبلی حساب می‌شود.",
    )
    services = forms.ModelMultipleChoiceField(
        label="خدمات انجام‌شده",
        queryset=ServiceType.objects.filter(is_active=True),
        widget=forms.CheckboxSelectMultiple,
    )
    total_price = FlexibleIntegerField(
        label="مبلغ کل (تومان)", required=False,
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )
    date = forms.CharField(label="تاریخ (شمسی)", max_length=12)
    notes = forms.CharField(label="توضیحات", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    sms_consent = forms.BooleanField(label="مشتری اجازه پیامک یادآوری داد", required=False, initial=True)
    reminder_code = forms.CharField(
        label="کد پیامک (اگر مشتری گفت)", max_length=6, required=False,
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.initial.setdefault("date", jalali_str(timezone.localdate()))

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("شماره موبایل معتبر نیست (مثلاً ۰۹۱۲۳۴۵۶۷۸۹).")
        return phone

    def clean_date(self):
        date = parse_jalali(self.cleaned_data["date"])
        if not date:
            raise forms.ValidationError("تاریخ را به شکل ۱۴۰۵/۰۹/۲۰ وارد کنید.")
        if date > timezone.localdate():
            raise forms.ValidationError("تاریخ نمی‌تواند در آینده باشد.")
        return date

    def clean_daily_km(self):
        value = self.cleaned_data.get("daily_km")
        if value is not None and not 1 <= value <= MAX_DAILY_KM:
            raise forms.ValidationError(f"عدد بین ۱ تا {MAX_DAILY_KM} وارد کنید.")
        return value

    def clean_reminder_code(self):
        return to_en_digits(self.cleaned_data.get("reminder_code", "")).strip()

    def clean(self):
        data = super().clean()
        phone = data.get("phone")
        bike_id = data.get("motorcycle")
        data["motorcycle_obj"] = None
        if phone and bike_id and bike_id != "new":
            bike = Motorcycle.objects.filter(pk=parse_int(bike_id), customer__phone=phone).first()
            if bike is None:
                raise forms.ValidationError("موتور انتخاب‌شده متعلق به این مشتری نیست.")
            data["motorcycle_obj"] = bike
        return data

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer, created = Customer.objects.get_or_create(phone=d["phone"])
        for field in ("first_name", "last_name"):
            if d.get(field):
                setattr(customer, field, d[field].strip())
        customer.sms_consent = d.get("sms_consent", False)
        customer.save()

        bike = d.get("motorcycle_obj")
        if bike is None:
            bike = Motorcycle(customer=customer)
        if d.get("bike_model"):
            bike.model = d["bike_model"].strip()
        if d.get("plate"):
            bike.plate = to_en_digits(d["plate"]).strip()
        bike.save()

        km = d.get("km")
        daily = d.get("daily_km") or self._estimate_daily_km(bike, d["date"], km)
        if daily:
            bike.daily_km = daily
        if km is not None and (bike.current_km is None or km >= bike.current_km):
            bike.current_km = km
        bike.save()

        visit = Visit.objects.create(
            motorcycle=bike, date=d["date"], km=km,
            total_price=d.get("total_price"), notes=d.get("notes", ""),
        )
        for service in d["services"]:
            VisitItem.objects.create(visit=visit, service_type=service)
        attribute_return(visit, d.get("reminder_code", ""))
        return visit

    @staticmethod
    def _estimate_daily_km(bike, date, km):
        """از روی مراجعه قبلی با کیلومتر ثبت‌شده، میانگین روزانه را حدس می‌زند."""
        if km is None or bike.pk is None:
            return None
        previous = (
            bike.visits.filter(date__lt=date, km__isnull=False).order_by("-date", "-id").first()
        )
        if not previous or km <= previous.km:
            return None
        days = (date - previous.date).days
        if days < 3:
            return None
        estimate = round((km - previous.km) / days)
        # بیشتر از این احتمالاً اشتباه تایپی در کیلومتر است
        if estimate > MAX_DAILY_KM:
            return None
        return max(1, estimate)


class SearchForm(forms.Form):
    q = forms.CharField(required=False)

