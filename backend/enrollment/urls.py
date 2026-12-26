from django.urls import path

from . import views

urlpatterns = [
    path("enroll/<slug:slug>/", views.EnrollView.as_view(), name="enroll"),
    path("applications/", views.ApplicationListView.as_view(), name="applications"),
    path("applications/pending/", views.ApplicationPendingView.as_view(), name="applications-pending"),
    path("applications/link/", views.RegistrationLinkView.as_view(), name="registration-link"),
    path("applications/<int:pk>/", views.ApplicationDetailView.as_view(), name="application-detail"),
    path("applications/<int:pk>/approve/", views.ApplicationApproveView.as_view(), name="application-approve"),
    path("applications/<int:pk>/reject/", views.ApplicationRejectView.as_view(), name="application-reject"),
    path("students/<int:pk>/details/", views.StudentDetailsView.as_view(), name="student-details"),
]
