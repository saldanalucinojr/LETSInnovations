from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.permissions import SAFE_METHODS, AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts import services as account_services
from accounts.permissions import IsAccountingAdmin, IsAccountingUser, IsEmployee, IsPayer
from accounts.selectors import recent_events_of_school
from accounts.serializers import AuditEventSerializer, ChosenLoginSerializer, MeSerializer, PasswordSerializer, SchoolUserSerializer
from accounts.views import set_auth_cookies
from enrollment.selectors import is_open
from enrollment.services import new_transaction_no
from schools import services as school_services
from schools.serializers import SchoolDetailsSerializer
from schools.views import LogoView

from . import demo, selectors, services
from .serializers import (
    BusinessSerializer,
    CustomerAccountSerializer,
    CustomerCreateSerializer,
    CustomerSerializer,
    DemoSerializer,
    ExpensePaymentSerializer,
    ExpenseSerializer,
    ImportResultSerializer,
    InvoiceFilterSerializer,
    InvoiceSerializer,
    OwnAccountSerializer,
    PeriodSerializer,
    ReceiptSerializer,
    ReceiptVoidSerializer,
    RegistrationApproveSerializer,
    RegistrationLinkSerializer,
    RegistrationSerializer,
    RegistrationSubmitSerializer,
    ReportPeriodSerializer,
    ReportSerializer,
    StaffWriteSerializer,
    StudentListSerializer,
    StudentRowSerializer,
    SummarySerializer,
    StockChangeSerializer,
    SupplierCreateSerializer,
    SupplierSerializer,
    SupplyEditSerializer,
    SupplySerializer,
)

LIST_COLUMNS = {"lrn": "LRN", "last_name": "Last name", "first_name": "First name", "middle_name": "Middle name", "grade": "Grade level",
                "section": "Section", "guardian_name": "Guardian", "phone": "Guardian's phone"}
LIST_LIMIT = 500  # shortcut: only the newest 500 are listed, add paging when a client outgrows it


def _valid(serializer_class, data, **kwargs):
    serializer = serializer_class(data=data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class OnFile(APIException):
    """Send the same again with "anyway" to save it."""

    status_code = 409


def _apply(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except services.LooksDuplicate as e:
        raise OnFile(str(e))
    except services.RuleBroken as e:
        raise serializers.ValidationError({"detail": str(e)})


class OfficeView(APIView):
    """The accounting admin and the finance officer. Every query below is then filtered by their school."""

    permission_classes = [IsAccountingUser]

    def invoice(self, pk):
        return selectors.get_or_404(selectors.invoices_of(self.request.user.school_id), pk)

    def expense(self, pk):
        return selectors.get_or_404(selectors.expenses_of(self.request.user.school_id), pk)


class SummaryView(OfficeView):
    trial = "read"

    @extend_schema(responses=SummarySerializer)
    def get(self, request):
        return Response(SummarySerializer(selectors.summary(request.user.school_id)).data)


class AdminWritesView(APIView):
    """Everyone in the Accounting System reads it; only the accounting admin changes it."""

    def get_permissions(self):
        return [IsAccountingUser() if self.request.method in SAFE_METHODS else IsAccountingAdmin()]


class BusinessView(AdminWritesView):
    """The school itself, as printed on its papers."""

    trial = "read"

    @extend_schema(responses=BusinessSerializer)
    def get(self, request):
        return Response(BusinessSerializer(request.user.school).data)

    @extend_schema(request=SchoolDetailsSerializer, responses=BusinessSerializer)
    def patch(self, request):
        data = _valid(SchoolDetailsSerializer, request.data, partial=True)
        return Response(BusinessSerializer(school_services.update_school_details(actor=request.user, school=request.user.school, data=data)).data)


class BusinessLogoView(AdminWritesView, LogoView):
    """The same logo as in the school system. It has its own address because these log ins open /accounting/ only.
    A student, another payer and an employee see it too."""

    trial = "read"

    def get_permissions(self):
        return [(IsAccountingUser | IsPayer | IsEmployee)()] if self.request.method in SAFE_METHODS else super().get_permissions()


class UpgradeRequestView(APIView):
    """A school on Trial asks for the Standard plan. Allowed after the Trial has ended too."""

    permission_classes = [IsAccountingUser]
    trial = "always"

    @extend_schema(request=None, responses=BusinessSerializer)
    def post(self, request):
        return Response(BusinessSerializer(school_services.request_upgrade(actor=request.user, school=request.user.school)).data)


class ReportView(OfficeView):
    @extend_schema(parameters=[ReportPeriodSerializer], responses=ReportSerializer)
    def get(self, request):
        asked = _valid(ReportPeriodSerializer, request.query_params)
        if "received_by" in asked:
            selectors.collector_or_404(request.user.school_id, asked["received_by"])
        return Response(ReportSerializer(selectors.report_of(request.user.school_id, **asked)).data)


class CustomerListView(OfficeView):
    @extend_schema(parameters=[OpenApiParameter("removed", bool, description="1 lists those the office removed instead.")], responses=CustomerAccountSerializer(many=True))
    def get(self, request):
        listed = selectors.removed_customers_of if request.query_params.get("removed") == "1" else selectors.customers_of
        customers = selectors.with_account(listed(request.user.school_id)).select_related("user")
        return Response(CustomerAccountSerializer(customers, many=True).data)

    @extend_schema(request=CustomerCreateSerializer, responses={201: CustomerSerializer})
    def post(self, request):
        data = _valid(CustomerCreateSerializer, request.data)
        customer = _apply(services.create_customer, request.user.school, warn=not data.pop("anyway", False), actor=request.user, **data)
        return Response(CustomerSerializer(customer).data, status=201)


class CustomerLoginView(OfficeView):
    @extend_schema(request=ChosenLoginSerializer, responses={204: None})
    def post(self, request, pk):
        """Gives a student or other payer their log in, or a new username and password when they already have one."""
        customer = selectors.get_or_404(selectors.customers_of(request.user.school_id), pk)
        typed = _valid(ChosenLoginSerializer, request.data, context={"user_id": customer.user_id})
        _apply(services.give_login, request.user, customer, **typed)
        return Response(status=204)


class OwnAccountView(APIView):
    """The one page of a student or other payer. It takes no id: the record is the one tied to their log in."""

    trial = "read"

    permission_classes = [IsPayer]

    @extend_schema(responses=OwnAccountSerializer)
    def get(self, request):
        return Response(OwnAccountSerializer(selectors.account_of_payer_or_404(request.user)).data)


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


class RegisterView(APIView):
    """A school's public form: a student, or their parent or guardian, types the details once. The school is the one in the link."""

    authentication_classes = []
    permission_classes = [AllowAny]
    # No limit per address: many people register from one school's Wi-Fi. MAX_PENDING stops a flood.

    @extend_schema(responses=inline_serializer("RegisterSchool", {"school": serializers.CharField(), "open": serializers.BooleanField()}))
    def get(self, request, slug):
        school = selectors.school_of_link_or_404(slug)
        return Response({"school": school.name, "open": is_open(school)})

    @extend_schema(request=RegistrationSubmitSerializer, responses={201: inline_serializer("RegisterSent", {"number": serializers.CharField()})})
    def post(self, request, slug):
        school = selectors.school_of_link_or_404(slug)
        if hasattr(request.data, "get") and request.data.get("website"):
            return Response({"number": new_transaction_no()}, status=201)  # a hidden box only a bot fills in; nothing is saved and it is not told
        registration = _apply(services.submit_registration, school, _valid(RegistrationSubmitSerializer, request.data))
        return Response({"number": registration.number}, status=201)


class RegistrationLinkView(AdminWritesView):
    """The school's own link. Only the accounting admin opens or closes the form."""

    @extend_schema(responses=RegistrationLinkSerializer)
    def get(self, request):
        return Response(RegistrationLinkSerializer(request.user.school).data)

    @extend_schema(request=RegistrationLinkSerializer, responses=RegistrationLinkSerializer)
    def patch(self, request):
        is_open_now = _valid(RegistrationLinkSerializer, request.data)["registration_open"]
        return Response(RegistrationLinkSerializer(school_services.set_registration_open(actor=request.user, school=request.user.school, is_open=is_open_now)).data)


class RegistrationListView(OfficeView):
    @extend_schema(responses=RegistrationSerializer(many=True))
    def get(self, request):
        return Response(RegistrationSerializer(selectors.registrations_of(request.user.school_id), many=True).data)


class RegistrationApproveView(OfficeView):
    @extend_schema(request=RegistrationApproveSerializer, responses={201: CustomerSerializer})
    def post(self, request, pk):
        registration = selectors.find_registration(request.user.school_id, pk)  # None when someone else just checked it: the service says so
        data = _valid(RegistrationApproveSerializer, request.data, context={"registration": registration})
        student = _apply(services.approve_registration, request.user, pk, **data)
        return Response(CustomerSerializer(student).data, status=201)


class RegistrationRemoveView(OfficeView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        _apply(services.remove_registration, request.user, pk)
        return Response(status=204)


class CustomerDetailView(OfficeView):
    @extend_schema(request=CustomerSerializer, responses=CustomerSerializer)
    def patch(self, request, pk):
        customer = selectors.get_or_404(selectors.customers_of(request.user.school_id), pk)
        _apply(services.update_customer, customer, **_valid(CustomerSerializer, request.data, partial=True))
        return Response(CustomerSerializer(customer).data)

    @extend_schema(responses={200: inline_serializer("CustomerRemoved", {"kept": serializers.BooleanField(help_text="They had bills or payments, so they can be brought back.")})})
    def delete(self, request, pk):
        customer = selectors.get_or_404(selectors.customers_of(request.user.school_id), pk)
        return Response({"kept": services.remove_customer(request.user, customer)})


class CustomerRestoreView(OfficeView):
    @extend_schema(request=None, responses=CustomerSerializer)
    def post(self, request, pk):
        customer = selectors.get_or_404(selectors.removed_customers_of(request.user.school_id), pk)
        return Response(CustomerSerializer(services.restore_customer(request.user, customer)).data)


class SupplierListView(OfficeView):
    @extend_schema(responses=SupplierSerializer(many=True))
    def get(self, request):
        return Response(SupplierSerializer(selectors.suppliers_of(request.user.school_id), many=True).data)

    @extend_schema(request=SupplierCreateSerializer, responses={201: SupplierSerializer})
    def post(self, request):
        data = _valid(SupplierCreateSerializer, request.data)
        supplier = _apply(services.create_supplier, request.user.school, warn=not data.pop("anyway", False), **data)
        return Response(SupplierSerializer(supplier).data, status=201)


class SupplierDetailView(OfficeView):
    @extend_schema(request=SupplierSerializer, responses=SupplierSerializer)
    def patch(self, request, pk):
        supplier = selectors.get_or_404(selectors.suppliers_of(request.user.school_id), pk)
        services.update_contact(supplier, **_valid(SupplierSerializer, request.data, partial=True))
        return Response(SupplierSerializer(supplier).data)


class SupplyListView(OfficeView):
    @extend_schema(responses=SupplySerializer(many=True))
    def get(self, request):
        return Response(SupplySerializer(selectors.supplies_of(request.user.school_id), many=True).data)

    @extend_schema(request=SupplySerializer, responses={201: SupplySerializer})
    def post(self, request):
        supply = _apply(services.create_supply, request.user, **_valid(SupplySerializer, request.data))
        return Response(SupplySerializer(supply).data, status=201)


class SupplyDetailView(OfficeView):
    def supply(self, pk):
        return selectors.get_or_404(selectors.supplies_of(self.request.user.school_id), pk)

    @extend_schema(request=SupplyEditSerializer, responses=SupplyEditSerializer)
    def patch(self, request, pk):
        data = _valid(SupplyEditSerializer, request.data, partial=True)
        return Response(SupplySerializer(_apply(services.update_supply, request.user, self.supply(pk), **data)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.remove_supply(request.user, self.supply(pk))
        return Response(status=204)


class SupplyStockView(OfficeView):
    @extend_schema(request=StockChangeSerializer, responses=SupplySerializer)
    def post(self, request, pk):
        supply = selectors.get_or_404(selectors.supplies_of(request.user.school_id), pk)
        return Response(SupplySerializer(_apply(services.change_stock, request.user, supply, **_valid(StockChangeSerializer, request.data))).data)


class InvoiceListView(OfficeView):
    trial = "read"

    @extend_schema(parameters=[InvoiceFilterSerializer], responses=InvoiceSerializer(many=True))
    def get(self, request):
        invoices = selectors.invoices_of(request.user.school_id)
        if _valid(InvoiceFilterSerializer, request.query_params)["owed"]:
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
    @extend_schema(parameters=[PeriodSerializer], responses=ReceiptSerializer(many=True))
    def get(self, request):
        period = _valid(PeriodSerializer, request.query_params)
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
        expense = _apply(services.create_expense, request.user, warn=not data.pop("anyway", False), **data)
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
        data = _valid(StaffWriteSerializer, request.data)
        data.pop("status", None)  # a new user is always Invited
        user = account_services.create_user_in_own_school(actor=request.user, **data)
        return Response(SchoolUserSerializer(user).data, status=201)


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

    @extend_schema(request=PasswordSerializer, responses={204: None})
    def post(self, request, pk):
        """The admin types the new password."""
        user = selectors.get_or_404(selectors.staff_of(request.user.school_id), pk)
        account_services.reset_user_password(actor=request.user, user=user, password=_valid(PasswordSerializer, request.data)["password"])
        return Response(status=204)


class ActivityView(APIView):
    permission_classes = [IsAccountingAdmin]

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request):
        return Response(AuditEventSerializer(recent_events_of_school(request.user.school_id), many=True).data)


@method_decorator(csrf_protect, name="dispatch")
class DemoView(APIView):
    """Open to anyone: it only ever opens a sample school of their own."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "demo"

    @extend_schema(request=DemoSerializer, responses={200: MeSerializer, 409: None, 429: None})
    def post(self, request):
        serializer = DemoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        old = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH)
        school = demo.school_of(old)
        try:
            user = demo.start(serializer.validated_data["role"], school)
        except demo.DemosFull:
            return Response({"detail": "Every demo school is in use. Try again in an hour."}, status=409)
        if school:
            account_services.revoke_refresh_token(old)
        access, refresh = account_services.issue_tokens(user)
        response = Response(MeSerializer(user).data)
        set_auth_cookies(response, access, refresh)
        return response
