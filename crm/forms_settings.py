"""فرم‌های بخش تنظیمات داخل برنامه (به‌جای پنل مدیریت جنگو)."""
import re

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.forms import modelformset_factory

from .forms import FlexibleIntegerField
from .models import BikeBrand, BikeModel, Customer, ExpenseCategory, Motorcycle, ServiceType, ShopSettings, Technician
from .utils import normalize_phone, to_en_digits

ROLE_OWNER = "owner"
ROLE_WORKER = "worker"
ROLE_CHOICES = [(ROLE_OWNER, "مدیر (همه‌چیز، از جمله حساب‌ها)"), (ROLE_WORKER, "شاگرد / تعمیرکار (کار روزانه)")]


class BlankRowMixin:
    """ردیف خالی آخر جدول (بدون نام) نادیده گرفته می‌شود، حتی اگر کلید «فعال» آن عوض شده باشد."""

    def has_changed(self):
        if self.instance.pk is None and not (self.data.get(self.add_prefix("name")) or "").strip():
            return False
        return super().has_changed()


class ShopInfoForm(forms.ModelForm):
    opening_cash = FlexibleIntegerField(money=True, label="موجودی اول صندوق (تومان)", required=False)
    opening_bank = FlexibleIntegerField(money=True, label="موجودی اول حساب بانکی (تومان)", required=False)
    warranty_days = FlexibleIntegerField(
        label="گارانتی تعمیر (روز)", required=False,
        help_text="از روز تحویل. صفر یعنی گارانتی نمی‌دهیم. برای هر کار جدا هم قابل تغییر است.",
    )
    warranty_km = FlexibleIntegerField(
        label="یا تا چند کیلومتر", required=False,
        help_text="هرکدام زودتر تمام شود. صفر یعنی محدودیت کیلومتر ندارد.",
    )
    job_number_start = FlexibleIntegerField(
        label="شماره اولین پذیرش", required=False,
        help_text="اگر از برنامه دیگری آمده‌اید، شماره کارهای تازه از این عدد ادامه پیدا می‌کند.",
    )

    class Meta:
        model = ShopSettings
        fields = [
            "name", "phone", "address", "card_number", "card_owner", "bank_name", "iban", "opening_cash", "opening_bank",
            "receipt_note", "warranty_days", "warranty_km", "warranty_note", "job_number_start", "intake_faults",
            "intake_items", "intake_checks",
        ]
        widgets = {
            "receipt_note": forms.Textarea(attrs={"rows": 3}), "warranty_note": forms.Textarea(attrs={"rows": 2}),
            "intake_faults": forms.Textarea(attrs={"rows": 6}), "intake_items": forms.Textarea(attrs={"rows": 4}),
            "intake_checks": forms.Textarea(attrs={"rows": 8}),
        }
        help_texts = {
            "card_number": "روی فاکتور، لینک مشتری و پیامک بدهی نشان داده می‌شود.",
        }

    def clean_warranty_days(self):
        days = self.cleaned_data.get("warranty_days") or 0
        if days > 3650:
            raise forms.ValidationError("حداکثر ۳۶۵۰ روز.")
        return days

    def clean_warranty_km(self):
        return self.cleaned_data.get("warranty_km") or 0

    def clean_opening_cash(self):
        return self.cleaned_data.get("opening_cash") or 0

    def clean_opening_bank(self):
        return self.cleaned_data.get("opening_bank") or 0

    def clean_card_number(self):
        return to_en_digits(self.cleaned_data.get("card_number", "")).strip()

    def clean_iban(self):
        iban = re.sub(r"[\s\-]", "", to_en_digits(self.cleaned_data.get("iban", ""))).upper()
        if iban and not iban.startswith("IR"):
            iban = "IR" + iban
        if iban and not re.fullmatch(r"IR\d{24}", iban):
            raise forms.ValidationError("شماره شبا باید IR و ۲۴ رقم باشد.")
        # چهار رقم چهار رقم، مثل روی کارت
        return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))

    def clean_job_number_start(self):
        start = self.cleaned_data.get("job_number_start") or 1
        return max(1, start)


SMS_FIELDS = [
    ("reminder_template", "یادآوری سرویس دوره‌ای", ["name", "service", "bike", "code", "shop", "phone"]),
    ("estimate_template", "برآورد هزینه و لینک تأیید", ["name", "bike", "total", "link", "shop", "phone"]),
    ("ready_template", "آماده تحویل", ["name", "bike", "total", "balance", "link", "shop", "phone"]),
    ("debt_template", "یادآوری بدهی", ["name", "balance", "card", "shop", "phone"]),
    ("appointment_template", "یادآوری نوبت", ["name", "date", "time", "shop", "phone"]),
    ("recommendation_template", "پیگیری کار پیشنهادی", ["name", "work", "bike", "shop", "phone"]),
]

PLACEHOLDER_LABELS = {
    "name": "نام مشتری", "service": "نوع سرویس", "bike": "موتور", "code": "کد پیگیری", "shop": "نام مغازه",
    "phone": "تلفن مغازه", "total": "مبلغ کل", "balance": "مانده", "link": "لینک مشتری", "card": "شماره کارت",
    "date": "تاریخ", "time": "ساعت", "work": "کار پیشنهادی",
}


class SmsSettingsForm(forms.ModelForm):
    class Meta:
        model = ShopSettings
        fields = [f for f, _, _ in SMS_FIELDS] + [
            "auto_status_sms", "auto_intake_sms", "lead_days", "experiment_enabled", "return_window_days",
        ]
        widgets = {f: forms.Textarea(attrs={"rows": 4, "class": "sms-text"}) for f, _, _ in SMS_FIELDS}


class ServiceTypeForm(BlankRowMixin, forms.ModelForm):
    default_price = FlexibleIntegerField(money=True, label="اجرت (تومان)", required=False)
    interval_km = FlexibleIntegerField(label="هر چند کیلومتر", required=False)
    interval_days = FlexibleIntegerField(label="هر چند روز", required=False)

    class Meta:
        model = ServiceType
        fields = ["name", "default_price", "interval_km", "interval_days", "is_active"]

    def clean_default_price(self):
        return self.cleaned_data.get("default_price") or 0


ServiceFormSet = modelformset_factory(ServiceType, form=ServiceTypeForm, extra=1)


class TechnicianForm(BlankRowMixin, forms.ModelForm):
    phone = forms.CharField(label="موبایل", max_length=20, required=False)

    class Meta:
        model = Technician
        fields = ["name", "phone", "commission_percent", "is_active"]
        widgets = {"commission_percent": forms.TextInput(attrs={"inputmode": "decimal"})}

    def clean_phone(self):
        raw = self.cleaned_data.get("phone", "").strip()
        if not raw:
            return ""
        phone = normalize_phone(raw)
        if not phone:
            raise forms.ValidationError("موبایل معتبر نیست.")
        return phone


TechnicianFormSet = modelformset_factory(Technician, form=TechnicianForm, extra=1)
class ExpenseCategoryForm(BlankRowMixin, forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ["name", "is_active"]


class BikeBrandForm(BlankRowMixin, forms.ModelForm):
    class Meta:
        model = BikeBrand
        fields = ["name", "name_fa", "is_iranian", "is_active"]


class BikeModelForm(BlankRowMixin, forms.ModelForm):
    class Meta:
        model = BikeModel
        fields = ["name", "is_active"]


ExpenseCategoryFormSet = modelformset_factory(ExpenseCategory, form=ExpenseCategoryForm, extra=1)
BikeBrandFormSet = modelformset_factory(BikeBrand, form=BikeBrandForm, extra=1)
BikeModelFormSet = modelformset_factory(BikeModel, form=BikeModelForm, extra=2)


class UserCreateForm(forms.Form):
    first_name = forms.CharField(label="نام", max_length=150)
    username = forms.CharField(
        label="نام کاربری (برای ورود)", max_length=150,
        widget=forms.TextInput(attrs={"autocapitalize": "none", "autocomplete": "off", "dir": "ltr"}),
        help_text="فقط حروف انگلیسی و عدد، مثلاً reza",
    )
    password = forms.CharField(label="رمز عبور", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    role = forms.ChoiceField(label="دسترسی", choices=ROLE_CHOICES, initial=ROLE_WORKER, widget=forms.RadioSelect)

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if not username.replace("_", "").replace(".", "").isalnum() or not username.isascii():
            raise forms.ValidationError("فقط حروف انگلیسی، عدد، نقطه و _")
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("این نام کاربری قبلاً ثبت شده.")
        return username

    def clean(self):
        d = super().clean()
        if d.get("password"):
            user = User(username=d.get("username", ""), first_name=d.get("first_name", ""))
            try:
                validate_password(d["password"], user)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return d

    def save(self):
        d = self.cleaned_data
        user = User.objects.create_user(d["username"], password=d["password"], first_name=d["first_name"])
        user.is_staff = d["role"] == ROLE_OWNER
        user.save(update_fields=["is_staff"])
        return user


class PasswordResetByOwnerForm(forms.Form):
    password = forms.CharField(label="رمز جدید", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password, self.user)
        return password


class CustomerEditForm(forms.ModelForm):
    phone = forms.CharField(label="موبایل", max_length=20)

    class Meta:
        model = Customer
        fields = ["first_name", "last_name", "phone", "sms_consent", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("موبایل معتبر نیست.")
        if Customer.objects.filter(phone=phone).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("مشتری دیگری با این موبایل هست.")
        return phone


class MotorcycleEditForm(forms.ModelForm):
    current_km = FlexibleIntegerField(label="آخرین کیلومتر", required=False)
    daily_km = FlexibleIntegerField(label="کیلومتر روزانه", required=False)

    class Meta:
        model = Motorcycle
        fields = ["brand", "model", "plate", "current_km", "daily_km"]
        widgets = {
            "brand": forms.TextInput(attrs={"list": "bike-brands", "autocomplete": "off"}),
            "model": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def save(self, commit=True):
        bike = super().save(commit=commit)
        BikeBrand.learn(bike.brand, bike.model)
        return bike


MotorcycleFormSet = forms.inlineformset_factory(
    Customer, Motorcycle, form=MotorcycleEditForm, extra=0, can_delete=False,
)
