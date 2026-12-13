from django.urls import path

from . import views

app_name = "crm"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("visit/new/", views.visit_new, name="visit_new"),
    path("jobs/", views.jobs_board, name="jobs_board"),
    path("jobs/new/", views.job_new, name="job_new"),
    path("jobs/<int:pk>/", views.job_detail, name="job_detail"),
    path("jobs/<int:pk>/status/", views.job_status, name="job_status"),
    path("jobs/<int:pk>/update/", views.job_update, name="job_update"),
    path("jobs/<int:pk>/lines/add/", views.job_line_add, name="job_line_add"),
    path("jobs/<int:pk>/lines/<int:line_id>/delete/", views.job_line_delete, name="job_line_delete"),
    path("jobs/<int:pk>/payments/add/", views.job_payment_add, name="job_payment_add"),
    path("jobs/<int:pk>/payments/<int:payment_id>/delete/", views.job_payment_delete, name="job_payment_delete"),
    path("j/<str:token>/", views.public_job, name="public_job"),
    path("j/<str:token>/approve/", views.public_job_approve, name="public_job_approve"),
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("api/customer/", views.customer_lookup, name="customer_lookup"),
    path("parts/", views.parts_list, name="parts_list"),
    path("parts/new/", views.part_edit, name="part_new"),
    path("parts/<int:pk>/", views.part_detail, name="part_detail"),
    path("parts/<int:pk>/edit/", views.part_edit, name="part_edit"),
    path("debtors/", views.debtors, name="debtors"),
    path("due/", views.due_list, name="due_list"),
    path("reminders/<int:pk>/sent/", views.reminder_mark_sent, name="reminder_mark_sent"),
    path("reminders/send-all/", views.reminders_send_all, name="reminders_send_all"),
    path("report/", views.report, name="report"),
    path("more/", views.more, name="more"),
]
