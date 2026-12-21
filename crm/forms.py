import datetime
import re
import uuid
from decimal import Decimal, InvalidOperation

from django import forms
from django.db import transaction
from django.utils import timezone

from itertools import zip_longest

from .models import (
    ACCOUNT_CASH, ACCOUNT_CHOICES, Appointment, BikeBrand, CashMove, Customer, Expense,
    ExpenseCategory, JobLine, Motorcycle, Part, Payment, PurchaseInvoice, PurchaseLine,
    Recommendation, Sale, SaleLine, ServicePackage, ServiceType, ShopSettings, StockMove, Supplier, SupplierPayment,
    Technician, Visit,
)
from .services import attribute_return
from .utils import jalali_str, normalize_phone, parse_int, parse_int_strict, parse_jalali, to_en_digits, to_fa_digits

MAX_DAILY_KM = 400

NUMERIC = {"inputmode": "numeric", "autocomplete": "off"}


class FlexibleIntegerField(forms.CharField):
    """عدد با رقم فارسی یا جداکننده هزارگان را هم قبول می‌کند."""

    def __init__(self, *args, money=False, **kwargs):
        attrs = dict(NUMERIC, **({"data-money": "1"} if money else {}))
        kwargs.setdefault("widget", forms.TextInput(attrs=attrs))
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        # نمایش با رقم فارسی؛ موقع ذخیره هر دو نوع رقم قبول می‌شود
        return to_fa_digits(value) if isinstance(value, int) else value

    def to_python(self, value):
        value = super().to_python(value)
        if value in ("", None):
            return None
        number = parse_int_strict(value)
        if number is None:
            raise forms.ValidationError("فقط عدد صحیح بنویسید (بدون منفی، اعشار یا حروف).")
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
        text = to_en_digits(value).replace("٫", ".").replace("/", ".").replace(",", "").replace("\u066c", "").strip()
        try:
            number = Decimal(text)
        except InvalidOperation:
            raise forms.ValidationError("یک عدد وارد کنید.")
        if not number.is_finite() or not Decimal("0.01") <= number <= Decimal("99999999.99"):
            raise forms.ValidationError("تعداد معتبر و بیشتر از صفر وارد کنید.")
        return number.quantize(Decimal("0.01"))


class JalaliDateField(forms.CharField):
    def __init__(self, *args, allow_future=False, **kwargs):
        self.allow_future = allow_future
        kwargs.setdefault("max_length", 12)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off", "class": "jdate"}))
        super().__init__(*args, **kwargs)
        if allow_future:
            self.widget.attrs["data-future"] = "1"  # تقویم روزهای آینده را هم انتخاب‌پذیر نشان دهد

    def clean(self, value):
        value = super().clean(value)
        if not value and not self.required:
            return None
        date = parse_jalali(value)
        if not date:
            raise forms.ValidationError("تاریخ را به شکل ۱۴۰۵/۰۹/۲۰ وارد کنید.")
        if date > timezone.localdate() and not self.allow_future:
            raise forms.ValidationError("تاریخ نمی‌تواند در آینده باشد.")
        return date


class TodayInitialMixin:
    """فیلد date را پیش‌فرض امروز (شمسی) پر می‌کند."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and "date" in self.fields:
            self.initial.setdefault("date", jalali_str(timezone.localdate()))


def active_services():
    return ServiceType.objects.filter(is_active=True)


class CustomerBikeForm(forms.Form):
    """بخش مشترک فرم‌های ثبت: مشتری، موتور، کیلومتر، تاریخ."""

    submission_id = forms.UUIDField(required=False, initial=uuid.uuid4, widget=forms.HiddenInput)

    phone = forms.CharField(
        label="موبایل مشتری", max_length=20,
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off", "placeholder": "۰۹۱۲..."}),
    )
    title = forms.ChoiceField(label="عنوان", choices=Customer.TITLE_CHOICES, required=False, initial=Customer.TITLE_MR,
                              widget=forms.RadioSelect)
    first_name = forms.CharField(label="نام", max_length=50, required=False)
    last_name = forms.CharField(label="نام خانوادگی", max_length=50, required=False)
    motorcycle = forms.CharField(required=False, widget=forms.HiddenInput)
    bike_brand = forms.CharField(
        label="برند", max_length=40, required=False,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً Honda", "list": "bike-brands", "autocomplete": "off"}),
    )
    bike_model = forms.CharField(
        label="مدل", max_length=60, required=False,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً ADV 150", "list": "bike-models", "autocomplete": "off"}),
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
        if d.get("title") in dict(Customer.TITLE_CHOICES):
            customer.title = d["title"]
        customer.sms_consent = d.get("sms_consent", False)
        customer.save()

        bike = d.get("motorcycle_obj") or Motorcycle(customer=customer)
        if d.get("bike_brand"):
            bike.brand = d["bike_brand"].strip()
        if d.get("bike_model"):
            bike.model = d["bike_model"].strip()
        BikeBrand.learn(bike.brand, bike.model)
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


def active_packages():
    return ServicePackage.objects.filter(is_active=True)


class ReadyWorkMixin(forms.Form):
    """پکیج‌های آماده و «مثل دفعه قبل» در فرم پذیرش و ثبت سریع."""

    packages = forms.ModelMultipleChoiceField(label="پکیج آماده", queryset=ServicePackage.objects.none(), required=False,
                                              widget=forms.CheckboxSelectMultiple)
    repeat_last = forms.BooleanField(label="مثل دفعه قبل", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["packages"].queryset = active_packages()
        self.work_warnings = []

    def add_ready_work(self, visit):
        """کار تکراری اضافه نمی‌کند: خدمتی که هم تیک خورده و هم در پکیج است، یک بار حساب می‌شود."""
        from . import services

        d = self.cleaned_data
        skipped, lines = [], []
        for package in d.get("packages") or []:
            added, off = services.add_package_lines(visit, package, skip_existing=True)
            lines += added
            skipped += off
        if d.get("repeat_last") and d.get("motorcycle_obj"):
            source = services.last_job(visit.motorcycle, exclude=visit)
            if source is not None:
                added, off = services.repeat_last_lines(visit, source, skip_existing=True)
                lines += added
                skipped += off
        if skipped:
            self.work_warnings.append(f"«{'، '.join(dict.fromkeys(skipped))}» دیگر فعال نیست و اضافه نشد.")
        self.work_warnings += services.stock_warnings(lines)


class QuickVisitForm(ReadyWorkMixin, CustomerBikeForm):
    """ثبت سریع: کار همین حالا انجام و تحویل شد (مثل تعویض روغن)."""

    services = forms.ModelMultipleChoiceField(
        label="خدمات انجام‌شده", queryset=active_services(), widget=forms.CheckboxSelectMultiple, required=False,
    )
    total_price = FlexibleIntegerField(money=True,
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

    def clean(self):
        d = super().clean()
        repeat = d.get("repeat_last") and d.get("motorcycle_obj")
        if "services" not in self.errors and not (d.get("services") or d.get("packages") or repeat):
            self.add_error("services", "حداقل یک خدمت یا پکیج را انتخاب کنید.")
        return d

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer, bike = self.save_customer_bike()
        visit = Visit.objects.create(
            submission_id=d.get("submission_id"), motorcycle=bike, date=d["date"], km=d.get("km"), notes=d.get("notes", ""),
            status=Visit.STATUS_DELIVERED, delivered_at=timezone.now(),
        )
        add_service_lines(visit, d.get("services") or [])
        self.add_ready_work(visit)
        total = d.get("total_price")
        if total is not None:
            listed = visit.subtotal
            if total < listed:
                visit.discount = listed - total
                visit.save(update_fields=["discount"])
            elif total > listed:
                lines = list(visit.lines.all())
                if len(lines) == 1 and lines[0].qty == 1:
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


class JobIntakeForm(ReadyWorkMixin, CustomerBikeForm):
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
        label="چک‌لیست پذیرش: هر مورد که ایراد دارد، تیکش را بردارید", required=False,
        choices=[], widget=forms.CheckboxSelectMultiple,
    )
    items = forms.MultipleChoiceField(
        label="وسایلی که از مشتری تحویل گرفتید", required=False, choices=[], widget=forms.CheckboxSelectMultiple,
    )
    promised_date = JalaliDateField(label="موعد تحویل", required=False, allow_future=True)
    estimate = FlexibleIntegerField(money=True, label="هزینه تقریبی (تومان)", required=False)
    urgent = forms.BooleanField(label="فوری (بالای لیست کارها)", required=False)
    customer_note = forms.CharField(
        label="توضیح برای مشتری (روی رسید چاپ می‌شود)", required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "مثلاً: قطعه با هماهنگی شما خریده می‌شود"}),
    )
    deposit = FlexibleIntegerField(money=True, label="بیعانه (تومان)", required=False)
    deposit_method = forms.ChoiceField(label="روش", choices=Payment.METHOD_CHOICES, initial=Payment.METHOD_CASH, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = active_services()
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)
        shop = ShopSettings.load()
        self.fields["items"].choices = [(c, c) for c in shop.item_list]
        self.check_list = shop.check_list
        self.fields["checklist"].choices = [(c, c) for c in self.check_list]
        if not self.is_bound:
            # پیش‌فرض همه سالم؛ تعمیرکار فقط موارد خراب را برمی‌دارد
            self.initial.setdefault("checklist", list(self.check_list))

    def clean_deposit(self):
        deposit = self.cleaned_data.get("deposit") or 0
        if deposit < 0:
            raise forms.ValidationError("بیعانه نمی‌تواند منفی باشد.")
        return deposit

    def clean_deposit_method(self):
        return self.cleaned_data.get("deposit_method") or Payment.METHOD_CASH

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer, bike = self.save_customer_bike()
        visit = Visit.objects.create(
            submission_id=d.get("submission_id"), motorcycle=bike, date=d["date"], km=d.get("km"), complaint=d.get("complaint", ""),
            technician=d.get("technician"), intake_checklist=d.get("checklist", []),
            intake_checks_all=list(self.check_list),
            status=Visit.STATUS_RECEIVED, promised_date=d.get("promised_date"), estimate=d.get("estimate") or None,
            urgent=bool(d.get("urgent")), customer_note=d.get("customer_note", ""), items_received=d.get("items", []),
        )
        add_service_lines(visit, d.get("services") or [])
        self.add_ready_work(visit)
        visit.recalc()
        attribute_return(visit, d.get("reminder_code", ""))
        self.deposit_payment = None
        if d.get("deposit"):
            self.deposit_payment = Payment.objects.create(
                visit=visit, amount=d["deposit"], method=d["deposit_method"], date=timezone.localdate(),
                note="بیعانه پذیرش",
            )
        return visit


class JobLineForm(forms.Form):
    kind = forms.ChoiceField(label="نوع", choices=JobLine.KIND_CHOICES)
    service_type = forms.ModelChoiceField(
        label="خدمت", queryset=active_services(), required=False, empty_label="— از تعرفه —",
        widget=forms.Select(attrs={"aria-label": "اجرت از تعرفه"}),
    )
    part = forms.ModelChoiceField(
        label="قطعه از انبار", queryset=Part.objects.filter(is_active=True), required=False,
        empty_label="— از انبار —", widget=forms.Select(attrs={"aria-label": "قطعه از انبار"}),
    )
    description = forms.CharField(label="شرح", max_length=150, required=False)
    qty = FlexibleDecimalField(label="تعداد", required=False)
    unit_price = FlexibleIntegerField(money=True, label="قیمت واحد (تومان)", required=False)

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
    submission_id = forms.UUIDField(required=False, initial=uuid.uuid4, widget=forms.HiddenInput)
    amount = FlexibleIntegerField(money=True, label="مبلغ (تومان)")

    class Meta:
        model = Payment
        fields = ["amount", "method", "note"]

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount


class JobEditForm(forms.ModelForm):
    discount = FlexibleIntegerField(money=True, label="تخفیف (تومان)", required=False)
    km = FlexibleIntegerField(label="کیلومتر", required=False)
    warranty_days = FlexibleIntegerField(label="گارانتی (روز)", required=False)
    promised_date = JalaliDateField(label="موعد تحویل", required=False, allow_future=True)
    estimate = FlexibleIntegerField(money=True, label="هزینه تقریبی (تومان)", required=False)

    class Meta:
        model = Visit
        fields = [
            "complaint", "notes", "customer_note", "technician", "km", "discount", "warranty_days",
            "promised_date", "estimate", "urgent",
        ]
        widgets = {
            "complaint": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "customer_note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)
        self.fields["technician"].empty_label = "— انتخاب نشده —"
        if not self.is_bound and self.instance.promised_date:
            self.initial["promised_date"] = jalali_str(self.instance.promised_date)

    def clean_estimate(self):
        return self.cleaned_data.get("estimate") or None

    def clean_discount(self):
        return self.cleaned_data.get("discount") or 0

    def clean_warranty_days(self):
        days = self.cleaned_data.get("warranty_days")
        if days is not None and not 0 <= days <= 3650:
            raise forms.ValidationError("گارانتی باید بین ۰ تا ۳۶۵۰ روز باشد.")
        return days


class PartForm(forms.ModelForm):
    buy_price = FlexibleIntegerField(money=True, label="قیمت خرید (تومان)", required=False)
    sell_price = FlexibleIntegerField(money=True, label="قیمت فروش (تومان)", required=False)
    min_stock = FlexibleDecimalField(label="حداقل موجودی (برای هشدار)", required=False)
    initial_stock = FlexibleDecimalField(label="موجودی اولیه", required=False)

    class Meta:
        model = Part
        fields = [
            "name", "category", "brand", "code", "fits", "location", "unit", "buy_price", "sell_price",
            "min_stock", "is_active",
        ]
        widgets = {"category": forms.TextInput(attrs={"list": "part-categories"})}

    def __init__(self, *args, owner=True, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields["initial_stock"]
        if not owner:
            del self.fields["buy_price"]  # قیمت خرید فقط برای مدیر است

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
    """خرید یک قطعه از صفحه همان قطعه. پشت صحنه یک فاکتور خرید یک‌ردیفی ساخته می‌شود."""

    qty = FlexibleDecimalField(label="تعداد خرید")
    unit_cost = FlexibleIntegerField(money=True, label="قیمت خرید هر واحد (تومان)", required=False)
    supplier = forms.ModelChoiceField(
        label="فروشنده", queryset=Supplier.objects.filter(is_active=True), required=False,
        empty_label="— خرید آزاد (نقدی) —",
    )
    paid_now = forms.BooleanField(
        label="همین حالا پول را دادم", required=False, initial=True,
        help_text="اگر تیک نخورد، به بدهی ما به این فروشنده اضافه می‌شود.",
    )
    account = forms.ChoiceField(label="از کجا پرداخت شد", choices=ACCOUNT_CHOICES, initial=ACCOUNT_CASH, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["supplier"].queryset = Supplier.objects.filter(is_active=True)

    @transaction.atomic
    def save(self, part):
        d = self.cleaned_data
        cost = d.get("unit_cost") or part.buy_price
        invoice = PurchaseInvoice.objects.create(supplier=d.get("supplier"), date=timezone.localdate())
        PurchaseLine.objects.create(invoice=invoice, part=part, qty=d["qty"], unit_cost=cost)
        if d.get("unit_cost"):
            part.buy_price = d["unit_cost"]
            part.save(update_fields=["buy_price"])
        total = invoice.total
        if total and (d.get("paid_now") or not invoice.supplier):
            SupplierPayment.objects.create(
                supplier=invoice.supplier, invoice=invoice, date=invoice.date, amount=total,
                account=d.get("account") or ACCOUNT_CASH,
            )
        return invoice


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


# ---------------------------------------------------------------------------
# حسابداری: هزینه، جابه‌جایی پول، فروشنده، خرید، فروش مستقیم


class ExpenseForm(TodayInitialMixin, forms.ModelForm):
    amount = FlexibleIntegerField(money=True, label="مبلغ (تومان)")
    date = JalaliDateField(label="تاریخ")

    class Meta:
        model = Expense
        fields = ["category", "amount", "date", "account", "technician", "note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = ExpenseCategory.objects.filter(is_active=True)
        self.fields["category"].empty_label = None
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)
        self.fields["technician"].empty_label = "—"
        self.fields["technician"].required = False

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount


class TechnicianPayoutForm(TodayInitialMixin, forms.Form):
    technician = forms.ModelChoiceField(label="تعمیرکار", queryset=Technician.objects.filter(is_active=True), empty_label=None)
    amount = FlexibleIntegerField(money=True, label="مبلغ (تومان)")
    date = JalaliDateField(label="تاریخ")
    account = forms.ChoiceField(label="از کجا پرداخت شد", choices=ACCOUNT_CHOICES, initial=ACCOUNT_CASH)
    note = forms.CharField(label="توضیح", max_length=150, required=False,
                           widget=forms.TextInput(attrs={"placeholder": "مثلاً پورسانت آبان یا مساعده"}))

    CATEGORY = "حقوق و پورسانت تعمیرکار"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = Technician.objects.filter(is_active=True)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount

    def save(self):
        d = self.cleaned_data
        category, _ = ExpenseCategory.objects.get_or_create(name=self.CATEGORY)
        return Expense.objects.create(
            category=category, technician=d["technician"], amount=d["amount"], date=d["date"],
            account=d["account"], note=d.get("note", ""),
        )


class CashMoveForm(TodayInitialMixin, forms.ModelForm):
    amount = FlexibleIntegerField(money=True, label="مبلغ (تومان)")
    date = JalaliDateField(label="تاریخ")

    class Meta:
        model = CashMove
        fields = ["kind", "amount", "date", "account", "note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = CashMove.KIND_CHOICES
        self.fields["kind"].initial = CashMove.KIND_TO_BANK

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount


class CashClosingForm(forms.Form):
    counted = FlexibleIntegerField(
        money=True, label="پول داخل صندوق (شمرده‌شده، تومان)",
        help_text="همه اسکناس‌ها و پول خرد داخل کشو را بشمارید. پول کارت‌خوان را حساب نکنید.",
    )
    note = forms.CharField(
        label="توضیح (اختیاری)", max_length=150, required=False,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً: ۵۰ هزار تومان پول خرد به همسایه قرض داده شد"}),
    )

    def clean_counted(self):
        counted = self.cleaned_data.get("counted")
        if counted is None or counted < 0:
            raise forms.ValidationError("مبلغ شمرده‌شده را وارد کنید (صفر هم قبول است).")
        return counted


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["name", "phone", "address", "notes", "is_active"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}


class SupplierPaymentForm(TodayInitialMixin, forms.ModelForm):
    amount = FlexibleIntegerField(money=True, label="مبلغ (تومان)")
    date = JalaliDateField(label="تاریخ")

    class Meta:
        model = SupplierPayment
        fields = ["amount", "date", "account", "note"]

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount or amount <= 0:
            raise forms.ValidationError("مبلغ باید بیشتر از صفر باشد.")
        return amount


def _decimal(text):
    text = to_en_digits(text or "").replace("٫", ".").replace("/", ".").replace(",", "").replace("\u066c", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text).quantize(Decimal("0.01"))
        return value if value.is_finite() and value <= Decimal("99999999.99") else False
    except InvalidOperation:
        return False


def parse_lines(data, price_attr):
    """
    ردیف‌های فرم چندردیفی (خرید و فروش) را می‌خواند:
    line_part، line_desc، line_qty، line_price. ردیف خالی نادیده گرفته می‌شود.
    (ردیف‌ها, خطاها) برمی‌گرداند.
    """
    rows, errors = [], []
    parts = {str(p.pk): p for p in Part.objects.all()}
    for i, (part_id, desc, qty, price) in enumerate(zip_longest(
        data.getlist("line_part"), data.getlist("line_desc"),
        data.getlist("line_qty"), data.getlist("line_price"), fillvalue="",
    ), start=1):
        part_id, desc = (part_id or "").strip(), (desc or "").strip()
        if not part_id and not desc:
            continue
        part = parts.get(part_id)
        if part_id and part is None:
            errors.append(f"ردیف {i}: قطعه پیدا نشد.")
            continue
        q = _decimal(qty)
        if q is False or (q is not None and q <= 0):
            errors.append(f"ردیف {i}: تعداد درست نیست.")
            continue
        p = parse_int_strict(price) if price else None
        if price.strip() and p is None:
            errors.append(f"ردیف {i}: قیمت را به تومان و بدون اعشار وارد کنید.")
            continue
        if p is None:
            p = getattr(part, price_attr) if part else 0
        rows.append({"part": part, "description": desc or (part.name if part else ""), "qty": q or Decimal(1), "price": p})
    if not rows and not errors:
        errors.append("حداقل یک ردیف وارد کنید.")
    return rows, errors


class PurchaseForm(TodayInitialMixin, forms.Form):
    supplier = forms.ModelChoiceField(
        label="فروشنده", queryset=Supplier.objects.filter(is_active=True), required=False,
        empty_label="— خرید آزاد (نقدی) —",
    )
    date = JalaliDateField(label="تاریخ فاکتور")
    number = forms.CharField(label="شماره فاکتور فروشنده", max_length=30, required=False)
    note = forms.CharField(label="توضیح", max_length=150, required=False)
    paid = FlexibleIntegerField(money=True,
        label="مبلغی که همین حالا پرداخت شد (تومان)", required=False,
        help_text="خالی = نسیه (به بدهی ما به فروشنده اضافه می‌شود). خرید آزاد همیشه نقدی حساب می‌شود.",
    )
    account = forms.ChoiceField(label="از کجا پرداخت شد", choices=ACCOUNT_CHOICES, initial=ACCOUNT_CASH)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["supplier"].queryset = Supplier.objects.filter(is_active=True)
        self.lines = []

    def clean(self):
        d = super().clean()
        rows, errors = parse_lines(self.data, "buy_price")
        for row in rows:
            if row["part"] is None:
                errors.append(f"«{row['description']}»: در خرید باید قطعه را از لیست انتخاب کنید (یا اول قطعه را تعریف کنید).")
        if errors:
            raise forms.ValidationError(errors)
        self.lines = rows
        total = int(sum(r["qty"] * r["price"] for r in rows))
        paid = d.get("paid")
        if not d.get("supplier"):
            paid = total if paid is None else paid
            if paid < total:
                raise forms.ValidationError("برای خرید نسیه، فروشنده را انتخاب کنید.")
        d["paid"] = paid or 0
        d["total"] = total
        return d

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        invoice = PurchaseInvoice.objects.create(
            supplier=d.get("supplier"), date=d["date"], number=d.get("number", ""), note=d.get("note", ""),
        )
        for row in self.lines:
            PurchaseLine.objects.create(invoice=invoice, part=row["part"], qty=row["qty"], unit_cost=row["price"])
            if row["price"] and row["part"].buy_price != row["price"]:
                row["part"].buy_price = row["price"]
                row["part"].save(update_fields=["buy_price"])
        if d["paid"]:
            SupplierPayment.objects.create(
                supplier=invoice.supplier, invoice=invoice, date=d["date"], amount=d["paid"],
                account=d["account"],
            )
        return invoice


class SaleForm(TodayInitialMixin, forms.Form):
    phone = forms.CharField(
        label="موبایل مشتری (اختیاری)", max_length=20, required=False,
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off"}),
    )
    name = forms.CharField(label="نام مشتری (اختیاری)", max_length=100, required=False)
    date = JalaliDateField(label="تاریخ")
    discount = FlexibleIntegerField(money=True, label="تخفیف (تومان)", required=False)
    method = forms.ChoiceField(label="روش پرداخت", choices=Payment.METHOD_CHOICES, initial=Payment.METHOD_CASH)
    note = forms.CharField(label="توضیح", max_length=150, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lines = []

    def clean_phone(self):
        raw = self.cleaned_data.get("phone", "").strip()
        if not raw:
            return ""
        phone = normalize_phone(raw)
        if not phone:
            raise forms.ValidationError("شماره موبایل معتبر نیست.")
        return phone

    def clean(self):
        d = super().clean()
        rows, errors = parse_lines(self.data, "sell_price")
        if errors:
            raise forms.ValidationError(errors)
        self.lines = rows
        d["discount"] = d.get("discount") or 0
        return d

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        customer = None
        if d.get("phone"):
            customer, created = Customer.objects.get_or_create(phone=d["phone"])
            if d.get("name") and not customer.full_name:
                first, _, last = d["name"].strip().partition(" ")
                customer.first_name, customer.last_name = first, last
                customer.save()
        sale = Sale.objects.create(
            date=d["date"], customer=customer, discount=d["discount"], method=d["method"],
            note=d.get("note") or (d.get("name") if not customer else ""),
        )
        for row in self.lines:
            part = row["part"]
            SaleLine.objects.create(
                sale=sale, part=part, description=row["description"], qty=row["qty"],
                unit_price=row["price"], unit_cost=part.buy_price if part else 0,
            )
        return sale


# ---------------------------------------------------------------------------
# کار پیشنهادی و نوبت


FOLLOW_UP_CHOICES = [
    ("7", "یک هفته دیگر"), ("14", "دو هفته دیگر"), ("30", "یک ماه دیگر"),
    ("60", "دو ماه دیگر"), ("90", "سه ماه دیگر"),
]


class RecommendationForm(forms.Form):
    description = forms.CharField(
        label="کار پیشنهادی", max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً لنت عقب نصفه است / زنجیر کشیده شده", "aria-label": "کار پیشنهادی"}),
    )
    estimate = FlexibleIntegerField(money=True, label="هزینه تقریبی (تومان)", required=False)
    after_days = forms.ChoiceField(label="کی پیگیری شود؟", choices=FOLLOW_UP_CHOICES, initial="30")

    def save(self, visit):
        d = self.cleaned_data
        return Recommendation.objects.create(
            visit=visit, motorcycle=visit.motorcycle, description=d["description"],
            estimate=d.get("estimate") or 0,
            follow_up=timezone.localdate() + datetime.timedelta(days=int(d["after_days"])),
        )


def parse_time(value):
    text = to_en_digits(value or "").strip().replace("٫", ":").replace(".", ":")
    if not text:
        return None
    match = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", text)
    if not match:
        return False
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        return False
    return datetime.time(hour, minute)


class AppointmentForm(forms.Form):
    phone = forms.CharField(
        label="موبایل", max_length=20,
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off", "placeholder": "۰۹۱۲..."}),
    )
    title = forms.ChoiceField(label="عنوان", choices=Customer.TITLE_CHOICES, required=False, initial=Customer.TITLE_MR,
                              widget=forms.RadioSelect)
    name = forms.CharField(label="نام", max_length=100, required=False)
    bike = forms.CharField(label="موتور", max_length=60, required=False)
    service = forms.CharField(label="کار درخواستی", max_length=150, required=False)
    date = JalaliDateField(label="تاریخ", allow_future=True)
    time = forms.CharField(
        label="ساعت", max_length=5, required=False,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "مثلاً ۱۰:۳۰"}),
    )

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("شماره موبایل معتبر نیست.")
        return phone

    def clean_time(self):
        value = parse_time(self.cleaned_data.get("time"))
        if value is False:
            raise forms.ValidationError("ساعت را به شکل ۱۰:۳۰ وارد کنید.")
        return value

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date < timezone.localdate():
            raise forms.ValidationError("نوبت نمی‌تواند در گذشته باشد.")
        return date

    def save(self):
        d = self.cleaned_data
        customer = Customer.objects.filter(phone=d["phone"]).first()
        name = d.get("name") or (customer.full_name if customer else "")
        return Appointment.objects.create(
            date=d["date"], time=d.get("time"), customer=customer, title=d.get("title") or "", name=name, phone=d["phone"],
            bike=d.get("bike", ""), service=d.get("service", ""),
        )


class OfficialInvoiceForm(forms.Form):
    """فاکتور رسمی: مشخصات خریدار (روی مشتری می‌ماند) و فروشنده (روی تنظیمات تعمیرگاه، فقط مدیر)."""

    buyer = forms.CharField(label="نام خریدار", max_length=120, required=False,
                            help_text="خالی = نام مشتری. برای شرکت، نام شرکت را بنویسید.")
    national_code = forms.CharField(label="کد ملی / شناسه ملی خریدار", max_length=20, required=False)
    economic_code = forms.CharField(label="کد اقتصادی خریدار", max_length=20, required=False)
    address = forms.CharField(label="نشانی خریدار", max_length=250, required=False)
    postal_code = forms.CharField(label="کد پستی خریدار", max_length=10, required=False)
    vat = forms.BooleanField(label="مالیات بر ارزش افزوده اضافه شود", required=False)
    vat_percent = FlexibleDecimalField(label="درصد مالیات", required=False)
    s_legal_name = forms.CharField(label="نام فروشنده", max_length=120, required=False)
    s_economic_code = forms.CharField(label="کد اقتصادی فروشنده", max_length=20, required=False)
    s_national_id = forms.CharField(label="شناسه ملی / کد ملی فروشنده", max_length=20, required=False)
    s_registration_no = forms.CharField(label="شماره ثبت", max_length=20, required=False)
    s_postal_code = forms.CharField(label="کد پستی فروشنده", max_length=10, required=False)
    s_address = forms.CharField(label="نشانی فروشنده", max_length=200, required=False)

    def clean(self):
        d = super().clean()
        for key in ("national_code", "economic_code", "postal_code", "s_economic_code", "s_national_id",
                    "s_registration_no", "s_postal_code"):
            d[key] = to_en_digits(d.get(key) or "").strip()
        pct = d.get("vat_percent")
        if d.get("vat") and (pct is None or not 0 < pct <= 30):
            self.add_error("vat_percent", "درصد مالیات را درست بنویسید (مثلاً ۱۰).")
        return d
