from django.urls import path

from . import views

urlpatterns = [
    path("enroll/<slug:slug>/", views.EnrollView.as_view(), name="enroll"),
    path("portal/student/enrollment/", views.ReturningEnrollView.as_view(), name="portal-student-enrollment"),
    path("applications/", views.ApplicationListView.as_view(), name="applications"),
    path("applications/pending/", views.ApplicationPendingView.as_view(), name="applications-pending"),
    path("applications/link/", views.RegistrationLinkView.as_view(), name="registration-link"),
    path("applications/<int:pk>/", views.ApplicationDetailView.as_view(), name="application-detail"),
    path("applications/<int:pk>/approve/", views.ApplicationApproveView.as_view(), name="application-approve"),
    path("applications/<int:pk>/reject/", views.ApplicationRejectView.as_view(), name="application-reject"),
    path("school/students/import/", views.StudentImportView.as_view(), name="school-student-import"),
    path("students/<int:pk>/password/", views.StudentPasswordView.as_view(), name="student-password"),
    path("students/<int:pk>/details/", views.StudentDetailsView.as_view(), name="student-details"),
]
