from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import SAFE_METHODS, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounting.selectors import get_or_404, staff_of, school_of_link_or_404
from accounting.serializers import ImportResultSerializer
from accounting.views import LIST_LIMIT, OfficeView, StudentImportView, _apply, _valid
from accounts.permissions import IsAccountingAdmin, IsAccountingUser, IsEmployee, IsFinanceOfficer
from accounts.serializers import ChosenLoginSerializer
from enrollment.services import new_transaction_no

from . import rates, selectors, services
from .serializers import (
    AgencySerializer,
    EmployeeCreateSerializer,
    EmployeeLinkSerializer,
    EmployeeListUploadSerializer,
    EmployeeListSerializer,
    EmployeeRegistrationSerializer,
    EmployeeRowSerializer,
    EmployeeSubmitSerializer,
    DeductionSerializer,
    OwnPayslipsSerializer,
    PayrollRatesSerializer,
    RatesSerializer,
    PayrollCreateSerializer,
    PayrollDetailSerializer,
    PayrollEmployeeSerializer,
    PayrollFinalizeSerializer,
    PayrollSerializer,
    PayslipSerializer,
)


class EmployeeListView(OfficeView):
    @extend_schema(parameters=[OpenApiParameter("removed", bool, description="1 lists those the office removed instead.")], responses=EmployeeListSerializer(many=True))
    def get(self, request):
        listed = selectors.removed_employees_of if request.query_params.get("removed") == "1" else selectors.employees_of
        return Response(EmployeeListSerializer(selectors.with_login(listed(request.user.school_id)), many=True).data)

    @extend_schema(request=EmployeeCreateSerializer, responses={201: PayrollEmployeeSerializer})
    def post(self, request):
        data = _valid(EmployeeCreateSerializer, request.data)
        staff_id = data.pop("staff_id", None)
        staff = get_or_404(staff_of(request.user.school_id), staff_id) if staff_id else None
        employee = _apply(services.create_employee, request.user, staff=staff, warn=not data.pop("anyway", False), **data)
        return Response(PayrollEmployeeSerializer(employee).data, status=201)


class EmployeeImportView(OfficeView):
    @extend_schema(request=inline_serializer("EmployeeImport", {"employees": EmployeeRowSerializer(many=True)}), responses=ImportResultSerializer)
    def post(self, request):
        """All or nothing. When a line is wrong the answer is 400 with problems: [{row, text}], row counted from 0."""
        rows = EmployeeRowSerializer(data=_valid(EmployeeListUploadSerializer, request.data)["employees"], many=True)
        if not rows.is_valid():
            return StudentImportView.refused((n, " ".join(f"{field.replace('_', ' ').capitalize()}: {m}" for field, messages in errors.items() for m in messages))
                                             for n, errors in rows.errors.items())
        try:
            return Response(services.import_employees(request.user, rows.validated_data))
        except services.ListRefused as e:
            return StudentImportView.refused(e.problems)


class EmployeeDetailView(OfficeView):
    @extend_schema(request=PayrollEmployeeSerializer, responses=PayrollEmployeeSerializer)
    def patch(self, request, pk):
        employee = get_or_404(selectors.employees_of(request.user.school_id), pk)
        _apply(services.update_employee, request.user, employee, **_valid(PayrollEmployeeSerializer, request.data, partial=True))
        return Response(PayrollEmployeeSerializer(employee).data)

    @extend_schema(responses={200: inline_serializer("EmployeeRemoved", {"kept": serializers.BooleanField(help_text="They had payslips, so they can be brought back.")})})
    def delete(self, request, pk):
        employee = get_or_404(selectors.employees_of(request.user.school_id), pk)
        return Response({"kept": _apply(services.remove_employee, request.user, employee)})


class EmployeeRestoreView(OfficeView):
    @extend_schema(request=None, responses=PayrollEmployeeSerializer)
    def post(self, request, pk):
        employee = get_or_404(selectors.removed_employees_of(request.user.school_id), pk)
        return Response(PayrollEmployeeSerializer(_apply(services.restore_employee, request.user, employee)).data)


class EmployeeLoginView(OfficeView):
    @extend_schema(request=ChosenLoginSerializer, responses={204: None})
    def post(self, request, pk):
        """Gives an employee their log in, or a new username and password when they already have one."""
        employee = get_or_404(selectors.employees_of(request.user.school_id), pk)
        typed = _valid(ChosenLoginSerializer, request.data, context={"user_id": employee.user_id})
        _apply(services.give_login, request.user, employee, **typed)
        return Response(status=204)


class RegisterEmployeeView(APIView):
    """A school's public form: an employee types their own details once. The school is the one in the link."""

    authentication_classes = []
    permission_classes = [AllowAny]
    # No limit per address: many people register from one school's Wi-Fi. MAX_PENDING stops a flood.

    @extend_schema(responses=inline_serializer("RegisterEmployeeSchool", {"school": serializers.CharField(), "open": serializers.BooleanField()}))
    def get(self, request, slug):
        school = school_of_link_or_404(slug)
        return Response({"school": school.name, "open": school.accounting_forms_open})

    @extend_schema(request=EmployeeSubmitSerializer, responses={201: inline_serializer("RegisterEmployeeSent", {"number": serializers.CharField()})})
    def post(self, request, slug):
        school = school_of_link_or_404(slug)
        if hasattr(request.data, "get") and request.data.get("website"):
            return Response({"number": new_transaction_no()}, status=201)  # a hidden box only a bot fills in; nothing is saved and it is not told
        registration = _apply(services.submit_registration, school, _valid(EmployeeSubmitSerializer, request.data))
        return Response({"number": registration.number}, status=201)


class EmployeeLinkView(OfficeView):
    """The school's own link for employees. The form is always open."""

    @extend_schema(responses=EmployeeLinkSerializer)
    def get(self, request):
        return Response(EmployeeLinkSerializer(request.user.school).data)


class EmployeeRegistrationListView(OfficeView):
    @extend_schema(responses=EmployeeRegistrationSerializer(many=True))
    def get(self, request):
        return Response(EmployeeRegistrationSerializer(selectors.registrations_of(request.user.school_id), many=True).data)


class EmployeeRegistrationApproveView(OfficeView):
    @extend_schema(request=EmployeeCreateSerializer, responses={201: PayrollEmployeeSerializer})
    def post(self, request, pk):
        registration = selectors.find_registration(request.user.school_id, pk)  # None when someone else just checked it: the service says so
        data = _valid(EmployeeCreateSerializer, request.data, context={"registration": registration})
        for key in ("staff_id", "anyway"):  # for the Employees page only. The registration already says who has the same name
            data.pop(key, None)
        employee = _apply(services.approve_registration, request.user, pk, **data)
        return Response(PayrollEmployeeSerializer(employee).data, status=201)


class EmployeeRegistrationRemoveView(OfficeView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        _apply(services.remove_registration, request.user, pk)
        return Response(status=204)


class PayrollView(OfficeView):
    """What the payroll pages share. Both roles read. The finance officer makes and changes a draft; the accounting admin
    only approves or voids, so nobody approves a payroll they typed themselves."""

    write_permission = IsFinanceOfficer

    def get_permissions(self):
        return [IsAccountingUser() if self.request.method in SAFE_METHODS else self.write_permission()]

    def payroll(self, pk):
        return get_or_404(selectors.payrolls_of(self.request.user.school_id), pk)

    def answer(self, pk, status=200):
        payroll = self.payroll(pk)
        slips = list(selectors.payslips_of(self.request.user.school_id).filter(payroll=payroll))
        shares = selectors.government_shares(slips)
        return Response({**PayrollSerializer(payroll).data, "payslips": PayslipSerializer(slips, many=True).data, "government": AgencySerializer(shares, many=True).data}, status=status)


class PayrollListView(PayrollView):
    @extend_schema(responses=PayrollSerializer(many=True))
    def get(self, request):
        return Response(PayrollSerializer(selectors.payrolls_of(request.user.school_id)[:LIST_LIMIT], many=True).data)

    @extend_schema(request=PayrollCreateSerializer, responses={201: PayrollDetailSerializer})
    def post(self, request):
        return self.answer(_apply(services.create_payroll, request.user, **_valid(PayrollCreateSerializer, request.data)).pk, 201)


class PayrollDetailView(PayrollView):
    @extend_schema(responses=PayrollDetailSerializer)
    def get(self, request, pk):
        return self.answer(pk)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        """Only a draft."""
        _apply(services.delete_draft, request.user, self.payroll(pk))
        return Response(status=204)


class DeductionListView(OfficeView):
    """The repeating deductions. Both office roles change them."""

    @extend_schema(responses=DeductionSerializer(many=True))
    def get(self, request):
        return Response(DeductionSerializer(selectors.deductions_of(request.user.school_id), many=True).data)

    @extend_schema(request=DeductionSerializer, responses={201: DeductionSerializer})
    def post(self, request):
        data = _valid(DeductionSerializer, request.data)
        employee = get_or_404(selectors.employees_of(request.user.school_id), data.pop("employee_id"))
        return Response(DeductionSerializer(_apply(services.save_deduction, request.user, employee, **data)).data, status=201)


class DeductionDetailView(OfficeView):
    def deduction(self, pk):
        return get_or_404(selectors.deductions_of(self.request.user.school_id), pk)

    @extend_schema(request=DeductionSerializer, responses=DeductionSerializer)
    def patch(self, request, pk):
        deduction = self.deduction(pk)
        data = _valid(DeductionSerializer, request.data, partial=True)
        data.pop("employee_id", None)  # it stays with the same employee
        _apply(services.save_deduction, request.user, deduction.employee, deduction, **data)
        return Response(DeductionSerializer(self.deduction(pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        _apply(services.delete_deduction, request.user, self.deduction(pk))
        return Response(status=204)


class PayrollRatesView(OfficeView):
    """The government rates of this school. PUT changes them, DELETE goes back to the official ones."""

    def answer(self):
        school_id = self.request.user.school_id
        return Response({"custom": selectors.own_rates(school_id), "rates": selectors.rates_of(school_id), "official": rates.OFFICIAL})

    @extend_schema(responses=PayrollRatesSerializer)
    def get(self, request):
        return self.answer()

    @extend_schema(request=RatesSerializer, responses=PayrollRatesSerializer)
    def put(self, request):
        _apply(services.set_rates, request.user, _valid(RatesSerializer, request.data))
        return self.answer()

    @extend_schema(responses=PayrollRatesSerializer)
    def delete(self, request):
        _apply(services.set_rates, request.user, None)
        return self.answer()


class PayslipView(PayrollView):
    """Only while the payroll is a draft. Both office roles change the amounts; only the finance officer takes someone out."""

    def get_permissions(self):
        return [IsAccountingUser()] if self.request.method == "PATCH" else super().get_permissions()

    def slip(self, pk):
        return get_or_404(selectors.payslips_of(self.request.user.school_id), pk)

    @extend_schema(request=PayslipSerializer, responses=PayrollDetailSerializer)
    def patch(self, request, pk):
        slip = _apply(services.update_payslip, self.slip(pk), **_valid(PayslipSerializer, request.data, partial=True))
        return self.answer(slip.payroll_id)

    @extend_schema(responses=PayrollDetailSerializer)
    def delete(self, request, pk):
        slip = self.slip(pk)
        _apply(services.remove_payslip, slip)
        return self.answer(slip.payroll_id)


class PayrollFinalizeView(PayrollView):
    """The approval of the accounting admin."""

    write_permission = IsAccountingAdmin

    @extend_schema(request=PayrollFinalizeSerializer, responses=PayrollDetailSerializer)
    def post(self, request, pk):
        _apply(services.finalize_payroll, request.user, self.payroll(pk), **_valid(PayrollFinalizeSerializer, request.data))
        return self.answer(pk)


class PayrollVoidView(PayrollView):
    write_permission = IsAccountingAdmin

    @extend_schema(request=None, responses=PayrollDetailSerializer)
    def post(self, request, pk):
        _apply(services.void_payroll, request.user, self.payroll(pk))
        return self.answer(pk)


class OwnPayslipsView(APIView):
    """The one page of an employee. It takes no id: the record is the one tied to their log in."""

    trial = "read"

    permission_classes = [IsEmployee]

    @extend_schema(responses=OwnPayslipsSerializer)
    def get(self, request):
        return Response(OwnPayslipsSerializer(selectors.payslips_of_employee_or_404(request.user)).data)
