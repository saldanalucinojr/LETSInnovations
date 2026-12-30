from decimal import Decimal

from rest_framework import serializers

from accounting.models import Method
from accounting.serializers import BusinessSerializer
from accounts.serializers import full_name, government_number, phone_field

from .models import Employee, EmployeeRegistration, Payroll, Payslip


def _money(**kwargs):
    return serializers.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class GovernmentNumbersFields(serializers.Serializer):
    sss_no = government_number("SSS number", 10)
    philhealth_no = government_number("PhilHealth number", 12)
    pagibig_no = government_number("Pag-IBIG number", 12)
    tin = government_number("TIN", 9, 12, 14)


class PayrollEmployeeSerializer(GovernmentNumbersFields, serializers.ModelSerializer):
    monthly_salary = _money(min_value=Decimal("1"))

    class Meta:
        model = Employee
        fields = ["id", "code", "name", "position", "monthly_salary", "minimum_wage", "phone", "email", "address", "sss_no", "philhealth_no", "pagibig_no", "tin"]
        read_only_fields = ["code"]


class EmployeeListSerializer(PayrollEmployeeSerializer):
    has_payslips = serializers.BooleanField(read_only=True, help_text="Removing them then keeps the record.")
    login = serializers.CharField(source="user.email", default="", read_only=True, help_text="Empty until the office gives them a log in.")

    class Meta(PayrollEmployeeSerializer.Meta):
        fields = [*PayrollEmployeeSerializer.Meta.fields, "has_payslips", "login"]


class EmployeeSubmitSerializer(GovernmentNumbersFields):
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
        data.pop("consent")
        data["name"] = full_name(data.pop("first_name"), data.pop("middle_name"), data.pop("last_name"))
        return data


class EmployeeRegistrationSerializer(serializers.ModelSerializer):
    on_file = serializers.CharField(source="on_file.code", default="", read_only=True, help_text="The ID of an employee with the same name, if any.")

    class Meta:
        model = EmployeeRegistration
        fields = ["id", "number", "name", "position", "phone", "email", "address", "sss_no", "philhealth_no", "pagibig_no", "tin", "consent_name", "created_at", "on_file"]


class EmployeeLinkSerializer(serializers.Serializer):
    school = serializers.CharField(source="name", read_only=True)
    slug = serializers.CharField(read_only=True)
    open = serializers.BooleanField(source="employee_registration_open")


class PayslipSerializer(serializers.ModelSerializer):
    """The office may change only the fields below that are not read-only."""

    name = serializers.CharField(source="employee.name", read_only=True)
    code = serializers.CharField(source="employee.code", read_only=True)
    position = serializers.CharField(source="employee.position", read_only=True)
    absences, overtime, allowance, loans, other_deductions = (_money(min_value=Decimal("0"), required=False) for _ in range(5))

    class Meta:
        model = Payslip
        fields = ["id", "name", "code", "position", "monthly_salary", "minimum_wage", "basic", "absences", "overtime", "allowance", "loans", "other_deductions", "note",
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
