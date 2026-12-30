from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import services as account_services
from accounts.permissions import IsAccountingOffice, IsAccountingUser, IsAccountingAdmin
from accounts.roles import ACCOUNTING_CASHIER
from accounts.selectors import recent_events_of_school
from accounts.serializers import AuditEventSerializer, SchoolUserSerializer
from schools import services as school_services
from schools.serializers import SchoolDetailsSerializer
from schools.views import LogoView

from . import selectors, services
from .serializers import (
    BusinessSerializer,
    CustomerSerializer,
    DeskSerializer,
    ExpensePaymentSerializer,
    ExpenseSerializer,
    ImportResultSerializer,
    InvoiceSerializer,
    OwedInvoiceSerializer,
    PayerAccountSerializer,
    PeriodSerializer,
    ReceiptSerializer,
    ReceiptVoidSerializer,
    ReportPeriodSerializer,
    ReportSerializer,
    StaffWriteSerializer,
    StudentListSerializer,
    StudentRowSerializer,
    SummarySerializer,
    SupplierSerializer,
)

LIST_COLUMNS = {"lrn": "LRN", "last_name": "Last name", "first_name": "First name", "middle_name": "Middle name", "grade": "Grade level",
                "section": "Section", "guardian_name": "Guardian", "phone": "Guardian's phone"}
LIST_LIMIT = 500  # shortcut: only the newest 500 are listed, add paging when a client outgrows it


def _valid(serializer_class, data, **kwargs):
    serializer = serializer_class(data=data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _apply(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except services.RuleBroken as e:
        raise serializers.ValidationError({"detail": str(e)})


class OfficeView(APIView):
    """The accounting admin and the finance officer. Every query below is then filtered by their school."""

    cashier_may = ()  # the methods a cashier may use too

    def get_permissions(self):
        return [IsAccountingUser() if self.request.method in self.cashier_may else IsAccountingOffice()]

    def invoice(self, pk):
        return selectors.get_or_404(selectors.invoices_of(self.request.user.school_id), pk)

    def expense(self, pk):
        return selectors.get_or_404(selectors.expenses_of(self.request.user.school_id), pk)


class SummaryView(OfficeView):
    @extend_schema(responses=SummarySerializer)
    def get(self, request):
        return Response(SummarySerializer(selectors.summary(request.user.school_id)).data)


class AdminWritesView(APIView):
    """Everyone in the Accounting System reads it; only the accounting admin changes it."""

    def get_permissions(self):
        return [IsAccountingUser() if self.request.method in SAFE_METHODS else IsAccountingAdmin()]


class BusinessView(AdminWritesView):
    """The school itself, as printed on its papers."""

    @extend_schema(responses=BusinessSerializer)
    def get(self, request):
        return Response(BusinessSerializer(request.user.school).data)

    @extend_schema(request=SchoolDetailsSerializer, responses=BusinessSerializer)
    def patch(self, request):
        data = _valid(SchoolDetailsSerializer, request.data, partial=True)
        return Response(BusinessSerializer(school_services.update_school_details(actor=request.user, school=request.user.school, data=data)).data)


class BusinessLogoView(AdminWritesView, LogoView):
    """The same logo as in the school system. It has its own address because these log ins open /accounting/ only."""


class DeskView(APIView):
    """Only what the person who asks collected themselves."""

    permission_classes = [IsAccountingUser]

    @extend_schema(responses=DeskSerializer)
    def get(self, request):
        return Response(DeskSerializer(selectors.desk_of(request.user)).data)


class ReportView(APIView):
    """A cashier gets only what they collected themselves, whoever they ask for."""

    permission_classes = [IsAccountingUser]

    @extend_schema(parameters=[ReportPeriodSerializer], responses=ReportSerializer)
    def get(self, request):
        asked = _valid(ReportPeriodSerializer, request.query_params)
        if request.user.role == ACCOUNTING_CASHIER:
            asked["received_by"] = request.user.pk
        elif "received_by" in asked:
            selectors.collector_or_404(request.user.school_id, asked["received_by"])
        report = selectors.report_of(request.user.school_id, **asked)
        if request.user.role == ACCOUNTING_CASHIER:
            report["people"] = []
        return Response(ReportSerializer(report).data)


class CustomerListView(OfficeView):
    cashier_may = ("GET", "POST")

    @extend_schema(responses=CustomerSerializer(many=True))
    def get(self, request):
        """A cashier gets only the name, the ID number or LRN, the grade and section, and the total paid."""
        customers = selectors.customers_of(request.user.school_id)
        if request.user.role == ACCOUNTING_CASHIER:
            return Response(PayerAccountSerializer(selectors.with_total_paid(customers), many=True).data)
        return Response(CustomerSerializer(customers, many=True).data)

    @extend_schema(request=CustomerSerializer, responses={201: CustomerSerializer})
    def post(self, request):
        customer = _apply(services.create_customer, request.user.school, **_valid(CustomerSerializer, request.data))
        return Response(CustomerSerializer(customer).data, status=201)


class StudentImportView(OfficeView):
    @extend_schema(request=inline_serializer("StudentImport", {"students": StudentRowSerializer(many=True)}), responses=ImportResultSerializer)
    def post(self, request):
        """All or nothing. When a line is wrong the answer is 400 with problems: [{row, text}], row counted from 0."""
        rows = StudentRowSerializer(data=_valid(StudentListSerializer, request.data)["students"], many=True)
        if not rows.is_valid():
            return self.refused((n, " ".join(f"{LIST_COLUMNS[field]}: {m}" for field, messages in errors.items() for m in messages)) for n, errors in rows.errors.items())
        try:
            return Response(services.import_students(request.user, rows.validated_data))
        except services.ListRefused as e:
            return self.refused(e.problems)

    @staticmethod
    def refused(problems):
        return Response({"detail": "Nothing was saved. Correct the list and upload it again.", "problems": [{"row": n, "text": text} for n, text in problems]}, status=400)


class CustomerDetailView(OfficeView):
    @extend_schema(request=CustomerSerializer, responses=CustomerSerializer)
    def patch(self, request, pk):
        customer = selectors.get_or_404(selectors.customers_of(request.user.school_id), pk)
        _apply(services.update_customer, customer, **_valid(CustomerSerializer, request.data, partial=True))
        return Response(CustomerSerializer(customer).data)


class SupplierListView(OfficeView):
    @extend_schema(responses=SupplierSerializer(many=True))
    def get(self, request):
        return Response(SupplierSerializer(selectors.suppliers_of(request.user.school_id), many=True).data)

    @extend_schema(request=SupplierSerializer, responses={201: SupplierSerializer})
    def post(self, request):
        supplier = services.create_supplier(request.user.school, **_valid(SupplierSerializer, request.data))
        return Response(SupplierSerializer(supplier).data, status=201)


class SupplierDetailView(OfficeView):
    @extend_schema(request=SupplierSerializer, responses=SupplierSerializer)
    def patch(self, request, pk):
        supplier = selectors.get_or_404(selectors.suppliers_of(request.user.school_id), pk)
        services.update_contact(supplier, **_valid(SupplierSerializer, request.data, partial=True))
        return Response(SupplierSerializer(supplier).data)


class InvoiceListView(OfficeView):
    cashier_may = ("GET",)

    @extend_schema(responses=InvoiceSerializer(many=True))
    def get(self, request):
        """A cashier gets only the invoices that can still take a payment."""
        invoices = selectors.invoices_of(request.user.school_id)
        if request.user.role == ACCOUNTING_CASHIER:
            return Response(OwedInvoiceSerializer(selectors.owed(invoices)[:LIST_LIMIT], many=True).data)
        return Response(InvoiceSerializer(invoices[:LIST_LIMIT], many=True).data)

    @extend_schema(request=InvoiceSerializer, responses={201: InvoiceSerializer})
    def post(self, request):
        data = _valid(InvoiceSerializer, request.data)
        data["customer"] = selectors.get_or_404(selectors.customers_of(request.user.school_id), data.pop("customer_id"))
        invoice = _apply(services.create_invoice, request.user, **data)
        return Response(InvoiceSerializer(self.invoice(invoice.pk)).data, status=201)


class InvoiceVoidView(OfficeView):
    @extend_schema(request=None, responses=InvoiceSerializer)
    def post(self, request, pk):
        _apply(services.void_invoice, request.user, self.invoice(pk))
        return Response(InvoiceSerializer(self.invoice(pk)).data)


class ReceiptListView(OfficeView):
    cashier_may = ("GET", "POST")

    @extend_schema(parameters=[PeriodSerializer], responses=ReceiptSerializer(many=True))
    def get(self, request):
        """A cashier gets only the receipts they made themselves."""
        period = _valid(PeriodSerializer, request.query_params)
        if request.user.role == ACCOUNTING_CASHIER:
            period["received_by"] = request.user
        return Response(ReceiptSerializer(selectors.receipts_of(request.user.school_id, **period)[:LIST_LIMIT], many=True).data)

    @extend_schema(request=ReceiptSerializer, responses={201: ReceiptSerializer})
    def post(self, request):
        data = _valid(ReceiptSerializer, request.data)
        if invoice_id := data.pop("invoice_id", None):
            data["invoice"] = self.invoice(invoice_id)
        if customer_id := data.pop("customer_id", None):
            data["customer"] = selectors.get_or_404(selectors.customers_of(request.user.school_id), customer_id)
        return Response(ReceiptSerializer(_apply(services.record_receipt, request.user, **data)).data, status=201)


class ReceiptVoidView(OfficeView):
    @extend_schema(request=ReceiptVoidSerializer, responses=ReceiptSerializer)
    def post(self, request, pk):
        receipts = selectors.receipts_of(request.user.school_id)
        _apply(services.void_receipt, request.user, selectors.get_or_404(receipts, pk), **_valid(ReceiptVoidSerializer, request.data))
        return Response(ReceiptSerializer(selectors.get_or_404(receipts, pk)).data)


class ExpenseListView(OfficeView):
    @extend_schema(responses=ExpenseSerializer(many=True))
    def get(self, request):
        return Response(ExpenseSerializer(selectors.expenses_of(request.user.school_id)[:LIST_LIMIT], many=True).data)

    @extend_schema(request=ExpenseSerializer, responses={201: ExpenseSerializer})
    def post(self, request):
        data = _valid(ExpenseSerializer, request.data)
        if supplier_id := data.pop("supplier_id", None):
            data["supplier"] = selectors.get_or_404(selectors.suppliers_of(request.user.school_id), supplier_id)
        expense = _apply(services.create_expense, request.user, **data)
        return Response(ExpenseSerializer(self.expense(expense.pk)).data, status=201)


class ExpensePayView(OfficeView):
    @extend_schema(request=ExpensePaymentSerializer, responses={201: ExpenseSerializer})
    def post(self, request, pk):
        _apply(services.pay_expense, request.user, self.expense(pk), **_valid(ExpensePaymentSerializer, request.data))
        return Response(ExpenseSerializer(self.expense(pk)).data, status=201)


class ExpenseVoidView(OfficeView):
    @extend_schema(request=None, responses=ExpenseSerializer)
    def post(self, request, pk):
        _apply(services.void_expense, request.user, self.expense(pk))
        return Response(ExpenseSerializer(self.expense(pk)).data)


class ExpensePaymentVoidView(OfficeView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        payment = selectors.get_or_404(selectors.expense_payments_of(request.user.school_id), pk)
        _apply(services.void_expense_payment, request.user, payment)
        return Response(status=204)


# ---------- the accounting admin only ----------
class StaffListView(APIView):
    permission_classes = [IsAccountingAdmin]

    @extend_schema(responses=SchoolUserSerializer(many=True))
    def get(self, request):
        return Response(SchoolUserSerializer(selectors.staff_of(request.user.school_id), many=True).data)

    @extend_schema(request=StaffWriteSerializer, responses={201: SchoolUserSerializer})
    def post(self, request):
        """The answer carries the temporary password. It is shown this once only."""
        data = _valid(StaffWriteSerializer, request.data)
        data.pop("status", None)  # a new user is always Invited
        user, temporary = account_services.create_user_in_own_school(actor=request.user, **data)
        return Response({**SchoolUserSerializer(user).data, "temporary_password": temporary}, status=201)


class StaffDetailView(APIView):
    """No delete: receipts keep the name of who made them. Someone who left is suspended."""

    permission_classes = [IsAccountingAdmin]

    @extend_schema(request=StaffWriteSerializer, responses=SchoolUserSerializer)
    def patch(self, request, pk):
        staff = selectors.staff_of(request.user.school_id)
        user = selectors.get_or_404(staff, pk)
        data = _valid(StaffWriteSerializer, request.data, partial=True, context={"user_id": user.pk})
        account_services.update_user_in_own_school(actor=request.user, user=user, data=data)
        return Response(SchoolUserSerializer(selectors.get_or_404(staff, pk)).data)


class StaffPasswordView(APIView):
    permission_classes = [IsAccountingAdmin]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, pk):
        user = selectors.get_or_404(selectors.staff_of(request.user.school_id), pk)
        return Response({"temporary_password": account_services.reset_user_password(actor=request.user, user=user)})


class ActivityView(APIView):
    permission_classes = [IsAccountingAdmin]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(recent_events_of_school(request.user.school_id), many=True).data)
