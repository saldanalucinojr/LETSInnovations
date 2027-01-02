from django.urls import path

from . import views

# Under accounting/ because the log ins of the Accounting System open no other address.
urlpatterns = [
    path("accounting/employees/", views.EmployeeListView.as_view()),
    path("accounting/employees/import/", views.EmployeeImportView.as_view()),
    path("accounting/employees/<int:pk>/", views.EmployeeDetailView.as_view()),
    path("accounting/employees/<int:pk>/login/", views.EmployeeLoginView.as_view()),
    path("accounting/employees/<int:pk>/restore/", views.EmployeeRestoreView.as_view()),
    path("accounting/register-employee/<slug:slug>/", views.RegisterEmployeeView.as_view()),
    path("accounting/employee-registrations/", views.EmployeeRegistrationListView.as_view()),
    path("accounting/employee-registrations/link/", views.EmployeeLinkView.as_view()),
    path("accounting/employee-registrations/<int:pk>/approve/", views.EmployeeRegistrationApproveView.as_view()),
    path("accounting/employee-registrations/<int:pk>/remove/", views.EmployeeRegistrationRemoveView.as_view()),
    path("accounting/payrolls/", views.PayrollListView.as_view()),
    path("accounting/payrolls/<int:pk>/", views.PayrollDetailView.as_view()),
    path("accounting/payrolls/<int:pk>/hours/", views.PayrollHoursView.as_view()),
    path("accounting/payrolls/<int:pk>/send/", views.PayrollSendView.as_view()),
    path("accounting/payrolls/<int:pk>/return/", views.PayrollReturnView.as_view()),
    path("accounting/payrolls/<int:pk>/finalize/", views.PayrollFinalizeView.as_view()),
    path("accounting/payrolls/<int:pk>/void/", views.PayrollVoidView.as_view()),
    path("accounting/payslips/<int:pk>/", views.PayslipView.as_view()),
    path("accounting/payroll-days/", views.WorkDaysView.as_view()),
    path("accounting/my-payslips/", views.OwnPayslipsView.as_view()),
]
