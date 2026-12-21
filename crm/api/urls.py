from django.urls import path

from . import views

urlpatterns = [
    path("auth/login/", views.login, name="api_login"),
    path("auth/code/", views.login_code, name="api_login_code"),
    path("auth/logout/", views.logout, name="api_logout"),
    path("auth/web/", views.web_session, name="api_web_session"),
    path("auth/web/<str:code>/", views.web_enter, name="api_web_enter"),
    path("me/", views.me, name="api_me"),
    path("app/", views.app_info, name="api_app"),
    path("dashboard/", views.dashboard, name="api_dashboard"),
    path("catalog/", views.catalog, name="api_catalog"),
    path("jobs/", views.jobs, name="api_jobs"),
    path("quick/", views.quick, name="api_quick"),
    path("jobs/<int:pk>/", views.job, name="api_job"),
    path("jobs/<int:pk>/status/", views.job_status, name="api_job_status"),
    path("jobs/<int:pk>/lines/", views.job_lines, name="api_job_lines"),
    path("jobs/<int:pk>/lines/<int:line_id>/", views.job_line, name="api_job_line"),
    path("jobs/<int:pk>/payments/", views.job_payments, name="api_job_payments"),
    path("jobs/<int:pk>/payments/<int:payment_id>/", views.job_payment, name="api_job_payment"),
    path("jobs/<int:pk>/photos/", views.job_photos, name="api_job_photos"),
    path("jobs/<int:pk>/sms/", views.job_sms, name="api_job_sms"),
    path("photos/<int:photo_id>/", views.photo_file, name="api_photo"),
    path("customers/", views.customers, name="api_customers"),
    path("customers/<int:pk>/", views.customer, name="api_customer"),
    path("lookup/", views.lookup, name="api_lookup"),
    path("parts/", views.parts, name="api_parts"),
    path("search/", views.search, name="api_search"),
    path("due/", views.due, name="api_due"),
    path("due/<int:pk>/sent/", views.due_sent, name="api_due_sent"),
    path("due/send-all/", views.due_send_all, name="api_due_send_all"),
]
