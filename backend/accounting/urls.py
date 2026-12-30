from django.urls import path

from . import views

urlpatterns = [
    path("accounting/summary/", views.SummaryView.as_view()),
    path("accounting/business/", views.BusinessView.as_view()),
    path("accounting/logo/", views.BusinessLogoView.as_view()),
    path("accounting/report/", views.ReportView.as_view()),
    path("accounting/activity/", views.ActivityView.as_view()),
    path("accounting/staff/", views.StaffListView.as_view()),
    path("accounting/staff/<int:pk>/", views.StaffDetailView.as_view()),
    path("accounting/staff/<int:pk>/password/", views.StaffPasswordView.as_view()),
    path("accounting/customers/", views.CustomerListView.as_view()),
    path("accounting/customers/import/", views.StudentImportView.as_view()),
    path("accounting/register/<slug:slug>/", views.RegisterView.as_view()),
    path("accounting/registrations/", views.RegistrationListView.as_view()),
    path("accounting/registrations/link/", views.RegistrationLinkView.as_view()),
    path("accounting/registrations/<int:pk>/approve/", views.RegistrationApproveView.as_view()),
    path("accounting/registrations/<int:pk>/remove/", views.RegistrationRemoveView.as_view()),
    path("accounting/customers/<int:pk>/", views.CustomerDetailView.as_view()),
    path("accounting/customers/<int:pk>/login/", views.CustomerLoginView.as_view()),
    path("accounting/my-account/", views.OwnAccountView.as_view()),
    path("accounting/suppliers/", views.SupplierListView.as_view()),
    path("accounting/suppliers/<int:pk>/", views.SupplierDetailView.as_view()),
    path("accounting/invoices/", views.InvoiceListView.as_view()),
    path("accounting/invoices/<int:pk>/void/", views.InvoiceVoidView.as_view()),
    path("accounting/receipts/", views.ReceiptListView.as_view()),
    path("accounting/receipts/<int:pk>/void/", views.ReceiptVoidView.as_view()),
    path("accounting/expenses/", views.ExpenseListView.as_view()),
    path("accounting/expenses/<int:pk>/payments/", views.ExpensePayView.as_view()),
    path("accounting/expenses/<int:pk>/void/", views.ExpenseVoidView.as_view()),
    path("accounting/expense-payments/<int:pk>/void/", views.ExpensePaymentVoidView.as_view()),
]
