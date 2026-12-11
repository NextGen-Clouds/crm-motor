from django.urls import path

from . import views

app_name = "crm"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("visit/new/", views.visit_new, name="visit_new"),
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("api/customer/", views.customer_lookup, name="customer_lookup"),
    path("due/", views.due_list, name="due_list"),
    path("reminders/<int:pk>/sent/", views.reminder_mark_sent, name="reminder_mark_sent"),
    path("reminders/send-all/", views.reminders_send_all, name="reminders_send_all"),
    path("report/", views.report, name="report"),
]
