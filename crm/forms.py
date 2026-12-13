from decimal import Decimal, InvalidOperation

from django import forms
from django.db import transaction
from django.utils import timezone

from .models import (
    INTAKE_CHECKLIST, Customer, JobLine, Motorcycle, Part, Payment, ServiceType, StockMove,
    Technician, Visit,
)
from .services import attribute_return
from .utils import jalali_str, normalize_phone, parse_int, parse_jalali, to_en_digits

MAX_DAILY_KM = 400

NUMERIC = {"inputmode": "numeric", "autocomplete": "off"}


class FlexibleIntegerField(forms.CharField):
    """عدد با رقم فارسی یا جداکننده هزارگان را هم قبول می‌کند."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs=NUMERIC))
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        value = super().to_python(value)
        if value in ("", None):
            return None
        number = parse_int(value)
        if number is None:
            raise forms.ValidationError("یک عدد وارد کنید.")
        return number


class FlexibleDecimalField(forms.CharField):
    """«۱٫۵» یا «1.5» یا «۲»"""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}))
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        value = super().to_python(value)
        if value in ("", None):
            return None
        text = to_en_digits(value).replace("٫", ".").replace("/", ".").replace(",", "").strip()
        try:
            number = Decimal(text)
        except InvalidOperation:
            raise forms.ValidationError("یک عدد وارد کنید.")
        if number <= 0:
            raise forms.ValidationError("باید بیشتر از صفر باشد.")
        return number.quantize(Decimal("0.01"))


class JalaliDateField(forms.CharField):
    def clean(self, value):
        value = super().clean(value)
        date = parse_jalali(value)
        if not date:
            raise forms.ValidationError("تاریخ را به شکل ۱۴۰۵/۰۹/۲۰ وارد کنید.")
        if date > timezone.localdate():
            raise forms.ValidationError("تاریخ نمی‌تواند در آینده باشد.")
        return date


def active_services():
    return ServiceType.objects.filter(is_active=True)


class CustomerBikeForm(forms.Form):
    """بخش مشترک فرم‌های ثبت: مشتری، موتور، کیلومتر، تاریخ."""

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
    km = FlexibleIntegerField(label="کیلومتر فعلی", required=False)
    daily_km = FlexibleIntegerField(
        label="روزی چقدر می‌راند؟ (کیلومتر)", required=False,
        help_text="اگر خالی بماند، از روی مراجعه‌های قبلی حساب می‌شود.",
    )
    date = JalaliDateField(label="تاریخ (شمسی)", max_length=12)
    sms_consent = forms.BooleanField(label="مشتری اجازه پیامک داد", required=False, initial=True)
    reminder_code = forms.CharField(
        label="کد پیامک (اگر مشتری گفت)", max_length=6, required=False,
        widget=forms.TextInput(attrs=NUMERIC),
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

    def save_customer_bike(self):
        d = self.cleaned_data
        customer, _ = Customer.objects.get_or_create(phone=d["phone"])
        for field in ("first_name", "last_name"):
            if d.get(field):
                setattr(customer, field, d[field].strip())
        customer.sms_consent = d.get("sms_consent", False)
        customer.save()

        bike = d.get("motorcycle_obj") or Motorcycle(customer=customer)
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
        return customer, bike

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


def add_service_lines(visit, services):
    for st in services:
        JobLine.objects.create(
            visit=visit, kind=JobLine.KIND_LABOR, service_type=st,
            description=st.name, qty=1, unit_price=st.default_price,
        )


class QuickVisitForm(CustomerBikeForm):
    """ثبت سریع: کار همین حالا انجام و تحویل شد (مثل تعویض روغن)."""

    services = forms.ModelMultipleChoiceField(
        label="خدمات انجام‌شده", queryset=active_services(), widget=forms.CheckboxSelectMultiple,
    )
    total_price = FlexibleIntegerField(
        label="مبلغ کل (تومان)", required=False,
        help_text="اگر خالی بماند، از تعرفه خدمات حساب می‌شود.",
    )
    paid = forms.BooleanField(label="کامل پرداخت شد", required=False, initial=True)
    pay_method = forms.ChoiceField(
        label="روش پرداخت", choices=Payment.METHOD_CHOICES, initial=Payment.METHOD_CASH, required=False,
    )
    notes = forms.CharField(label="توضیحات", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = active_services()

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer, bike = self.save_customer_bike()
        visit = Visit.objects.create(
            motorcycle=bike, date=d["date"], km=d.get("km"), notes=d.get("notes", ""),
            status=Visit.STATUS_DELIVERED, delivered_at=timezone.now(),
        )
        add_service_lines(visit, d["services"])
        total = d.get("total_price")
        if total is not None:
            listed = visit.subtotal
            if total < listed:
                visit.discount = listed - total
                visit.save(update_fields=["discount"])
            elif total > listed:
                lines = list(visit.lines.all())
                if len(lines) == 1:
                    lines[0].unit_price = total
                    lines[0].save()
                else:
                    JobLine.objects.create(
                        visit=visit, kind=JobLine.KIND_OTHER, description="سایر خدمات",
                        qty=1, unit_price=total - listed,
                    )
        visit.recalc()
        if d.get("paid") and visit.total_price:
            Payment.objects.create(
                visit=visit, amount=visit.total_price, date=d["date"],
                method=d.get("pay_method") or Payment.METHOD_CASH,
            )
        attribute_return(visit, d.get("reminder_code", ""))
        return visit


class JobIntakeForm(CustomerBikeForm):
    """پذیرش موتور برای تعمیر: کارت کار ساخته می‌شود و بعداً تکمیل می‌شود."""

    complaint = forms.CharField(
        label="مشکل از زبان مشتری", required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "مثلاً: صدای زنجیر، روشن نمی‌شود، سرویس کامل"}),
    )
    services = forms.ModelMultipleChoiceField(
        label="کارهای درخواستی (اختیاری)", queryset=active_services(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    technician = forms.ModelChoiceField(
        label="تعمیرکار", queryset=Technician.objects.filter(is_active=True), required=False,
        empty_label="— انتخاب نشده —",
    )
    checklist = forms.MultipleChoiceField(
        label="چک‌لیست پذیرش: موارد سالم را تیک بزنید", required=False,
        choices=[(c, c) for c in INTAKE_CHECKLIST], widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = active_services()
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer, bike = self.save_customer_bike()
        visit = Visit.objects.create(
            motorcycle=bike, date=d["date"], km=d.get("km"), complaint=d.get("complaint", ""),
            technician=d.get("technician"), intake_checklist=d.get("checklist", []),
            status=Visit.STATUS_RECEIVED,
        )
        add_service_lines(visit, d.get("services") or [])
        visit.recalc()
        attribute_return(visit, d.get("reminder_code", ""))
        return visit


class JobLineForm(forms.Form):
    kind = forms.ChoiceField(label="نوع", choices=JobLine.KIND_CHOICES)
    service_type = forms.ModelChoiceField(
        label="خدمت", queryset=active_services(), required=False, empty_label="— از تعرفه —",
    )
    part = forms.ModelChoiceField(
        label="قطعه از انبار", queryset=Part.objects.filter(is_active=True), required=False,
        empty_label="— از انبار —",
    )
    description = forms.CharField(label="شرح", max_length=150, required=False)
    qty = FlexibleDecimalField(label="تعداد", required=False)
    unit_price = FlexibleIntegerField(label="قیمت واحد (تومان)", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service_type"].queryset = active_services()
        self.fields["part"].queryset = Part.objects.filter(is_active=True)

    def clean(self):
        d = super().clean()
        kind = d.get("kind")
        st, part = d.get("service_type"), d.get("part")
        if kind == JobLine.KIND_LABOR and st:
            d["description"] = d.get("description") or st.name
            if d.get("unit_price") is None:
                d["unit_price"] = st.default_price
        if kind == JobLine.KIND_PART:
            if part:
                d["description"] = d.get("description") or part.name
                if d.get("unit_price") is None:
                    d["unit_price"] = part.sell_price
        if kind != JobLine.KIND_LABOR:
            d["service_type"] = None
        if kind != JobLine.KIND_PART:
            d["part"] = None
        if not d.get("description"):
            raise forms.ValidationError("شرح ردیف را بنویسید یا از لیست انتخاب کنید.")
        d["qty"] = d.get("qty") or Decimal(1)
        d["unit_price"] = d.get("unit_price") or 0
        return d

    def save(self, visit):
        d = self.cleaned_data
        part = d.get("part")
        line = JobLine.objects.create(
            visit=visit, kind=d["kind"], service_type=d.get("service_type"), part=part,
            description=d["description"], qty=d["qty"], unit_price=d["unit_price"],
            unit_cost=part.buy_price if part else 0,
        )
        visit.recalc()
        return line


class PaymentForm(forms.ModelForm):
    amount = FlexibleIntegerField(label="مبلغ (تومان)")

    class Meta:
        model = Payment
        fields = ["amount", "method", "note"]

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount


class JobEditForm(forms.ModelForm):
    discount = FlexibleIntegerField(label="تخفیف (تومان)", required=False)
    km = FlexibleIntegerField(label="کیلومتر", required=False)

    class Meta:
        model = Visit
        fields = ["complaint", "notes", "technician", "km", "discount"]
        widgets = {
            "complaint": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)
        self.fields["technician"].empty_label = "— انتخاب نشده —"

    def clean_discount(self):
        return self.cleaned_data.get("discount") or 0


class PartForm(forms.ModelForm):
    buy_price = FlexibleIntegerField(label="قیمت خرید (تومان)", required=False)
    sell_price = FlexibleIntegerField(label="قیمت فروش (تومان)", required=False)
    min_stock = FlexibleDecimalField(label="حداقل موجودی (برای هشدار)", required=False)
    initial_stock = FlexibleDecimalField(label="موجودی اولیه", required=False)

    class Meta:
        model = Part
        fields = ["name", "code", "fits", "unit", "buy_price", "sell_price", "min_stock", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields["initial_stock"]

    def clean_buy_price(self):
        return self.cleaned_data.get("buy_price") or 0

    def clean_sell_price(self):
        return self.cleaned_data.get("sell_price") or 0

    def clean_min_stock(self):
        return self.cleaned_data.get("min_stock") or 0

    @transaction.atomic
    def save(self, commit=True):
        part = super().save(commit=True)
        initial = self.cleaned_data.get("initial_stock")
        if initial:
            StockMove.objects.create(
                part=part, qty=initial, kind=StockMove.KIND_PURCHASE,
                unit_cost=part.buy_price, note="موجودی اولیه",
            )
        return part


class StockInForm(forms.Form):
    qty = FlexibleDecimalField(label="تعداد خرید")
    unit_cost = FlexibleIntegerField(label="قیمت خرید هر واحد (تومان)", required=False)
    note = forms.CharField(label="توضیح (مثلاً نام فروشنده)", max_length=150, required=False)

    @transaction.atomic
    def save(self, part):
        d = self.cleaned_data
        cost = d.get("unit_cost")
        if cost:
            part.buy_price = cost
            part.save(update_fields=["buy_price"])
        return StockMove.objects.create(
            part=part, qty=d["qty"], kind=StockMove.KIND_PURCHASE,
            unit_cost=cost or part.buy_price, note=d.get("note", ""),
        )


class StockAdjustForm(forms.Form):
    counted = forms.CharField(
        label="موجودی واقعی (شمارش‌شده)", widget=forms.TextInput(attrs={"inputmode": "decimal"})
    )

    def clean_counted(self):
        text = to_en_digits(self.cleaned_data["counted"]).replace("٫", ".").strip()
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise forms.ValidationError("یک عدد وارد کنید.")
        if value < 0:
            raise forms.ValidationError("نمی‌تواند منفی باشد.")
        return value

    def save(self, part):
        diff = self.cleaned_data["counted"] - part.stock
        if diff:
            StockMove.objects.create(
                part=part, qty=diff, kind=StockMove.KIND_ADJUST, unit_cost=part.buy_price,
                note="شمارش انبار",
            )
        return diff
