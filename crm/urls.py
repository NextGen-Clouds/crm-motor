from django.urls import path

from . import views, views_extra, views_money, views_settings

app_name = "crm"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("search/", views_extra.search, name="search"),
    path("visit/new/", views.visit_new, name="visit_new"),
    # کارت کار
    path("jobs/", views.jobs_board, name="jobs_board"),
    path("jobs/new/", views.job_new, name="job_new"),
    path("jobs/<int:pk>/", views.job_detail, name="job_detail"),
    path("jobs/<int:pk>/receipt/", views_extra.job_receipt, name="job_receipt"),
    path("jobs/<int:pk>/status/", views.job_status, name="job_status"),
    path("jobs/<int:pk>/update/", views.job_update, name="job_update"),
    path("jobs/<int:pk>/lines/add/", views.job_line_add, name="job_line_add"),
    path("jobs/<int:pk>/lines/<int:line_id>/delete/", views.job_line_delete, name="job_line_delete"),
    path("jobs/<int:pk>/payments/add/", views.job_payment_add, name="job_payment_add"),
    path("jobs/<int:pk>/payments/<int:payment_id>/delete/", views.job_payment_delete, name="job_payment_delete"),
    path("jobs/<int:pk>/photos/add/", views_extra.job_photo_add, name="job_photo_add"),
    path("jobs/<int:pk>/photos/<int:photo_id>/delete/", views_extra.job_photo_delete, name="job_photo_delete"),
    path("jobs/<int:pk>/recos/add/", views_extra.reco_add, name="reco_add"),
    path("recos/<int:pk>/", views_extra.reco_update, name="reco_update"),
    # صفحه عمومی مشتری
    path("j/<str:token>/", views.public_job, name="public_job"),
    path("j/<str:token>/approve/", views.public_job_approve, name="public_job_approve"),
    # مشتری و نوبت
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("api/customer/", views.customer_lookup, name="customer_lookup"),
    path("appointments/", views_extra.appointments, name="appointments"),
    path("appointments/<int:pk>/status/", views_extra.appointment_status, name="appointment_status"),
    # انبار
    path("parts/", views.parts_list, name="parts_list"),
    path("parts/new/", views.part_edit, name="part_new"),
    path("parts/<int:pk>/", views.part_detail, name="part_detail"),
    path("parts/<int:pk>/edit/", views.part_edit, name="part_edit"),
    path("parts/<int:pk>/delete/", views_money.part_delete, name="part_delete"),
    path("parts/shopping/", views_money.shopping, name="shopping"),
    path("sales/", views_money.sales, name="sales"),
    path("sales/new/", views_money.sale_new, name="sale_new"),
    path("sales/<int:pk>/", views_money.sale_detail, name="sale_detail"),
    path("sales/<int:pk>/delete/", views_money.sale_delete, name="sale_delete"),
    path("suppliers/", views_money.suppliers, name="suppliers"),
    path("suppliers/<int:pk>/", views_money.supplier_detail, name="supplier_detail"),
    path("supplier-payments/<int:pk>/delete/", views_money.supplier_payment_delete, name="supplier_payment_delete"),
    path("purchases/new/", views_money.purchase_new, name="purchase_new"),
    path("purchases/<int:pk>/", views_money.purchase_detail, name="purchase_detail"),
    path("purchases/<int:pk>/delete/", views_money.purchase_delete, name="purchase_delete"),
    # حساب‌ها
    path("money/", views_money.money, name="money"),
    path("money/moves/<int:pk>/delete/", views_money.cashmove_delete, name="cashmove_delete"),
    path("expenses/", views_money.expenses, name="expenses"),
    path("expenses/<int:pk>/delete/", views_money.expense_delete, name="expense_delete"),
    path("technicians/", views_money.technicians, name="technicians"),
    path("debtors/", views.debtors, name="debtors"),
    # یادآوری و گزارش
    path("due/", views.due_list, name="due_list"),
    path("reminders/<int:pk>/sent/", views.reminder_mark_sent, name="reminder_mark_sent"),
    path("reminders/send-all/", views.reminders_send_all, name="reminders_send_all"),
    path("report/", views.report, name="report"),
    path("more/", views.more, name="more"),
    # تنظیمات
    path("settings/", views_settings.settings_home, name="settings"),
    path("settings/shop/", views_settings.settings_shop, name="settings_shop"),
    path("settings/sms/", views_settings.settings_sms, name="settings_sms"),
    path("settings/services/", views_settings.settings_services, name="settings_services"),
    path("settings/technicians/", views_settings.settings_technicians, name="settings_technicians"),
    path("settings/expense-categories/", views_settings.settings_expense_categories, name="settings_expense_categories"),
    path("settings/bikes/", views_settings.settings_bikes, name="settings_bikes"),
    path("settings/bikes/<int:pk>/", views_settings.settings_bike_brand, name="settings_bike_brand"),
    path("settings/users/", views_settings.settings_users, name="settings_users"),
    path("settings/users/<int:pk>/", views_settings.settings_user_action, name="settings_user_action"),
    path("settings/password/", views_settings.settings_password, name="settings_password"),
    path("settings/backup/", views_settings.settings_backup, name="settings_backup"),
    path("customers/<int:pk>/edit/", views_settings.customer_edit, name="customer_edit"),
]
