"""گرانی یک‌جا: قیمت فروش یک دسته قطعه یا همه اجرت‌ها با یک درصد؛ اول پیش‌نمایش، بعد ثبت، و قابل برگرداندن."""
from decimal import ROUND_HALF_UP, Decimal

from django import forms
from django.core import signing
from django.db import transaction
from django.utils import timezone

from .forms import FlexibleDecimalField
from .models import Part, PriceChange, ServiceType

STEPS = [(1000, "هزار تومان"), (5000, "۵ هزار تومان"), (10000, "۱۰ هزار تومان"), (1, "بدون گرد کردن")]
MAX_PRICE = 2_000_000_000
SALT = "piston.price-change"
ALL = "__all__"


class PriceChangeForm(forms.Form):
    target = forms.ChoiceField(label="چه چیزی گران شده؟", choices=PriceChange.TARGET_CHOICES,
                               initial=PriceChange.TARGET_PARTS, widget=forms.RadioSelect)
    category = forms.ChoiceField(label="کدام دسته", required=False)
    direction = forms.ChoiceField(label="گران یا ارزان", choices=[("up", "گران شد"), ("down", "ارزان شد")],
                                  initial="up", widget=forms.RadioSelect)
    percent = FlexibleDecimalField(label="چند درصد")
    step = forms.TypedChoiceField(label="گرد شود به", choices=STEPS, coerce=int, initial=1000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        used = (Part.objects.filter(is_active=True, sell_price__gt=0).exclude(category="")
                .values_list("category", flat=True).distinct().order_by("category"))
        self.fields["category"].choices = [(ALL, "همه قطعه‌ها")] + [(c, c) for c in used]
        self.fields["percent"].widget.attrs["placeholder"] = "مثلاً ۱۰"

    def clean_percent(self):
        value = self.cleaned_data["percent"]
        if not Decimal("0.1") <= value <= 300:
            raise forms.ValidationError("درصد را بین ۰٫۱ تا ۳۰۰ بنویسید.")
        return value.quantize(Decimal("0.1"))

    def clean(self):
        d = super().clean()
        if d.get("direction") == "down" and d.get("percent") and d["percent"] > 90:
            self.add_error("percent", "بیشتر از ۹۰ درصد ارزان نمی‌شود.")
        return d

    @property
    def signed_percent(self):
        value = self.cleaned_data["percent"]
        return -value if self.cleaned_data["direction"] == "down" else value


def new_price(old, percent, step):
    raw = Decimal(old) * (100 + Decimal(percent)) / 100
    value = int((raw / step).quantize(Decimal(1), rounding=ROUND_HALF_UP)) * step
    if percent > 0:
        value = max(value, old)  # گرد کردن قیمت کوچک نباید گرانی را به ارزانی تبدیل کند
    else:
        value = min(value, old)
    return min(max(value, 0), MAX_PRICE)


def _queryset(target, category):
    if target == PriceChange.TARGET_SERVICES:
        return ServiceType.objects.filter(is_active=True, default_price__gt=0)
    qs = Part.objects.filter(is_active=True, sell_price__gt=0).order_by("category", "name")
    return qs if category in ("", ALL) else qs.filter(category=category)


def _price_field(target):
    return "default_price" if target == PriceChange.TARGET_SERVICES else "sell_price"


def preview(form):
    """[{"id", "name", "sub", "old", "new"}] و یک بسته امضاشده که «ثبت» از روی آن انجام می‌شود."""
    d = form.cleaned_data
    target, category = d["target"], d.get("category") or ALL
    percent, field = form.signed_percent, _price_field(target)
    rows = []
    for obj in _queryset(target, category):
        old = getattr(obj, field)
        rows.append({"id": obj.pk, "name": obj.name, "old": old, "new": new_price(old, percent, d["step"]),
                     "sub": obj.fits or obj.brand if target == PriceChange.TARGET_PARTS else "",
                     "buy": obj.buy_price if target == PriceChange.TARGET_PARTS else 0})
    label = "" if target == PriceChange.TARGET_SERVICES or category == ALL else category
    token = signing.dumps({"t": target, "l": label, "p": str(percent),
                           "i": [[r["id"], r["old"], r["new"]] for r in rows]}, salt=SALT, compress=True)
    return rows, token


class StalePreview(Exception):
    """قیمتی بعد از پیش‌نمایش عوض شده؛ باید دوباره دیده شود."""


@transaction.atomic
def apply(token, chosen, user):
    """ثبت پیش‌نمایش (فقط ردیف‌های تیک‌خورده). خروجی: PriceChange یا None اگر چیزی عوض نشد."""
    data = signing.loads(token, salt=SALT, max_age=3600)
    model = ServiceType if data["t"] == PriceChange.TARGET_SERVICES else Part
    field = _price_field(data["t"])
    rows = [r for r in data["i"] if r[0] in chosen and r[1] != r[2]]
    current = dict(model.objects.filter(pk__in=[r[0] for r in rows]).values_list("pk", field))
    if any(current.get(pk) != old for pk, old, _new in rows):
        raise StalePreview
    for pk, _old, new in rows:
        model.objects.filter(pk=pk).update(**{field: new})
    if not rows:
        return None
    return PriceChange.objects.create(target=data["t"], label=data["l"], percent=Decimal(data["p"]), items=rows, user=user)


@transaction.atomic
def undo(change):
    """برگرداندن؛ فقط قیمت‌هایی که از آن موقع دست نخورده‌اند. خروجی: (برگشته، دست‌نخورده)"""
    if not PriceChange.objects.filter(pk=change.pk, undone_at__isnull=True).update(undone_at=timezone.now()):
        return None
    model = ServiceType if change.target == PriceChange.TARGET_SERVICES else Part
    field = _price_field(change.target)
    back = sum(model.objects.filter(pk=pk, **{field: new}).update(**{field: old}) for pk, old, new in change.items)
    return back, len(change.items) - back
