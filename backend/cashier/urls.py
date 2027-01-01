from django.urls import path

from . import views

urlpatterns = [
    path("school/reports/collections/", views.SchoolReportView.as_view(), name="school-collections-report"),
    path("school/reports/students/", views.StudentExportView.as_view(), name="school-student-export"),
    path("school/summary/", views.SchoolSummaryView.as_view(), name="school-summary"),
    path("school/students/", views.SchoolStudentsView.as_view(), name="school-students"),
    path("school/students/<int:pk>/", views.SchoolStudentDetailView.as_view(), name="school-student-detail"),
    path("student-lrns/", views.LrnHoldersView.as_view(), name="lrn-holders"),
    path("student-lrns/<int:pk>/release/", views.LrnReleaseView.as_view(), name="lrn-release"),
    path("school/payments/", views.SchoolPaymentsView.as_view(), name="school-payments"),
    path("portal/student/", views.PortalStudentView.as_view(), name="portal-student"),
    path("portal/teacher/students/", views.PortalTeacherStudentsView.as_view(), name="portal-teacher-students"),
    path("portal/registrar/students/", views.RegistrarStudentsView.as_view(), name="portal-registrar-students"),
    path("portal/registrar/students/<int:pk>/", views.RegistrarStudentDetailView.as_view(), name="portal-registrar-student"),
    path("portal/registrar/students/<int:pk>/grade/", views.RegistrarStudentGradeView.as_view(), name="portal-registrar-student-grade"),
    path("portal/children/", views.PortalChildrenView.as_view(), name="portal-children"),
    path("cashier/summary/", views.SummaryView.as_view(), name="cashier-summary"),
    path("cashier/students/", views.StudentListView.as_view(), name="cashier-students"),
    path("cashier/students/<int:pk>/", views.StudentDetailView.as_view(), name="cashier-student-detail"),
    path("cashier/report/", views.ReportView.as_view(), name="cashier-report"),
    path("cashier/payments/", views.PaymentListCreateView.as_view(), name="cashier-payments"),
    path("cashier/payments/<int:pk>/void/", views.PaymentVoidView.as_view(), name="cashier-payment-void"),
]
