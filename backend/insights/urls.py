from django.urls import path

from . import views

urlpatterns = [
    path("visits/", views.VisitView.as_view(), name="visit"),
    path("platform-reports/visits/", views.VisitsReportView.as_view(), name="platform-report-visits"),
    path("platform-reports/schools/", views.SchoolsReportView.as_view(), name="platform-report-schools"),
    path("platform-reports/users/", views.UsersReportView.as_view(), name="platform-report-users"),
    path("platform-reports/analytics/", views.AnalyticsReportView.as_view(), name="platform-report-analytics"),
    path("platform-reports/database/", views.DatabaseReportView.as_view(), name="platform-report-database"),
    path("platform-reports/database/health/", views.DatabaseHealthView.as_view(), name="platform-report-database-health"),
]
