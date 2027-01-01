from django.urls import path

from . import views

urlpatterns = [
    path("schools/", views.SchoolListCreateView.as_view(), name="schools"),
    path("plans/", views.PlanPricesView.as_view(), name="plan-prices"),
    path("plans/<int:pk>/", views.PlanPriceView.as_view(), name="plan-price"),
    path("logo/", views.LogoView.as_view(), name="school-logo"),
    path("schools/seen/", views.SchoolsSeenView.as_view(), name="schools-seen"),
    path("schools/restore/", views.SchoolRestoreView.as_view(), name="school-restore"),
    path("schools/<int:pk>/logo/", views.SchoolLogoView.as_view(), name="school-logo-of"),
    path("schools/<int:pk>/trash/", views.SchoolTrashView.as_view(), name="school-trash"),
    path("schools/<int:pk>/backup/", views.SchoolBackupView.as_view(), name="school-backup"),
    path("schools/<int:pk>/erase/", views.SchoolEraseView.as_view(), name="school-erase"),
    path("schools/<int:pk>/", views.SchoolDetailView.as_view(), name="school-detail"),
]
