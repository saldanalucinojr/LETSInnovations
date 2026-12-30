from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import services as account_services
from accounts.permissions import IsAccountingOffice, IsAccountingUser, IsBusinessOwner
from accounts.roles import ACCOUNTING_CASHIER
from accounts.selectors import recent_events_of_school
from accounts.serializers import AuditEventSerializer, SchoolUserSerializer

from . import selectors, services
from .serializers import (
    BusinessSerializer,
    CustomerSerializer,
    ExpensePaymentSerializer,
    ExpenseSerializer,
    InvoiceSerializer,
    PeriodSerializer,
    ReceiptSerializer,
    ReceiptVoidSerializer,
    StaffWriteSerializer,
    SummarySerializer,
    SupplierSerializer,
)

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
    """The business owner and the finance officer. Every query below is then filtered by their business."""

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


class BusinessView(APIView):
    permission_classes = [IsAccountingUser]

    @extend_schema(responses=BusinessSerializer)
    def get(self, request):
        return Response(BusinessSerializer(request.user.school).data)


class CustomerListView(OfficeView):
    @extend_schema(responses=CustomerSerializer(many=True))
    def get(self, request):
        return Response(CustomerSerializer(selectors.customers_of(request.user.school_id), many=True).data)

    @extend_schema(request=CustomerSerializer, responses={201: CustomerSerializer})
    def post(self, request):
        customer = services.create_customer(request.user.school, **_valid(CustomerSerializer, request.data))
        return Response(CustomerSerializer(customer).data, status=201)


class CustomerDetailView(OfficeView):
    @extend_schema(request=CustomerSerializer, responses=CustomerSerializer)
    def patch(self, request, pk):
        customer = selectors.get_or_404(selectors.customers_of(request.user.school_id), pk)
        services.update_contact(customer, **_valid(CustomerSerializer, request.data, partial=True))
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
            invoices = selectors.owed(invoices)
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


# ---------- the business owner only ----------
class StaffListView(APIView):
    permission_classes = [IsBusinessOwner]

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

    permission_classes = [IsBusinessOwner]

    @extend_schema(request=StaffWriteSerializer, responses=SchoolUserSerializer)
    def patch(self, request, pk):
        staff = selectors.staff_of(request.user.school_id)
        user = selectors.get_or_404(staff, pk)
        data = _valid(StaffWriteSerializer, request.data, partial=True, context={"user_id": user.pk})
        account_services.update_user_in_own_school(actor=request.user, user=user, data=data)
        return Response(SchoolUserSerializer(selectors.get_or_404(staff, pk)).data)


class StaffPasswordView(APIView):
    permission_classes = [IsBusinessOwner]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, pk):
        user = selectors.get_or_404(selectors.staff_of(request.user.school_id), pk)
        return Response({"temporary_password": account_services.reset_user_password(actor=request.user, user=user)})


class ActivityView(APIView):
    permission_classes = [IsBusinessOwner]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(recent_events_of_school(request.user.school_id), many=True).data)
