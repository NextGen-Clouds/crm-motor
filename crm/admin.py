from django.contrib import admin

from .models import Customer, Motorcycle, Reminder, ShopSettings, ServiceType, Visit, VisitItem
from .templatetags.crm_tags import jdate


@admin.register(ShopSettings)
class ShopSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not ShopSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ServiceType)
class ServiceTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "interval_km", "interval_days", "order", "is_active")
    list_editable = ("interval_km", "interval_days", "order", "is_active")


class MotorcycleInline(admin.TabularInline):
    model = Motorcycle
    extra = 0
    fields = ("model", "plate", "current_km", "daily_km")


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


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("motorcycle", "jalali_date", "km", "total_price")
    search_fields = ("motorcycle__customer__phone", "motorcycle__customer__last_name", "motorcycle__plate")
    date_hierarchy = "date"
    inlines = [VisitItemInline]
    autocomplete_fields = ("motorcycle",)

    @admin.display(description="تاریخ", ordering="date")
    def jalali_date(self, obj):
        return jdate(obj.date)


@admin.register(Motorcycle)
class MotorcycleAdmin(admin.ModelAdmin):
    list_display = ("__str__", "customer", "current_km", "daily_km")
    search_fields = ("model", "plate", "customer__phone", "customer__last_name")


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
