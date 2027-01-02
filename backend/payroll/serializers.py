from decimal import Decimal

from rest_framework import serializers

from accounting.models import Method
from accounting.serializers import BusinessSerializer
from accounts import roles
from accounts.serializers import ChosenLoginSerializer, LoginIdField, NewPasswordField, compose_name, full_name, government_number, phone_field

from .models import Deduction, Employee, EmployeeRegistration, Payroll, Payslip, PayslipDeduction


def _money(**kwargs):
    return serializers.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class GovernmentNumbersFields(serializers.Serializer):
    sss_no = government_number("SSS number", 10)
    philhealth_no = government_number("PhilHealth number", 12)
    pagibig_no = government_number("Pag-IBIG number", 12)
    tin = government_number("TIN", 9, 12, 14)


class PayrollEmployeeSerializer(GovernmentNumbersFields, serializers.ModelSerializer):
    name = serializers.CharField(max_length=150, required=False, help_text="Or the three parts, which build it.")
    first_name = serializers.CharField(max_length=70, required=False)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False)
    monthly_salary = _money(min_value=Decimal("1"))

    class Meta:
        model = Employee
        fields = ["id", "code", "name", "first_name", "middle_name", "last_name", "position", "monthly_salary", "minimum_wage", "phone", "email", "address", "sss_no", "philhealth_no", "pagibig_no", "tin"]
        read_only_fields = ["code"]

    def validate_position(self, value):
        """However it is typed, "finance officer" is the one position that opens the Accounting System."""
        return roles.FINANCE_OFFICER if value.lower() == roles.FINANCE_OFFICER.lower() else value

    def validate(self, data):
        if "name" in data and "last_name" not in data:
            data |= {"first_name": "", "middle_name": "", "last_name": ""}  # a typed full name makes the parts stale
        else:
            compose_name(data, creating=not self.partial)
        return data


class EmployeeRowSerializer(PayrollEmployeeSerializer):
    """One line of an uploaded list. It makes no log in."""

    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)


class EmployeeListUploadSerializer(serializers.Serializer):
    employees = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=500,
                                      error_messages={"max_length": "Upload up to 500 employees at a time.", "min_length": "The list has no employees."})


class EmployeeCreateSerializer(ChosenLoginSerializer, PayrollEmployeeSerializer):
    username = LoginIdField(required=False, allow_blank=True, write_only=True)
    password = NewPasswordField(required=False, allow_blank=True)
    staff_id = serializers.IntegerField(required=False, write_only=True, help_text="A finance officer who has a log in but no salary yet.")
    anyway = serializers.BooleanField(required=False, write_only=True, help_text="Save it even though it looks like one already on file (409).")

    class Meta(PayrollEmployeeSerializer.Meta):
        fields = [*PayrollEmployeeSerializer.Meta.fields, "staff_id", "username", "password", "anyway"]


class EmployeeListSerializer(PayrollEmployeeSerializer):
    has_payslips = serializers.BooleanField(read_only=True, help_text="Removing them then keeps the record.")
    login = serializers.CharField(source="user.email", default="", read_only=True, help_text="Empty until the office gives them a log in.")
    login_id = serializers.IntegerField(source="user_id", read_only=True, allow_null=True)
    login_role = serializers.CharField(source="user.role", default="", read_only=True, help_text="What the log in opens.")
    login_status = serializers.CharField(source="user.status", default="", read_only=True)

    class Meta(PayrollEmployeeSerializer.Meta):
        fields = [*PayrollEmployeeSerializer.Meta.fields, "has_payslips", "login", "login_id", "login_role", "login_status"]


class EmployeeSubmitSerializer(ChosenLoginSerializer, GovernmentNumbersFields):
    """What the public form sends. It never asks for a salary: the office types that."""

    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, allow_blank=True, default="")
    position = serializers.CharField(max_length=80)
    phone = phone_field(required=True)
    email = serializers.EmailField(max_length=254, allow_blank=True, default="")
    address = serializers.CharField(max_length=300)
    consent = serializers.BooleanField()
    consent_name = serializers.CharField(max_length=150)

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Agree to the privacy notice to send the form.")
        return value

    def validate(self, data):
        data = super().validate(data)
        data.pop("consent")
        data["name"] = full_name(data["first_name"], data["middle_name"], data["last_name"])
        return data


class EmployeeRegistrationSerializer(serializers.ModelSerializer):
    on_file = serializers.CharField(source="on_file.code", default="", read_only=True, help_text="The ID of an employee with the same name, if any.")

    has_password = serializers.BooleanField(read_only=True, help_text="They chose a password on the form. It is never shown.")

    class Meta:
        model = EmployeeRegistration
        fields = ["id", "number", "name", "first_name", "middle_name", "last_name", "position", "phone", "email", "address", "sss_no", "philhealth_no", "pagibig_no", "tin", "consent_name", "created_at", "on_file", "username", "has_password"]


class EmployeeLinkSerializer(serializers.Serializer):
    school = serializers.CharField(source="name", read_only=True)
    slug = serializers.CharField(read_only=True)
    open = serializers.BooleanField(source="accounting_forms_open")


class PayslipDeductionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayslipDeduction
        fields = ["name", "amount", "scheduled", "balance"]


class DeductionSerializer(serializers.ModelSerializer):
    employee = serializers.IntegerField(source="employee_id")
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    name = serializers.CharField(max_length=60)
    amount = _money(min_value=Decimal("0.01"), help_text="For one month.")
    total = _money(min_value=Decimal("0.01"), required=False, allow_null=True, help_text="Of a loan. Empty when it never finishes.")
    balance = serializers.SerializerMethodField()
    unpaid = serializers.SerializerMethodField()

    class Meta:
        model = Deduction
        fields = ["id", "employee", "employee_name", "name", "amount", "schedule", "total", "balance", "unpaid"]

    def get_balance(self, d) -> str | None:
        return None if d.total is None else f"{max(d.total - getattr(d, 'taken', 0), 0):.2f}"

    def get_unpaid(self, d) -> str:
        """What short pay left for the next payroll."""
        return f"{max(getattr(d, 'due', 0) - getattr(d, 'taken', 0), 0):.2f}"


class TaxRowField(serializers.ListField):
    child = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))

    def __init__(self, **kwargs):
        super().__init__(min_length=3, max_length=3, **kwargs)


class RatesSerializer(serializers.Serializer):
    sss_employee, sss_employer, philhealth, pagibig_employee, pagibig_employer = (
        serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("50")) for _ in range(5))
    sss_min_credit, sss_max_credit, philhealth_floor, philhealth_ceiling, pagibig_ceiling = (_money(min_value=Decimal("0")) for _ in range(5))
    tax_monthly = serializers.ListField(child=TaxRowField(), min_length=1, max_length=10, help_text="[from, tax on that much, percent on the rest]")
    tax_semi_monthly = serializers.ListField(child=TaxRowField(), min_length=1, max_length=10)

    def validate(self, data):
        for low, high, field in (("sss_min_credit", "sss_max_credit", "SSS"), ("philhealth_floor", "philhealth_ceiling", "PhilHealth")):
            if data[low] > data[high]:
                raise serializers.ValidationError({low: f"The lowest {field} salary is above the highest."})
        for key in ("tax_monthly", "tax_semi_monthly"):
            if any(percent > 100 for _, _, percent in data[key]):
                raise serializers.ValidationError({key: "A tax percent cannot be above 100."})
        return {k: [[str(v) for v in row] for row in value] if k.startswith("tax_") else str(value) for k, value in data.items()}


class PayrollRatesSerializer(serializers.Serializer):
    custom = serializers.BooleanField(help_text="The school changed them.")
    rates = RatesSerializer()
    official = RatesSerializer()


class PayslipSerializer(serializers.ModelSerializer):
    """The office may change only the fields below that are not read-only."""

    name = serializers.CharField(source="employee.name", read_only=True)
    code = serializers.CharField(source="employee.code", read_only=True)
    position = serializers.CharField(source="employee.position", read_only=True)
    absences, overtime, allowance, loans, other_deductions = (_money(min_value=Decimal("0"), required=False) for _ in range(5))
    sss_override, philhealth_override, pagibig_override, tax_override = (_money(min_value=Decimal("0"), required=False, allow_null=True) for _ in range(4))
    deductions = PayslipDeductionSerializer(source="lines", many=True, read_only=True)

    class Meta:
        model = Payslip
        fields = ["id", "name", "code", "position", "monthly_salary", "minimum_wage", "basic", "absences", "overtime", "allowance", "loans", "other_deductions", "note",
                  "sss_override", "philhealth_override", "pagibig_override", "tax_override", "deductions",
                  "gross", "sss", "philhealth", "pagibig", "tax", "net", "sss_employer", "philhealth_employer", "pagibig_employer"]
        read_only_fields = ["monthly_salary", "minimum_wage", "basic", "gross", "sss", "philhealth", "pagibig", "tax", "net", "sss_employer", "philhealth_employer", "pagibig_employer"]


class PayrollSerializer(serializers.ModelSerializer):
    number = serializers.SerializerMethodField()
    people = serializers.IntegerField(read_only=True)
    gross = _money(read_only=True)
    net = _money(read_only=True)
    prepared_by = serializers.CharField(source="created_by.name", read_only=True)
    finalized_by = serializers.CharField(source="finalized_by.name", default="", read_only=True)

    class Meta:
        model = Payroll
        fields = ["id", "number", "part", "start", "end", "pay_date", "status", "people", "gross", "net", "prepared_by", "finalized_by", "finalized_at", "updated_at"]

    def get_number(self, p) -> str:
        return f"PR-{p.number:04d}"


class AgencySerializer(serializers.Serializer):
    agency = serializers.CharField()
    employees = _money(help_text="Taken from the employees' pay.")
    school = _money(help_text="Added by the school.")
    total = _money()


class PayrollDetailSerializer(PayrollSerializer):
    payslips = PayslipSerializer(many=True)
    government = AgencySerializer(many=True)

    class Meta(PayrollSerializer.Meta):
        fields = [*PayrollSerializer.Meta.fields, "payslips", "government"]


class PayrollCreateSerializer(serializers.Serializer):
    month = serializers.DateField(help_text="Any day of the month.")
    part = serializers.ChoiceField(Payroll.Part.choices)
    pay_date = serializers.DateField()

    def validate(self, data):
        if not 2000 <= data["month"].year <= 2100:
            raise serializers.ValidationError({"month": "Check the year."})
        if data["pay_date"] < data["month"].replace(day=1):
            raise serializers.ValidationError({"pay_date": "The pay date is before the month of this payroll."})
        return data


class PayrollFinalizeSerializer(serializers.Serializer):
    seen = serializers.DateTimeField(help_text="The updated_at of the payroll being approved.")
    paid_with = serializers.ChoiceField(Method.choices, allow_blank=True, default="", help_text="Empty when the salaries are paid later.")


class OwnPayslipSerializer(PayslipSerializer):
    number = serializers.SerializerMethodField()
    start = serializers.DateField(source="payroll.start")
    end = serializers.DateField(source="payroll.end")
    pay_date = serializers.DateField(source="payroll.pay_date")

    class Meta(PayslipSerializer.Meta):
        fields = [*PayslipSerializer.Meta.fields, "number", "start", "end", "pay_date"]

    def get_number(self, p) -> str:
        return f"PR-{p.payroll.number:04d}"


class OwnPayslipsSerializer(serializers.Serializer):
    """What an employee sees after they log in."""

    school = BusinessSerializer()
    employee = PayrollEmployeeSerializer()
    payslips = OwnPayslipSerializer(many=True)
