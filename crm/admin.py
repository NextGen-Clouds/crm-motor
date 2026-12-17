from django.contrib import admin

from .models import (
    ActivityLog, CashClosing,
    Appointment, BikeBrand, BikeModel, CashMove, Customer, Expense, ExpenseCategory, JobLine, JobPhoto, Motorcycle, Part,
    Payment, PurchaseInvoice, PurchaseLine, Recommendation, Reminder, Sale, SaleLine, ServiceType,
    ShopSettings, StockMove, Supplier, SupplierPayment, Technician, Visit, VisitItem,
)
from .templatetags.crm_tags import jdate


@admin.register(ShopSettings)
class ShopSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("مغازه", {"fields": ["name", "phone", "address", "card_number", "card_owner"]}),
        ("حساب‌ها", {"fields": ["opening_cash", "opening_bank"]}),
        ("یادآوری سرویس", {"fields": ["reminder_template", "lead_days", "experiment_enabled", "return_window_days"]}),
        ("پیامک‌های دیگر", {"fields": [
            "estimate_template", "ready_template", "auto_status_sms", "debt_template",
            "appointment_template", "recommendation_template",
        ]}),
        ("رسید پذیرش", {"fields": ["receipt_note"]}),
    ]

    def has_add_permission(self, request):
        return not ShopSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ServiceType)
class ServiceTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "default_price", "interval_km", "interval_days", "order", "is_active")
    list_editable = ("default_price", "interval_km", "interval_days", "order", "is_active")


class MotorcycleInline(admin.TabularInline):
    model = Motorcycle
    extra = 0
    fields = ("brand", "model", "plate", "current_km", "daily_km")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("__str__", "phone", "sms_consent", "ab_group", "joined")
    list_filter = ("sms_consent", "ab_group")
    search_fields = ("first_name", "last_name", "phone", "motorcycles__plate")
    inlines = [MotorcycleInline]

    @admin.display(description="تاریخ ثبت")
    def joined(self, obj):
        return jdate(obj.created_at)


class VisitItemInline(admin.TabularInline):
    model = VisitItem
    extra = 0
    fields = ("service_type", "next_due_date", "next_due_km")
    readonly_fields = ("next_due_date", "next_due_km")


class JobLineInline(admin.TabularInline):
    model = JobLine
    extra = 0
    fields = ("kind", "service_type", "part", "description", "qty", "unit_price", "unit_cost")


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    fields = ("amount", "method", "date", "note")


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("__str__", "jalali_date", "status", "technician", "total_price")
    list_filter = ("status", "technician")
    search_fields = ("motorcycle__customer__phone", "motorcycle__customer__last_name", "motorcycle__plate")
    date_hierarchy = "date"
    inlines = [JobLineInline, PaymentInline, VisitItemInline]
    autocomplete_fields = ("motorcycle",)
    readonly_fields = ("total_price", "approved_at", "approved_total", "status")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalc()

    @admin.display(description="تاریخ", ordering="date")
    def jalali_date(self, obj):
        return jdate(obj.date)


@admin.register(Motorcycle)
class MotorcycleAdmin(admin.ModelAdmin):
    list_display = ("__str__", "customer", "current_km", "daily_km")
    search_fields = ("brand", "model", "plate", "customer__phone", "customer__last_name")


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ("customer", "service", "ab_group", "status", "code", "sent", "returned_visit")
    list_filter = ("status", "ab_group", "channel")
    search_fields = ("customer__phone", "code")
    readonly_fields = ("visit_item", "customer", "motorcycle", "created_at", "sent_at", "returned_visit")

    @admin.display(description="خدمت")
    def service(self, obj):
        return obj.visit_item.service_type

    @admin.display(description="ارسال")
    def sent(self, obj):
        return jdate(obj.sent_at)


@admin.register(Technician)
class TechnicianAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "commission_percent", "is_active")
    list_editable = ("commission_percent", "is_active")


class StockMoveInline(admin.TabularInline):
    model = StockMove
    extra = 0
    fields = ("kind", "qty", "unit_cost", "note", "line")
    readonly_fields = ("line",)


@admin.register(Part)
class PartAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "brand", "code", "fits", "buy_price", "sell_price", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("name", "code", "fits", "brand")
    inlines = [StockMoveInline]


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "is_active")
    list_editable = ("order", "is_active")


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("category", "amount", "jalali_date", "account", "technician", "note")
    list_filter = ("category", "account", "technician")
    date_hierarchy = "date"

    @admin.display(description="تاریخ", ordering="date")
    def jalali_date(self, obj):
        return jdate(obj.date)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "is_active")
    search_fields = ("name", "phone")


class PurchaseLineInline(admin.TabularInline):
    model = PurchaseLine
    extra = 0


@admin.register(PurchaseInvoice)
class PurchaseInvoiceAdmin(admin.ModelAdmin):
    list_display = ("__str__", "supplier", "date", "number")
    list_filter = ("supplier",)
    inlines = [PurchaseLineInline]


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
    list_display = ("supplier", "amount", "date", "account", "invoice")


@admin.register(CashMove)
class CashMoveAdmin(admin.ModelAdmin):
    list_display = ("kind", "amount", "date", "account", "note")


class SaleLineInline(admin.TabularInline):
    model = SaleLine
    extra = 0


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("__str__", "date", "customer", "method", "discount")
    inlines = [SaleLineInline]


@admin.register(Recommendation)
class RecommendationAdmin(admin.ModelAdmin):
    list_display = ("description", "motorcycle", "estimate", "follow_up", "status")
    list_filter = ("status",)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "date", "time", "status")
    list_filter = ("status",)
    date_hierarchy = "date"


@admin.register(JobPhoto)
class JobPhotoAdmin(admin.ModelAdmin):
    list_display = ("visit", "stage", "created_at")


class BikeModelInline(admin.TabularInline):
    model = BikeModel
    extra = 1
    fields = ("name", "order", "is_active")


@admin.register(BikeBrand)
class BikeBrandAdmin(admin.ModelAdmin):
    list_display = ("name", "name_fa", "order", "is_active")
    list_editable = ("name_fa", "order", "is_active")
    search_fields = ("name", "name_fa", "models__name")
    inlines = [BikeModelInline]


class ReadOnlyAdmin(admin.ModelAdmin):
    """گزارش‌ها فقط خواندنی‌اند؛ حتی از پنل فنی هم ویرایش یا حذف نمی‌شوند."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ActivityLog)
class ActivityLogAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "username", "area", "text", "amount", "important")
    list_filter = ("area", "important")
    search_fields = ("text", "username")


@admin.register(CashClosing)
class CashClosingAdmin(ReadOnlyAdmin):
    list_display = ("date", "expected", "counted", "username", "note")
